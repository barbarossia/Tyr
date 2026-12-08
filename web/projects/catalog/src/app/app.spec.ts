import { TestBed } from '@angular/core/testing';
import { CatalogItem, TyrEvents } from '@tyr/shared';
import { App, formatUsdCents } from './app';

const SAMPLE_ITEMS: CatalogItem[] = [
  {
    productId: 'prod_felt_ball',
    name: 'Felt Orbit Ball',
    species: ['cat'],
    category: 'toy',
    kind: 'product',
    priceCents: 1999,
    currency: 'USD',
    inStock: true,
    summary: 'A lightweight felt ball for gentle batting and chasing.',
    imageAlt: 'Felt Orbit Ball',
  },
  {
    productId: 'prod_puzzle_box',
    name: 'Treat Puzzle Box',
    species: ['cat', 'dog'],
    category: 'toy',
    kind: 'product',
    priceCents: 2000,
    currency: 'USD',
    inStock: true,
    summary: 'A wooden puzzle with sliding compartments.',
    imageAlt: 'Treat Puzzle Box',
  },
  {
    productId: 'prod_sold_out_mouse',
    name: 'Moon Mouse',
    species: ['cat'],
    category: 'toy',
    kind: 'product',
    priceCents: 850,
    currency: 'USD',
    inStock: false,
    summary: 'A fabric mouse that is currently out of stock.',
    imageAlt: 'Moon Mouse',
  },
  {
    productId: 'prod_nail_trim',
    name: 'Gentle Nail Trim',
    species: ['cat', 'dog'],
    category: 'grooming',
    kind: 'service',
    priceCents: 1500,
    currency: 'USD',
    inStock: true,
    summary: 'A fictional in-store nail-trim consultation.',
    imageAlt: 'Gentle Nail Trim',
  },
];

describe('Catalog App', () => {
  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [App],
    }).compileComponents();
  });

  it('formats integer priceCents accurately as USD', () => {
    expect(formatUsdCents(1999)).toBe('$19.99');
    expect(formatUsdCents(2000)).toBe('$20.00');
    expect(formatUsdCents(850)).toBe('$8.50');
    expect(formatUsdCents(5)).toBe('$0.05');
    expect(formatUsdCents(0)).toBe('$0.00');
    expect(formatUsdCents(125000)).toBe('$1,250.00');
  });

  it('renders an accessible loading status state', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentRef.setInput('loading', true);
    fixture.componentRef.setInput('products', SAMPLE_ITEMS);
    await fixture.whenStable();

    const status = fixture.nativeElement.querySelector('[role="status"]') as HTMLElement | null;
    expect(status?.textContent).toContain('Loading catalog');
    expect(fixture.nativeElement.querySelectorAll('.product').length).toBe(0);
  });

  it('renders an accessible empty status state when products is empty', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentRef.setInput('loading', false);
    fixture.componentRef.setInput('products', []);
    await fixture.whenStable();

    const status = fixture.nativeElement.querySelector('[role="status"]') as HTMLElement | null;
    expect(status?.textContent).toContain('No catalog items are available right now.');
  });

  it('renders physical products, fictional services with non-booking badges, and authoritative USD prices', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentRef.setInput('products', SAMPLE_ITEMS);
    await fixture.whenStable();

    const cards = Array.from(fixture.nativeElement.querySelectorAll('.product')) as HTMLElement[];
    expect(cards.length).toBe(4);

    const ballCard = cards[0];
    expect(ballCard.textContent).toContain('Product');
    expect(ballCard.textContent).toContain('Felt Orbit Ball');
    expect(ballCard.textContent).toContain('$19.99');
    expect(ballCard.textContent).toContain('Available');
    expect(ballCard.textContent).toContain('For Cat');

    const puzzleCard = cards[1];
    expect(puzzleCard.textContent).toContain('$20.00');
    expect(puzzleCard.textContent).toContain('For Cat, Dog');

    const serviceCard = cards[3];
    expect(serviceCard.textContent).toContain('Fictional service · No appointment booked');
    expect(serviceCard.textContent).toContain('Gentle Nail Trim');
    expect(serviceCard.textContent).toContain('$15.00');
  });

  it('shows unavailable status and disables add-to-cart for out-of-stock items', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentRef.setInput('products', SAMPLE_ITEMS);
    await fixture.whenStable();

    const emitted: Array<TyrEvents['tyr:cart-add']> = [];
    fixture.nativeElement.addEventListener('tyr:cart-add', (event: Event) => {
      emitted.push((event as CustomEvent<TyrEvents['tyr:cart-add']>).detail);
    });

    const cards = Array.from(fixture.nativeElement.querySelectorAll('.product')) as HTMLElement[];
    const soldOutCard = cards[2];
    expect(soldOutCard.textContent).toContain('Currently unavailable');

    const addButton = soldOutCard.querySelector('.btn-primary') as HTMLButtonElement;
    expect(addButton.disabled).toBe(true);
    addButton.click();
    fixture.componentInstance.addToCart(SAMPLE_ITEMS[2], 1);
    expect(emitted).toEqual([]);
  });

  it('renders the detail view when selectedProductId matches an item', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentRef.setInput('products', SAMPLE_ITEMS);
    fixture.componentRef.setInput('selectedProductId', 'prod_nail_trim');
    await fixture.whenStable();

    const detail = fixture.nativeElement.querySelector('.detail-panel') as HTMLElement | null;
    expect(detail).not.toBeNull();
    expect(detail?.textContent).toContain('Gentle Nail Trim');
    expect(detail?.textContent).toContain('$15.00');
    expect(detail?.textContent).toContain('Fictional service · No appointment booked');
    expect(detail?.textContent).toContain('never schedules a real appointment');
    expect(detail?.textContent).toContain('Cat, Dog');
    expect(detail?.textContent).toContain('Grooming');
  });

  it('emits composed bubbling CustomEvents with exact TyrEvents payloads', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentRef.setInput('products', SAMPLE_ITEMS);
    fixture.componentRef.setInput('selectedProductId', 'prod_felt_ball');
    await fixture.whenStable();

    const host = fixture.nativeElement as HTMLElement;
    const parent = document.createElement('div');
    parent.appendChild(host);

    const openEvents: Array<{ detail: TyrEvents['tyr:product-open']; bubbles: boolean; composed: boolean }> = [];
    const chatEvents: Array<{ detail: TyrEvents['tyr:product-add-to-chat']; bubbles: boolean; composed: boolean }> = [];
    const cartEvents: Array<{ detail: TyrEvents['tyr:cart-add']; bubbles: boolean; composed: boolean }> = [];

    parent.addEventListener('tyr:product-open', (event: Event) => {
      const ce = event as CustomEvent<TyrEvents['tyr:product-open']>;
      openEvents.push({ detail: ce.detail, bubbles: ce.bubbles, composed: ce.composed });
    });
    parent.addEventListener('tyr:product-add-to-chat', (event: Event) => {
      const ce = event as CustomEvent<TyrEvents['tyr:product-add-to-chat']>;
      chatEvents.push({ detail: ce.detail, bubbles: ce.bubbles, composed: ce.composed });
    });
    parent.addEventListener('tyr:cart-add', (event: Event) => {
      const ce = event as CustomEvent<TyrEvents['tyr:cart-add']>;
      cartEvents.push({ detail: ce.detail, bubbles: ce.bubbles, composed: ce.composed });
    });

    const firstCard = host.querySelector('.product') as HTMLElement;
    const [openBtn, chatBtn, cartBtn] = Array.from(firstCard.querySelectorAll('button'));
    openBtn.click();
    chatBtn.click();
    cartBtn.click();

    expect(openEvents).toEqual([
      { detail: { productId: 'prod_felt_ball' }, bubbles: true, composed: true },
    ]);
    expect(chatEvents).toEqual([
      { detail: { productId: 'prod_felt_ball' }, bubbles: true, composed: true },
    ]);
    expect(cartEvents).toEqual([
      { detail: { productId: 'prod_felt_ball', quantity: 1 }, bubbles: true, composed: true },
    ]);

    const qtyInput = host.querySelector('.detail-panel .qty-input') as HTMLInputElement;
    qtyInput.value = '150';
    qtyInput.dispatchEvent(new Event('change'));
    await fixture.whenStable();

    const detailCartBtn = host.querySelector('.detail-panel .btn-primary') as HTMLButtonElement;
    detailCartBtn.click();
    expect(cartEvents[1]).toEqual({
      detail: { productId: 'prod_felt_ball', quantity: 99 },
      bubbles: true,
      composed: true,
    });

    qtyInput.value = '0';
    qtyInput.dispatchEvent(new Event('change'));
    await fixture.whenStable();
    detailCartBtn.click();
    expect(cartEvents[2]).toEqual({
      detail: { productId: 'prod_felt_ball', quantity: 1 },
      bubbles: true,
      composed: true,
    });

    parent.remove();
  });

  it('reacts to direct CatalogProps property updates and reports missing selectedProductId', async () => {
    const fixture = TestBed.createComponent(App);
    const instance = fixture.componentInstance;

    instance.products = SAMPLE_ITEMS;
    instance.selectedProductId = 'non_existent_id';
    instance.loading = false;
    await fixture.whenStable();

    expect(fixture.nativeElement.querySelector('.detail-panel')).toBeNull();
    const notice = fixture.nativeElement.querySelector('[role="status"]') as HTMLElement | null;
    expect(notice?.textContent).toContain('selected item is not in the current catalog view');

    instance.selectedProductId = 'prod_felt_ball';
    await fixture.whenStable();
    expect(fixture.nativeElement.querySelector('.detail-panel')?.textContent).toContain('Felt Orbit Ball');
  });

  it('supports client-side display filtering and resetting without mutating products prop', async () => {
    const fixture = TestBed.createComponent(App);
    fixture.componentRef.setInput('products', SAMPLE_ITEMS);
    await fixture.whenStable();

    const kindSelect = fixture.nativeElement.querySelectorAll('.filter-field select')[0] as HTMLSelectElement;
    kindSelect.value = 'service';
    kindSelect.dispatchEvent(new Event('change'));
    await fixture.whenStable();

    const filteredCards = fixture.nativeElement.querySelectorAll('.product');
    expect(filteredCards.length).toBe(1);
    expect(filteredCards[0].textContent).toContain('Gentle Nail Trim');

    const resetBtn = Array.from(fixture.nativeElement.querySelectorAll('button')).find((btn) =>
      (btn as HTMLButtonElement).textContent?.includes('Reset view filters'),
    ) as HTMLButtonElement;
    resetBtn.click();
    await fixture.whenStable();

    expect(fixture.nativeElement.querySelectorAll('.product').length).toBe(4);
  });

  it('escapes HTML-like characters safely without unsafe innerHTML injection', async () => {
    const unsafeItem: CatalogItem = {
      productId: 'prod_xss',
      name: '<script>window.__xss=true</script>Safe Toy',
      species: ['cat'],
      category: 'toy',
      kind: 'product',
      priceCents: 1200,
      currency: 'USD',
      inStock: true,
      summary: '<img src=x onerror="alert(1)"> & durable',
      imageAlt: '<b>Preview</b>',
    };

    const fixture = TestBed.createComponent(App);
    fixture.componentRef.setInput('products', [unsafeItem]);
    fixture.componentRef.setInput('selectedProductId', 'prod_xss');
    await fixture.whenStable();

    const root = fixture.nativeElement as HTMLElement;
    expect(root.querySelector('script')).toBeNull();
    expect(root.querySelector('img')).toBeNull();
    expect(root.textContent).toContain('<script>window.__xss=true</script>Safe Toy');
    expect(root.textContent).toContain('<img src=x onerror="alert(1)"> & durable');
    expect(root.textContent).toContain('<b>Preview</b>');
  });
});
