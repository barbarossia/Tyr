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
  ItemKind,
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

const CATEGORY_ORDER: Category[] = ['toy', 'food', 'bed', 'litter', 'grooming', 'travel'];
const SPECIES_ORDER: Species[] = ['cat', 'dog', 'bird', 'fish', 'small-pet'];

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

  readonly kindFilter = signal<'all' | ItemKind>('all');
  readonly categoryFilter = signal<'all' | Category>('all');
  readonly speciesFilter = signal<'all' | Species>('all');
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

  readonly availableCategories = computed<Category[]>(() => {
    const present = new Set(this.productsSignal().map((item) => item.category));
    return CATEGORY_ORDER.filter((category) => present.has(category));
  });

  readonly availableSpecies = computed<Species[]>(() => {
    const present = new Set(this.productsSignal().flatMap((item) => item.species));
    return SPECIES_ORDER.filter((species) => present.has(species));
  });

  readonly showFilters = computed(
    () => !this.loadingSignal() && this.productsSignal().length > 1,
  );

  readonly hasActiveLocalFilters = computed(
    () =>
      this.kindFilter() !== 'all' ||
      this.categoryFilter() !== 'all' ||
      this.speciesFilter() !== 'all',
  );

  readonly visibleProducts = computed<CatalogItem[]>(() => {
    const kind = this.kindFilter();
    const category = this.categoryFilter();
    const species = this.speciesFilter();
    return this.productsSignal().filter((item) => {
      if (kind !== 'all' && item.kind !== kind) {
        return false;
      }
      if (category !== 'all' && item.category !== category) {
        return false;
      }
      if (species !== 'all' && !item.species.includes(species)) {
        return false;
      }
      return true;
    });
  });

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

  onKindFilterChange(event: Event): void {
    const value = (event.target as HTMLSelectElement | null)?.value;
    this.kindFilter.set(value === 'product' || value === 'service' ? value : 'all');
  }

  onCategoryFilterChange(event: Event): void {
    const value = (event.target as HTMLSelectElement | null)?.value as Category | 'all' | undefined;
    this.categoryFilter.set(value && value in CATEGORY_LABELS ? (value as Category) : 'all');
  }

  onSpeciesFilterChange(event: Event): void {
    const value = (event.target as HTMLSelectElement | null)?.value as Species | 'all' | undefined;
    this.speciesFilter.set(value && value in SPECIES_LABELS ? (value as Species) : 'all');
  }

  resetLocalFilters(): void {
    this.kindFilter.set('all');
    this.categoryFilter.set('all');
    this.speciesFilter.set('all');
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
