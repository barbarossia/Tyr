export type Species = 'cat' | 'dog' | 'bird' | 'fish' | 'small-pet';
export type Category = 'toy' | 'food' | 'bed' | 'litter' | 'grooming' | 'travel';
export type ItemKind = 'product' | 'service';
export type PreferenceKey =
  | 'preferredSpecies'
  | 'preferredCategory'
  | 'preferredBudgetCents';

export interface Citation {
  id: string;
  kind: 'product' | 'policy';
  title: string;
  excerpt: string;
  url: string | null;
}

export interface CatalogItem {
  productId: string;
  name: string;
  species: Species[];
  category: Category;
  kind: ItemKind;
  priceCents: number;
  currency: 'USD';
  inStock: boolean;
  summary: string;
  imageAlt: string;
}

export type ProductCard = CatalogItem;

export interface SavedPreference {
  key: PreferenceKey;
  value: Species | Category | number;
  label: string;
}

export interface WorkflowSnapshot {
  skill: string | null;
  version: string | null;
  state: 'idle' | 'collecting' | 'answering';
  fields: Record<string, string | number | boolean | null>;
  pendingQuestion: string | null;
}

export interface SessionMessage {
  turnId: string;
  role: 'user' | 'assistant';
  text: string;
  citations: Citation[];
  products: CatalogItem[];
  followUp: { text: string; kind: 'clarify' | 'suggest' } | null;
  preferencesApplied: PreferenceKey[];
}

export interface ApiSessionSnapshot {
  sessionId: string;
  revision: number;
  messages: SessionMessage[];
  workflow: WorkflowSnapshot;
  preferences: SavedPreference[];
}

export interface SessionSnapshot extends ApiSessionSnapshot {
  busy: boolean;
  notice: { kind: 'info' | 'warn' | 'error'; text: string } | null;
}

export interface AssistantProps {
  snapshot: SessionSnapshot;
  skills: Array<{ id: string; name: string; description: string }>;
}

export interface CatalogProps {
  products: CatalogItem[];
  selectedProductId: string | null;
  loading: boolean;
}

export interface TyrEvents {
  'tyr:turn-intent': { message: string };
  'tyr:product-open': { productId: string };
  'tyr:product-add-to-chat': { productId: string };
  'tyr:cart-add': { productId: string; quantity: number };
  'tyr:cart-remove': { productId: string };
  'tyr:cart-quantity-change': { productId: string; quantity: number };
  'tyr:session-reset': Record<string, never>;
  'tyr:preference-clear': { key: PreferenceKey };
  'tyr:retry': Record<string, never>;
}
