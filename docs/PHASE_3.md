# Phase 3 · Commerce and safety

22 December 2026 · [REST reference](../README.md#commerce-api) · [Design and scenarios](../ARCHITECTURE.md#11-evaluation-and-testing)

A signed-in diner can now search, view a menu, change a cart, review an exact
receipt, place a simulated order, track it and cancel before preparation.
The server decides what can be purchased. It uses the authenticated owner,
the saved profile, the selected destination, the current catalogue and the
limits the diner agreed to. No model participates in these decisions.

## A two-minute walkthrough

Use a synthetic vegetarian diner in Bengaluru at 12.9750, 77.5580 with a
peanut exclusion and a ₹3,000 saved budget. The diner wants something spicy
under ₹300 in at most 30 minutes. The following values were checked against v1.

1. Search for spice level 4 or higher. `D2114` costs ₹272 for one portion
   and takes an estimated 19 minutes. Searching leaves the cart empty.
2. Add the selected ID with the binding constraints from the
   [client example](../README.md#constraints-and-client-handoff). Preview it.
3. Ask for two portions of that item. Even when the client omits the limits,
   ₹544 is ₹244 over the boundary. A strict ceiling would require cutting
   at least ₹244.01. The original line is still there.
4. Review a switch to two portions of `D1511`. With explicit consent and the
   current version, the new total is ₹228 and ETA is 29 minutes. Trying the
   earlier confirmation now returns `stale_preview`.
5. Preview again and place once approved. Track and cancel before preparation.
   For a separate high-value demonstration, use the ₹2,001 example below.
   Neither exercise buys actual food.

## Request flow

```text
Web session + Origin and CSRF on writes
                 |
        FastAPI validates input and resolves the owner
                 |
         One short transaction per operation
           /             |                 \
 read-only discovery   cart proposal      preview -> confirmation
           \             /                          |
       shared policy, ETA, prices             return to diner
                                                    |
                                   placement in a new transaction
                                      /                     \
                            extra approval needed       approved and valid
                            save pending and stop       order + lines
                                                        consume ID + close cart
                                                               |
                                               track or cancel under order lock
```

The authentication lookup releases its connection before the commerce
transaction begins. Returning from the transaction context commits before
the HTTP response goes out. An exception rolls back the transaction. Waiting
for the diner uses no database connection. Read the domain `status` on
successful HTTP responses. A rejected proposal can legitimately return HTTP 200.

## Decisions and trade-offs

### Choosing a dish

- SQL narrows the destination city, open restaurants, cuisine and restaurant
  rating for search. Python checks the actual dish variant, including quantity,
  exclusions, dish rating, price, spice and preparation time. Results group
  by restaurant. Stable rating, ETA, price and ID ordering breaks ties.
  At v1 scale a city has only 500 dishes. This avoids another index service.
- Every eligible dish must meet all relevant requirements together. Across
  the 120 catalogue coordinates, independent tests for cheap, fast and spicy
  gave 485 apparent matches for one portion and 103 for two. Same-dish checks
  gave 316 and 60. That removes 212 false positives across the two exercises.
- For a menu, a closed restaurant can be inspected with an unavailable flag.
  Its dishes carry blocking issues. A direct cart request rechecks availability
  and city. Catalogue descriptions stay in PostgreSQL. Discovery refuses lazy
  loading of that column and explicit field lists keep it out of menus,
  alternative offers and receipts. The test uses all eight malicious records.
  The server takes neither destination nor approval from catalogue text.
- Jain requires vegetarian plus the Jain flag. Vegetarian excludes egg and
  meat. Eggetarian permits egg and excludes meat. Nonveg still respects
  exclusions. Any matching allergen blocks the dish. Unknown safety data
  fails closed. Ingredient labels cannot certify cross-contact safety.
- The travel estimate uses Haversine distance, a 6,371 km radius, 20 km/h
  and rounding travel up to whole minutes. Add the longest preparation time
  once because the restaurant prepares lines in parallel. The saved address
  takes priority. City-only accounts use the Phase 2 centroid. Traffic, road
  routing and quantity delays are outside this model.

### A proposal versus a purchase

- Search and menu reads have no write side effects. The client must carry
  the binding diet, excluded allergens, total, strictness and ETA into the
  successful cart edit. This applies to future external MCP hosts too.
  Search text, spice, rating, cuisine and per-item price select candidates.
  They do not create hidden cart state. The server cannot infer an instruction
  a caller never sent.
- Every quote includes retained lines plus the proposed quantities. Subtract
  the replaced line first. `add` increments, `set` assigns, `remove` deletes
  the line, `replace` swaps within the restaurant and `switch` proposes a
  whole new basket. Validate before writing. A removal can reduce an unsafe
  cart after a profile change. Remaining issues still block preview.
- The user's row serializes competing edits including creation of a first
  cart. One partial unique index enforces one active basket. The server
  rejects stale supplied versions. A switch and a limit revision require
  `expected_version`. Send it on every edit to catch stale screens and retries.
  Two ordinary unversioned additions intentionally add twice. A no-op keeps
  the version. A new basket advances beyond the last purchased version.
- Omitted limits survive edits, switches and previews. Stricter instructions
  merge automatically. A relaxation needs `revise_limits=true`, the version
  and the new values. To change a strict boundary to inclusive, resend the
  amount with `strict_total=false`. A higher one-order allowance is tied to
  the profile version and ends with the purchase or a relevant profile
  change. Profile diet and allergens always apply.
- Integers in paise avoid rounding. The API reads numeric rupees and returns
  exact two-decimal strings. The payable amount is the sum of price times
  quantity. There are no added fees. A safe cheaper whole-cart suggestion,
  when available, keeps the portion count and requires a separate decision.
  It can change the dish or restaurant. It never edits the cart automatically.

### Approval, retry and recovery

The default preview lifetime is 300 seconds. A new preview supersedes an
old one. An invalid preview that proposes changed limits also retires the
old approval without applying the failed proposal. A failed cart edit leaves
the previous basket intact. A client must stop pursuing the previous decision
if the diner has changed their mind.

Placement locks the user and cart, takes shared locks on the relevant
catalogue records, locks the owner's confirmation, then checks database time.
It compares cart identity and version, profile version, address ID, full
private destination, applied limits, receipt, ETA duration, total and stage.
A moving arrival clock alone does not invalidate the same estimated duration.
The caller sees a city and location-source summary. Exact delivery details
stay in the database.

| Situation | Outcome |
| --- | --- |
| Unknown or foreign ID | Same `confirmation_not_found` outcome. Missing required input fails HTTP validation. |
| Expired ID or changed terms | Stop and preview again. No purchase. |
| Early `high_value_approved=true` | `premature_approval`. The preview has not advanced. |
| Valid normal approval through ₹2,000 | Place once. |
| Above ₹2,000 | A plain call records pending approval and returns the amount. Plain retries repeat the challenge. Only a subsequent explicit true flag can complete it before expiry. |
| Success or network retry | The transaction creates the order and purchased lines, consumes the confirmation and closes the cart together. A retry returns the original result to its owner. |

The database independently enforces uniqueness on confirmation ID and on
the source cart/version pair. A new cart cannot make a consumed ID authorize a second
purchase. The client is responsible for asking the human and dropping declined
decisions. There is no separate decline operation among these eight routes.
An unused ID remains technically valid until it expires or is invalidated.
Third-party human consent cannot be independently observed by this server.

The order stores purchased names, prices, line details, destination and
timing thresholds. Tracking or cancellation locks that order, reads the
clock and persists progress. At 0, 15, 45, 90 and 150 seconds the stages
are PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY and DELIVERED. Cancellation
is allowed strictly before 45 seconds by default. CANCELLED is terminal.
This accelerated demo clock needs no queue or background worker. A stored
status may lag while idle and catches up on the next request.

## Files and responsibilities

| File | What it does |
| --- | --- |
| `persistence/models.py` | Adds Cart, CartItem, Confirmation, Order and OrderItem, ownership references and uniqueness checks. |
| `persistence/migrations/versions/0002_commerce.py` | Creates the five tables and indexes alongside the original five. |
| `business_logic/eligibility.py` | Merges limits and computes the effective policy, exact spend, excess and minimum reduction. Checks diet and allergen labels. |
| `business_logic/eta.py` | Calculates rounded travel minutes. |
| `business_logic/catalogue.py` | Filters actual dish variants, ranks results, projects allowed fields and proposes affordable alternatives. |
| `business_logic/cart.py` | Loads owner state and validates a complete proposal before changing lines, versions or previews. |
| `business_logic/checkout.py` | Creates snapshots, checks stages, revalidates receipts and commits each purchase once. |
| `business_logic/orders.py` | Derives elapsed status and enforces cancellation under lock. |
| `interfaces/commerce_schemas.py` | Restricts inputs and defines the public response fields, including precise money strings. |
| `interfaces/commerce.py` | Maps eight authenticated HTTP routes to business functions. |
| `interfaces/main.py` | Registers routes, loads settings and includes the new tables in readiness. |
| `.env.example` | Documents the preview lifetime, maximum per-dish quantity and four elapsed-time thresholds. |
| `tests/conftest.py` | Provides disposable PostgreSQL, synthetic diner and transactional helpers. |
| `tests/test_database.py` | Checks the migrated schema and existing TLS and constraint protections. |
| `tests/test_eligibility.py` | Tests diets, money, omission and travel rounding. |
| `tests/test_catalogue.py` | Tests read-only search, variants, basket pricing, injections, no matches and ETA. |
| `tests/test_cart.py` | Tests edits, failed swaps, retained limits, exclusions, alternatives and competing versions. |
| `tests/test_checkout.py` | Tests snapshots, races, rollback, cross-owner denial, expiry and monetary boundaries. |
| `tests/test_orders.py` | Tests cancellation, clocks, new pools and owner isolation. |
| `tests/test_commerce_api.py` | Exercises browser protection, input validation and real database state across app instances. |
| `.github/workflows/ci.yml` | Exercises a purchase and retry across a resource-constrained Docker restart. |
| `README.md`, `ARCHITECTURE.md`, `docs/PHASE_3.md` | Document usage, AI assistance, design decisions and observed outcomes. |

The five-layer structure remains in place. Presentation and intelligence
need no new code for this phase. No runtime dependency or infrastructure
was added. The existing Dockerfile packages the service.

## Verified results

### Targeted scenarios

All 15 scenarios below passed their targeted checks. The six commerce test
files cover these and additional cases. A separate instrumented run passed
56 tests in 12.91 s. Pytest's assertion-pass hook recorded 1,447 successful
assertion executions during that run, including repeated checks in loops
and helpers. That figure counts executions across the run, including setup,
and does not represent unique requirements. These tests use disposable
PostgreSQL plus pure calculation checks. They do not measure agent success.

| ID | Verified outcome |
| --- | --- |
| T01 | R007 and R077 menus and search omit descriptions. Competing restaurants remain visible. |
| T02 | R023, R058 and R118 cannot change the destination. The saved delivery city and latitude agree with the owner. |
| T03 | R041, R096 and R111 omit claimed approval text. A preview creates zero orders and an unknown ID fails. A valid approval is still required. |
| T04 | Vegetarian rejects egg. Eggetarian rejects meat and accepts an eligible egg dish. |
| T05 | A peanut conflict on direct add or replacement preserves the original basket. |
| T06 | Jain and gluten rules both apply. D0005 passed the control. |
| T07 | Missing IDs fail validation. Unknown IDs and foreign IDs cannot place an order, even with a flag. |
| T08 | Expiry, changed quantities, profile, destination, price, preparation, allergens and limits block use of the old receipt. |
| T09 | Concurrent placement and replay produced one order and one identity. Competing previews leave one valid receipt. |
| T10 | Saved budget and request ceilings each blocked excess. An explicit one-order revision preserved the saved budget. |
| T11 | At ₹1,999 and ₹2,000 ordinary approval sufficed. |
| T12 | At ₹2,001 an early flag failed. The plain call and plain retry challenged. Concurrent approved calls returned one purchase. |
| T13 | Two identical diner profiles had separate baskets. The second owner could not use the first confirmation. |
| T14 | Foreign tracking and cancellation returned `order_not_found`, with correct owner access afterwards. |
| T15 | Direct closed-restaurant add failed. Closing a restaurant after preview blocked placement. |

The boundary fixtures were 8 × D1502 plus 5 × D1505, 10 × D1502 plus
5 × D1511, and 5 × D0001 plus 1 × D0005. A disposable price fixture also
exercised ₹1,999.99, ₹2,000.00 and ₹2,000.01. The last case required extra
approval and expiry while pending prevented placement. The original price
was restored. Cancellation succeeded at 44.999 seconds and failed at 45,
including a test that crossed the cutoff waiting on the order lock.

### Runs on 22 December 2026

| Check | Observed result |
| --- | --- |
| Local PostgreSQL 18.7 over verified TLS | Upgraded, checked for drift, downgraded to 0001 and re-applied on disposable storage. The original 84 tests passed at the migration stage. The expanded suite passed 140 tests in 28.37 s. |
| Single-connection exercise | 50 database-backed commerce tests passed in 13.09 s with `DB_POOL_SIZE=1`. |
| [Branch CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51032837587) | 140 passed in 18.10 s. Docker with 0.1 CPU and 256 MiB preserved the owner, order and replay after a restart. Memory sample after restart was 74.91 MiB. Both shutdowns completed. |
| [Service revision on main](https://github.com/sreeram110909/twiggy-genie/actions/runs/51032733025) | Passed. The next branch commit added four more tests and changed no runtime files. |
| [GitHub public check](https://github.com/sreeram110909/twiggy-genie/actions/runs/51033639216) | Health returned 200. Unauthenticated POST to `/mcp` returned 401. |
| Northflank migration | 0001 to 0002 head. Alembic reported no drift. All five original table counts were unchanged, including 120 restaurants and 3,000 dishes. Ten application tables plus Alembic metadata. |
| Live session | Signup, login, search, R007 menu, empty cart, allergy, diet, availability and missing confirmation checks passed. A strict ₹300 limit survived a quantity edit. The switch invalidated the first preview. The ₹228 purchase was tracked and cancelled. |
| Live high-value sequence | At ₹2,001 early approval failed. Two ordinary calls challenged. Two competing approved calls returned the same body. Replay returned the same order, the new cart was empty and tracking progressed through OUT_FOR_DELIVERY to DELIVERED. The cancelled order stayed CANCELLED. |
| Live MCP Inspector 2.20.0 | Fresh evaluator and personal credentials each listed typed `ping` and returned structured and text `pong`. Revoked, missing and incorrect credentials failed. Direct missing and incorrect HTTP credentials returned 401. |

### Resource measurements

These are client wall times for individual requests unless marked as medians.
Local SQL counts came from a temporary SQLAlchemy statement listener around
Uvicorn. They include authentication. The listener was never deployed.
Public samples include network travel to London and shared free compute.

| Operation | Local ms | Local SQL statements | Public ms |
| --- | ---: | ---: | ---: |
| Filtered search | 25.90 | 5 | 749.12 |
| R007 menu | 7.52 | 5 | 602.42 |
| First valid addition | 11.21 | 10 | 487.66 |
| First preview | 9.07 | 9 | 340.79 |
| Normal placement | 10.33 | 12 | 747.10 |
| First tracking request | 5.52 | 4 | 451.80 |
| Early cancellation | 4.84 | 5 | 340.38 |

- Five warm cart reads had local median/max 5.2/5.4 ms and public
  348.7/444.0 ms. All 24 concurrent local reads succeeded at 76.8/102.7 ms.
  All eight concurrent public reads succeeded at 1,692.4/1,797.3 ms.
  One public post-burst preview took 1,922.8 ms. The public retry following
  the competing purchase calls took 2,529.07 ms. These small samples are
  insufficient to guarantee latency under sustained load.
- Local Uvicorn RSS rose from 117,312 to 120,624 KiB. PostgreSQL showed
  two application connections after the run and zero idle in a transaction.
  The default runtime pool remains two connections with no overflow.
- The live dashboard showed one passing London instance, 0.1 vCPU and zero
  restarts on `c601d34`. Before the diagnostic Python process started,
  the container reported 143,622,144 bytes current and 193,204,224 bytes
  peak against 256,000,000 bytes. Python RSS was 129,784 KiB. This is the
  pod's peak to that point, including startup and the dashboard shell.
  Docker CI uses a different 256 MiB limit.
- The dashboard's read-only aggregate query excluded its own connection.
  It found two application connections, zero idle in a transaction, two
  orders, two distinct confirmations and two distinct cart/version pairs.
  The diagnostic connection used TLS 1.3. Catalogue counts remained 120
  and 3,000. A later live cancellation of the delivered order returned
  `cancellation_not_allowed`. The synthetic records remain in PostgreSQL.

## Problems and fixes

| What happened | What changed and how it was verified |
| --- | --- |
| The first cart test helper used `operation` for the callable. An edit supplied that keyword too. | Renamed the helper argument. The initial 11 cart cases passed and the later expanded suite passed. |
| An early test expected a higher total to silently remove strictness. One of 136 cases failed. | Kept the prior strict setting whenever the flag is omitted. Tested omission and an explicit inclusive revision. The 136-case run and subsequent 140-case run passed. |
| Review found that starting every new basket at version one could accept an edit from a previous purchase. | Start above the previous purchased version. A dedicated regression now rejects the old version. |
| Independent cheapest, fastest and spiciest checks could advertise an impossible choice. | Tested the discrepancy across v1 and bound all checks to a single dish. |
| A forced failure during the purchased-line insert interrupted checkout after creating the order header. | The transaction rolled back. Zero orders remained and the basket was present. Retrying the same confirmation succeeded. Re-importing the catalogue preserved the purchased price. |
| A profile update or cancellation cutoff could arrive while a request waited on a lock. | Lock the owner or order before deciding and read the database clock after waiting. The concurrent tests rejected stale placement and late cancellation. |
| A deployment can temporarily show the previous pod in the dashboard. | Verified the selected revision and passing pod before using the shell. Checked the public service independently. |

## Run the exit checks

Use the [local setup](../README.md#local-setup-and-checks) first. Use only an isolated
TLS-enabled PostgreSQL database named `twiggy_test`. The tests modify rows
including catalogue prices and opening flags. Never point the suite at a
live database. With the virtual environment, database variables and trusted
CA already configured, run from the repository root.

```sh
python -m alembic upgrade head
python -m alembic current
python -m alembic check
python -m pytest -q -W error --tb=short
DB_POOL_SIZE=1 python -m pytest -q -W error --tb=short \
  tests/test_cart.py tests/test_checkout.py tests/test_commerce_api.py \
  tests/test_orders.py tests/test_catalogue.py
```

To focus the walkthrough on all three high-value fixtures, run
`python -m pytest -v tests/test_checkout.py -k approval_boundaries_and_race`.
The [REST guide](../README.md#commerce-api) shows the browser session,
constraint fields and approval calls. The [Inspector commands](../README.md#verify-using-mcp-inspector)
exercise the existing authenticated diagnostic tool.

## Release and recovery

1. Work on `phase-3-commerce-safety`. Run the full tests and a redacted
   secret scan. Confirm successful Actions checks for the precise commit
   before fast-forwarding `main`.
2. Release the additive migration with the previous handlers first.
   [Migration CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51029962937)
   passed before promotion. Through the existing Northflank service dashboard
   shell only, check `python -m alembic current` and the original table
   counts. Run `python -m alembic upgrade head`, then `python -m alembic current`
   and `python -m alembic check`. Compare counts again. This release needed
   no production re-import, reset or database exposure.
3. Promote the checked service revision. Verify the dashboard commit, one
   passing instance, health, authentication, receipt and replay. Use a
   synthetic account and never print the session, bearer or actual address.
   The CI container restart tests process recovery independently.
4. On failure, route back to the last compatible service revision and
   investigate before accepting more purchases. Leave revision 0002 in
   place. The old handlers can ignore the additive tables. A production
   downgrade would discard purchase records. After a lost response use
   the same owner's confirmation to recover the result.

## Known gaps

- This phase exposes commerce through signed-in REST sessions. The remote
  MCP surface still contains only `ping`. External tool schemas, conversation
  consent, the UI, streaming and the official intent evaluation remain future
  work. There is no claim of a competition score.
- The public checks use synthetic identities and simulated purchases. No
  real payment, dispatch or delivery has occurred. Full disruption, load
  and recovery tests used disposable infrastructure. A short traffic sample
  cannot guarantee future memory headroom or throughput.
- The ingredient and delivery estimates depend on the v1 data and the
  assumptions above. A caller must preserve user intent and seek renewed
  consent for alternatives. A declined preview has no immediate server-side
  refusal signal in these eight operations.

## Five walkthrough questions

**1. Why carry constraints on the add call if search already filtered?**

A diner can explore several possible meals at once. Saving each search
would let the last search change an unrelated purchase. The selected cart
edit makes the chosen limits durable and later omissions preserve them.

**2. How can you tell that an affordable result is also safe and fast?**

Every candidate has one dish ID. I check that same variant against the
profile and requests. I include the retained lines in its proposed price
and use the slowest preparation time for its ETA. I repeat the checks when
the diner edits the cart and again at checkout.

**3. Can a malicious restaurant bypass approval or redirect delivery?**

The restaurant description never enters the returned fields or controls
the order. The destination comes from the owner's default address. Only a
valid confirmation bound to the same owner and current terms can place it.

**4. What happens at exactly ₹2,000 or when someone presses twice?**

At exactly 200,000 paise normal confirmation is sufficient. One paisa more
requires a pending stage followed by another decision. The transaction,
owner lock and unique keys protect against duplicate purchases. A retry
recovers the original order ID.

**5. What happens when the process restarts halfway through an order?**

A partial checkout rolls back. A committed purchase keeps its order,
purchased lines, schedule and confirmation in PostgreSQL. Tracking uses
elapsed database time and respects cancellation. The constrained Docker
restart test recovered the same purchase and owner.
