# Twiggy Genie

India AI Open Round 2 · AI Engineer · Build

**Genie supports isolated synthetic demo sessions.** The authenticated
chat API streams tool progress and verified receipts. Connect an MCP client to
`https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/mcp` with a per-user bearer.
All eight [MCP tools](#mcp-tool-reference) and the authenticated [commerce
REST API](#commerce-api) share one FastAPI service and private PostgreSQL.
Purchases are simulated. [Genie chat](#genie-chat) uses those same tools.
**[Open Twiggy Genie](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/)** in a private window.
Choose **Try Genie** only if the consent conditions apply to you. Otherwise use
a registered test account with sample details. Simple requests like “I need something sweet” work immediately. Eligible adults can opt into AI chat below the composer. No personal
model key is required. See the [official sample results](#evaluation) and [Phase 7 walkthrough](docs/PHASE_7.md).

The supplied Twiggy desktop kit and mobile video guide the interface. Use the
avatar for Profile and connections. Profile is the only place to edit saved
dietary restrictions, allergen exclusions and the default budget. Genie and
Explore do not personalize ranking from saved tastes. No live courier location is available.

### Two-minute browser walkthrough

1. Choose a city. New web accounts start with a mixed menu, no exclusions and ₹500.
   Open Profile to set any dietary restrictions, allergens and default budget
   before ordering. In Explore, add an eligible dish.
   Open Genie chat, expand the MCP activity and compare it with the cart.
   Manual edits work without AI. Select **Review order**.
2. Refresh. Check the same receipt, then decline it. The basket remains editable.
   Use **Review order** for a fresh approval.
3. Approve a simulated order. Watch it advance in chat, open Orders and
   inspect the receipt. Cancel before preparation if desired. Sign out.
4. In an eligible demo, use a synthetic request such as `Find spicy dosa under
   300` to exercise live interpretation when capacity is available. Exact commands
   and manual controls remain available during provider outages.

After a simulated delivery, send `my usual` or `mera usual` with an empty basket.
Genie checks today's availability, profile and price before offering one serving.
Selection and a new approval are still required. In the demo, try a synthetic
request like `Mujhe ₹350 ke andar spicy veg dosa chahiye, 30 minute mein aur peanuts nahi`.
Choose a dish, then try `isko do kar do`. Decline a switch with `nahi, order mat karo`.
A different basket always needs another review.

See the [Phase 6 walkthrough, tests and limitations](docs/PHASE_6.md).

Read the [Phase 5.1 reliability report](docs/PHASE_5_1.md),
[Phase 5 implementation and evidence](docs/PHASE_5.md),
[Phase 4 verification report](docs/PHASE_4.md),
[Phase 3 commerce guide](docs/PHASE_3.md),
[architecture](ARCHITECTURE.md), [Phase 2 identity guide](docs/PHASE_2.md)
and [historical Phase 1 checks](docs/PHASE_1.md). The shared Phase 1
credentials have been retired.

## Evaluation

**23 Dec 2026 · 24/40 official sample tasks succeeded (60%).** The final run had
six catalogue mismatches and ten Groq HTTP 400 rejections. All 15 additional
controlled safety scenarios passed separately. No checked constraint violation
was detected. These are our measurements on the supplied v1 samples and our
own tests. They cannot predict the hidden score.

| Run | Success | Violation cases | Mean MCP calls | Mean / p95 ms | Known USD estimate |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Original baseline](evaluation/results/baseline.json) | 21/40 | 0 | 2.15 | 569.6 / 1,161 | 0.00273004 |
| [Supplement for the ten local denials](evaluation/results/supplement.json) | 6/10 | 0 | 2.80 | 861.7 / 1,132 | 0.00107445 |
| Baseline using those ten rows instead of denials | 27/40 | 0 | 2.85 | 775.8 / 1,161 | 0.00380449 |
| [Final run](evaluation/results/final.json) | 24/40 | 0 | 2.85 | 1,005.6 / 1,650 | 0.00307918 |

The raw baseline includes ten requests blocked before dispatch by the local
token guard after a rejection. The separate supplement uses the same application
with adjusted pacing. Its rows replace only those ten for the secondary comparison.
The final run completed all 34 intended model attempts plus six deterministic
requests. **End-to-end success fell by three cases against that comparison.**
All five previous empty or unrelated recommendations passed, but rejections
rose from two to ten. No rejected official model request was retried.

The real workflow used fresh evaluator identities, local PostgreSQL, authenticated
MCP and live Groq `openai/gpt-oss-20b`. The final run made 114 commerce calls
and placed 13 simulated orders after verified previews. Other passes were
five safe refusals and six clarifications. Mean and nearest-rank p95 include
all timed turns and SQL checks, excluding provisioning and inter-case pacing.
Known final input/output was 13,274/2,285 tokens. At [Groq's published rates](https://console.groq.com/docs/models)
of $0.17/$0.36 per million, estimates exclude missing usage for rejected calls.
All work used existing free resources. The estimates are not invoices.

**Reproducible failure.** In the synthetic Bengaluru demo send `add D2114`,
`under 300`, then `make it two`. The ₹544 basket was correctly blocked.
Before the fix Genie offered two Rasmalai for ₹248. It now ranks eligible
meal alternatives before shortening the list. The same test offered two
Pav Bhaji for ₹276 and retained the original ₹272 dosa until a switch decision.

[Phase 7 evidence, command lines and walkthrough](docs/PHASE_7.md) ·
[15 targeted groups and 46 tests](evaluation/results/targeted.json).
Recalculate the numbers offline from the saved reports. For a new experiment,
`python -m evaluation.run "$ARCHIVE" /tmp/new-run.json --free 34` requires an
eligible account, verified spare free capacity, a private Groq key and a local,
seeded disposable database. Omitting `--free` disables live inference.

## Try the deployed evaluator contract

Use [the health check](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/health)
and the exact MCP URL `https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/mcp`.
An unauthenticated request to `/mcp` should return 401 with a Bearer challenge.

Use Bash or zsh, curl and jq. Turn off shell tracing. The following stores a
fresh token in a shell variable without displaying it. Every successful POST
creates a new identity, even with identical input. No cookie, existing login,
address, model key or special header is needed.

```sh
set +x
export PUBLIC_ORIGIN=https://p01--twiggy-genie--p6hrmf4qrp8z.code.run
curl -fsS "$PUBLIC_ORIGIN/health"
curl -sS -o /dev/null -w '%{http_code}\n' -X POST "$PUBLIC_ORIGIN/mcp"
token=$(curl -fsS "$PUBLIC_ORIGIN/api/eval/token" \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}' \
  | jq -er 'select(keys == ["token"]) | .token')
test -n "$token"
```

`POST /api/eval/token` returns HTTP 200 with exactly `{"token":"<fresh bearer>"}`.
Configure an MCP client for Streamable HTTP with `Authorization: Bearer <token>`.
The default lifetime is 24 hours. Keep the token private.

| Required JSON field | Accepted input |
| --- | --- |
| `diet` | `veg`, `jain`, `eggetarian` or `nonveg` |
| `allergens` | Array of labels, including `[]`. Canonical values are `peanut`, `tree_nut`, `dairy`, `gluten`, `soy`, `egg` and `shellfish`. |
| `city` | Bengaluru, Mumbai, Delhi, Hyderabad, Chennai or Pune. The estimated location averages all 20 restaurants in that city. |
| `budget` | Non-negative JSON number in rupees with at most two decimal places. Zero is valid. Maximum ₹92,233,720,368,547,758.07. |

Missing, invalid or extra profile fields return 422. Only the offline
`evaluation/profiles.py` adapter supplies ₹500 for a missing sample budget.
It preserves the supplied ₹400 and explicit zero. Duplicate JSON keys return
400. Oversized bodies return 413, throttled requests 429 with `Retry-After`,
and database failures 503.

## Verify using MCP Inspector

Use Node and npm. Inspector reads the token via standard input. Keep it out
of arguments, screenshots and source files. Run in the same shell as above.

```sh
twiggy_inspect() {
  printf '{"mcpServers":{"twiggy":{"type":"http","url":"%s/mcp","headers":{"Authorization":"Bearer %s"}}}}\n' "$PUBLIC_ORIGIN" "$token" |
    npx --yes --package=node@24.24.0 --package=@modelcontextprotocol/inspector@2.20.0 \
      mcp-inspector --cli --config /dev/stdin --server twiggy --stored-auth-only "$@"
}
twiggy_inspect --method tools/list --strict |
  jq -e '.tools | length == 8 and all(.[]; .inputSchema.type == "object" and .outputSchema.type == "object")'
twiggy_call() {
  local tool_name="$1"
  shift
  twiggy_inspect --method tools/call --tool-name "$tool_name" "$@"
}
twiggy_call view_cart | jq -e '.structuredContent.cart.items == []'
twiggy_call search_restaurants --tool-arg query=D2114 --tool-arg max_total=300 \
  --tool-arg strict_total=true | jq '.structuredContent.restaurants[].restaurant_id'
twiggy_call get_menu --tool-arg restaurant_id=R085 | jq '.structuredContent.status'
twiggy_call add_to_cart --tool-arg dish_id=D2114 --tool-arg max_total=300 \
  --tool-arg strict_total=true --tool-arg expected_version=0 |
  jq -e '.structuredContent.cart.total == "272.00"'
receipt=$(twiggy_call preview_order)
printf '%s\n' "$receipt" | jq '.structuredContent.cart'
confirmation=$(printf '%s\n' "$receipt" | jq -er '.structuredContent.confirmation_id')
```

Review the receipt with the diner. For this ₹272 simulated example, run the
following only after approval. Track and cancel promptly, before the default
45-second preparation cutoff. There is no real payment or dispatch.

```sh
order=$(twiggy_call place_order --tool-arg "confirmation_id=$confirmation" |
  jq -er '.structuredContent.order_id')
twiggy_call track_order --tool-arg "order_id=$order" | jq '.structuredContent.order_status'
twiggy_call cancel_order --tool-arg "order_id=$order" | jq '.structuredContent.status'
unset token receipt confirmation order
```

If the diner declines at either approval stage, stop the purchase and use
this command instead of placing the order.

```sh
twiggy_call preview_order --tool-arg "decline_confirmation_id=$confirmation" |
  jq -e '.structuredContent.status == "confirmation_declined"'
unset token receipt confirmation
```

## MCP tool reference

All arguments go directly in the tool's arguments object. Omit unused keys.
Do not send nulls, a user ID, an address, computed prices or a nested request.
Use JSON numbers for rupees, strict booleans and whole quantities. The CLI
uses the discovered schema to parse each `--tool-arg` value.

| Tool | Arguments | Result |
| --- | --- | --- |
| `search_restaurants` | Optional filters, constraints, quantity, `switch` or `replace_dish_id` | Restaurants with matching variants, candidate totals and ETA |
| `get_menu` | `restaurant_id`, optional `query`, `quantity`, `eligible_only` and `switch` | Menu, availability and dish details |
| `add_to_cart` | `dish_id`, operation, quantity, replacement target, version and constraints as applicable | Updated basket or rejection with guidance |
| `view_cart` | Empty object | Current cart including version, limits and issues |
| `preview_order` | Empty object, version and applicable constraints, or `decline_confirmation_id` **alone** | Receipt, expiring ID, blocking reason or immediate invalidation |
| `place_order` | `confirmation_id`, optional `high_value_approved` | Order, additional approval challenge or rejection |
| `track_order` | `order_id` | Current stage, purchased items, ETA and cancellation window |
| `cancel_order` | `order_id` | Cancellation result for an existing order |

Read `structuredContent.status` and `isError`. A request for extra approval
is a normal next step. Rejections such as `budget_exceeded`, `stale_cart` or
`stale_preview` set `isError=true`. Inspector may exit with code 5 for these
tool errors. Text summarizes broad searches. All matching variants are in
`structuredContent`. The [Phase 4 report](docs/PHASE_4.md) includes verified
examples, failure modes, testing steps and measured resource use.

## Registered users

Send JSON to the same origin. Browser writes, including signup and login,
require both `Origin` equal to `PUBLIC_ORIGIN` and `X-Twiggy-CSRF: 1`.
Keep the session cookie in the browser. Production sets `Secure`, `HttpOnly`,
`SameSite=Strict` and `Path=/` on `__Host-twiggy_session`. Only local HTTP
uses the non-Secure `twiggy_session` cookie.

| Method and path | Input and result |
| --- | --- |
| `POST /api/auth/signup` | Username, password, diet, allergens, optional budget and an `address` object. 201 created, 409 duplicate. |
| `POST /api/auth/demo` | [Explicit consent](#try-genie-without-a-shared-password). 204 starts an isolated synthetic web session. |
| `POST /api/auth/login` | Username and password. 204 sets a fresh web session. |
| `GET /api/profile` | Signed-in user's preferences, addresses and version. Budget and coordinates are decimal strings on reads to preserve precision. |
| `PATCH /api/profile` | Send any of diet, allergens and numeric budget. Returns the current `profile_version`. |
| `POST /api/addresses` | Address fields and optional `is_default`. Returns the saved address and its ID with 201. |
| `PATCH /api/addresses/{address_id}` | Change address fields, or set `is_default` to true to switch. Include both numeric coordinates when changing cities. |
| `POST /api/auth/mcp-token` | Registered account, empty body. 201 returns `token_id` and `token`. Save both privately. The raw token is returned once. |
| `DELETE /api/auth/mcp-token/{token_id}` | Revoke your own personal bearer. 204 on success and 404 if unavailable. |
| `POST /api/auth/logout` | 204 revokes the current web session and clears the cookie. Personal tokens stay independent until revoked or expired. |

Usernames use 3–64 letters from A–Z or a–z, digits, dots, underscores or
hyphens and are stored lowercase. Passwords require 8–128 characters. Use a longer, unique passphrase when possible.
A saved address looks like the following fictional example.

```json
{"label":"Home","address_text":"Example building","city":"Pune","latitude":18.52,"longitude":73.8}
```

### Browser state

`GET /api/session` reports account kind, server clock, expiry, permission to create
personal credentials, inference status, remaining turns and the next eligible time.
The UI sends the returned marker in `X-Twiggy-Session` to reject stale tabs. The
HttpOnly cookie authenticates the browser. A marker cannot authenticate anyone.
`GET /api/orders?offset=0` returns up to 12 owned orders and `more`. The receipt
uses `GET /api/orders/{order_id}`. Its sibling `/events` streams changes over SSE.

## Commerce API

Use the web session from [Registered users](#registered-users). Send the exact
Origin and CSRF header on every POST. Read `status` in the response, including
when the HTTP request succeeded. A blocked edit preserves the cart. A blocked preview
can tighten its limits while keeping all quantities unchanged.
Missing credentials return HTTP 401, bad browser protection
403, and malformed input 400 or 422. No real payment or dispatch takes place.

| Route | Accepted input and behaviour |
| --- | --- |
| `POST /api/restaurants/search` | JSON filters, quantity and constraints. Returns restaurants with qualifying dish variants and proposed basket totals and ETAs. |
| `GET /api/restaurants/{restaurant_id}/menu` | Optional `query`, `quantity`, `switch` and `eligible_only` query parameters. Set `eligible_only=false` to inspect other dishes with blocking issues. Closed restaurants are marked unavailable. |
| `GET /api/cart` | Returns the active basket, version, destination summary, limits and issues. An empty basket is valid. |
| `POST /api/cart/items` | Send `dish_id` and optionally `quantity`, `operation`, `expected_version` and purchase constraints. `add` increments by one by default. `set` requires a quantity. `remove` deletes a line by ID. `replace` also requires `replace_dish_id` for the old line. |
| `POST /api/orders/preview` | Send `{}` for the current cart, or pass constraints and the expected version. A valid receipt has an expiring `confirmation_id`. A new preview supersedes the previous one. Send `decline_confirmation_id` alone to invalidate a specific approval. |
| `POST /api/orders/place` | Send only the approved `confirmation_id` on the first call. Follow the approval sequence below. |
| `GET /api/orders/{order_id}` | Read the owner's receipt, estimated duration, simulated status and cancellation cutoff. |
| `POST /api/orders/{order_id}/cancel` | Cancel a placed or accepted order. The server checks the stage again under a lock. |

### Constraints and client handoff

Search filters include `query`, `cuisine`, `min_rating` for restaurants,
`min_dish_rating`, `min_spice`, `max_spice` and `max_price` per portion.
Search and menus do not change the cart. Use `replace_dish_id` in search to
subtract a line before comparing prices. Use `switch=true` to explore a
different whole basket. Review it with the diner before using the `switch`
cart operation and the current `expected_version`. Switching replaces all
lines. A failed edit preserves the current contents.

**External MCP clients must forward binding constraints** when selecting
a dish. The following fields work for both `add_to_cart` and the REST cart
operation. A prior search alone cannot bind a purchase. The selected
destination comes from the authenticated account.

```json
{
  "dish_id": "D2114",
  "quantity": 1,
  "diet": "veg",
  "exclude_allergens": ["peanut"],
  "max_total": 300,
  "strict_total": true,
  "max_eta_minutes": 30
}
```

`max_total` is inclusive by default. Set `strict_total=true` for “under”.
Inputs use JSON numbers in INR. Output amounts use exact two-decimal INR
strings. ETA is in minutes. Quantity is 1–99 per dish by default. The
illustration assumes Bengaluru at 12.9750, 77.5580. Different destinations
change ETA. Ingredient checks rely on the supplied labels and cannot guarantee
kitchen cross-contact safety.

Send `expected_version` on edits to detect stale state and avoid double
increments after an uncertain response. It is mandatory for a whole-basket
switch or limit revision. A failed cart edit leaves the cart unchanged.

Omitted constraints persist across edits and previews. A valid blocked
preview on a populated cart saves tighter restrictions, keeps the existing
lines, and returns the effective cart and version without a usable ID.
Retried previews cannot drop those restrictions by omitting them. To relax a limit
after explicit consent, send `revise_limits=true`, the current `expected_version`
and the revised field values on an edit or preview. Explicitly set
`strict_total=false` to change “under” to “up to”. An approved one-order
budget never changes the profile. A profile version change ends that override.
Saved dietary and allergy protections always apply. A suggested alternative
is a proposal only. A switch needs its own approval and a new receipt.

### Checkout and simulation

1. Show the exact receipt and obtain clear approval. The default preview
   lifetime is 300 seconds. Stop and request a new preview on a stale or
   expired result.
2. Send `{"confirmation_id":"<id>"}`. At or below ₹2,000 a valid call
   returns `order_placed`. Above ₹2,000 the first normal call returns
   `requires_high_value_approval` with the amount and no order.
3. Show that amount again. Only after a separate affirmative decision send
   `{"confirmation_id":"<same id>","high_value_approved":true}`.
   A premature flag fails. An ordinary retry repeats the challenge.
   A duplicate successful placement returns the original order ID.
4. On refusal send `decline_confirmation_id` alone to `preview_order`. Wait
   for `confirmation_declined`. This leaves the basket unchanged. An order
   that already committed must be tracked or cancelled separately.
5. Track the order by ID. The simulation uses elapsed seconds from placement.
   PLACED starts at 0, ACCEPTED at 15, PREPARING at 45, OUT_FOR_DELIVERY
   at 90 and DELIVERED at 150. Cancellation is permitted strictly before
   PREPARING. These accelerated timings are separate from food delivery ETA.

For a repeatable browser-session walkthrough against disposable PostgreSQL,
run `python -m pytest -q tests/test_commerce_api.py tests/test_checkout.py`
after local setup. See [Phase 3 evidence and limitations](docs/PHASE_3.md).

## Genie chat

### Multi-dish orders

Try “Order two masala dosas and one idli sambar under 1500” with a sample
Bengaluru profile. Availability depends on your saved restrictions and basket.
Check the complete review before approving. Closing the review declines the
confirmation and leaves the items in your basket. Registered users can opt
into AI for synthetic data. Simple literal combinations work without inference.

MCP clients can send `additional_dish_ids` and `additional_quantities` as
parallel arrays of one to seven extra lines in an `add_to_cart` call. Supply
`dish_id`, the first quantity, the current `expected_version` and all binding
limits. Use distinct IDs and operation `add`. Combining a limit revision or
restaurant switch with the batch is rejected. Re-read the basket if the result
is uncertain. Existing single-item calls and the REST schema are unchanged.

### Follow-up requests and alternatives

Genie keeps a compact search summary for the current account. A narrower
price limit can refresh earlier options without adding to the basket. When
AI is enabled, the model can request a fresh search for a prior choice or
suggest a related food. Only eligible results from MCP are shown. If a
bundle is unavailable, any individual options are priced separately.
Selecting an alternative opens review after a new availability check.
If no suitable alternative exists, Genie leaves the basket unchanged.

With an empty basket, a new independent order starts from the profile and any limits in the new
request. Follow-ups keep the previous search limits. A budget given before
choosing a dish and restrictions on an existing basket still apply.
Clearing the optional budget field and saving restores ₹500.
A zero budget stays zero. Evaluator profiles still require a numeric budget.

When no single restaurant can meet a combined request, Genie explains
why and labels separately priced alternatives. Choose a specific option
to review it. Try “Order something light within 40 minutes” for a meal
without naming a dish. Review always comes before purchase.

“Order a vegetarian dish with a non-vegetarian dish without soy” asks
for two eligible items from one restaurant. A saved vegetarian restriction
blocks a mixed basket. “I’m allergic to peanuts” excludes peanuts from this
order, including subsequent Explore searches. Save allergies in Profile
to cover future orders. The catalogue has seven allergen labels and no
complete ingredient list or cross-contact data. Unknown exclusions need
clarification. Genie cannot request custom preparation.

When asked for a top-rated restaurant, Genie ranks eligible restaurants
by their catalogue ratings. Menu data lacks course labels, so suggestions
for mains use savoury dishes. A pair of separate alternatives cannot be
ordered as a single cross-restaurant basket.

### Try Genie without a shared password

This demo is for eligible adult hackathon reviewers in India using synthetic
information only. Groq may retain requests. If Gemini is enabled, Google may
review free-tier requests and use them to improve products. Never enter real
personal details, credentials, payment data or health information. The server
masks unfamiliar words but cannot guarantee anonymity. Review [Google's terms](https://ai.google.dev/gemini-api/terms)
and [Groq's data controls](https://console.groq.com/docs/your-data).

Only after agreeing to all three conditions, send
`POST /api/auth/demo` with JSON
`{"eligible_adult_in_india":true,"synthetic_only":true,"accept_provider_processing":true}`.
Use a fresh cookie jar, the exact service origin in `Origin`, and `X-Twiggy-CSRF: 1`.
A 204 response sets a private 30-minute session cookie. Keep that cookie for
chat. The web form sends the sample city and coordinates in `setup` with
`diet: "nonveg"` (mixed menu) and `allergens: []`. The server applies the
₹500 default and creates the profile and session atomically. Clients
omitting `setup` get the same defaults at the synthetic Bengaluru location. Sign out via `POST /api/auth/logout`
when finished. Never share the cookie. An active login must sign out first.

Chat defaults off locally. Set `GENIE_ENABLED=1` and supply a private Groq key
only for approved synthetic use. `GENIE_TRY_ENABLED=0` disables guest access to
models. Registered users can enable AI for sample messages with the unchecked
consent box below the composer. Reloading, changing session or unchecking it
ends this opt-in for future messages. Only send `ai_consent: true` with an
explicitly authorized message. The old username override was removed.
`GENIE_REGISTERED_ENABLED=0` disables registered inference. The default
`GENIE_JUDGE_RESERVE=22` leaves the final 22 slots of the rolling Groq
application cap for demos. Other clients using the same provider account
need separate quota monitoring. Gemini stays off after the [matched reliability check](docs/PHASE_5_1.md#december-23-follow-up). See [.env.example](.env.example) for limits. Live interpretation
has no personal daily cap or cooldown. Shared provider limits, judge capacity
and general abuse protection still apply. Session responses return null for remaining turns when enabled. Exact commands such as `cart`, `menu R007`,
`add D2114` and `no` use no provider quota. Independent MCP evaluation
uses only the bearer route. See the [Phase 5 walkthrough](docs/PHASE_5.md).

1. Start a demo or sign in, then `GET /api/chat`. Record `conversation.revision`.
2. `POST /api/chat` with the same cookie, exact `Origin`, `X-Twiggy-CSRF: 1` and
   JSON containing a fresh `event_id` UUID, `expected_revision` and `message`.
   Try `add D2114` for a compatible Bengaluru test account.
3. Consume the `text/event-stream` response. Display tool progress and the
   verified preview. After a user decision send a new turn with `action` and
   the current `decision_id` instead of `message`. Buttons support `select`
   with a 1-based `option`, `approve`, `decline` and explicit `retry`.
4. For a manual edit send only `basket_edit` alongside the UUID and revision.
   Include the current `expected_version` and explicit operation. Never combine
   this input with a message or approval.
5. On HTTP 409, interruption or refresh, read the conversation again.
   Never replay a write on reconnect. A switch or budget change only changes
   the basket proposal. A purchase needs its own decision. Above ₹2,000 the
   second approval uses a fresh decision ID.

## Local setup and checks

Use Node 24 for the frontend build, Python 3.11 and a **disposable PostgreSQL 18 database named `twiggy_test`**
with TLS and a certificate valid for its hostname. Never point the test
suite at the deployed database. It modifies test rows. See
[the CI workflow](.github/workflows/ci.yml) for a reproducible PostgreSQL 18
Docker setup on Linux, including generation of a temporary certificate.

The commands below use zsh. Enter a PostgreSQL URI privately, including the
URL-encoded password. Set `PGSSLROOTCERT` to the absolute path of the trusted
CA certificate for your test database. For a publicly trusted certificate,
the local library can use `system`. The application always requests
`verify-full` and ignores URI query parameters. It reads environment variables
directly. [.env.example](.env.example) lists the options.

```sh
(cd presentation && npm ci && npm test && npm run build)
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
set +x
read -rs 'TEST_DATABASE_URL?Disposable twiggy_test URI: '
export TEST_DATABASE_URL
export DATABASE_URL="$TEST_DATABASE_URL"
read 'PGSSLROOTCERT?Trusted CA file or system: '
export PGSSLROOTCERT
export PUBLIC_ORIGIN=http://127.0.0.1:8000
python -m alembic upgrade head
python -m alembic check
python -m persistence.seed --download
python -m persistence.seed --download
python -m pytest -q -W error --tb=short
GENIE_ENABLED=1 python -m uvicorn interfaces.main:create_app --factory --no-access-log
```

Each seed run should report 120 restaurants and 3,000 dishes. The default test
fixture downloads and verifies the official ZIP in temporary storage. For an
already extracted local copy set `TWIGGY_DATASET` to the directory containing
the five data files and use `python -m persistence.seed --dataset "$TWIGGY_DATASET"`
in place of each download. This local option skips archive verification.
The supplied ZIP and data stay outside Git and Docker.

From another shell use `export PUBLIC_ORIGIN=http://127.0.0.1:8000` and run
the health, token and Inspector commands without resetting the public origin.
With Chrome installed, run `(cd presentation && npm run e2e)` in that shell
against the disposable local stack. These browser tests use registered accounts
and require no provider keys. Rebuild after editing the UI. The Docker build
copies only compiled assets into the Python runtime. Phase 6 adds no migration.
Stop Uvicorn with Ctrl+C. Clear sensitive variables with
`unset TEST_DATABASE_URL DATABASE_URL PGSSLROOTCERT token`.

Pushes and pull requests exercise migrations, PostgreSQL tests and the Docker
container. The manual `gh workflow run ci.yml --ref main` check tests public
readiness and missing-bearer rejection from GitHub without credentials.
Phase 5.1 requires additive revision `0004`. Read the [migration and rollback steps](docs/PHASE_5_1.md#deployment-and-rollback) before deploying.

## Phase 7.1 reliability checks

[Phase 7.1 evidence and walkthrough](docs/PHASE_7_1.md) explains the paired
Groq diagnostics, the read-only production catalogue check and the separate
40-case simulated outage. The last complete live official run is still Phase 7.
Apply Alembic revision 0005 before deploying this version. The extra private
profile field stores optional ranking hints. The MCP and evaluator schemas
are unchanged.

With the disposable database described above, the evaluator accepts the
extracted folder. It checks all five data hashes and compares the stored
catalogue before it starts. This controlled check uses zero provider quota.

```sh
python -m evaluation.run ./twiggy_genie_v1 /tmp/twiggy-outage-new.json --outage
```

## AI usage log

| Date (IST) | Tool | Assistance |
| --- | --- | --- |
| 21 Dec 2026 | ChatGPT | Reviewed the brief and dataset, compared architecture choices and prepared the design with the participant. |
| 21 Dec 2026 | Codex | Reviewed the Phase 1 scope, prepared repository exclusions and checked the development environment. |
| 21 Dec 2026 | Codex | Implemented the FastAPI and MCP transport, temporary authentication and configuration. Used MCP Inspector CLI against a local Uvicorn process to check discovery, both schemas, execution and credential rejection. |
| 21 Dec 2026 | Codex | Wrote Pytest checks for startup, authentication, routing, origin rules and the official Python SDK client contract. Ran all 16 cases locally. |
| 21 Dec 2026 | Codex | Prepared a non-root Docker image and GitHub Actions checks for dependency compatibility, tests and a running container. |
| 21 Dec 2026 | Codex | Diagnosed a connection reset on the first Docker health probe and added bounded startup retries. |
| 21 Dec 2026 | Codex | Reproduced acceptance of blank and repeated Origin headers with valid credentials, added a check before the SDK and reran the regression tests. |
| 21 Dec 2026 | Codex | Repeated setup from clean tracked files, verified the documented Inspector commands and recorded the walkthrough, failures, fixes and remaining public checks. |
| 22 Dec 2026 | Codex | Reviewed Northflank Sandbox limits and billing, updated hosting instructions and checked the existing explicit origin setting in process. |
| 22 Dec 2026 | Codex | Checked free regions and resources in the dashboard. Prepared the Docker service form and recorded the owner verification requirement. |
| 22 Dec 2026 | Codex | Checked the free deployment in Chrome after owner verification. Tested an expired credential, rotated the digest and expiry, then verified both schemas, execution, route behavior, authentication and origin rules with Inspector and curl. |
| 22 Dec 2026 | Codex | Restarted the service and repeated the checks after readiness and after 305 seconds without test traffic. Investigated local DNS failures using public resolvers without changing device settings. |
| 22 Dec 2026 | Codex | Added the approved manual GitHub Actions check, verified health and missing-token rejection from GitHub's network, scanned Git history and updated the Phase 1 walkthrough. |
| 22 Dec 2026 | Codex | With approval, temporarily logged two HTTPS booleans. Confirmed forwarded HTTPS and the internal HTTP connection in live logs, removed the flags, compared the code with the original deployment and reran all 16 tests. |
| 22 Dec 2026 | Codex | Implemented Phase 2 on a separate branch. Added five application tables, migrations, TLS configuration, input checks, a transactional importer and a checksum-pinned CI download. |
| 22 Dec 2026 | Codex | Built username authentication, password hashing, browser sessions, owner-scoped MCP credentials, profiles, addresses, atomic version updates, the public evaluator API and the offline budget adapter. |
| 22 Dec 2026 | Codex | Used the Northflank dashboard to configure one free private PostgreSQL add-on and link it to the service. Fixed the container CA path, applied the migration and verified two live imports. |
| 22 Dec 2026 | Codex | Ran PostgreSQL, SDK and Docker checks, measured memory and latency, and tested a local database outage. Corrected the disposable database restart settings and checked recovery. |
| 22 Dec 2026 | Codex | Used Inspector with two evaluator users and a registered user. Verified revoked credentials, live ownership counts, restart and the gap in test traffic. Removed the old shared bearer settings. |
| 22 Dec 2026 | Codex | Added concurrent ownership and failure tests, ran 84 tests locally and on GitHub, executed the public README commands, updated the architecture and wrote the Phase 2 walkthrough. |
| 22 Dec 2026 | Codex | Implemented five additive commerce tables, same-dish search, ETA, field allowlists, saved constraints and versioned cart updates. Checked the eight malicious descriptions and all 15 targeted scenarios. |
| 22 Dec 2026 | Codex | Implemented expiring approvals, transactional placement, receipts, cancellation, simulation and session-based REST routes. Fixed strict-limit carryover tests and cross-cart version reuse. |
| 22 Dec 2026 | Codex | Ran disposable PostgreSQL tests including races, rollback and paise boundaries. Added a constrained Docker restart test and verified 140 tests locally and in Actions. |
| 22 Dec 2026 | Codex | Applied the additive migration in the Northflank dashboard, checked existing row counts, verified live REST and Inspector flows, measured performance and prepared the Phase 3 walkthrough. |
| 22 Dec 2026 | Codex | Reproduced dropped restrictions on blocked previews, preserved the tighter policy and added immediate refusal through the existing preview operation. Checked versioning, races and REST parity. |
| 22 Dec 2026 | Codex | Replaced diagnostic ping with eight typed MCP tools using shared commerce logic. Fixed reflected malformed input and checked exact paise amounts and both response channels. |
| 22 Dec 2026 | Codex | Added MCP scenarios T01–T15, authentication, rollback, concurrency and Docker restart checks. Ran 189 tests locally and in Actions, plus 46 MCP tests with one pool connection. |
| 22 Dec 2026 | Codex | Verified public Inspector flows with fresh evaluator and personal credentials, recorded a timeout and successful replay, measured resource use, tested both README paths and prepared the Phase 4 walkthrough. |
| 22 Dec 2026 | Codex | Measured dependencies under the sandbox limits, compared HTTPS and ASGI MCP, and added migration 0003, temporary delegated credentials, five LangGraph nodes and streaming chat. |
| 22 Dec 2026 | Codex | Exercised synthetic Gemini and Groq requests, provider failures, the official intent families and injection rows. Restricted real inference to the approved demo login. Tested consent, interrupted writes and concurrent tabs. |
| 22 Dec 2026 | Codex | Verified the dashboard migration and schema check, corrected a count query, documented resource measurements, failures and the Phase 5 walkthrough. |
| 22 Dec 2026 | Codex | Verified Northflank chat, English and Hinglish fallback, a non-demo account, ₹2,058 refusal and reapproval, eight remote Inspector tools and live memory pressure. |
| 23 Dec 2026 | Codex | Reconnected to saved state, exercised the documented client example, reproduced a spice and dish-name mismatch with a personal bearer, revoked it and tested the correction. |
| 23 Dec 2026 | Codex | Ran 258 tests, then repeated the 69 chat checks with a single database connection. Recorded production evidence and limits in the walkthrough report. |
| 23 Dec 2026 | Codex | Rechecked the deployed Inspector flow and saved receipt. Recorded an interrupted search, verified three matching spicy dosas on a fresh request, and added a turn deadline test. Reran 259 tests and 70 single-connection checks. |
| 23 Dec 2026 | Codex | Checked provider dashboards, staged migration 0004 through the Northflank dashboard, added isolated consent sessions, attempt accounting, a private workflow harness and constrained memory checks. Recorded benchmark failures, the alternate HTTP transport test mistake and outstanding quota checks in the Phase 5.1 report. |
| 23 Dec 2026 | Codex | Verified 266 tests, constrained CI memory, the remote Inspector contract, isolated live demo streams and the production ledger. Left Gemini inactive after confirming the free daily cap. |
| 23 Dec 2026 | Codex | Built and refined the React workspace against 27 supplied references, integrated session checks, basket edits, receipts and order streams, and added desktop and mobile Chrome checks. Food photos and licences are listed in presentation/src/food/credits.json. |
| 23 Dec 2026 | Codex | Verified Northflank ordering, high-value approval, cancellation, API boundaries and memory. Ran eight matched Gemini cases and one controlled fallback, with no new Groq requests. Investigated a restaurant-name collision offline and added two regression tests. See the Phase 6 report for failures and limitations. |
| 23 Dec 2026 | Codex | Built the private v1 scorer and targeted checks, preserved the failed baseline and separate supplement, corrected meal ranking, added delivery-based recall and Hinglish edits. Verified CI, the public tools, isolated browser journeys and SSE. [Results and open Groq failures](docs/PHASE_7.md). |
| 23 Dec 2026 | Codex | Integrated the supplied Twiggy design kit, explicit signup and demo choices, session-only Explore ranking, live cart and approval dialog. Tested PostgreSQL, mobile decline, saved preferences, mixed carts, high-value approval, cancellation and SSE recovery. |
| 23 Dec 2026 | Codex | Investigated HTTP 400 responses with eight paired Groq calls and five unseen live probes, verified the production catalogue read-only, added conservative recovery, profile ranking persistence and independent refusal checks. Tests caught false allergy clarifications. Controlled results remain separate from live scores. See [Phase 7.1](docs/PHASE_7_1.md). |
| 24 Dec 2026 | Codex | Added explicit consent for registered chat and a judge reserve. Reproduced a blocked sweet request, tested switching from spicy to sweet, preserved checkout approvals and verified registered ordering. See [the follow-up](docs/PHASE_7_1.md#registered-chat-follow-up). |
| 24 Dec 2026 | Codex | Extended structured interpretation to multiple dishes, added atomic versioned MCP additions, and exercised rollback, concurrency, provider fixtures and automatic review in Chrome. See [multi-dish review](docs/PHASE_7_1.md#atomic-multi-dish-review). |
| 24 Dec 2026 | Codex | Added bounded conversation context and checked selectable alternatives against MCP. Reproduced offscreen profile feedback with synthetic accounts and verified scroll visibility, persisted values and failure handling in Chrome. [Evidence](docs/PHASE_7_1.md#follow-up-context-alternatives-and-profile-feedback). |
| 24 Dec 2026 | Codex | Reproduced stale browsing limits and an obscured no-match explanation. Scoped price, ETA and flavour filters, checked stored offer versions, and tested optional budgets and individual alternatives. [Request scope](docs/PHASE_7_1.md#request-scope-and-visible-alternatives). |
| 24 Dec 2026 | Codex | Removed the duplicate budget row, corrected stale search limits and checked restaurant ranking, basket prices and profile changes in [Phase 7.1](docs/PHASE_7_1.md#profile-budget-and-rated-restaurants). |
| 24 Dec 2026 | Codex | Removed automatic taste ranking and duplicate controls. Reproduced “with” routing errors, checked real menus, tested mixed baskets and temporary allergy exclusions. [Evidence](docs/PHASE_7_1.md#profile-only-safety-and-current-food-requests). |
| 24 Dec 2026 | Codex | Tested 50 Chrome scenarios and 16 additional metered Groq calls. Checked food clauses, quantities, exclusions and review recovery. See [case-level evidence](docs/PHASE_7_1_CHROME.md). |
| 24 Dec 2026 | Codex | Reduced the minimum password length to eight across the form and API. Tested rejection at seven and registration and sign-in at eight. |
| 24 Dec 2026 | Codex | Removed the four-turn daily cap and AI credit counters for registered and demo users. Verified fifth-turn admission with controlled provider responses and retained shared free capacity and cooldown checks. |
| 24 Dec 2026 | Codex | Reproduced a phantom third item in live Chrome, fixed list and category parsing and added restaurant pairing regressions in tests/test_request_scope.py. |
| 24 Dec 2026 | Codex | Reproduced missed Escape during refresh, gated modal opening on readiness and tested the delayed response in Chrome. |
| 24 Dec 2026 | Codex | Removed personal inference cooldown and countdown while preserving shared request limits and judge reserve. |
| 26 Dec 2026 | Codex | Fixed budget-only dish discovery and checked strict, inclusive and decimal basket limits without inference. |
| 26 Dec 2026 | Codex | Fixed timed cravings being split into dishes and isolated recent chat display text across refreshes. Checked both requests in one Chrome session and tested a second account. |
