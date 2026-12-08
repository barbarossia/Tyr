# Tyr Pet Store Agent

Tyr is a portfolio demo of a pet-store shopping assistant. A reviewer should be able to open one hosted URL, complete a short shopping conversation, and see how the agent uses retrieved evidence, preserves an interrupted workflow, and recalls a preference in a new session. The catalog and store policies are fictional. The demo covers shopping advice and store policies.

## Required capabilities

- Implement the basic shop experience with category browsing, product cards, product details, and a shopping cart. Shoppers must be able to add and remove items, change quantities, and see the cart total.
- Use an LLM for product and service recommendations and conversational chatbot support. Ground recommendations in the available catalog and store information, respect the shopper's constraints, and ask follow-up questions when information is missing. Recommend services only when the demo catalog contains supporting service records.
- Use `C:\dev\gen-ai-platform` and `C:\dev\apac-harness` as code references. Do not reuse enterprise or company names from either repository in Tyr's code, UI, prompts, configuration, seed data, or documentation. Replace such names with Tyr or fictional store names when adapting reference code.

## Interview walkthrough

| Step | Reviewer action | Expected result |
| --- | --- | --- |
| 1 | “I need something for my cat.” | The agent records the species and asks what kind of product the shopper wants. |
| 2 | “A toy. How long do I have to return it?” | The agent records the category, cites the return policy, and asks for a budget without losing the shopping context. |
| 3 | “Under $20.” | The agent recommends an eligible toy, shows its price and source, and keeps products priced at $20 or above out of the results. Seed both eligible and ineligible products for this test. |
| 4 | Reload the page, then ask “What if I can spend up to $30?” | The same session reopens, keeps the cat and toy constraints, and updates the results to reflect an inclusive $30 cap. |
| 5 | “Remember that I shop for a cat.” Start a new chat, then ask “Show me toys under $20.” | The agent saves the explicit preference, recalls it in the new session, and identifies it as a saved preference. A fresh visitor receives a species question. |

## Service boundaries

```mermaid
flowchart LR
  B[Browser] --> E[Cloudflare Worker]
  E --> S[Angular shell and micro-frontends]
  E --> A[ASP.NET Core API container]
  A --> H[Python Harness container]
  H --> D[(Supabase Postgres and pgvector)]
  H --> M[Chat and embedding providers]
```

- **Angular shell and micro-frontends** — The shell owns routing, the visitor session, and navigation. The assistant remote owns chat, citations, and follow-up prompts. The catalog remote owns product cards and product details. Build and version the remotes independently and resolve them at runtime through a same-origin manifest. Angular Elements provide the component boundary. Use typed DOM events to open a product or bring it into the chat. [Angular Elements](https://angular.dev/guide/elements)
- **ASP.NET Core on .NET 10 and C#** — Owns the public API, visitor identity, request validation, rate limits, and the read-only catalog API. Publishes OpenAPI for Angular. The public assistant surface covers session creation and retrieval, turns, preference updates, and skill discovery. Use a signed, HTTP-only visitor cookie and check session ownership on every access.
- **Python Harness on FastAPI** — Owns turn execution, skill routing, context assembly, retrieval, model calls, and checkpoints. Access it through the .NET API over a private service route. Both services can read the demo catalog. The Harness is the sole writer of conversation state and preferences.

## Agent runtime

### Skills and workflows

Keep a versioned, declarative skill registry. Each manifest names the skill, describes when it applies, declares its inputs and permitted tools, and points to a registered workflow. Validate manifests at startup. The public discovery endpoint exposes names and descriptions. Deploy changes through Git and pin a workflow version to each active checkpoint.

| Skill | Workflow |
| --- | --- |
| Product finder | Collect species, category, and budget. If a field is missing, checkpoint and ask a targeted question. Filter the catalog, retrieve matching product evidence, and render cited recommendations. Accept a changed constraint in a later turn. |
| Store policy | Retrieve the relevant shipping or returns document and cite it. When invoked during shopping, return to the pending shopping question after answering. |
| Saved preferences | Accept an explicit request to save a supported preference. Let the shopper view, change, or clear it. Use saved values as defaults that current instructions can override. |

Use bounded, typed steps with an explicit branch for missing information. Model calls can help interpret a shopper’s wording and draft an answer. Server code validates structured outputs and controls tool selection, checkpoint transitions, and data writes. The demo tools read a seeded catalog and policies or update the current visitor’s saved preferences.

### Session, context, and pluggable memory

- **Session state** persists the transcript, current workflow and version, collected fields, pending question, and revision in Postgres. Reloading the page or restarting a container preserves the conversation. Starting a new chat creates a new session under the same visitor.
- **Turn context** combines a bounded window of recent turns, checkpointed fields, relevant saved preferences, and current retrieved passages. Current instructions take precedence over saved defaults. Treat retrieved text as evidence and validate citation IDs against the passages retrieved for the current turn.
- **Long-term memory** uses a `MemoryStore` interface with read, upsert, and delete operations keyed by visitor. Use a Postgres adapter for both deployed environments and an in-memory adapter for deterministic tests. Persist only explicit preference updates.
- **Turn consistency** uses a client-issued turn ID and expected session revision. Commit the turn result and session checkpoint together. An identical retry returns the saved result, and a stale concurrent turn receives a conflict and can reload the latest state. Keep model calls outside the write transaction.

### Retrieval-augmented generation

Seed product records and policy passages with stable IDs. Store embeddings and source metadata in pgvector alongside the relational tables. Keep catalog constraints such as species, category, availability, and price in Postgres and apply them before ranking candidates by vector similarity. Use a separate filter for policy documents. Record the embedding model and dimension with the index and use the same embedding model for queries and indexing.

Generate the response from the retrieved passages and show source titles and excerpts in the assistant. For a policy question with no relevant passage, report that the demo knowledge base lacks an answer. For a catalog query with no eligible items, ask which constraint the shopper wants to change. A deterministic test profile uses fixed model outputs and embeddings while exercising the same retrieval and persistence path.

## Deployment design

| Environment | Frontend and services | Persistence and retrieval |
| --- | --- | --- |
| Hosted interview demo | Cloudflare Worker with Static Assets for the Angular shell, versioned Angular remote assets, and Cloudflare Containers for the .NET API and Python Harness | Supabase Postgres with pgvector, beginning with the Free plan |
| Local demo | Docker Compose starts the Angular frontend, .NET API, Python Harness, and a PostgreSQL image with pgvector | A named Postgres volume with the same schema, migrations, and demo seed data |

### Cloudflare

Deploy directly with Cloudflare Workers and Containers. Use same-origin static routes for the shell and remotes. Route `/api` and `/api/*` to the .NET container before SPA fallback. Give each service its own image and container binding. Route the API container’s private HTTP requests to a Harness-only hostname using a container outbound intercept and the Harness binding. Publish the shell and API through the Worker and keep the Harness address private. [Configure Cloudflare Containers](https://developers.cloudflare.com/containers/configuration/wrangler/) · [Container outbound traffic](https://developers.cloudflare.com/containers/configuration/outbound-traffic/) · [SPA routing](https://developers.cloudflare.com/workers/static-assets/routing/single-page-application/)

Use Worker secrets for the database connection string, visitor cookie signing key, and model credentials. Use the Supabase session pooler for IPv4 compatibility, connect over TLS, and limit application connections with small pools. Run schema migrations and seed embeddings before deploying against a new database. Sessions, preferences, and indexes live in Supabase so containers can restart or sleep without losing data. Check the database and warm the demo ahead of a live interview. Cloudflare Containers require Workers Paid. Supabase Free has its own quotas, and the model provider may bill separately. [Cloudflare Containers pricing](https://developers.cloudflare.com/containers/platform/pricing/) · [Supabase plans](https://supabase.com/docs/guides/platform/billing-on-supabase) · [Supabase connections](https://supabase.com/docs/guides/database/connecting-to-postgres) · [Supabase pgvector](https://supabase.com/docs/guides/database/extensions/pgvector)

### Docker Compose

Target `docker compose up --build --wait` as the local entry point. The database health check gates migrations and seed data, which gate API readiness. Expose the local frontend and route its API traffic to .NET on the Compose network. Keep the Harness and database on that network. Verify that recreating the service containers retains sessions, preferences, and the vector index. [Docker Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/)

## Acceptance criteria

- Shoppers can browse categories, open product cards and details, and add, update, or remove cart items with an accurate total.
- The LLM supports conversational chat and recommends eligible products and any seeded services using retrieved evidence.
- Adapted reference code and project content contain no enterprise or company names from the reference repositories.
- The hosted URL loads both Angular remotes and completes the interview walkthrough with visible citations and prices.
- The browser reaches the C# API through Cloudflare, and the API reaches the Python container through its private route. Traces carry the same request ID across both services.
- Product eligibility rules apply before retrieval ranking. Answers cite only evidence retrieved for the current turn. An unrelated or unsupported policy question produces a clear fallback.
- Refresh and service restart both preserve the pending workflow. A duplicate turn ID produces one stored turn, and stale revisions produce a conflict.
- A preference saved in one session is available in a second session for the same visitor. Clearing it removes that default, and another visitor cannot read it.
- The Compose and hosted environments use the same migrations and seed data. A clean local start and a hosted cold start both pass a smoke test through the public API.

## Design references

- `01-Projects/AI-Agent/apac-harness-快速上手` — Python request orchestration, session persistence, skill registration, and the checkpoint-and-resume pattern from H05 and H06.
- `01-Projects/AI-Agent/gen-ai-platform-快速上手` — Task, Chain, and Plan composition from G03, the RAG execution boundary from G04, and separate session and memory lifecycles from G05.
