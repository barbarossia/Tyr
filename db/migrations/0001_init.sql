CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS tyr;

CREATE TABLE tyr.visitors (
    visitor_id uuid PRIMARY KEY,
    first_seen_at timestamptz NOT NULL DEFAULT now(),
    last_seen_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE tyr.sessions (
    session_id uuid PRIMARY KEY,
    visitor_id uuid NOT NULL REFERENCES tyr.visitors,
    status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','closed')),
    revision integer NOT NULL DEFAULT 0 CHECK (revision >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sessions_by_visitor ON tyr.sessions(visitor_id, updated_at DESC);

-- A turn stores both messages and its complete response for exact retry replay.
CREATE TABLE tyr.turns (
    session_id uuid NOT NULL REFERENCES tyr.sessions ON DELETE CASCADE,
    turn_id uuid NOT NULL,
    seq integer NOT NULL CHECK (seq > 0),
    user_text text NOT NULL,
    result jsonb NOT NULL,
    request_id uuid NOT NULL,
    request_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(session_id, turn_id),
    UNIQUE(session_id, seq)
);
CREATE TABLE tyr.checkpoints (
    session_id uuid PRIMARY KEY REFERENCES tyr.sessions ON DELETE CASCADE,
    skill text NOT NULL,
    workflow_version text NOT NULL,
    state text NOT NULL CHECK (state IN ('idle','collecting','answering')),
    fields jsonb NOT NULL DEFAULT '{}',
    pending_question text,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE tyr.preferences (
    visitor_id uuid NOT NULL REFERENCES tyr.visitors,
    key text NOT NULL CHECK (key IN ('preferredSpecies','preferredCategory','preferredBudgetCents')),
    value jsonb NOT NULL,
    source text NOT NULL DEFAULT 'explicit' CHECK (source = 'explicit'),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY(visitor_id,key)
);
CREATE TABLE tyr.retrieval_events (
    event_id bigserial PRIMARY KEY,
    request_id uuid NOT NULL,
    session_id uuid NOT NULL,
    turn_id uuid NOT NULL,
    kind text NOT NULL CHECK (kind IN ('product','policy')),
    filters jsonb NOT NULL DEFAULT '{}',
    evidence_ids text[] NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    FOREIGN KEY(session_id,turn_id) REFERENCES tyr.turns ON DELETE CASCADE
);
CREATE TABLE tyr.products (
    product_id text PRIMARY KEY,
    name text NOT NULL,
    species text[] NOT NULL CHECK (cardinality(species)>0 AND species <@ ARRAY['cat','dog','bird','fish','small-pet']),
    category text NOT NULL CHECK (category IN ('toy','food','bed','litter','grooming','travel')),
    kind text NOT NULL DEFAULT 'product' CHECK (kind IN ('product','service')),
    price_cents integer NOT NULL CHECK (price_cents>0),
    currency text NOT NULL DEFAULT 'USD' CHECK (currency='USD'),
    in_stock boolean NOT NULL DEFAULT true,
    summary text NOT NULL,
    image_alt text NOT NULL,
    attributes jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX products_eligibility ON tyr.products(category,price_cents) INCLUDE(species,in_stock,kind);
CREATE TABLE tyr.policy_documents (
    doc_id text PRIMARY KEY,
    title text NOT NULL,
    topic text NOT NULL CHECK(topic IN ('returns','shipping','food','grooming')),
    version text NOT NULL
);
CREATE TABLE tyr.policy_passages (
    passage_id text PRIMARY KEY,
    doc_id text NOT NULL REFERENCES tyr.policy_documents,
    ord integer NOT NULL,
    heading text NOT NULL,
    body text NOT NULL,
    UNIQUE(doc_id,ord)
);
CREATE TABLE tyr.embedding_models (
    model_id text PRIMARY KEY,
    provider text NOT NULL,
    dimension integer NOT NULL CHECK(dimension=1536),
    metric text NOT NULL DEFAULT 'cosine' CHECK(metric='cosine')
);
CREATE TABLE tyr.product_embeddings (
    product_id text NOT NULL REFERENCES tyr.products ON DELETE CASCADE,
    model_id text NOT NULL REFERENCES tyr.embedding_models,
    embedding vector(1536) NOT NULL,
    PRIMARY KEY(product_id,model_id)
);
CREATE TABLE tyr.policy_passage_embeddings (
    passage_id text NOT NULL REFERENCES tyr.policy_passages ON DELETE CASCADE,
    model_id text NOT NULL REFERENCES tyr.embedding_models,
    embedding vector(1536) NOT NULL,
    PRIMARY KEY(passage_id,model_id)
);
CREATE TABLE tyr.seed_versions (
    id integer PRIMARY KEY,
    checksum text NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT now()
);
