# Phase 6 · The ordering workspace

**23 December 2026 · [Open the app](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/)**

A diner can start an isolated demo, choose from available food, inspect what Genie did, review the whole basket and explicitly approve a simulated purchase. The same page shows the order moving through delivery. Registered users have guided commands, discovery, account management and personal MCP credentials. The public demo offers language interpretation subject to eligibility and capacity. No money changes hands.

## Resume checkpoint

- Work branch `phase-6-frontend`. The first seven implementation commits through `500eaad` passed branch and main CI and were verified on Northflank. `7e1831a` adds a recommendation correction and two tests. Look up [current CI by branch and commit](https://github.com/sreeram110909/twiggy-genie/actions) before repeating any work.
- No new tables, migrations, infrastructure, provider settings or server processes. Schema revision stays at 0004. Credential inventory and its proposed migration (B07) remain deferred.
- [Provider follow-up](PHASE_5_1.md#december-23-follow-up) consumed **10 of 12 Gemini** and **11 of 12 Groq** attempts cumulatively. Both matched benchmarks are finished. The controlled live fallback failed. Leave Gemini off. Do not retry automatically.
- Stop here for approval. The official 40 cases, scored targeted run and release rehearsal belong to later phases. The checks below are engineering checks.

## How the parts fit

```text
React workspace
  ├─ session, preferences, discovery and order reads → authenticated FastAPI
  ├─ message, manual edit or explicit decision → POST /api/chat
  │     → LangGraph → short-lived MCP client → /mcp → commerce → PostgreSQL
  │     ← SSE progress, actual tools, basket, approval and completion
  ├─ refresh or uncertain result → GET /api/chat → verified snapshot
  └─ active receipt → GET /api/orders/{id}/events → existing simulator
        └─ interrupted stream → authenticated status reads
```

The browser holds a draft and recent display state. Python owns interpretation boundaries, purchase decisions, pricing and eligibility. A browser action never grants itself an approval. The same PostgreSQL transaction still validates the owner, exact receipt, expiry, cart version and high-value stage. The public evaluator endpoint and eight MCP tool schemas are unchanged.

### What changed and why

| Files | Responsibility |
|---|---|
| `presentation/index.html`, `src/main.tsx`, `vite.config.ts`, `tsconfig.json`, package manifest and lock | Build the SPA, route URLs, check session time and reset the query cache on sign-out. Disable automatic query and mutation retries. |
| `presentation/src/api/{client,contracts,stream}.ts` | Send same-origin requests, a CSRF header on writes and a session marker. Type the response shapes and decode SSE frames across arbitrary UTF-8 chunks. |
| `src/features/{Access,Preferences,Account}.tsx` | Entry, consent, login, sample locations, optional coordinates, profile changes and credential controls. |
| `src/features/{Workspace,Genie,Basket,Discovery}.tsx` and `useGenie.ts` | Shell, composer, tool details, interactive offers, receipt, manual controls and reconciliation. Use the revision to tie a trace to the correct turn. |
| `src/features/Orders.tsx`, `src/lib/money.ts` | History, tracking, cancellation and exact display arithmetic. Rupees are converted to integer paise with BigInt. Numeric input must round-trip and strict limits reserve one paise. |
| `src/components/Brand.tsx`, `mark.svg`, `styles/`, `food/`, `DM-Sans-LICENSE.txt` under `presentation/src` | Brand, native dialogs, responsive styles, licensed local media, font and attribution. |
| `interfaces/main.py`, `interfaces/web.py`, Dockerfile, ignore files | Mount only known navigation routes and static files. Apply a same-origin content policy to the shell. Node builds the bundle in a separate stage. FastAPI serves it in production. |
| `interfaces/auth.py`, `business_logic/inference.py` | Session marker, database clock, expiry and distinct-event allowance. A stale tab cannot use its old marker with a different login. The marker alone grants nothing. |
| `interfaces/chat.py`, `chat_schemas.py`, `intelligence/{graph,decisions,resolver,responses}.py` | Enforce one input type per event, preserve constraints and return safe state. Pass manual edits through the same workflow. Refine agent food matches without changing public search. |
| `business_logic/checkout.py`, `orders.py`, `interfaces/commerce.py`, `limits.py` | Receipt validity and exact order matching, constrained menus, owned history, bounded status stream and opening limits. |
| `tests/test_web.py`, `test_demo.py`, `test_agent_conversations.py`, `stack_probe.py`, `presentation/src/lib/money.test.ts`, `presentation/tests/web.spec.ts`, Playwright config and CI workflow | PostgreSQL and agent regressions, money, SSE framing, real Chrome journeys and constrained Docker measurements. |

### The 27 references and their live equivalents

The supplied screens guided layout and interaction. Several states share one route. Examples in the references do not supply restaurant data, delivery promises or tool results.

| References | What the user sees | Source of truth |
|---|---|---|
| 01–05 | Welcome with a labelled example, Try Genie, sign-in, signup and preferences. Sample location first. | `/api/auth/demo`, `/signup` and `/login` under the auth prefix, then `GET /api/session` and `/api/profile`. |
| 06–09 | Genie starts with available dishes. Explore, menu and dish views explain restrictions. Blocked items cannot be added. | `POST /api/restaurants/search` and `GET /api/restaurants/{id}/menu`. The home tiles and prices come from catalogue responses. |
| 10–12 | Inspect the tool sequence, expand why an option fits, choose an option or answer a clarification. | `POST /api/chat` events and the completed conversation. Tool name, status and elapsed time come from the server. |
| 13–15 | Edit quantities, see a budget issue, choose a replacement or explicitly switch restaurants and review the basket. | A versioned `basket_edit` or command goes through chat. The server computes full totals and ETA. No speculative purchase. |
| 16–19 | Second approval, tracking, cancellation, orders and receipt. | A new decision ID for the second stage. Owner-scoped `/api/orders`, `/{id}`, `/{id}/events` and `/{id}/cancel` under that prefix. |
| 20–21 | Change preferences, delivery details and personal connection settings. | Profile and address routes. Registered users can issue a personal token once per request and revoke by credential ID. The secret hides when the page becomes hidden or after one minute. Save the ID privately. |
| 22–26 | Uncertain outcome, expired receipt, depleted turns, allergens and empty results. | Reload the session and snapshot. Check exact confirmation ownership. Offer review, track, manual controls or updated filters as appropriate. |
| 27 | Phone navigation and basket sheet with keyboard dismissal. | Same requests and shared state as the desktop basket. |

The desktop split is roughly two thirds conversation to one third basket. The phone swaps the rail for a dialog. DM Sans, orange monogram, navy type, cool blue, peach and sage follow the selected references. Dark type keeps the orange buttons readable. Twelve locally served WebP photos cover known food families. Other names get a neutral icon. These are representative images. [Credits and licences](../presentation/src/food/credits.json) are available in the app. No external image service is required.

## Execution and recovery rules

1. The server gives a fresh demo a synthetic owner after all three consent checks. Default duration is 30 minutes. The UI uses server time, checks again on focus and shows the remaining allowance. Four turns is an individual ceiling. Shared or minute limits can still intervene. A provider fallback counts against provider capacity separately. Manual controls do not consume those turns.
2. Each chat POST has a new UUID and the expected conversation revision. Send exactly one message, decision or basket edit. An edit also carries the basket version. It cannot request a silent relaxation. A failed or pending restriction remains visible to discovery. A manual switch requires confirmation.
3. `turn_started`, `progress`, `tool_started`, `tool_finished`, `cart_updated`, `message_delta`, `blocked`, `preview_ready`, `approval_required`, `order_changed`, `recoverable_error` and `turn_completed` describe workflow events. The server streams the operation as it runs. A completed state and refreshed snapshot govern controls. This is not raw model token streaming.
4. For ordinary approval the server validates a current receipt. Above ₹2,000 it first records approval and asks for a second decision. An exact ₹2,000 receipt uses the ordinary path. A decline invalidates the pending confirmation. A changed address, stale cart or expired confirmation needs another review.
5. After an interrupted write, refresh the snapshot. It contains the current basket, conversation, effective limits, receipt status, order and any matched order ID. Match an uncertain placement by owner and confirmation. Never guess from amount or the most recent order. A refresh never resends checkout. The same rule applies when another tab updates the basket. A broadcast tells visible tabs to reread state.
6. The active order stream checks owner and session, releases its database connection, then sleeps three seconds. It emits changes and occasional keepalives. It stops at a terminal stage or after about five minutes. The browser then checks active orders every seven seconds if needed. The order list checks active pages every ten seconds. Cancellation rereads status before the dialog and rechecks on the server under lock.

## Verified results

### Local and CI

| Check | Observed result |
|---|---|
| Disposable PostgreSQL 18, Python | 276 passed in 86.67 s before the dish correction. **278 passed in 83.02 s** afterwards, including the two new regressions. |
| Frontend | TypeScript and Vite build succeeded. Seven Vitest checks passed, covering precision, invalid values and split SSE frames. Three isolated Chrome journeys passed locally in 49.0 s. |
| Constrained CI | [Branch](https://github.com/sreeram110909/twiggy-genie/actions/runs/51188934154), [main](https://github.com/sreeram110909/twiggy-genie/actions/runs/51288874681) and [public readiness](https://github.com/sreeram110909/twiggy-genie/actions/runs/51289488014) passed for the UI release. [Dish correction CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51290590036) records the follow-up. |
| Browser coverage | Registered signup through staged purchase, reload, Accepted push, cancellation, one history entry and sign-out. Mobile add, basket, Escape, decline and cleared session. An aborted status stream fell back to reads with only two chat writes across refresh. |
| Extra local checks | Created, hid and revoked a personal token. Checked Explore, dish details and profile edits. A disposable fault harness shortened expiry to 12 s, dropped an MCP result after real placement and simulated a provider outage. The matched order could be tracked without another purchase. Four fixture reservations exhausted the allowance and manual add and decline still worked. These are controlled local failures. |

At 0.1 vCPU and 256,000,000 bytes with one worker, the branch probe served 765,457 bytes of UI. Current cgroup memory went from 129,855,488 to 131,166,208 bytes. The integrated workload peaked at 205,045,760 with simulated vendor I/O. The separate browser container peaked at 139,116,544 bytes with no limit hits or OOMs. The existing two-connection pool was retained. The order-stream database test observed zero outstanding checkouts on completion.

Vite reported 359.35 kB of JavaScript (114.30 kB gzip), 22.76 kB CSS (6.59 kB gzip) and a 36.93 kB local font. These gzip figures are build estimates. Vite warned about dependency-level “use client” directives in the browser-only build. Chrome exercised the resulting assets.

### Public verification on 500eaad

- A fresh isolated Chrome context opened the deployed welcome page, started an eligible synthetic demo, added Medu Vada at ₹341 and expanded three MCP steps. Reload recovered the review. The mobile sheet showed the same line. After explicit approval the order advanced to Accepted in chat, then cancellation was reflected in history. Four AI turns remained before and after. No production provider call was needed.
- In a separate registered session with a ₹3,000 budget, six portions of D0001 totalled ₹2,058. After reload the first click produced a second approval and **zero orders**. The next click placed one. The browser observed Accepted, one cancellation POST, one cancelled history row, three chat POSTs and zero page exceptions. The anonymous session check returned the expected 401.
- A timed HTTPS client observed the first chat frame at 217 ms, first tool start at 588 ms and completion at 3,201 ms for the six-portion request. Stage one took 1,185 ms and stage two 1,195 ms. These are individual client observations, not percentiles.
- The public home page and Orders deep link returned 200. The linked JS, CSS and mark matched local build bytes. Unknown API and trailing-slash MCP paths returned 404. Anonymous MCP and session checks returned 401. A fresh evaluator received the token-only envelope. The official SDK found exactly eight tools with input and output schemas and a successful `view_cart`. A web cookie alone could not use MCP and an evaluator bearer alone could not read chat.
- On the passing Northflank pod the dashboard reported zero restarts. After browser traffic the cgroup showed 164,876,288 current bytes, 223,678,464 peak, 256,000,000 limit, 121,470,976 anonymous and 37,416,960 inactive file bytes. Peak headroom was **32,321,536 bytes**. No max, OOM or kill events were recorded. This is a short observation with deterministic commerce. It cannot predict sustained concurrent model traffic.

### Problems found and fixes

- The mobile basket appeared on desktop because of a CSS override. The welcome panel and prompts also clipped at some heights. Adjusted responsive rules and inspected 1440 × 900 and 390 × 844 renders. A menu could legitimately have no remaining options under the active budget. The local browser check used the explicit switch flow in that situation.
- Chrome rejected unescaped hyphens in form patterns. Escaped the patterns and checked registration and credential management. A 204 response also needed a body-free client path.
- Sending a null message with a manual edit triggered 422. The client omits unused fields. A fast click could arrive before the final refresh, so controls stay busy through reconciliation. Revision-keyed activity prevents a completed turn showing another turn’s trace.
- Strict browser locators matched both responsive controls or the trace and the response. Scoped the checks to visible roles and specific panels. Two temporary public probes had incorrect assumptions. Cancellation uses its own endpoint, and history exposes `order_status`. A fresh registered Chrome run checked both and passed. Neither error triggered an automatic purchase retry.
- Offline investigation reproduced restaurant-name collisions with two query shapes. The agent now filters the existing MCP results before presenting choices. Under ₹300 each variant went from three mixed suggestions to one suitable spicy dosa. A third probe simulated rejection of a light vegetarian request. It retained restrictions and issued no tools. These checks use controlled interpretations and leave the original live benchmark unchanged.
- The paired provider follow-up produced five temporary errors and three timeouts. A synthetic primary timeout routed once to live Gemini and failed. The provider walkthrough must describe that failure honestly. No provider setting was changed.

## Reproduction and rollback

Use [the local setup](../README.md#local-setup-and-checks) with a disposable TLS PostgreSQL database and the official dataset. Never run the database suite against production. The following assumes that setup, with the virtual environment active and Chrome installed.

```sh
(cd presentation && npm ci && npm test && npm run build)
python -m pytest -q -W error --tb=short
export PUBLIC_ORIGIN=http://127.0.0.1:8000
GENIE_ENABLED=1 python -m uvicorn interfaces.main:create_app --factory --no-access-log
```

In a second shell from the project root, run the local browser journeys and read the release evidence.

```sh
(cd presentation && PUBLIC_ORIGIN=http://127.0.0.1:8000 npm run e2e)
gh run view 51188934154 --log
gh run view 51290590036
curl -fsS https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/health
```

For a manual check use a fresh private window and a synthetic Bengaluru account. Choose a ₹3,000 budget and send `add 6 D0001`. Reload before approval, check the total and confirm the second step only for a simulated purchase you intend to place. Watch the status and inspect the single receipt. Do not enter private details. The contracted test prices are observations from the supplied catalogue.

For rollback, redeploy the preceding checked image through the existing dashboard. A rollback to `500eaad` retains the UI but loses the name-match correction. The pre-UI image at `4de4a13` removes the browser interface. Keep schema 0004 and existing environment settings. Recheck readiness, authentication and the saved order before any further action. No rollback was performed.

## Trade-offs and limits

- React Router supports deep links. TanStack Query holds server snapshots. Component state holds form edits and the current stream. No separate global store, Redis, worker, WebSocket or Node production service.
- Short polling inside the event stream trades a small read load for a simple simulator. It does not reserve connections while waiting. The history filter applies to the current 12-row page.
- On reload the server restores recent safe actions and answers. Raw submitted text and detailed traces stay in the current tab and may disappear on refresh. A saved label such as “Manual” can replace a longer local caption.
- Exact food photos are unavailable for every variant. No dish is inferred from a photograph. Dataset labels cannot certify kitchen cross-contact.
- Chrome desktop and mobile viewport checks do not establish Safari, physical-phone or assistive-technology compatibility. No formal accessibility certification or production load test was performed.
- Public checks exercised real deterministic ordering. Live Groq was not repeated through the new UI. Quota, expiry and failure screens used controlled local conditions. The public evaluation token still grants only MCP access.

## Walkthrough questions

**Why use a real MCP client if everything runs together?**

The agent uses the same authenticated protocol as another assistant. In-process transport saves a network round trip while retaining authentication and schemas. Public HTTPS is tested separately.

**Can a model or an orange button place an order by itself?**

No. Python requires an explicit action tied to the current decision and server receipt. Above ₹2,000 the first approval creates another decision. The database accepts only the valid stage and owner.

**What if the network fails after checkout?**

Read the saved operation and look for an order with the same confirmation and owner. Show that receipt if it exists. A refresh never makes another purchase.

**What keeps manual edits and chat in sync?**

They share the conversation revision and basket version. Stale changes are rejected. A fresh snapshot updates both views and preserves tighter constraints.

**How does a judge get a fresh experience?**

Consent starts an isolated synthetic account with a short-lived cookie. Each owner has separate orders, preferences and allowance. Signing out clears browser state. MCP credentials have a different purpose.

**Why can order updates fit on a small service?**

The server reads the existing simulator in short sessions, sends changes and releases the connection between reads. One Python worker serves the compiled files. Show the measured peak and its limited observation window.

**What if both providers fail?**

A failed interpretation cannot approve an order. The diner can use the catalogue, basket and exact commands. Show the failed Gemini comparison and explain why the fallback stays disabled.

**What would you demonstrate in twenty minutes?**

Spend three minutes on entry and isolation, five on constraints and activity, five on reload and two-stage approval, three on tracking and cancellation and four on the code, test evidence and known limits.
