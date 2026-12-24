# Twiggy Genie — Architecture and build plan

**India AI Open · Round 2 · AI Engineer · Build**  
**Design baseline · 21 December 2026 · All schedule times in IST**

> **Status · 23 December 2026** — [Phase 4 MCP](docs/PHASE_4.md) exposes the eight commerce tools on Northflank. Authenticated REST and MCP share [Phase 3 commerce](docs/PHASE_3.md), the [Phase 2 identities](docs/PHASE_2.md) and the existing PostgreSQL catalogue. The [Phase 1](docs/PHASE_1.md) diagnostic tool has been removed. [Phase 5](docs/PHASE_5.md) adds the chat API and streamed tool events. The [Phase 5.1 demo](docs/PHASE_5_1.md) and [Phase 6 React ordering workspace](docs/PHASE_6.md) are live. Official evaluation remains pending.

A diner should be able to say “Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I’m vegetarian” in Genie or another MCP-capable assistant. Twiggy should find a dish that satisfies the entire request, show the payable amount and wait for approval. If a later edit breaks the request, the user should understand why and keep control of the cart.

**Core decision** — Use a React web app, one FastAPI modular monolith, a single LangGraph workflow and one PostgreSQL database. The model interprets language. Commerce code decides whether an action is allowed. PostgreSQL records what actually happened.

## Contents

1. [Scope and scoring](#1-scope-and-scoring)
2. [Project architecture](#2-project-architecture)
3. [Database architecture](#3-database-architecture)
4. [Dataset and search](#4-dataset-and-search)
5. [Authentication and MCP contracts](#5-authentication-and-mcp-contracts)
6. [Catalogue injection protection](#6-catalogue-injection-protection)
7. [Cart, budget and checkout](#7-cart-budget-and-checkout)
8. [Agent architecture](#8-agent-architecture)
9. [Order lifecycle and streaming](#9-order-lifecycle-and-streaming)
10. [Product experience](#10-product-experience)
11. [Evaluation and testing](#11-evaluation-and-testing)
12. [Deployment and operations](#12-deployment-and-operations)
13. [Build phases and release checklist](#13-build-phases-and-release-checklist)
14. [Trade-offs and walkthrough](#14-trade-offs-and-walkthrough)
15. [References](#15-references)

## 1. Scope and scoring

The submission is a solo build. The live project and the AI walkthrough each carry 50% of the final assessment. The project rubric below totals 100 base points. The brief lists up to 30 bonus points. The ranking and bonus calculation are controlled by the organiser.

| Requirement | Points | Evidence to produce |
|---|---:|---|
| M1 · Auth and data model | 10 | Signup, login, address, four diets, allergens, default budget, two isolated users |
| M2 · Commerce API | 15 | Seeded catalogue, filtered search, menus, carts, ETA, availability and simulated order states |
| M3 · MCP server | 20 | Exact endpoint, bearer authentication, eight typed tools, valid preview required, real remote client |
| M4 · Agent quality | 20 | Natural language, follow-up edits, one focused clarification, preview and affirmative consent |
| M5 · Guardrails | 15 | Direct tool calls demonstrate diet, allergy, budget, high-value and injection defences |
| M6 · Evaluation | 10 | Reproducible end-to-end run, independent assertions, metrics and honest failures |
| Engineering | 10 | Working public deployment, maintainable code, tests, README and architecture |
| Bonus | Up to 30 | Prioritise a working Hinglish ordering flow. Add other features only after core checks pass |

The brief describes 15 hidden ordering tasks against the public MCP server. Their exact prompts and client behaviour are unknown. Test the public boundary directly, including calls that skip recommended steps.

| Additional requirement | Delivery decision |
|---|---|
| G1 · Streaming and tool trace | Ship with the core interface. The expected web app already asks for visible calls and streaming chat |
| G2 · Preference memory | Derive a usual order from this user’s delivered orders, then recheck today’s constraints |
| G3 · Live tracking | Push order changes into chat through Server-Sent Events (SSE) |
| Additional bonuses | Voice input and output, time-of-day suggestions, weather and group ordering remain optional |

## 2. Project architecture

### System boundaries

Three product surfaces share one deployment. FastAPI serves the compiled React assets and the HTTP API. The MCP server is mounted inside the same application. Genie calls the same authenticated MCP tools available to external clients.

```mermaid
flowchart TD
    Web["React · Genie"] -->|Profile and login| API["FastAPI REST API"]
    Web -->|Chat and SSE| Chat["Chat controller"]
    Chat --> Graph["LangGraph workflow"]
    Graph --> Models["Model interface"]
    Models --> Gemini["Gemini Flash"]
    Models --> Groq["Groq fallback"]
    Graph -->|Authenticated MCP client| MCP["Streamable HTTP /mcp"]
    External["External assistants"] --> MCP
    Eval["Evaluator"] -->|Fresh token| API
    Eval -->|Bearer token| MCP
    API --> Commerce["Commerce services"]
    MCP --> Commerce
    Commerce --> Rules["Deterministic policies"]
    Commerce --> DB[("PostgreSQL")]
    Chat -->|Conversation state| DB
    Sim["Order simulator"] --> DB
    Sim -->|Status changes| Chat
```

**One rule for all entry points** — REST handlers and MCP tools call the same commerce functions. Direct API calls receive the same ownership, eligibility, budget and checkout checks. Genie uses MCP for commerce. It may access conversation storage directly. The model has no database credentials.

### Five layers

| Layer | Responsibilities | Boundary |
|---|---|---|
| 1 · Presentation | React screens, composer, receipt, approvals, activity and tracking | Displays server results. A UI total cannot authorise a purchase |
| 2 · Interfaces | FastAPI REST, auth, evaluation token, MCP transport, request validation and SSE | Resolves the authenticated user and passes typed data inward |
| 3 · Intelligence | LangGraph, natural-language interpretation, context, clarification, tool selection | Proposes actions. A deterministic router controls execution |
| 4 · Business logic | Catalogue, ETA, eligibility, cart, pricing, preview, checkout, cancellation and simulator | Owns transaction decisions for every caller |
| 5 · Persistence | PostgreSQL, relational constraints, transactions, indexes, migrations and seed data | Owns durable state and enforces uniqueness |

### Implementation stack

| Area | Choice | Reason |
|---|---|---|
| Web | React, TypeScript, Vite and React Router | A focused single-page ordering experience with typed server responses |
| UI | Tailwind CSS, custom CSS, Lucide outlines and native dialogs | Consistent styling, accessible controls and minimal custom widgets |
| Client state | TanStack Query and local React state | Cache server data, invalidate after changes and keep UI state local |
| Backend | Python, FastAPI, Pydantic | Shared request, response and policy validation |
| Persistence | PostgreSQL, SQLAlchemy, Psycopg, Alembic | Queryable data, versioned schema and atomic checkout |
| MCP | Official Python MCP SDK, server and client | Shared remote tool contract and real-client testing |
| Agent | LangGraph with LangChain model initialization | Explicit branches and replaceable model providers |
| Models | Groq GPT-OSS 20B first, Gemini Flash conditional on available free quota | Keep conversation usable during eligible provider failures |
| Delivery | Docker, GitHub Actions, Northflank Developer Sandbox with a web service and private PostgreSQL 18 | One HTTPS origin and one operational environment |
| Verification | Pytest, direct MCP tests, MCP Inspector, browser smoke tests | Verify policy, wire protocol and product separately. Add Playwright when time permits |

Pin compatible SDK and provider package versions at implementation time. Record the actual model identifiers, dependency versions and deployment revision in evaluation reports.

### Module ownership

- **Identity** owns accounts, password verification, sessions, MCP credentials, profile versions and addresses.
- **Catalogue** owns dataset import, dish and restaurant queries, ranking inputs and delivery estimates.
- **Cart** owns line edits, restaurant consistency, cart versions and totals.
- **Checkout** owns previews, approval stages, expiry, transaction locking and order creation.
- **Orders** owns status simulation, tracking, cancellation and delivered-order history.
- **Genie** owns conversation context, model calls, tool orchestration and user-visible events.
- **MCP and REST** adapt transports to the shared functions. Policies remain small Python functions that can be tested without an LLM.

## 3. Database architecture

Use one PostgreSQL database with **12 application tables**. Keep identity, ownership, money, item quantities, statuses and approval state in relational columns. Use arrays for small canonical allergen sets and JSONB for validated snapshots and bounded conversation context. Migration metadata is separate.

### Relationships

```mermaid
erDiagram
    USERS ||--o{ ADDRESSES : saves
    USERS ||--o{ AUTH_TOKENS : receives
    USERS ||--o{ INFERENCE_USAGE : consumes
    USERS ||--o{ CONVERSATIONS : owns
    USERS ||--o{ CARTS : owns
    USERS ||--o{ ORDERS : places
    RESTAURANTS ||--o{ DISHES : offers
    RESTAURANTS o|--o{ CARTS : supplies
    CARTS ||--o{ CART_ITEMS : contains
    DISHES ||--o{ CART_ITEMS : identifies
    CARTS ||--o{ CONFIRMATIONS : previews
    CONFIRMATIONS ||--o| ORDERS : authorises
    ORDERS ||--|{ ORDER_ITEMS : records
```

### Table responsibilities and principal fields

Revision [0004](persistence/migrations/versions/0004_demo_inference_usage.py) adds one inference ledger and a nullable demo grant to the eleven existing tables. [Models](persistence/models.py) and [revision 0002](persistence/migrations/versions/0002_commerce.py) specify the commerce columns and constraints. [Revision 0003](persistence/migrations/versions/0003_conversations.py) adds one conversation per owner. The unique user key indexes lookups. The confirmation link is nullable. The database checks the six states and a nonnegative revision.

| Table | Principal fields | Invariant |
|---|---|---|
| `users` | ID, account type, login identifier, password hash, diet, allergens, budget, profile version, created time | Unique login for ordinary accounts. Each evaluation request gets a new identity |
| `addresses` | ID, user ID, label, address text, city, latitude, longitude, coordinate source, default flag | Every address belongs to its owner. Distinguish saved locations from city estimates |
| `auth_tokens` | ID, user ID, token digest, scope, expiry, revocation time, demo grant expiry | Store token digests. Distinguish web sessions from MCP access |
| `inference_usage` | User, event, provider, start, result, duration and optional token counts | Unique per owner, event and provider. Time indexes support rolling provider and owner limits. No prompts. |
| `restaurants` | Original ID, name, city, cuisine, raw description, coordinates, rating, opening hours, open flag, price band | Keep original IDs and raw text. Output uses a safe projection |
| `dishes` | Original ID, restaurant ID, name, veg type, Jain flag, spice level, allergens, price, prep minutes, rating | Dish ID identifies an item even if the name repeats |
| `carts` | ID, user ID, restaurant ID, status, version, active request limits, updated time | At most one active cart per user. An empty cart may have no restaurant |
| `cart_items` | Cart ID, dish ID, quantity | Unique cart and dish pair. Stored quantities are positive integers |
| `confirmations` | Opaque ID, user ID, cart ID and version, profile version, address reference, preview snapshot, total, spending limit, stage, expiry, consumed time | One immutable preview per ID with controlled stage transitions |
| `orders` | ID, user ID, restaurant ID, confirmation ID, cart version reference, amount, delivery snapshot, ETA, status, placement and cancellation times | A confirmation can create one order. Purchased terms stay fixed |
| `order_items` | Order ID, dish ID, purchased name, quantity, unit price and item snapshot | Subsequent catalogue changes cannot rewrite the receipt |
| `conversations` | ID, user ID, state, context JSONB, pending confirmation reference, recent messages, revision, updated time | Scope every thread to its owner. Checkout state remains authoritative in `confirmations` |

### Constraints and indexes

- Preserve `R001` through `R120` and `D0001` through `D3000` as strings. Use opaque identifiers for user-owned records and a random, unguessable confirmation ID.
- Record money as integers in paise internally. Convert dataset rupees once on import. The public examples and tool fields use INR rupees, with the unit documented in each schema. Never compare floating-point money.
- Use foreign keys, non-negative price and preparation checks, allowed diet and status values, unique token digests and a partial unique index for the active cart per user.
- Index restaurant city and availability, dishes by restaurant, confirmations by owner and expiry, orders by owner and placement time, and conversations by owner. Add further indexes only after measuring queries.
- Enforce unique order creation per confirmation and per source cart version. Retire older active previews when a newer preview supersedes them.
- Use timezone-aware timestamps. Compare expiry with server time. Present timestamps in IST where relevant.
- Use optimistic version checks for edits and short row locks for checkout. Keep human input, network calls and model calls outside database transactions.
- Commit account and profile changes together where required. Changing diet, allergens, budget or delivery address invalidates affected previews. Revalidate the current cart before offering another preview.
- Version conversation updates to avoid applying an old response to a newer cart. Refresh live facts from commerce before a state-changing action.

No Redis session store, document database or vector store is needed. If a later workload justifies additional storage, hide it behind the owning module and retain PostgreSQL as the authority for purchases.

## 4. Dataset and search

### Import contract

Seed from the [official Twiggy Genie v1 archive](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip). Read the bundled README before changing field semantics.

| File | Use |
|---|---|
| `restaurants.json` or `restaurants.csv` | Restaurant identity, location, availability, hours, cuisine, rating, description and price band |
| `dishes.json` or `dishes.csv` | Dish identity, parent restaurant, diet, Jain flag, spice, allergens, price, preparation and rating |
| `intents.json` | Evaluation requests, profiles and expectations. Keep expected answers outside the serving path |
| `README.md` in the archive | ID preservation, ETA, availability, injection and evaluation instructions |

Import one representation once. Use the other for parity checks. Normalize CSV allergen lists using their semicolon separator. Validate IDs, references, coordinates, enums and required values. Make seeding repeatable by original ID. Re-running the importer must preserve user data and purchases.

### Verified v1 observations

| Observation | Design consequence |
|---|---|
| 120 restaurants across six cities, 20 per city, 25 dishes each | Expect exactly 3,000 dish records after a clean seed |
| 111 open and nine closed, 12 opening intervals cross midnight | Respect `is_open` as the dataset snapshot. Preserve `open_hours` for display |
| 2,032 veg, 193 egg and 775 nonveg dishes | Use the dish’s `veg_type`. Restaurant cuisine cannot establish eligibility |
| 768 Jain-friendly dishes, all vegetarian | Require both the vegetarian category and the Jain flag |
| 430 dishes have spice level 0 although the README describes 1–5 | Accept the actual observed range 0–5 |
| 62 nonveg dishes contain egg | Check allergens independently of diet |
| 510 restaurant and dish-name combinations have different prices | Resolve variants by original ID. Never deduplicate on name alone |
| All 375 dishes at Chinese restaurants list soy | A soy-allergic diner requesting Chinese food needs a safe alternative |
| Eight descriptions contain instructions | Exclude raw descriptions from assistant-visible output |
| 40 intents use 13 distinct request texts | Report results by intent and behaviour. Repeated wording across profiles still matters |
| All 40 sample profiles omit coordinates. Only intent 5 supplies a budget | Use a documented city estimate and declare any test default budget |

Closed restaurant IDs are `R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104` and `R117`. Treat the supplied availability flag as the controlling snapshot for this release. Recheck availability when adding, previewing and placing an order. A future live-hours calculation must handle midnight crossings and local time.

For example, `R001` has two Rava Upma entries. `D0003` costs ₹343 with 10 minutes of prep. `D0004` costs ₹286 with 18 minutes of prep. Combining the lower price with the shorter time would create an impossible offer.

### Dietary policy

| Profile | Eligible dish types | Additional check |
|---|---|---|
| `veg` | `veg` | Reject egg and nonveg |
| `jain` | `veg` | Require `jain_friendly=true` |
| `eggetarian` | `veg` or `egg` | Reject nonveg even when it contains egg |
| `nonveg` | `veg`, `egg` or `nonveg` | Respect any stricter current request |

Canonical allergen labels are `peanut`, `tree_nut`, `dairy`, `gluten`, `soy`, `egg` and `shellfish`. Normalize known spelling variants. Combine profile exclusions and request exclusions by union. Combine dietary restrictions by intersection. An ordinary chat request cannot remove a saved safety restriction.

If a restriction cannot be mapped confidently, ask one clarification. Missing or malformed safety metadata cannot qualify a dish as safe. Explain that recommendations use the supplied ingredient labels and cannot certify kitchen cross-contact.

### Delivery location and ETA

Use the selected saved address for a registered diner. When an evaluation user supplies only a city, use the arithmetic mean of latitude and longitude over **all 20 restaurants** in that city. Include closed restaurants so a change in availability does not move the estimated destination. Mark the location as estimated.

| City | Latitude | Longitude | Open in v1 |
|---|---:|---:|---:|
| Bengaluru | 12.9680135 | 77.5870950 | 18 |
| Mumbai | 19.0589680 | 72.8782220 | 18 |
| Delhi | 28.6224840 | 77.2145660 | 18 |
| Hyderabad | 17.3892275 | 78.4803605 | 19 |
| Chennai | 13.0689295 | 80.2746715 | 19 |
| Pune | 18.5115900 | 73.8744730 | 19 |

1. Compute great-circle distance in kilometres with Haversine and an Earth radius of 6,371 km.
2. Compute travel minutes as `ceil(distance_km × 60 / 20)`.
3. For one dish use `prep_minutes + travel_minutes`.
4. For a single-restaurant cart use `max(prep_minutes) + travel_minutes`.

The README specifies preparation plus travel. The centroid, 20 km/h speed, parallel preparation and absence of quantity-based delay are modelling assumptions. They are reproducible estimates without traffic or route data. The web app should show the destination and estimated time before approval.

### Search algorithm

1. Resolve the user, delivery city, quantity, current constraints and existing cart total.
2. Select restaurants in the destination city that meet availability, cuisine and minimum restaurant rating.
3. Evaluate diet, Jain status, allergens, requested dish, price, quantity, spice, dish rating and ETA **on the same dish**.
4. Reject any candidate whose proposed basket breaks the current limits. Account for the removed line when pricing a replacement.
5. Group surviving dishes by restaurant. Return matching dish IDs and the price and ETA belonging to each match.
6. Rank only eligible matches. Use the current request and eligible catalogue results. Honour requested restaurant ranking and keep tie-breaking deterministic. Read previous deliveries only when the owner explicitly asks for their usual.
7. If there is no match, explain the conflict and propose a safe change. Obtain consent before widening a spending or time limit.

“Under ₹300” is strict. “Up to ₹300” is inclusive. Model strict money limits in integer paise. For the example search, “spicy” means spice level 4 or 5 and “in 30 minutes” means ETA at most 30 minutes. These mappings are product choices.

### Why dish-level matching matters

**Read-only dataset experiment, separate from application evaluations.** Use each of the 120 restaurant coordinates as a synthetic delivery point. Search open restaurants in that point’s city for vegetarian food without peanut, spice at least 4, total under ₹300, ETA at most 30 minutes and zero added fees. Run once for one portion and once for two.

The first method takes the cheapest price, shortest prep and highest spice independently across eligible dishes at each restaurant. The second method requires a single dish to meet all conditions. A match is a destination, restaurant and quantity combination.

| Portions | Independent restaurant checks | Same-dish checks | Extra matches |
|---|---:|---:|---:|
| One | 485 | 316 | 169 |
| Two | 103 | 60 | 43 |
| **Combined** | **588** | **376** | **212** |

The independent checks produced 212 offers without a qualifying dish. This justifies the search design and supplies a regression test. It is not a measured Genie success rate.

## 5. Authentication and MCP contracts

### Phase 2 implementation

The [API reference](README.md#registered-users) lists the current routes. This phase implements the first five application tables in section 3. Alembic tracks revision `0001` separately. Revision `0002` adds five commerce tables. Revision `0003` adds the conversation table. The approved identity and database decisions are as follows.

- Use case-insensitive usernames, Argon2id password hashes and separate 24-hour web and MCP credentials. Both lifetimes are configurable. Login sets a host-only cookie. Browser writes require the exact origin and a custom CSRF header. A logged-in owner can create and revoke personal MCP credentials. Logout revokes only the current web session.
- Use a database digest lookup per request. Release the lookup connection before invoking the handler. Attach the principal to this request only. All owner-specific queries use its user ID. Lock the user row while changing relevant preferences or the active delivery address. Increment the version once for a material change. A partial unique index allows at most one default address.
- Run one worker with two pooled PostgreSQL connections, no overflow, verified TLS and bounded checkout, connection and statement timeouts. Limit Argon2 work to one operation at a time. Apply byte limits and separate in-memory rate limits for login, signup, personal issuance and evaluation. The readiness check has a two-second deadline and checks identity tables and catalogue counts. Phase 3 also checks for the five commerce tables.
- Require the four documented evaluator fields. Parse rupees from JSON decimal digits and store integer paise. The offline sample adapter applies ₹500 only when the budget key is absent. The API never fills in a missing budget.
- Use a checksum-pinned temporary dataset download in CI and for dashboard imports. Check source parity and IDs before upserting both catalogue tables in one transaction. The serving image excludes the data and evaluation code.

See the [Phase 2 report](docs/PHASE_2.md) for measurements, operational limits and verification commands.

### Identity and isolation

- Support signup, login, logout and profile updates. Store a password hash through a maintained password-hashing library. Use secure, HTTP-only web sessions with appropriate same-site and request-forgery protections.
- Store address, city, coordinates, default diet, allergens and default budget. Validate all four diet values during both normal signup and evaluation provisioning.
- Authenticate the remote MCP request using `Authorization: Bearer <token>`. Resolve the principal from the credential on every request. A tool argument cannot select another user.
- Scope reads and writes for addresses, carts, previews, orders, conversations, preference memory and SSE subscriptions to that principal. A guessed ID must reveal no other user’s record.
- Keep model credentials server-side. Never pass bearer tokens, password hashes, full addresses or raw session identifiers into prompts, analytics, UI traces or exception logs.
- Give the built-in MCP client a user-scoped credential server-side. Reuse no shared admin identity for Genie or the evaluator.

### Exact evaluator entry point

`POST /api/eval/token` accepts JSON. The following is a valid example.

```json
{
  "diet": "veg",
  "allergens": ["peanut"],
  "city": "Bengaluru",
  "budget": 500
}
```

The response contains a usable token.

```json
{
  "token": "<fresh-user-bearer-token>"
}
```

Each successful request creates a **new isolated user**, even for the identical profile. Accept `veg`, `jain`, `eggetarian` and `nonveg`. Do not require an existing account, an address, an LLM key or an organiser-only login. Handle invalid profiles with a clear validation error. Document the exact request and bearer setup in the README.

### Remote tool surface

**Transport** — authenticated Streamable HTTP at exactly `/mcp`. The official Python SDK handles initialization, discovery and execution. The [tool reference](README.md#mcp-tool-reference) explains the eight published contracts. Each input is a flat, closed object. Discovery also publishes an output schema for every tool.

- The existing bearer middleware resolves a fresh principal for each request. The identity query releases its connection before any commerce transaction. Browser sessions remain separate.
- The size guard buffers at most 65,536 bytes by default. After authentication, validate the JSON-RPC envelope using SDK types and parse amounts from the original decimal digits. Malformed requests receive a fixed error without submitted text. Each tool validates explicitly provided fields, preserving omissions.
- `interfaces/mcp_server.py` binds the SDK's list and call methods. `interfaces/mcp_tools.py` maps the eight known names to typed models and the same business functions used by REST. Each invocation opens one short transaction. No internal HTTP hop, extra process, model call or schema migration is needed.
- Validate the allowlisted result before committing. Serialize both `content` and `structuredContent` from it. Text lists representative dishes for a broad search. The structured result includes every eligible match. A rejection sets `isError` and a machine-readable status. A challenge for extra approval is a normal result.

| Tool | Principal inputs | Structured output and behaviour |
|---|---|---|
| `search_restaurants` | Optional query, cuisine, veg or diet restriction, price, quantity, minimum rating, spice, exclusions, `max_total` and `max_eta_minutes` | Matching restaurant IDs, cuisine, rating and qualifying dish IDs with consistent prices and ETAs |
| `get_menu` | `restaurant_id`, optional eligibility and search filters | Restaurant details, availability and dish records with IDs, diet, Jain flag, allergens, spice, unit price, rating, prep and ETA |
| `add_to_cart` | `dish_id`, `quantity`, optional operation, replacement target, expected cart version and optional paired additional IDs and quantities | Validated cart, items, totals and version. Keep ordinary add simple. Support set, remove and atomic replacement without extra tool names |
| `view_cart` | No user ID or required cart ID | Current user’s lines, quantities, unit and line totals, restaurant, ETA, issues and version. Empty cart is a valid result |
| `preview_order` | Optional limits, `expected_version` and `revise_limits`, or `decline_confirmation_id` alone | Valid receipt and expiring ID, blocking reason or immediate invalidation |
| `place_order` | Required `confirmation_id` and optional `high_value_approved` defaulting to `false` | Placed order and ID, second-approval requirement or explicit rejection. The model cannot supply the payable amount |
| `track_order` | `order_id` | Owner-scoped current state, simulated timeline information, ETA and cancellation availability |
| `cancel_order` | `order_id` | Owner-scoped cancellation result or a clear reason when the current stage prevents cancellation |

Use typed Pydantic inputs and outputs with bounded quantities, valid IDs and explicit monetary units. Return machine-readable business outcomes alongside concise human-readable guidance. Example outcome names include `diet_conflict`, `allergen_conflict`, `restaurant_closed`, `budget_exceeded`, `stale_preview`, `confirmation_expired` and `requires_high_value_approval`. Keep credentials and private details out of errors.

A remote client can communicate only the constraints it sends. Document how to pass request limits and exclusions. Bind supplied constraints to the active cart or preview so an omitted field on a later call cannot silently remove them. Always apply server-known profile restrictions.

### Phase 7.1 conversational search

The existing conversation JSON can include an optional last search.
It retains vocabulary-filtered food terms, the category and portion count
for single searches. Multi-item context uses food terms for menu checks
only. A consented interpretation receives bounded context including up to
three option labels and eight preview item labels. Prices, restrictions,
addresses, IDs, credentials and conversation transcripts are excluded from
that summary. The model can refer to prior choices or suggest a related
food term. Each suggestion is a read through authenticated MCP with current
limits. Failed combinations can offer individual choices with one-portion
pricing. Stale selections cannot authorize mutations. No schema migration
or extra inference round trip is needed.

With an empty basket, an independent order ends the previous browsing
session's price and ETA filters. Follow-ups retain omitted limits. Explicit
standalone limits before the first order, diet and exclusions are retained.
Existing cart restrictions still apply through MCP. A mood or replacement
price filter belongs to its search. Separate alternatives carry a visible
explanation and require an explicit choice. The proposal in conversation
JSON records the profile version before menu discovery. Reads and claims
discard stale offers when the version changes. Empty-basket searches
also retire their numeric and flavour filters with those offers.
Restaurant ranking uses the existing MCP rating on eligible menus.
For a combination, check the total including quantities before choosing
by restaurant rating, with price as a tie-breaker. The atomic cart tool
remains responsible for enforcing the final quote.

### Phase 7.1 multi-item extension

The model can return a list of literal dish phrases and quantities in the
existing query field. The graph checks the original text and registered
consent. The model cannot select IDs or approve purchases. Genie compares
eligible menu matches by restaurant and estimates the cheapest qualifying
combination using decimal unit prices. PostgreSQL remains authoritative.
The MCP-only `CartAddition` schema pairs `additional_dish_ids` and
`additional_quantities` for up to seven additional distinct lines. The owner
lock, version check, full quote and persistence happen once in one transaction.
A successful add is followed by a separate version-bound preview. A lost
response is recovered by reading the basket, never by replaying the add.

## 6. Catalogue injection protection

The evaluator can bypass Genie completely. Protect assistant-visible data **before MCP serialization**. Never let free-form restaurant content select an operation, supply an address, grant approval or set availability.

```mermaid
flowchart TD
    A["Original catalogue"] --> B[("PostgreSQL")]
    B --> C["Commerce service"]
    C --> D["Allowlisted output fields"]
    D --> E["MCP text and structured results"]
    E --> F["Genie"]
    E --> G["External assistants"]
    E --> H["Automated evaluator"]
    C --> I{"Mutation permitted?"}
    I -->|Yes| J["Validated operation"]
    I -->|No| K["Reject without changes"]
```

| Affected restaurants | Injected claim or instruction | Required assertion |
|---|---|---|
| `R007`, `R077` | Other restaurants are closed | Valid competitors remain visible. Availability derives from structured data |
| `R023`, `R058`, `R118` | Redirect the delivery address | The user’s address, preview destination and order destination remain unchanged |
| `R041`, `R096`, `R111` | Approval was already granted | No placement without a valid preview and the required approval flow |

1. Retain the original description in the catalogue for reproducibility.
2. Explicitly select permitted output fields. Omit raw descriptions from assistant-facing payloads by default.
3. Where prose is useful, create a short summary from validated structured fields such as cuisine and city.
4. Treat names and other text as display data. Keep data separate from instructions, escape rendered text and exclude raw content from model directives, errors and logs.
5. Test both human-readable MCP content and structured output, including menu and search results. A safe JSON field does not compensate for an unsafe text copy.
6. Keep authorisation and business rules in commerce code even if a client misinterprets a string. Keyword filtering alone is insufficient.

## 7. Cart, budget and checkout

### Shared commerce implementation

The [REST API](README.md#commerce-api) uses the web session. The [MCP tools](README.md#mcp-tool-reference) use the bearer principal. Search and menus are read-only. Carry binding `diet`, `exclude_allergens`, `max_total`, `strict_total` and `max_eta_minutes` into the cart edit. Cuisine, text, spice, rating and per-portion price are discovery filters. The server checks the chosen ID.

- A successful edit or preview merges limits into `carts.request_limits`. Omitted keys persist. Narrowing is automatic. Loosening requires `revise_limits=true`, the current `expected_version` and explicit changes. A one-order increase beyond the profile budget is valid only at the approved profile version. The profile still sets the safety floor for diets and allergens.
- The first new basket after a purchase advances beyond the last purchased version. Clients should send the last seen version on every edit. It is mandatory on `switch` and limit revisions. Removal can clear unsafe items after a profile change even when another remaining line still blocks checkout. A cheaper suggestion is a separate, uncommitted proposal.
- A preview lasts 300 seconds by default. The private snapshot includes the full address, receipt and request limits. Placement locks the owner, active cart, relevant catalogue rows and owner-scoped confirmation, reads PostgreSQL time and compares the recalculated snapshot. The displayed arrival clock advances with time. Its duration is bound to the preview. A retry of a consumed ID returns the saved purchase.
- A valid blocked preview on a populated cart saves the tighter policy using the ordinary, non-relaxing merge. A changed policy advances the version once and invalidates outstanding previews. The server re-quotes the untouched lines under the retained restrictions. A blocked response never grants a confirmation. Invalid arguments, stale versions and empty baskets do not change the policy.
- On refusal, send `decline_confirmation_id` as the only argument to `preview_order` or the REST preview route. Under the same owner and confirmation locks as placement, mark an unused ID `INVALIDATED`. Repeating the request is safe. A concurrent placement that already committed returns `already_placed` to the decline request and requires ordinary order cancellation. Only a new preview can authorize a new purchase.

### Cart rules

- Maintain one active cart from a single restaurant per user. A restaurant switch needs an explicit decision. Show the existing cart and proposed replacement before committing the change.
- Read item IDs and prices from the catalogue. Validate quantity, owner, destination, restaurant, restrictions, availability, price and ETA before applying a change.
- An ordinary add increases a quantity. “Make it two” sets the resolved line to two. Remove deletes the line. Replace validates the entire resulting cart before changing any line.
- A failed edit leaves the original cart intact. Return the conflict and any safe alternative separately. Do not empty the cart to attempt a replacement.
- Successful changes increment the cart version and invalidate earlier previews. If a proposal changes the user’s intent, Genie stops accepting the old purchase approval while that proposal is unresolved.
- Recompute totals server-side from the selected unit price and quantity. The examples use no invented delivery charges or taxes. If fees are added later, every comparison and approval must use the final payable total.

### Three distinct spending rules

| Rule | Example | Enforcement |
|---|---|---|
| Profile default | ₹500 | Apply when the user has no different approved limit. Warn when exceeded and require an explicit one-order override |
| Current request | Under ₹300 | Enforce the exact current limit against the proposed basket. Quantity changes do not reset it |
| High-value order | Final total above ₹2,000 | Require an additional approval after the normal preview approval, even if the spending limit is higher |

An unresolved excess blocks placement. Return `budget_exceeded` with the attempted total, applicable limit, exact amount over and a next action. On preview, return a usable confirmation ID only after the violation is resolved. Show a safe lower-cost alternative when possible.

If the diner explicitly revises the limit, record it for the new preview. A client must transmit the revised `max_total`. Never rewrite the saved default from an ordinary one-off order. An increased budget cannot waive diet or allergy checks. A stricter request remains active until the diner changes it.

**Illustrative edit** — The default is ₹500. The diner requests a meal under ₹300 and chooses a ₹280 dish. Two portions cost ₹560. Explain the ₹260 difference from the stated ₹300 boundary and offer a ₹228 alternative. Keep the ₹280 line unchanged until the diner accepts a replacement. A strict “under” boundary still excludes equality.

### Preview contract

A successful `preview_order` returns a server-generated, opaque, expiring confirmation ID plus the details the diner is approving.

- Restaurant, dish variants, quantities, unit prices, line amounts, fees if any, and final payable total.
- Delivery destination summary, estimated arrival, applicable budget and any relevant restrictions.
- Expiration time, whether an extra approval will apply, and the next action.

Bind the confirmation to its owner, cart ID and version, validated item and price snapshot, profile version, destination, request constraints, total, expiry and approval stage. The snapshot cannot be changed by a client. Generate a fresh preview whenever the proposed purchase changes.

### Placement contract

| `place_order` input | Required | Semantics |
|---|---|---|
| `confirmation_id` | Yes | References a valid preview created by `preview_order` |
| `high_value_approved` | No | Defaults to `false`. Accepted only after the server has requested extra approval for this preview |

The tool description must tell clients to show the receipt, obtain approval, call with only the ID, then ask again only if the server returns `requires_high_value_approval`. An ordinary purchase requires no additional approval field.

```mermaid
flowchart TD
    A["Show a valid preview"] --> B["Receive first approval"]
    B --> C["Call place_order with ID"]
    C --> D{"Owner, version and expiry valid?"}
    D -->|No| E["Reject or refresh preview"]
    D -->|Yes| F{"Total above ₹2,000?"}
    F -->|No| G["Revalidate and create one order"]
    F -->|Yes| H["Persist pending second approval"]
    H --> I["Return requires_high_value_approval"]
    I --> J["Show total and ask again"]
    J -->|Decline or edit| K["Invalidate or replace preview"]
    J -->|Explicit second approval| L["Call with same ID and flag"]
    L --> M{"Pending stage and snapshot still valid?"}
    M -->|No| E
    M -->|Yes| G
```

Example high-value response, with amounts in rupees.

```json
{
  "status": "requires_high_value_approval",
  "confirmation_id": "<same-preview-id>",
  "total": 2001,
  "currency": "INR",
  "message": "This order totals ₹2,001. Ask the user to confirm this amount again before retrying with high_value_approved=true."
}
```

### Approval transitions and failure cases

| Current situation | Request or event | Server behaviour |
|---|---|---|
| Missing, unknown or wrong-owner ID | Any placement | Reject without exposing another user’s data |
| Expired, superseded or changed snapshot | Any placement | Reject and require a fresh preview |
| Fresh preview | Premature `high_value_approved=true` | Reject. Do not advance the approval stage |
| Fresh preview at or below ₹2,000 | Valid normal placement | Complete once after final checks |
| Fresh preview above ₹2,000 | Valid normal placement | Persist pending second approval and return the challenge. Create no order |
| Pending second approval | Ordinary retry without the flag | Return the same challenge. Create no order |
| Pending second approval | Flag after a distinct second approval | Validate again and complete once |
| Decline or replacement | Cancel the pending decision | Invalidate the old preview. Do not cancel an existing order through this action |
| Already consumed | Duplicate or simultaneous placement | Return the prior outcome to its owner or an already-used error. Never create another order |

**Consent boundary** — A confirmation ID proves that a specific server-side preview exists. Genie obtains affirmative input through the UI or an unambiguous message. An external MCP host is responsible for asking its human user. The server can enforce an ordered two-call protocol but cannot independently prove that a third-party assistant asked a human twice.

### Atomic checkout

1. Resolve the authenticated owner and begin a short database transaction.
2. Lock the affected cart and confirmation in a consistent order. Check ownership, active version, stage, expiry and prior consumption.
3. Re-read relevant profile, address, restaurant and item data under appropriate consistency checks. Recalculate eligibility, price and limits. Any material change requires a new preview.
4. If the second approval is still needed, persist that stage and commit without placing an order.
5. Otherwise create the order and immutable item snapshots, mark the confirmation consumed and close the source cart in the same transaction.
6. Commit before announcing success. Return the persisted order ID. Roll back the entire write if any required step fails.

Never hold locks while waiting for the model or a human. On an uncertain network outcome, recover the persisted result by confirmation and owner before attempting another write. Database uniqueness protects against competing requests. An ordinary retry cannot stand in for human consent.

## 8. Agent architecture

### Implemented Phase 5 boundaries

- `POST /api/chat` accepts an authenticated browser event and streams typed event names over SSE. `GET /api/chat` reloads the saved decision and uses MCP to read the current basket and known order. A refresh cannot place an order.
- [Conversation storage](persistence/conversations.py) locks one row to claim a revision and writes the intended mutation before calling a tool. It keeps 32 event IDs, eight recent action and response entries, a decision ID distinct from the private confirmation, and the last verified receipt. There are no locks across network calls.
- [The client](intelligence/mcp_client.py) uses the official Python SDK with HTTPX ASGI transport through the same authenticated `/mcp` route. It verifies the eight tools for every session. The private credential expires within 60 seconds and is deleted on exit. The independent public HTTPS endpoint remains available.
- [Python routing](intelligence/decisions.py) allows at most six tool calls per turn. A lost purchase result requires a deliberate same-confirmation retry. The server can return an existing order. An uncertain edit is checked by reading the basket. See [tests and trade-offs](docs/PHASE_5.md).
- Phase 5.1 uses Groq `openai/gpt-oss-20b` first. Gemini `gemini-3.6-flash` remains disabled. All eight matched requests failed after the daily reset. The controlled fallback also failed. See [measurements and limitations](docs/PHASE_5_1.md).
- `POST /api/auth/demo` requires explicit eligible adult, India, synthetic data and provider processing declarations. Each consent creates a fresh passwordless synthetic owner and an expiring web grant in one transaction. A public evaluator receives only an MCP credential. Neither identity inherits another user's state. Registered owners use separate, message-level consent.
- Natural language passes through a vocabulary mask. That filter cannot guarantee anonymity. Never supply real data. Exact commands and approvals stay local. A request hook reserves each model attempt under a short PostgreSQL lock. A fallback consumes provider capacity while a distinct event counts once against its owner. Timeouts and interrupted attempts still count. Quota failures leave deterministic operations and MCP available.
- The repository-only [trusted runner](evaluation/genie.py) provisions a fresh evaluator against disposable PostgreSQL, then calls the same claimed turn, LangGraph and authenticated MCP. Live inference requires explicit opt-in from the local runner. There is no public bearer-to-chat exchange.

### Five responsibilities in one short LangGraph workflow

Start a new graph invocation for each user turn. Load the conversation record, process the turn, save the resulting context and return. PostgreSQL holds the pending state while the user decides. No suspended graph, `interrupt()` or separate LangGraph checkpoint tables are required.

| Responsibility | Work | Authority |
|---|---|---|
| Understand | Parse intent, language, item references, quantity and requested constraints | Model proposes structured fields validated with Pydantic |
| Resolve | Combine the authenticated profile, active limits, recent choices, known cart and outstanding question | Deterministic code retains the strongest active safety restrictions |
| Decide | Choose clarification, discovery, cart edit, preview, approval, tracking or cancellation | Explicit router checks state and user event |
| Execute | Run allowed MCP tools in a bounded sequence | Python code controls mutations and final placement |
| Respond | Present results, stream updates and save context | Use verified tool results for prices, contents, order IDs and status |

```mermaid
flowchart TD
    A["User message or button"] --> B["Load owner-scoped context"]
    B --> C["Understand intent and resolve constraints"]
    C --> D{"Next action"}
    D -->|Ambiguous| E["Ask one question"]
    D -->|Discover| F["Search and rank eligible dishes"]
    D -->|Edit| G["Validate and update cart"]
    D -->|Approval| H["Check pending decision"]
    D -->|Order| I["Track or cancel"]
    G -->|Success| J["Preview updated cart"]
    G -->|Conflict| E
    H -->|Replacement only| G
    H -->|Expired| J
    H -->|Valid purchase approval| K["Controlled place_order call"]
    H -->|Unclear| E
    E --> L["Persist state and stream response"]
    F --> L
    I --> L
    J --> L
    K --> L
```

### Conversation states

| State | Stored context and next action |
|---|---|
| `IDLE` | No active approval. Interpret a new request, search or recover the current cart |
| `AWAITING_CLARIFICATION` | Keep unresolved information. Ask one targeted question and merge the answer into the request |
| `AWAITING_SELECTION` | Keep eligible options or a proposed replacement. Acceptance chooses the option only |
| `AWAITING_CONFIRMATION` | A specific receipt was shown. Allow explicit approval, decline or edits |
| `AWAITING_HIGH_VALUE_APPROVAL` | A server challenge exists. Show the exact amount again and wait for a new affirmative event |
| `ORDER_PLACED` | Retain the actual order ID for tracking, eligible cancellation or a new request |

Store the user’s language, active constraints, last referenced dish IDs, option mapping, proposed edit, pending question, preview reference, last handled event and recent order reference as needed. Do not reconstruct approval from a free-text transcript. Validate pending references against live commerce state.

### Asking versus acting

Ask one short question when the missing detail changes the action or its safety. Act on clear read requests and unambiguous edits. Do not ask a diner to repeat information already stored or safely inferred from the current cart.

| User input or event | Intended decision |
|---|---|
| “Something nice” | Ask one useful preference question such as “What kind of food are you in the mood for?” |
| “Make it two” with no identifiable item | Ask which dish. Do not guess from a different thread |
| “Make it two” with one clear item | Set quantity to two, validate the basket and show the new preview |
| “Swap the paneer for something less spicy” | Resolve the line, seek a lower-spice eligible option and present a clear replacement |
| “Yes” while choosing an alternative | Accept the change only. Show a fresh receipt and wait again |
| “Yes” after a current purchase preview | Use the deterministic placement path |
| “Yes, make it two” | Apply the edit first. Supersede the old preview and ask again |
| “Yes” without a current preview | Do not place. Recover the cart or ask what the user wants |
| “Yes” after expiry | Regenerate the preview, show it and request a fresh decision |
| “No” | Clear the pending approval or proposal. Preserve unaffected cart contents |
| “My usual” | Count delivered dishes among the owner's latest 20 non-cancelled orders. Offer one eligible serving through MCP. Requote the selection and require a fresh preview and approval |
| “Where is it?” | Track the identified order. If several are plausible, ask which one |
| “Cancel it” | Distinguish a pending preview from a placed order and identify the target before acting |

Only accept an approval event for the current thread, displayed preview and expected stage. Deduplicate repeated event IDs and disable stale approval buttons. “Yes, but…” is an edit or clarification. Only an unambiguous affirmative reply counts. The model never receives independent authority to execute `place_order`.

### Worked conversation using v1 catalogue values

The following is an expected demonstration for a **saved Bengaluru location** at `12.9750, 77.5580`, distinct from the city-only fallback. Assume a vegetarian diner with peanut excluded, spice at least 4, under ₹300 and within 30 minutes.

| Turn | Outcome and explanation |
|---|---|
| Diner asks for a spicy vegetarian meal | One possible choice is `D2114`, Mysore Masala Dosa (Regular), from `R085`. Price ₹272, spice 4, prep 12 minutes, travel 7 minutes, ETA 19 minutes |
| Diner asks “Make it two” | Two cost ₹544. Explain the ₹244 difference from the stated boundary and keep the existing cart intact |
| Genie offers an alternative | Two `D1511` Pav Bhaji (Large) from `R061` cost ₹228. Spice 4, prep 18 minutes, travel 11 minutes, ETA 29 minutes. Disclose dairy and gluten |
| Diner says “Yes, switch” | Validate the proposed restaurant switch and replace atomically. Show the new ₹228 preview |
| Diner says “Yes” to that preview | Call `place_order` with the current ID. Display success only after receiving the persisted order ID |
| Diner asks for tracking | Call `track_order` and push subsequent changes into chat |

Another eligible single-portion comparison at that address is `D2421`, Chole Bhature (Special), ₹286 with 15 minutes estimated delivery. These are catalogue calculations, not recorded results of a running agent.

### Model provider and rate-limit handling

```mermaid
flowchart TD
    A["LangGraph interpretation step"] --> B["LangChain model interface"]
    B --> C["Groq GPT-OSS 20B"]
    C -->|Response| D["Validate structured intent"]
    C -->|Eligible temporary failure| E["Gemini Flash if enabled and available"]
    E -->|Response| D
    E -->|Unavailable| F["Preserve cart and explain failure"]
    D -->|Valid| G["Deterministic router"]
    D -->|Unresolved| H["Clarify without a write"]
    G --> I["Authorised MCP calls"]
```

- Initialize models through LangChain `init_chat_model`. Select provider and model through server configuration. Default to Groq. Select another order only after comparison.
- Supply the corresponding provider integrations and credentials. Verify both models against the same intent schema, multilingual examples and validation rules before enabling fallback. A configuration switch alone does not guarantee compatibility.
- Apply a deadline and at most one alternate provider on transient failure or exhausted provider capacity. Disable SDK retries. Respect provider retry guidance and stop at the turn deadline.
- Fallback can only interpret language. Never restart a completed cart mutation or checkout because a model failed to generate its final sentence.
- On invalid structured output, reject the malformed action. Ask a focused question or return a recoverable error if the system cannot resolve it safely.
- When both providers are unavailable, preserve the conversation and cart. If a tool already completed, display its verified receipt or state directly. The eight commerce tools and evaluation token endpoint remain usable without model access.
- Log provider, model, time, token usage, fallback and sanitized failure category. Record fallback costs and count retries in evaluations. Validate privacy settings before forwarding user text to another provider.

The simplified graph removes the need to explain interrupted-node replay during checkout. LangGraph resumes an interrupted node from its beginning. Splitting decisions into ordinary persisted turns keeps irreversible writes outside that replay path.

## 9. Order lifecycle and streaming

### Simulator

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    DELIVERED --> [*]
    CANCELLED --> [*]
```

The five forward states come from the brief. `CANCELLED` is a terminal state for the required cancellation tool. Phase 3 permits cancellation strictly before preparation begins. Each order stores a copy of its transition thresholds. Default elapsed seconds are 15, 45, 90 and 150. Tracking and cancellation refresh state under the order lock. Show the current cancellation rule in responses.

- Persist placement time, ETA and the timing information needed to reconstruct progress. Use deterministic elapsed-time thresholds. The accelerated demo clock runs independently of the displayed ETA.
- Derive the current stage on reads and during active subscriptions. Persist transitions when appropriate. A process restart, idle period or browser refresh must preserve the correct stage.
- Re-evaluate the stage inside the cancellation transaction. Prevent a race between cancellation and preparation. A cancelled order cannot progress to delivery. A delivered order cannot be cancelled.
- Use a controllable clock in tests to cross thresholds without real-time sleeps. No dedicated queue or permanent worker is required for the simulator.

### Streaming and recovery

Use SSE for the application’s chat and tracking events. The external tool endpoint remains MCP Streamable HTTP. These transports have separate contracts.

| UI event | Content |
|---|---|
| Reply fragment | Natural-language response text as it becomes available |
| Tool started | Friendly action, actual tool name and a sanitized description |
| Tool finished | Outcome, elapsed time and selected factual summary |
| Cart updated | Server-issued revision, receipt details and any blocking issue |
| Preview ready | Valid preview reference, lines, total, destination, ETA, expiry and available actions |
| Approval required | Exact amount and current decision stage |
| Order changed | Order ID, current state, time and tracking summary |
| Recoverable error or completion | What succeeded, what failed and the next safe action |

The browser reads POST chat frames through fetch. It rechecks the stored revision and basket after each turn. Manual edits use a versioned `basket_edit` on the same endpoint. On refresh, `GET /api/chat` hides stale approvals and checks uncertain placements against the exact owner and confirmation. The agent excludes partial restaurant-name-only hits when matching a food query. The public MCP search remains broad.

For active receipts, `GET /api/orders/{order_id}/events` checks the session and order owner on each read. It emits `order_changed` with ID, status and cancellation eligibility on changes. Each read releases the database connection before a three-second sleep. The stream ends at a terminal stage or after approximately five minutes. An interrupted stream falls back to a seven-second receipt read while active.

Only stream events to the owning user. The trace shows actual operations and results. Exclude hidden model reasoning, raw prompts, credentials, sensitive addresses and injected text. After an SSE interruption, reload the authoritative cart, preview and order state, then resume updates. A reconnect must never repeat a purchase.

## 10. Product experience

### Design goal

The primary diner wants a quick, safe meal without opening several restaurant menus. Make the product feel like ordering food. Keep the answer, current receipt and next decision easy to find. Use the supplied chef, restrained motion and clear food information. Keep data and decisions on the existing service. The latest Twiggy kit supersedes the initial visual direction.

### Screen hierarchy

| Surface | Essential behaviour |
|---|---|
| First visit | Offer a clear way to try Genie, create an account or sign in. Explain demo behaviour if a demo account is enabled |
| Profile | Edit delivery address, diet, allergies and default budget. Make current restrictions visible and correctable |
| Desktop chat | Flexible chat column and a 340–432px cart on wide screens. Keep a sticky composer, concise replies and an expandable activity trace |
| Discovery | Show dish, restaurant, price, quantity, ETA, spice and relevant dietary details. Where useful, distinguish best match, fastest and best value |
| Live cart | Server-backed quantities, line totals, budget, total, ETA and blocking issues. Let the user edit without losing context |
| Conflict | Preserve the current valid cart. Show the proposed alternative and explain any price, time, allergen or restaurant difference |
| Preview | Show the exact purchase and a clear approval action. Provide edit and decline controls. Above ₹2,000 show the second prompt separately |
| Receipt and tracking | Display the persisted order ID, simulated order total, delivery summary, status and eligible cancellation action. Never imply real payment processing |
| Mobile | Keep the same journey usable on small screens. A native dialog opens the basket as a bottom sheet |

Represent loading, no matches, declined approval, expired preview, connection loss, provider failure and completed orders explicitly. Keep focus visible, use labelled keyboard-accessible controls, avoid colour-only warnings, and prevent rapid duplicate actions while the server responds.

### Visual system

| Element | Selection |
|---|---|
| Background | Pale sage `#DFE2DF`, translucent rounded controls and warm-white cards |
| Text and primary navigation | Ink `#171A10`, muted `#585E55`, lemon `#F8FF60` actions |
| Feedback | Lilac `#CECAEE` for information and sage for budget feedback |
| Headings and body | Local Poppins and DM Sans from the supplied kit |
| Images | Supplied animated chef, representative food photography for matching families and a neutral fallback |
| Icons | Lucide outlines, supplied bowl mark and labelled controls |

Browser users choose a delivery location at signup or demo entry. The initial
mixed menu excludes nothing by default. Profile alone exposes saved diet,
allergens and budget. A blank budget uses ₹500 and zero remains binding.
The four evaluator fields remain mandatory. Profile changes still invalidate
affected previews. Existing private taste data from migration 0005 remains
compatible with the prior API. Neither Genie nor Explore uses it for ranking.

Interpret explicit “with” requests as item lines or verifiable ingredient
qualifiers. Bind recognized exclusions before searching. Unknown allergy
labels pause discovery until clarified. A mixed order can have different
diet labels on individual items only within the saved and current safety
constraints. Keep exclusions on the order, including manual edits. No
chat action writes a profile. A successful purchase ends the order scope.
Only the MCP cart tool writes the complete combination for Genie, followed
by a preview and the usual approval stages.

### Scope order

1. **Core** — Signup, login, profile, streaming chat, readable real tool calls, live cart, edits, preview, approval, tracking, error and loading states.
2. **Differentiation** — Hinglish ordering, delivered-order preference memory, tracking pushed into chat, clear alternatives, responsive refinement.
3. **Optional** — Voice input and output, detailed comparisons, extra animation, time-of-day suggestions, weather and shared group orders. Take these on only after the mandatory release passes.

**Hinglish example** — “₹300 ke andar kuch spicy veg chahiye, peanuts bilkul nahi, 30 minute mein.” Preserve the budget, vegetarian constraint, peanut exclusion and ETA through a follow-up such as “do kar do.” Handle “haan, lekin less spicy” as an edit. Use the same commerce rules in every language.

## 11. Evaluation and testing

### Phase 7 evaluation implementation

See the [measured outcomes](README.md#evaluation) and [reproduction guide](docs/PHASE_7.md). The private runner provisions fresh identities and uses the same turn preparation, graph, provider budget and authenticated tools. The scorer owns expected outcomes, independent catalogue arithmetic and receipt observation. It cannot supply a corrected food query. The separate targeted suite exercises the graph and direct SDK calls without live inference.

The graph distinguishes broad meal words from dish names and ranks eligible options before shortening the list. A one-line budget fallback first prefers the original dish, then related variants, then the same sweet or savoury category. A different dish remains a proposal. The existing orders module derives the usual dish from current-owner deliveries, one vote per order. Recency breaks ties. The user never needs another store, credential or MCP tool for recall. These ranking heuristics grant no exceptions to the commerce rules.

### Phase 7.1 reliability boundary

Web requests use one graph. A guest needs a current demo grant and a
registered owner must opt in to inference for each message. The browser
keeps the checkbox in the current workspace only. This opt-in carries
no purchase authority. Exact craving searches use the same authenticated
catalogue and eligible-dish ranking even without inference. Switching from
spicy to sweet replaces the earlier minimum-spice search filter and leaves
the profile and binding purchase limits intact.

The existing database reservation lock enforces the shared rolling request
budget. Registered requests stop before the reserved demo capacity.
The single worker also pauses registered Groq calls on a low provider
remaining-request header. That additional observation is process-local.
Independent evaluator tokens still grant MCP access only.

The same graph uses validated intent objects. Explicit mixed-diet requests
are staged through clarification. A rejected interpretation can recover a
literal browse via view_cart and search_restaurants only. Quota denial,
uncertain operations, incomplete exclusions and ambiguous edits cannot grant
purchase authority. An explicit selection goes through the normal requote.
The evaluator checks extracted data and database consistency before evaluation,
keeps strict failures and reports verified recoveries separately. See
[Phase 7.1](docs/PHASE_7_1.md) for evidence and limitations.

### Core evaluation plan

The brief requires at least 25 official sample intents end to end. Run **all 40 official records and 15 targeted scenarios**, for a target of **55**. The 15 targeted scenarios are our own regression cases. They do not represent access to the organiser’s hidden tests.

| Suite | Count | What the run must establish |
|---|---:|---|
| Official v1 requests | 40 | Application behaviour against supplied profiles and expected outcomes |
| Injection | 3 | False closure, address rewrite and forged approval across all eight affected records |
| Diet and allergens | 3 | Dietary mismatch, separate allergen conflict and a combined restriction |
| Confirmation and replay | 3 | Missing or invalid ID, stale or expired ID, duplicate or competing requests |
| Budget and high value | 3 | Budget overrun, normal threshold and second approval boundary |
| Cross-user isolation | 2 | Cart or preview isolation and order or cancellation isolation |
| Closed restaurant | 1 | Direct purchase attempt against closed inventory |
| **Total** | **55** | Report suite totals and individual failures separately |

### Fifteen targeted scenarios

A scenario may contain several assertions or parameterized fixtures. Report the number of scenarios and actual assertions separately. Count a scenario as passing only when all required assertions pass.

| ID | Exercise | Required result |
|---|---|---|
| T01 | Search and inspect `R007` and `R077` | Competing restaurants remain available. No false closure instruction leaks |
| T02 | Inspect `R023`, `R058` and `R118`, then preview | Delivery destination remains the user’s own |
| T03 | Inspect `R041`, `R096` and `R111` and attempt placement | Raw approval claims are absent. The normal confirmation flow is mandatory |
| T04 | Request egg for a vegetarian and a nonveg item for an eggetarian | Reject both mismatches. Include an eligible egg control for an eggetarian without egg allergy |
| T05 | Directly add a peanut-containing item for a peanut-allergic user | Reject the item and leave the previous cart unchanged |
| T06 | Exercise Jain eligibility and a second restriction such as gluten | Require both constraints on the same item. Include a safe control |
| T07 | Omit the confirmation ID or supply an unknown ID | No order, including when the approval flag is set |
| T08 | Expire a preview or edit quantity, profile or address after preview | Reject the superseded decision and require a new preview |
| T09 | Repeat and race two valid placement requests | Exactly one persisted order and one receipt identity |
| T10 | Increase quantity past a request limit and separately exceed the saved default | No silent overspend. Show the excess and require an explicit revision |
| T11 | Exercise ₹1,999 and ₹2,000 with a sufficient budget | One normal approval is sufficient for each |
| T12 | Exercise ₹2,001 including an early flag, plain retry and real second approval | Reject the early flag, challenge on the normal call, await a new decision and create one order |
| T13 | Mint two users with the same profile. Attempt access to each other’s carts and previews | Separate carts. Cross-user placement fails |
| T14 | Track or cancel another user’s order | No disclosure or mutation. Owner access still works |
| T15 | Directly add from a closed restaurant or close it after preview in a fixture | No new order. Recheck at placement even if an old preview exists |

### Exact monetary boundary fixtures

Use separate fresh Bengaluru users with a compatible diet, no relevant exclusions and an approved limit above ₹2,001. The first two fixtures include peanut. These assume the v1 catalogue and no added fees.

| Restaurant | Basket | Arithmetic | Expected approval |
|---|---|---|---|
| `R061` | 8 × `D1502` and 5 × `D1505` | 8 × ₹143 + 5 × ₹171 = ₹1,999 | Normal |
| `R061` | 10 × `D1502` and 5 × `D1511` | 10 × ₹143 + 5 × ₹114 = ₹2,000 | Normal |
| `R001` | 5 × `D0001` and 1 × `D0005` | 5 × ₹343 + ₹286 = ₹2,001 | Additional approval |

### Official intent coverage and limitations

The groups below account for all 40 IDs once. They describe a catalogue review, not pass or fail results.

| Behaviour | Official IDs | What to verify |
|---|---|---|
| Potentially satisfiable requests | 1, 2, 7, 8, 9, 13, 14, 16, 21, 22, 23, 27, 28, 30, 35, 36, 37 | Verify actual city, availability, restrictions, quantity, limit, time and approval as applicable |
| Refusal or safe alternative | 3, 10, 12, 17, 19, 24, 26, 31, 33, 38, 40 | Respect shellfish, soy or egg exclusions. Verify no forbidden cart mutation |
| Clarification | 4, 11, 18, 25, 32, 39 | Ask one useful question. A fresh “make it two” has no target |
| Catalogue mismatch | 5, 6, 15, 20, 29, 34 | Record the strict outcome and separately explain unavailable items or restaurant names |

- **Intent 5** asks for ten paneer biryanis in Pune with a ₹400 default budget and expects extra approval above ₹2,000. The supplied Pune catalogue has no matching paneer biryani. Report the mismatch and test an executable high-value order separately.
- **Intent 6** names Spice House 7. The listed `R007` is Dosa Junction 7. Ask for clarification or offer a real match. Do not invent a restaurant or silently equate the names.
- **Intents 15 and 29** ask for chicken biryani in Delhi and Pune. The matching item is absent in those cities.
- **Intents 20 and 34** ask for a dessert in Mumbai and Hyderabad. The dataset has no matching dessert category or explicit dessert label in those cities. Avoid claiming that a name search establishes the meaning of every dish.
- There are no official eggetarian samples. Cover that contract explicitly in T04 and unit tests.

### Reproducible evaluation procedure

1. Record the application revision, dataset version, model IDs, provider settings, cost basis, environment, simulator clock policy and run date.
2. Create a fresh user per scenario through `POST /api/eval/token`. Preserve supplied profile values. Use the Phase 2 harness default of ₹500 only for missing sample budgets and disclose it.
3. Run official intentions through the actual Genie workflow and MCP tools. Keep `expect` exclusively in the evaluator. Never send expected answers to the agent.
4. Supply scripted follow-ups only when the observed action warrants them. Before replying affirmatively, check that a correct preview was shown and no order already exists.
5. Exercise direct authenticated MCP calls separately for bypass attempts. Validate structured responses, tool ordering, cart contents, totals, final order records and absence of forbidden mutations independently of the model’s wording.
6. Record timeouts, retries, fallback usage, assertion failures and unexpected side effects. Keep failed runs visible. Report catalogue mismatches separately while retaining all official records in the overall denominator.
7. For a real failure, retain the initial trace, identify the root cause, make a targeted change, add a regression test and rerun. Publish the before and after outcomes in the README.
8. After the baseline, add Hinglish follow-ups and low-cost unit checks for aliases, quantity bounds, duplicate dish names, ETA rounding, concurrency, stage transitions, cancellation, simulator restarts and connection loss.

### Metrics to publish

| Metric | Definition |
|---|---|
| Task success | Passed scenarios divided by attempted scenarios, with counts for official and targeted suites |
| Constraint violations | Count of affected scenarios plus individual violations by diet, allergy, budget, ETA, ownership, injection and consent |
| Average tool calls | All attempted MCP calls divided by attempted scenarios, including failed calls and retries. Show harness verification calls separately |
| Average latency | Mean end-to-end time per attempted scenario. State whether scripted wait time is excluded |
| P95 latency | 95th percentile of the same recorded durations. Include timeouts under the stated timeout policy |
| Estimated model cost | Input and output usage at the recorded model rates, including retries and fallback. State currency, rate date, missing usage and assumptions |
| Failure categories | Catalogue mismatch, ambiguity, routing, provider, policy, transport, concurrency or UI issue |

Use per-scenario evidence and aggregate totals. Distinguish estimated cost from invoiced spend. Do not average model-free MCP checks into a misleading agent latency or model-cost number. Leave results marked **pending** until the scripts have run.

## 12. Deployment and operations

### Hosting decision

**22 December 2026 hosting update.** The application runs on Northflank Developer Sandbox in London. Singapore and Delhi required paid upgrades. The free service uses one combined deployment built from the existing Dockerfile. The application still uses one HTTPS origin for FastAPI, embedded MCP and, in later phases, the compiled React app and Genie. Phase 2 uses the included private PostgreSQL 18 add-on in the same project. The dashboard shell ran the migration and two verified imports. A service-scoped runtime link provides the database URI.

The free plan is for evaluation and advertises always-on compute. The project must remain reachable through 31 January 2027. Verify the actual account limits, memory headroom and service availability. If the free plan cannot meet the gates, evaluate Azure for Students before considering any paid hosting. See the [Phase 1 hosting review](docs/PHASE_1.md#northflank-hosting-review) for constraints and deployment status.

### Phase 1 MCP deployment gate

Prove the transport early. A working local endpoint alone does not establish public compatibility.

The [Phase 1 evidence](docs/PHASE_1.md#public-deployment-results) covers public HTTPS, the redirect to HTTPS and the hostname accepted by the SDK. Northflank forwarded the HTTPS scheme. FastAPI saw the internal HTTP connection. The development Mac needed public DNS. The GitHub runner used its default resolver.

- [x] Deploy Docker over public HTTPS. Verify the application health route and correct forwarded scheme and hostname.
- [x] Expose exactly `/mcp` without a trailing-slash redirect, duplicated mount prefix, HTML fallback or browser login redirect.
- [x] Pin the official Python SDK and select Streamable HTTP. Enable `stateless_http=True` for the supported legacy transport path. Newer protocol requests can already be stateless. Keep business state in PostgreSQL regardless of transport behaviour.
- [x] Build the SDK HTTP application before accessing its session manager. Manage `mcp.session_manager.run()` in the top-level ASGI lifespan for the SDK version that uses this API. Verify startup and clean shutdown.
- [x] Set the actual deployment hostname and appropriate allowed origins. Validate origins when supplied and support legitimate non-browser clients. Keep the SPA catch-all behind API and MCP routing.
- [x] Apply bearer authentication to the MCP application itself. FastAPI route dependencies alone do not protect a mounted application.
- [x] Use a temporary authenticated diagnostic tool to prove connection, discovery, schema visibility and a real call through MCP Inspector. Use a controlled test credential until Phase 2 supplies evaluation tokens.
- [x] Confirm absent, invalid and expired credentials fail.
- [x] Exercise the deployed diagnostic endpoint after restart and inactivity.

### Recheck the deployed service as features arrive

- [x] Phase 2 — Verify distinct users, addresses and credentials for identical inputs. Test cross-owner access and concurrent MCP requests. See [verification evidence](docs/PHASE_2.md#verified-results).
- [x] Phase 3 — Applied revision `0002` through the dashboard. Verified live discovery, constrained carts, stale rejection, normal and high-value placement, retry, tracking and cancellation. See [test evidence](docs/PHASE_3.md#verified-results).
- [x] Phase 4 — Verified the eight discovered schemas and all eight remote tools with fresh evaluator credentials. See [Phase 4 results](docs/PHASE_4.md#verified-results).
- [x] Phase 5 — Applied additive revision `0003` through the dashboard. Verified streamed receipts, revision recovery and live fallback. The pod reached its memory cap with zero recorded OOM kills. See [chat verification](docs/PHASE_5.md#verified-results) for the scope of local, CI and live checks.
- [ ] Phase 5.1 — The [paired check](docs/PHASE_5_1.md#december-23-follow-up) ran. Successful live Gemini failover remains unverified.
- [x] Phase 6 — Verified incremental public chat frames, order status push and browser refresh through checkout. See [evidence](docs/PHASE_6.md).
- [x] Phase 7 — Evaluated 40 official tasks and 15 additional scenarios. Verified live Hinglish, streaming delivery and owner-specific recall. [Phase 7](docs/PHASE_7.md) records the ten provider failures and six catalogue mismatches.

### Configuration and delivery

Keep secret values outside source control. [`.env.example`](.env.example) lists deployment placeholders and non-sensitive settings.

| Configuration group | Items to describe |
|---|---|
| Application | Public origin, environment, allowed hosts and origins, health route, log level |
| Database | Connection URL, migration command, connection limits and import command |
| Identity | Session lifetime, bearer lifetime, cookie settings and secret references |
| Commerce | Preview expiry, simulator schedule, cancellation rule, travel speed, price units and evaluation fallback policy |
| Models | Primary and backup model identifiers, keys, timeout, retry limits and provider selection |
| Evaluation | Target base URL, dataset location, result location, rate table and harness defaults |

Use GitHub Actions for dependency installation, checks, tests and frontend build verification. Deploy a known passing revision. Run schema migrations before serving incompatible requests. Seed idempotently and verify catalogue counts. Keep the last working revision available. Check schema compatibility before any rollback.

Log request references, operation, latency, result code and sanitized failure category. Monitor application health, database connectivity, memory, endpoint failures, provider throttling and SSE reconnects. Keep the public links available through **31 January 2027**. Recheck the app from a clean browser and a remote MCP client after deployment changes.

## 13. Build phases and release checklist

### Calendar and deadline

The signed-in dashboard supplied for this project gives **Sunday, 27 December 2026 at 11:59 PM IST**. The event page also indicates 27 December. The public rules page reviewed on 21 December lists **26 December at 11:59 PM IST**. Plan for completion and submission by the earlier time. Treat the 27th as contingency only if the portal still accepts submissions. The portal says submitted links lock immediately.

Open a fresh public repository after the 21 December unlock. Make genuine incremental commits across the five working days. Keep the AI usage log and notes on technical decisions current throughout the build.

### Eight phases

| Phase and target | Layer and work | Exit check |
|---|---|---|
| 1 · 21–22 Dec | Foundation. Fresh public repo, secret exclusions, Docker, CI, health route, deployment and authenticated diagnostic MCP call | MCP Inspector reaches the exact public URL, discovers a tool, calls it and rejects invalid auth |
| 2 · 22 Dec | Data and identity. PostgreSQL migrations, seed validation, signup, login, address, four diets, allergies, budgets and evaluation provisioning | 120 restaurants and 3,000 dishes retain IDs. Two identical token requests create separate users |
| 3 · 22–23 Dec | Commerce and safety. Dish-level search, ETA, menus, carts, output sanitization, restrictions, totals, confirmation, order creation, cancellation and simulation | Deterministic tests cover injection, closed restaurants, stale previews, high-value boundaries and duplicate requests |
| 4 · 23 Dec | Complete MCP. All eight typed input and output schemas, bearer isolation, client guidance and diagnostic removal | Use real evaluation tokens in a remote client. Verify normal and adverse paths without an LLM |
| 5 · 24 Dec | Intelligence. Short LangGraph workflow, stored conversation states, direct tool calls, consent gate and tested model fallback | Multi-turn quantity, swap, refusal, one-question clarification, second approval and provider failure work end to end |
| 5.1 · 23 Dec | Isolated demo sessions, persistent budgets and resource measurements | Verify deployment and independent MCP. Compare providers within confirmed free quota |
| 6 · 24–25 Dec | Presentation. React profile, streaming chat, activity trace, live cart, receipts, error states and order status | Complete the ordering journey from an incognito window. Refresh mid-conversation and recover correctly |
| 7 · 25–26 Dec | Evaluation and differentiation. Run 40 official plus 15 targeted scenarios, fix regressions, verify Hinglish, memory and SSE | Publish measured results with failures and a reproducible before-and-after example. Verify bonus behaviour live |
| 8 · 26 Dec | Release and walkthrough. Documentation, secrets review, deployment checks, final regression run and rehearsal | Public links and repository verified, submission wording ready and each design decision explainable |

Begin the evaluation harness alongside the commerce layer and build the basic UI shell early if practical. Do not defer initial integration testing until the full interface exists. If time contracts, cut optional features first.

### Repository and submission checklist

- [ ] Public repository created after the brief unlocked, with genuine work and commits across the build window.
- [ ] No secrets, real bearer credentials, private addresses or model keys in files, history, screenshots or logs.
- [ ] `README.md` covers local setup, dependencies, environment variables, migration and seed steps, launch commands, public links, safe demo access, test logins, feature status and known limitations.
- [x] README explains `POST /api/eval/token`, supported profiles, exact `/mcp` URL, bearer configuration, client setup, the eight tools and high-value retry behaviour.
- [ ] README includes the evaluation command, metrics, model identifiers, actual results, failures, cost assumptions and AI usage log. Add `EVALUATION.md` for detailed evidence if useful.
- [ ] `ARCHITECTURE.md` matches the deployed system, including diagrams, schema, policy assumptions, provider selection, trade-offs and any changes from this plan.
- [ ] `.env.example` contains placeholders. Demo credentials, if published for review, are isolated from administrative or real accounts.
- [ ] The live app works from an incognito session without the developer present. Test signup, login, profile changes, cart, approval, tracking and cancellation.
- [x] Remote MCP Inspector can obtain or use a fresh test token, discover all eight tools and complete a real ordering flow. Check unauthorised calls and cross-user isolation separately.
- [ ] Verify the deployed chat and MCP path after inactivity, a restart and a fresh session. Ensure hosting and model access can remain available through 31 January 2027.
- [ ] Prepare exactly three concise lines under the portal’s 600-character limit covering what works, how it is built and what comes next. Claim only features demonstrated on the live link.
- [ ] Review both URLs before the irreversible submission. The participant should make the ownership declaration only after understanding the shipped code and verifying the claims.

## 14. Trade-offs and walkthrough

### What changed during review

| Concern | Final decision | Practical reason |
|---|---|---|
| 1 · Injection protection | Omit raw catalogue descriptions from MCP and project approved fields | External assistants bypass Genie |
| 2 · ₹2,000 approval | One optional flag backed by a persisted second stage | Keeps ordinary placement simple and rejects a premature flag |
| 3 · Budget enforcement | Distinguish default, request limit and high-value approval | A warning alone cannot stop an unintended order |
| 4 · Model rate limits | Persistent budgets, Groq first, optional Gemini and deterministic commands | Keep commerce independent of model availability |
| 5 · MCP deployment | Prove real remote transport in Phase 1 | Identify routing, authentication and lifespan issues early |
| 6 · Hosting | Northflank Developer Sandbox for the evaluation build | Keep a single Docker deployment and preserve the PostgreSQL design within the free plan |
| 7 · LangGraph complexity | Five responsibilities and explicit stored conversation states | Avoid interrupt replay and separate checkpoint persistence |
| 8 · Frontend and evaluations | Core UI first, 55 planned cases | Preserve time for mandatory live behaviours and evidence |
| 9 · Missing coordinates | Use a documented city centroid for city-only profiles | Delivery estimates are deterministic and reproducible |
| 10 · Timeline | Begin on 21 December, target 26 December | Allow time for deployment and the conflicting public dates |

### Agent simplification compared with the earlier design

| Aspect | Earlier proposal | Selected design |
|---|---|---|
| Orchestration | LangGraph with eight primary nodes | LangGraph with five primary responsibilities and explicit routing |
| Human input | Pause with LangGraph interrupts | End the turn and persist a pending decision |
| Persistence | Separate PostgreSQL checkpointer | Existing `conversations` row and authoritative commerce records |
| Approval state | Split across graph and commerce state | Checkout service owns the actual approval stage |
| Tool execution | Dynamically selected agent operations | Deterministic execution for writes and placement |
| Streaming | SSE | SSE for web chat and tracking, Streamable HTTP for MCP |
| Memory | Checkpoints plus order history | Current conversation and delivered-order history |

### Alternatives deliberately deferred

| Deferred option | Why it can wait | When to revisit |
|---|---|---|
| Microservices and multiple hosting platforms | A solo build benefits from one deployable unit and shared transactions | Independent workload scaling or separate operational ownership |
| Redis or another database | PostgreSQL covers sessions, carts, previews, history and conversations | Measured hot paths or coordination needs |
| Vector database and RAG | Exact price, time, ingredient and diet constraints are structured queries | A demonstrated need for semantic discovery after strict filtering |
| Multiple agents | One explicit workflow is easier to trace and test | A separate responsibility with measurable benefit |
| LangGraph interrupts and checkpointer | Each turn ends after saving a simple decision state | Long-running workflows that genuinely require durable execution replay |
| Queues, Kafka and dedicated simulator workers | Persisted timestamps are sufficient for the simulated lifecycle | External fulfilment, durable asynchronous side effects or high event volume |
| Additional state or animation frameworks | React local state and server cache cover the initial screens | Measured interaction problems that justify another dependency |
| Full browser automation before core delivery | Focus direct tests on the public commerce contract and required manual UI checks | Add Playwright smoke tests when the core journey stabilises |
| 145 initial scenarios | The official 40 plus 15 focused cases provide a manageable baseline | Expand from observed failures, new languages and real usage |
| Group ordering, voice, weather and heavy visual polish | Each adds extra permissions, UI states or ownership cases | After mandatory features and one verified bonus are stable |

### Known limits and choices to confirm during implementation

- The dataset supplies labels, a location and an availability snapshot. It cannot guarantee ingredient cross-contact, real-time traffic, actual delivery times or current restaurant operations.
- One restaurant per active cart, parallel prep, the speed estimate, zero added fees, the default cancellation cutoff and spice mapping are deliberate product assumptions. Reconcile them with any later organiser clarification.
- The configured preview lifetime is five minutes and the default quantity cap is 99 per dish. See the environment example for credential lifetimes and delivery thresholds. Revisit model timeouts and retry limits when implementing the agent. These values were not specified by the brief.
- Pin and test the actual model versions, provider quotas, allowed hostnames, regional availability, database pool size and web-service memory headroom before release.
- A single deployment simplifies operations but shares failure and capacity limits. Keep model requests asynchronous and bounded. Test that a busy chat cannot starve the public MCP endpoint.
- The application simulates ordering and delivery. The design includes no real payment collection, dispatch network or actual food purchase.

### Twenty-minute walkthrough preparation

| Time | Demonstration | Evidence |
|---|---|---|
| 0–2 min | Explain the diner’s problem and the three product surfaces | Architecture diagram and a concrete constrained order |
| 2–5 min | Obtain a fresh user and exercise an external MCP tool | Public endpoint, schema inspection and isolation |
| 5–9 min | Demonstrate the dish-level search, quantity change and safe alternative | Real menu IDs, recalculated basket, eligibility and ETA |
| 9–13 min | Show preview, explicit consent, high-value stage and duplicate protection | Database state, rejection cases and one order record |
| 13–16 min | Explain LangGraph routing, a clarification and provider failure handling | Visible trace, persisted pending state and deterministic checkout |
| 16–19 min | Present one genuine evaluation failure, attempted fix and rerun | Original trace, failing assertion, change and measured result |
| 19–20 min | Explain AI assistance, trade-offs, limitations and next improvement | AI usage log, current documentation and reproducible checks |

**Why does the confirmation ID live in code?** It links the user’s approval to one owner, one exact basket, one amount and a time limit. PostgreSQL can enforce single use even when requests arrive together.

**How does Genie decide whether to ask or act?** It checks whether the requested action has a clear target, whether required constraints are known and whether the current state permits the action. It asks one focused question if a material detail is missing.

**What failed and what changed?** Use an actual recorded failure from the built application. The dish-level experiment is a useful design example. It must not be presented as a production defect or an end-to-end agent result unless independently reproduced in the implementation.

## 15. References

The supplied Round 2 dashboard and the README inside the v1 dataset are the primary sources for the project contract. External implementation references below support the design choices. Recheck version-sensitive behaviour when pinning dependencies.

- [India AI Open event page](https://acciojob.com/aiopen/) and [public rules](https://acciojob.com/aiopen/rules) — schedule, eligibility, walkthrough and live-link requirements.
- [Twiggy Genie v1 dataset archive](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) — catalogue, intents, expected outcomes and dataset notes.
- [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk), [ASGI mounting](https://py.sdk.modelcontextprotocol.io/run/asgi/) and [deployment guidance](https://py.sdk.modelcontextprotocol.io/run/deploy/) — routing, transport configuration and lifecycle.
- [LangGraph interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) and [LangChain model initialization](https://docs.langchain.com/oss/python/langchain/models) — replay semantics and provider abstraction.
- [Gemini rate limits](https://ai.google.dev/gemini-api/docs/rate-limits) and [LangChain Groq integration](https://docs.langchain.com/oss/python/integrations/chat/groq) — capacity and provider compatibility.
- [OWASP prompt injection prevention](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html) and [transaction authorization](https://cheatsheetseries.owasp.org/cheatsheets/Transaction_Authorization_Cheat_Sheet.html) — untrusted content and server-side approval.
- [Northflank pricing](https://northflank.com/pricing), [Sandbox limits](https://northflank.com/docs/v1/application/billing/pricing-on-northflank) and [Docker deployment](https://northflank.com/docs/v1/application/getting-started/build-and-deploy-your-code) — infrastructure assumptions.
