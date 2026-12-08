import {
  afterEveryRender,
  Component,
  computed,
  ElementRef,
  inject,
  Input,
  signal,
} from '@angular/core';
import {
  AssistantProps,
  CatalogItem,
  Citation,
  PreferenceKey,
  SessionMessage,
  TyrEvents,
} from '@tyr/shared';

const PREFERENCE_LABELS: Record<PreferenceKey, string> = {
  preferredSpecies: 'Saved species',
  preferredCategory: 'Saved category',
  preferredBudgetCents: 'Saved budget',
};

const USD_FORMATTER = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
});

export function safeCitationUrl(url: string | null): string | null {
  if (!url) {
    return null;
  }
  const trimmed = url.trim();
  if (!trimmed) {
    return null;
  }
  if (trimmed.startsWith('/')) {
    if (trimmed.startsWith('//') || trimmed.startsWith('/\\') || /[\s\x00-\x1f]/.test(trimmed)) {
      return null;
    }
    return trimmed;
  }
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

function countAssistantMessages(messages: readonly SessionMessage[]): number {
  let count = 0;
  for (const message of messages) {
    if (message.role === 'assistant') {
      count += 1;
    }
  }
  return count;
}

function lastAssistantTurnId(messages: readonly SessionMessage[]): string | null {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    if (messages[i].role === 'assistant') {
      return messages[i].turnId;
    }
  }
  return null;
}

@Component({
  selector: 'tyr-assistant-root',
  styleUrl: './app.css',
  templateUrl: './app.html',
})
export class App {
  private readonly hostRef = inject<ElementRef<HTMLElement>>(ElementRef);

  readonly snapshotState = signal<AssistantProps['snapshot'] | null>(null);
  readonly skillsState = signal<AssistantProps['skills']>([]);
  readonly draftText = signal<string>('');
  readonly expandedCitationIds = signal<ReadonlySet<string>>(new Set());

  readonly isBusy = computed(() => this.snapshotState()?.busy ?? false);
  readonly notice = computed(() => this.snapshotState()?.notice ?? null);
  readonly workflow = computed(() => this.snapshotState()?.workflow ?? null);
  readonly isCollecting = computed(() => this.workflow()?.state === 'collecting');
  readonly preferences = computed(() => this.snapshotState()?.preferences ?? []);
  readonly canRetry = computed(() => {
    const kind = this.notice()?.kind;
    return kind === 'error' || kind === 'warn';
  });
  readonly canSubmit = computed(() => !this.isBusy() && this.draftText().trim().length > 0);
  readonly composerPlaceholder = computed(() => {
    const currentWorkflow = this.workflow();
    if (currentWorkflow?.state === 'collecting' && currentWorkflow.pendingQuestion) {
      return currentWorkflow.pendingQuestion;
    }
    return 'Ask about pet products, services, or store policies…';
  });

  private hasInitializedSnapshot = false;
  private baselineSessionId: string | null = null;
  private baselineMessageCount = 0;
  private baselineAssistantCount = 0;
  private pendingFocusTurnId: string | null = null;

  constructor() {
    afterEveryRender(() => {
      const turnId = this.pendingFocusTurnId;
      if (!turnId) {
        return;
      }
      this.pendingFocusTurnId = null;
      const headers = this.hostRef.nativeElement.querySelectorAll<HTMLElement>(
        '[data-assistant-header]',
      );
      for (const header of headers) {
        if (header.dataset['assistantHeader'] === turnId) {
          header.focus();
          break;
        }
      }
    });
  }

  @Input()
  get snapshot(): AssistantProps['snapshot'] | null {
    return this.snapshotState();
  }
  set snapshot(value: AssistantProps['snapshot'] | null) {
    this.handleSnapshotTransition(value);
    this.snapshotState.set(value);
  }

  @Input()
  get skills(): AssistantProps['skills'] {
    return this.skillsState();
  }
  set skills(value: AssistantProps['skills']) {
    this.skillsState.set(value ?? []);
  }

  @Input()
  get draft(): string {
    return this.draftText();
  }
  set draft(value: string) {
    this.draftText.set(value ?? '');
  }

  orderedCitations(citations: readonly Citation[]): Citation[] {
    const products: Citation[] = [];
    const policies: Citation[] = [];
    for (const citation of citations) {
      if (citation.kind === 'product') {
        products.push(citation);
      } else {
        policies.push(citation);
      }
    }
    return [...products, ...policies];
  }

  citationKey(message: SessionMessage, citation: Citation, index: number): string {
    return `${message.turnId}:${message.role}:${citation.id}:${index}`;
  }

  isCitationExpanded(message: SessionMessage, citation: Citation, index: number): boolean {
    return this.expandedCitationIds().has(this.citationKey(message, citation, index));
  }

  toggleCitation(message: SessionMessage, citation: Citation, index: number): void {
    const key = this.citationKey(message, citation, index);
    const next = new Set(this.expandedCitationIds());
    if (next.has(key)) {
      next.delete(key);
    } else {
      next.add(key);
    }
    this.expandedCitationIds.set(next);
  }

  safeCitationUrl(url: string | null): string | null {
    return safeCitationUrl(url);
  }

  formatPriceCents(priceCents: number): string {
    return USD_FORMATTER.format(priceCents / 100);
  }

  formatAppliedPreference(key: PreferenceKey): string {
    const active = this.preferences().find((pref) => pref.key === key);
    return active
      ? `Using your saved preference: ${active.label}`
      : `Using your saved preference: ${PREFERENCE_LABELS[key]}`;
  }

  openProduct(productId: string): void {
    this.emitEvent('tyr:product-open', { productId });
  }

  addToCart(item: CatalogItem): void {
    if (!item.inStock) {
      return;
    }
    this.emitEvent('tyr:cart-add', { productId: item.productId, quantity: 1 });
  }

  sendFollowUp(message: string): void {
    const trimmed = message.trim();
    if (this.isBusy() || !trimmed) {
      return;
    }
    this.emitEvent('tyr:turn-intent', { message: trimmed });
  }

  clearPreference(key: PreferenceKey): void {
    this.emitEvent('tyr:preference-clear', { key });
  }

  resetSession(): void {
    this.draftText.set('');
    this.expandedCitationIds.set(new Set());
    this.pendingFocusTurnId = null;
    this.emitEvent('tyr:session-reset', {});
  }

  retryTurn(): void {
    this.emitEvent('tyr:retry', {});
  }

  onDraftInput(event: Event): void {
    const target = event.target as HTMLTextAreaElement | HTMLInputElement | null;
    this.draftText.set(target?.value ?? '');
  }

  onComposerKeydown(event: KeyboardEvent): void {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      this.submitDraft();
    }
  }

  submitTurn(event: Event): void {
    event.preventDefault();
    this.submitDraft();
  }

  private submitDraft(): void {
    if (this.isBusy()) {
      return;
    }
    const message = this.draftText().trim();
    if (!message) {
      return;
    }
    this.emitEvent('tyr:turn-intent', { message });
  }

  private handleSnapshotTransition(next: AssistantProps['snapshot'] | null): void {
    const previous = this.snapshotState();
    if (!next) {
      this.hasInitializedSnapshot = false;
      this.baselineSessionId = null;
      this.baselineMessageCount = 0;
      this.baselineAssistantCount = 0;
      this.pendingFocusTurnId = null;
      return;
    }

    const nextAssistantCount = countAssistantMessages(next.messages);

    if (!this.hasInitializedSnapshot) {
      this.hasInitializedSnapshot = true;
      this.baselineSessionId = next.sessionId;
      this.baselineMessageCount = next.messages.length;
      this.baselineAssistantCount = nextAssistantCount;
      this.pendingFocusTurnId = null;
      return;
    }

    if (next.sessionId !== this.baselineSessionId) {
      this.baselineSessionId = next.sessionId;
      this.baselineMessageCount = next.messages.length;
      this.baselineAssistantCount = nextAssistantCount;
      this.draftText.set('');
      this.expandedCitationIds.set(new Set());
      this.pendingFocusTurnId = null;
      return;
    }

    const noticeBlocksClear = next.notice?.kind === 'error' || next.notice?.kind === 'warn';
    if (next.busy) {
      return;
    }

    if (noticeBlocksClear) {
      this.baselineMessageCount = next.messages.length;
      this.baselineAssistantCount = nextAssistantCount;
      return;
    }

    const messageGrew =
      next.messages.length > this.baselineMessageCount ||
      nextAssistantCount > this.baselineAssistantCount;
    if (messageGrew) {
      this.draftText.set('');
    }

    if (previous) {
      const prevAssistantTurn = lastAssistantTurnId(previous.messages);
      const nextAssistantTurn = lastAssistantTurnId(next.messages);
      if (nextAssistantTurn !== null && nextAssistantTurn !== prevAssistantTurn) {
        this.pendingFocusTurnId = nextAssistantTurn;
      }
    }

    this.baselineMessageCount = next.messages.length;
    this.baselineAssistantCount = nextAssistantCount;
  }

  private emitEvent<K extends keyof TyrEvents>(name: K, detail: TyrEvents[K]): void {
    this.hostRef.nativeElement.dispatchEvent(
      new CustomEvent<TyrEvents[K]>(name, {
        detail,
        bubbles: true,
        composed: true,
      }),
    );
  }
}
