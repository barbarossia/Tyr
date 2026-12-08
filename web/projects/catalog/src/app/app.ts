import {
  ChangeDetectionStrategy,
  Component,
  ElementRef,
  Input,
  computed,
  inject,
  signal,
} from '@angular/core';
import {
  CatalogItem,
  CatalogProps,
  Category,
  Species,
  TyrEvents,
} from '@tyr/shared';

const CATEGORY_LABELS: Record<Category, string> = {
  toy: 'Toy',
  food: 'Food',
  bed: 'Bed',
  litter: 'Litter',
  grooming: 'Grooming',
  travel: 'Travel',
};

const SPECIES_LABELS: Record<Species, string> = {
  cat: 'Cat',
  dog: 'Dog',
  bird: 'Bird',
  fish: 'Fish',
  'small-pet': 'Small pet',
};

export function formatUsdCents(priceCents: number): string {
  const safeCents = Number.isFinite(priceCents) ? Math.trunc(priceCents) : 0;
  const sign = safeCents < 0 ? '-' : '';
  const absCents = Math.abs(safeCents);
  const dollars = Math.floor(absCents / 100);
  const cents = absCents % 100;
  return `${sign}$${dollars.toLocaleString('en-US')}.${cents.toString().padStart(2, '0')}`;
}

function clampQuantity(value: number): number {
  if (!Number.isFinite(value)) {
    return 1;
  }
  return Math.min(99, Math.max(1, Math.trunc(value)));
}

@Component({
  changeDetection: ChangeDetectionStrategy.OnPush,
  selector: 'tyr-catalog-root',
  styleUrl: './app.css',
  templateUrl: './app.html',
})
export class App implements CatalogProps {
  private readonly host = inject(ElementRef<HTMLElement>);

  private readonly productsSignal = signal<CatalogItem[]>([]);
  private readonly selectedProductIdSignal = signal<string | null>(null);
  private readonly loadingSignal = signal<boolean>(false);

  readonly detailQuantity = signal<number>(1);

  @Input()
  get products(): CatalogItem[] {
    return this.productsSignal();
  }
  set products(value: CatalogItem[] | null | undefined) {
    this.productsSignal.set(Array.isArray(value) ? value : []);
  }

  @Input()
  get selectedProductId(): string | null {
    return this.selectedProductIdSignal();
  }
  set selectedProductId(value: string | null | undefined) {
    const next = value ?? null;
    if (next !== this.selectedProductIdSignal()) {
      this.detailQuantity.set(1);
    }
    this.selectedProductIdSignal.set(next);
  }

  @Input()
  get loading(): boolean {
    return this.loadingSignal();
  }
  set loading(value: boolean | null | undefined) {
    this.loadingSignal.set(Boolean(value));
  }

  readonly selectedProduct = computed<CatalogItem | null>(() => {
    const selectedId = this.selectedProductIdSignal();
    if (!selectedId) {
      return null;
    }
    return this.productsSignal().find((item) => item.productId === selectedId) ?? null;
  });

  readonly missingSelectedProduct = computed<boolean>(() => {
    const selectedId = this.selectedProductIdSignal();
    return Boolean(
      selectedId &&
        !this.loadingSignal() &&
        this.productsSignal().length > 0 &&
        !this.selectedProduct(),
    );
  });

  formatPrice(priceCents: number): string {
    return formatUsdCents(priceCents);
  }

  formatCategory(category: Category): string {
    return CATEGORY_LABELS[category] ?? category;
  }

  formatSpeciesList(species: readonly Species[]): string {
    return species.map((entry) => SPECIES_LABELS[entry] ?? entry).join(', ');
  }

  onQuantityChange(event: Event, normalizeInput: boolean): void {
    const input = event.target as HTMLInputElement | null;
    if (!input) {
      return;
    }
    if (!input.value.trim()) {
      if (normalizeInput) {
        this.detailQuantity.set(1);
        input.value = '1';
      }
      return;
    }
    const parsed = Number.parseInt(input.value, 10);
    const clamped = Number.isNaN(parsed) ? 1 : clampQuantity(parsed);
    this.detailQuantity.set(clamped);
    if (normalizeInput && input.value !== String(clamped)) {
      input.value = String(clamped);
    }
  }

  openProduct(productId: string): void {
    this.emitEvent('tyr:product-open', { productId });
  }

  addToChat(productId: string): void {
    this.emitEvent('tyr:product-add-to-chat', { productId });
  }

  addToCart(item: CatalogItem, quantity = 1): void {
    if (!item.inStock) {
      return;
    }
    this.emitEvent('tyr:cart-add', {
      productId: item.productId,
      quantity: clampQuantity(quantity),
    });
  }

  private emitEvent<K extends keyof TyrEvents>(type: K, detail: TyrEvents[K]): void {
    this.host.nativeElement.dispatchEvent(
      new CustomEvent<TyrEvents[K]>(type, {
        detail,
        bubbles: true,
        composed: true,
      }),
    );
  }
}
