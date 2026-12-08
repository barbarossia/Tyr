import { TestBed } from '@angular/core/testing';
import {
  AssistantProps,
  CatalogItem,
  SessionSnapshot,
  TyrEvents,
} from '@tyr/shared';
import { App, safeCitationUrl } from './app';

function createSnapshot(overrides: Partial<SessionSnapshot> = {}): SessionSnapshot {
  return {
    sessionId: 'sess-1',
    revision: 1,
    messages: [],
    workflow: {
      skill: null,
      version: null,
      state: 'idle',
      fields: {},
      pendingQuestion: null,
    },
    preferences: [],
    busy: false,
    notice: null,
    ...overrides,
  };
}

function createCatalogItem(overrides: Partial<CatalogItem> = {}): CatalogItem {
  return {
    productId: 'prod-1',
    name: 'Feather Wand Toy',
    species: ['cat'],
    category: 'toy',
    kind: 'product',
    priceCents: 1499,
    currency: 'USD',
    inStock: true,
    summary: 'Interactive wand toy for indoor cats.',
    imageAlt: 'Feather wand cat toy',
    ...overrides,
  };
}

describe('Assistant App', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
    }).compileComponents();
  });

  it('validates citation URLs safely', () => {
    expect(safeCitationUrl('https://tyr.demo/policies/returns')).toBe(
      'https://tyr.demo/policies/returns',
    );
    expect(safeCitationUrl('http://localhost:4173/catalog/prod-1')).toBe(
      'http://localhost:4173/catalog/prod-1',
    );
    expect(safeCitationUrl('/catalog/prod-1')).toBe('/catalog/prod-1');
    expect(safeCitationUrl('javascript:alert(1)')).toBeNull();
    expect(safeCitationUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
    expect(safeCitationUrl('//evil.example/phish')).toBeNull();
    expect(safeCitationUrl('/\\evil.example')).toBeNull();
    expect(safeCitationUrl('   ')).toBeNull();
    expect(safeCitationUrl(null)).toBeNull();
  });

  it('renders user and assistant turns, groups expandable citations, and escapes HTML', () => {
    const fixture = TestBed.createComponent(App);
    const snapshot = createSnapshot({
      messages: [
        {
          turnId: 't1',
          role: 'user',
          text: 'Need a toy <script>alert("xss")</script>',
          citations: [],
          products: [],
          followUp: null,
          preferencesApplied: [],
        },
        {
          turnId: 't1',
          role: 'assistant',
          text: 'Here is what I found <img src=x onerror=alert(1)>.',
          citations: [
            {
              id: 'pol-1',
              kind: 'policy',
              title: 'Return Policy',
              excerpt: '30-day returns <script>evil()</script>.',
              url: 'javascript:alert(1)',
            },
            {
              id: 'prod-1',
              kind: 'product',
              title: 'Feather Wand Toy',
              excerpt: 'Durable wand for playful cats.',
              url: '/catalog/prod-1',
            },
          ],
          products: [],
          followUp: null,
          preferencesApplied: [],
        },
      ],
    });

    fixture.componentRef.setInput('snapshot', snapshot);
    fixture.detectChanges();

    const host = fixture.nativeElement as HTMLElement;
    const turns = host.querySelectorAll('.transcript > li');
    expect(turns).toHaveLength(2);
    expect(turns[0].classList.contains('shopper')).toBe(true);
    expect(turns[1].classList.contains('assistant-turn')).toBe(true);

    // Unsafe HTML/script tags must be escaped as text, never parsed into DOM elements
    expect(host.querySelector('script')).toBeNull();
    expect(host.querySelector('img')).toBeNull();
    expect(turns[0].textContent).toContain('<script>alert("xss")</script>');
    expect(turns[1].textContent).toContain('<img src=x onerror=alert(1)>');

    // Product citations appear before policy citations
    const chips = Array.from(host.querySelectorAll<HTMLButtonElement>('.citation-chip'));
    expect(chips).toHaveLength(2);
    expect(chips[0].dataset['kind']).toBe('product');
    expect(chips[0].textContent).toContain('Feather Wand Toy');
    expect(chips[0].getAttribute('aria-expanded')).toBe('false');
    expect(chips[1].dataset['kind']).toBe('policy');
    expect(chips[1].textContent).toContain('Return Policy');

    // Expand product citation (safe relative URL)
    chips[0].click();
    fixture.detectChanges();
    expect(chips[0].getAttribute('aria-expanded')).toBe('true');
    const detailLink = host.querySelector<HTMLAnchorElement>('.citation-link');
    expect(detailLink?.getAttribute('href')).toBe('/catalog/prod-1');

    // Expand policy citation (unsafe URL rendered as plain text, no link, escaped excerpt)
    chips[1].click();
    fixture.detectChanges();
    expect(chips[1].getAttribute('aria-expanded')).toBe('true');
    const details = host.querySelectorAll('.citation-detail');
    expect(details).toHaveLength(2);
    expect(details[1].textContent).toContain('30-day returns <script>evil()</script>.');
    expect(details[1].querySelector('a')).toBeNull();
    expect(details[1].querySelector('.citation-url-plain')?.textContent).toBe('javascript:alert(1)');
    expect(host.querySelector('script')).toBeNull();
  });

  it('renders recommendation cards with USD prices from cents, service labels, stock states, and events', () => {
    const fixture = TestBed.createComponent(App);
    const host = fixture.nativeElement as HTMLElement;

    const opened: Array<TyrEvents['tyr:product-open']> = [];
    const added: Array<TyrEvents['tyr:cart-add']> = [];
    host.addEventListener('tyr:product-open', (event) => {
      opened.push((event as CustomEvent<TyrEvents['tyr:product-open']>).detail);
    });
    host.addEventListener('tyr:cart-add', (event) => {
      added.push((event as CustomEvent<TyrEvents['tyr:cart-add']>).detail);
    });

    const snapshot = createSnapshot({
      messages: [
        {
          turnId: 't2',
          role: 'assistant',
          text: 'Recommended options:',
          citations: [],
          products: [
            createCatalogItem({
              productId: 'toy-1',
              name: 'Catnip Mouse',
              kind: 'product',
              priceCents: 1999,
              inStock: true,
            }),
            createCatalogItem({
              productId: 'svc-1',
              name: 'Nail Trim Session',
              kind: 'service',
              category: 'grooming',
              priceCents: 2000,
              inStock: false,
            }),
          ],
          followUp: null,
          preferencesApplied: [],
        },
      ],
    });

    fixture.componentRef.setInput('snapshot', snapshot);
    fixture.detectChanges();

    const cards = Array.from(host.querySelectorAll<HTMLElement>('.recommendation-card'));
    expect(cards).toHaveLength(2);

    expect(cards[0].querySelector('.rec-price')?.textContent?.trim()).toBe('$19.99');
    expect(cards[0].querySelector('.kind-badge')?.textContent?.trim()).toBe('Product');
    expect(cards[0].querySelector('.stock-badge')?.textContent?.trim()).toBe('In stock');

    expect(cards[1].querySelector('.rec-price')?.textContent?.trim()).toBe('$20.00');
    expect(cards[1].querySelector('.kind-badge')?.textContent?.trim()).toBe('Fictional service');
    expect(cards[1].querySelector('.stock-badge')?.textContent?.trim()).toBe('Unavailable');

    const cartButtons = cards.map((card) => card.querySelector<HTMLButtonElement>('.cart-btn')!);
    expect(cartButtons[0].disabled).toBe(false);
    expect(cartButtons[1].disabled).toBe(true);

    // Open and add to cart events
    cards[0].querySelector<HTMLButtonElement>('.open-btn')?.click();
    cartButtons[0].click();
    cartButtons[1].click();

    expect(opened).toEqual([{ productId: 'toy-1' }]);
    expect(added).toEqual([{ productId: 'toy-1', quantity: 1 }]);
  });

  it('renders applied-preference provenance badges and emits tyr:preference-clear', () => {
    const fixture = TestBed.createComponent(App);
    const host = fixture.nativeElement as HTMLElement;

    const cleared: Array<TyrEvents['tyr:preference-clear']> = [];
    host.addEventListener('tyr:preference-clear', (event) => {
      cleared.push((event as CustomEvent<TyrEvents['tyr:preference-clear']>).detail);
    });

    const snapshot = createSnapshot({
      preferences: [
        { key: 'preferredSpecies', value: 'cat', label: 'shops for cats' },
        { key: 'preferredBudgetCents', value: 2500, label: 'under $25' },
      ],
      messages: [
        {
          turnId: 't3',
          role: 'assistant',
          text: 'Found cat toys within your saved budget.',
          citations: [],
          products: [],
          followUp: null,
          preferencesApplied: ['preferredSpecies', 'preferredCategory'],
        },
      ],
    });

    fixture.componentRef.setInput('snapshot', snapshot);
    fixture.detectChanges();

    const appliedBadges = Array.from(
      host.querySelectorAll<HTMLElement>('.applied-pref-badge'),
    );
    expect(appliedBadges).toHaveLength(2);
    expect(appliedBadges[0].textContent).toContain('Using your saved preference: shops for cats');
    expect(appliedBadges[1].textContent).toContain('Using your saved preference: Saved category');

    const clearButtons = Array.from(
      host.querySelectorAll<HTMLButtonElement>('.preference-clear-btn'),
    );
    expect(clearButtons).toHaveLength(2);
    clearButtons[1].click();

    expect(cleared).toEqual([{ key: 'preferredBudgetCents' }]);
  });

  it('emits tyr:turn-intent from follow-up, tyr:session-reset from New chat, and tyr:retry on warn/error', () => {
    const fixture = TestBed.createComponent(App);
    const host = fixture.nativeElement as HTMLElement;

    const intents: Array<TyrEvents['tyr:turn-intent']> = [];
    const resets: Array<TyrEvents['tyr:session-reset']> = [];
    const retries: Array<TyrEvents['tyr:retry']> = [];
    host.addEventListener('tyr:turn-intent', (event) => {
      intents.push((event as CustomEvent<TyrEvents['tyr:turn-intent']>).detail);
    });
    host.addEventListener('tyr:session-reset', (event) => {
      resets.push((event as CustomEvent<TyrEvents['tyr:session-reset']>).detail);
    });
    host.addEventListener('tyr:retry', (event) => {
      retries.push((event as CustomEvent<TyrEvents['tyr:retry']>).detail);
    });

    const snapshot = createSnapshot({
      notice: {
        kind: 'warn',
        text: "This chat was updated in another tab. Your message wasn't sent — send it again.",
      },
      messages: [
        {
          turnId: 't4',
          role: 'assistant',
          text: 'No cat toys matched under $10.',
          citations: [],
          products: [],
          followUp: { text: 'Show toys under $20 instead', kind: 'suggest' },
          preferencesApplied: [],
        },
      ],
    });

    fixture.componentRef.setInput('snapshot', snapshot);
    fixture.detectChanges();

    const notice = host.querySelector('.notice');
    expect(notice?.getAttribute('role')).toBe('alert');
    expect(notice?.getAttribute('data-kind')).toBe('warn');

    host.querySelector<HTMLButtonElement>('.followup-btn')?.click();
    host.querySelector<HTMLButtonElement>('.retry-btn')?.click();
    host.querySelector<HTMLButtonElement>('.new-chat-btn')?.click();

    expect(intents).toEqual([{ message: 'Show toys under $20 instead' }]);
    expect(retries).toEqual([{}]);
    expect(resets).toEqual([{}]);
  });

  it('shows collecting workflow pending question and disables composer during busy state', () => {
    const fixture = TestBed.createComponent(App);
    const host = fixture.nativeElement as HTMLElement;

    const skills: AssistantProps['skills'] = [
      { id: 'product-finder', name: 'Product finder', description: 'Find pet items' },
    ];
    fixture.componentRef.setInput('skills', skills);
    fixture.componentRef.setInput(
      'snapshot',
      createSnapshot({
        busy: true,
        notice: { kind: 'info', text: 'Reconnected to your session.' },
        workflow: {
          skill: 'product-finder',
          version: '1.0.0',
          state: 'collecting',
          fields: { species: 'cat' },
          pendingQuestion: 'What kind of product are you looking for?',
        },
      }),
    );
    fixture.detectChanges();

    expect(host.querySelector('.busy-pill')?.textContent).toContain('Thinking');
    expect(host.querySelector('.workflow-banner')?.textContent).toContain(
      'What kind of product are you looking for?',
    );
    expect(host.querySelector('.notice')?.getAttribute('role')).toBe('status');
    expect(host.querySelector('.retry-btn')).toBeNull();

    const textarea = host.querySelector<HTMLTextAreaElement>('#assistant-composer-input')!;
    const sendButton = host.querySelector<HTMLButtonElement>('.send-btn')!;
    expect(textarea.disabled).toBe(true);
    expect(sendButton.disabled).toBe(true);
    expect(textarea.placeholder).toBe('What kind of product are you looking for?');
    expect(host.querySelector('.skills')?.textContent).toContain('Product finder');
  });

  it('preserves draft across busy and error/warn snapshots and clears only on turn success or session reset', () => {
    const fixture = TestBed.createComponent(App);
    const host = fixture.nativeElement as HTMLElement;

    const intents: Array<TyrEvents['tyr:turn-intent']> = [];
    host.addEventListener('tyr:turn-intent', (event) => {
      intents.push((event as CustomEvent<TyrEvents['tyr:turn-intent']>).detail);
    });

    const initialSnapshot = createSnapshot({ sessionId: 'sess-draft', revision: 1 });
    fixture.componentRef.setInput('snapshot', initialSnapshot);
    fixture.detectChanges();

    const textarea = host.querySelector<HTMLTextAreaElement>('#assistant-composer-input')!;
    const form = host.querySelector<HTMLFormElement>('form.composer')!;

    // Type draft and submit -> draft stays intact while waiting
    textarea.value = 'Cat toys under $20';
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    form.dispatchEvent(new Event('submit'));
    fixture.detectChanges();

    expect(intents).toEqual([{ message: 'Cat toys under $20' }]);
    expect(textarea.value).toBe('Cat toys under $20');

    // Busy snapshot (with optimistic user turn) preserves draft
    fixture.componentRef.setInput(
      'snapshot',
      createSnapshot({
        sessionId: 'sess-draft',
        revision: 1,
        busy: true,
        messages: [
          {
            turnId: 't10',
            role: 'user',
            text: 'Cat toys under $20',
            citations: [],
            products: [],
            followUp: null,
            preferencesApplied: [],
          },
        ],
      }),
    );
    fixture.detectChanges();
    expect(textarea.value).toBe('Cat toys under $20');

    // Error / conflict snapshot preserves draft even if messages changed from another tab
    fixture.componentRef.setInput(
      'snapshot',
      createSnapshot({
        sessionId: 'sess-draft',
        revision: 2,
        busy: false,
        notice: {
          kind: 'warn',
          text: "This chat was updated in another tab. Your message wasn't sent — send it again.",
        },
        messages: [
          {
            turnId: 't-other',
            role: 'user',
            text: 'Other tab turn',
            citations: [],
            products: [],
            followUp: null,
            preferencesApplied: [],
          },
          {
            turnId: 't-other',
            role: 'assistant',
            text: 'Other tab answer',
            citations: [],
            products: [],
            followUp: null,
            preferencesApplied: [],
          },
        ],
      }),
    );
    fixture.detectChanges();
    expect(textarea.value).toBe('Cat toys under $20');

    // Successful turn clears draft
    fixture.componentRef.setInput(
      'snapshot',
      createSnapshot({
        sessionId: 'sess-draft',
        revision: 3,
        busy: false,
        notice: null,
        messages: [
          {
            turnId: 't-other',
            role: 'user',
            text: 'Other tab turn',
            citations: [],
            products: [],
            followUp: null,
            preferencesApplied: [],
          },
          {
            turnId: 't-other',
            role: 'assistant',
            text: 'Other tab answer',
            citations: [],
            products: [],
            followUp: null,
            preferencesApplied: [],
          },
          {
            turnId: 't10',
            role: 'user',
            text: 'Cat toys under $20',
            citations: [],
            products: [],
            followUp: null,
            preferencesApplied: [],
          },
          {
            turnId: 't10',
            role: 'assistant',
            text: 'Here are eligible cat toys.',
            citations: [],
            products: [],
            followUp: null,
            preferencesApplied: [],
          },
        ],
      }),
    );
    fixture.detectChanges();
    expect(textarea.value).toBe('');

    // Supports optional @Input() draft and clears on New chat
    fixture.componentRef.setInput('draft', 'Ask about Plush Mouse');
    fixture.detectChanges();
    expect(textarea.value).toBe('Ask about Plush Mouse');

    host.querySelector<HTMLButtonElement>('.new-chat-btn')?.click();
    fixture.detectChanges();
    expect(textarea.value).toBe('');
  });

  it('preserves draft on error/info without turn growth, clears on sessionId change, and handles keyboard submit', () => {
    const fixture = TestBed.createComponent(App);
    const host = fixture.nativeElement as HTMLElement;

    const intents: Array<TyrEvents['tyr:turn-intent']> = [];
    const retries: Array<TyrEvents['tyr:retry']> = [];
    host.addEventListener('tyr:turn-intent', (event) => {
      intents.push((event as CustomEvent<TyrEvents['tyr:turn-intent']>).detail);
    });
    host.addEventListener('tyr:retry', (event) => {
      retries.push((event as CustomEvent<TyrEvents['tyr:retry']>).detail);
    });

    fixture.componentRef.setInput(
      'snapshot',
      createSnapshot({ sessionId: 'sess-a', revision: 1 }),
    );
    fixture.detectChanges();

    const textarea = host.querySelector<HTMLTextAreaElement>('#assistant-composer-input')!;
    const sendButton = host.querySelector<HTMLButtonElement>('.send-btn')!;

    // Whitespace-only input keeps Send disabled and emits nothing
    textarea.value = '   ';
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(sendButton.disabled).toBe(true);
    textarea.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    expect(intents).toEqual([]);

    // Shift+Enter does not submit; plain Enter submits trimmed message
    textarea.value = '  Return window?  ';
    textarea.dispatchEvent(new Event('input'));
    fixture.detectChanges();
    expect(sendButton.disabled).toBe(false);

    textarea.dispatchEvent(
      new KeyboardEvent('keydown', { key: 'Enter', shiftKey: true, bubbles: true }),
    );
    expect(intents).toEqual([]);

    textarea.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    fixture.detectChanges();
    expect(intents).toEqual([{ message: 'Return window?' }]);

    // Error notice preserves draft and shows Retry
    fixture.componentRef.setInput(
      'snapshot',
      createSnapshot({
        sessionId: 'sess-a',
        revision: 1,
        busy: false,
        notice: { kind: 'error', text: 'Service temporarily unavailable.' },
      }),
    );
    fixture.detectChanges();
    expect(textarea.value).toBe('  Return window?  ');
    expect(host.querySelector('.notice')?.getAttribute('role')).toBe('alert');
    host.querySelector<HTMLButtonElement>('.retry-btn')?.click();
    expect(retries).toEqual([{}]);

    // Info notice with unchanged messages still preserves draft
    fixture.componentRef.setInput(
      'snapshot',
      createSnapshot({
        sessionId: 'sess-a',
        revision: 1,
        busy: false,
        notice: { kind: 'info', text: 'Connection restored.' },
      }),
    );
    fixture.detectChanges();
    expect(textarea.value).toBe('  Return window?  ');

    // Session ID change (new chat completed by shell) clears draft
    fixture.componentRef.setInput(
      'snapshot',
      createSnapshot({
        sessionId: 'sess-b',
        revision: 1,
        busy: false,
        notice: null,
      }),
    );
    fixture.detectChanges();
    expect(textarea.value).toBe('');
  });
});
