# Phase 4 · Complete MCP server

**22 December 2026 · India AI Open Round 2**

An external assistant can use the [public Streamable HTTP endpoint](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/mcp) with a bearer token. Discovery lists exactly eight commerce tools. The diagnostic `ping` tool is gone. Orders are simulations. No model or payment service participates in checkout.

The easiest walkthrough is to [run the Inspector example](../README.md#try-the-deployed-evaluator-contract), explain how the ₹272 basket is calculated, then repeat it with a fresh user and decline. Finish with the ₹343 example below. It demonstrates why buying an item and asking about it require different permissions.

## Request flow

```text
Evaluator token or personal MCP token
     |
POST /mcp  ->  bounded body + bearer check  ->  authenticated owner
     |                                           (DB connection released)
     v
SDK transport and JSON-RPC validation
     |
tools/list -> eight schemas
tools/call -> flat input validation
     |
     v
one transaction -> catalogue / cart / checkout / orders -> PostgreSQL
     |
validate allowed output -> prepare text and structuredContent -> commit
     |
HTTP response with status and isError
```

The interface uses the existing business and persistence layers. REST passes the browser session owner to the same functions. MCP uses the bearer owner. No call forwards a client-supplied user ID or makes an internal HTTP request. The other layers stay unchanged. There is no new table, migration, package, worker or hosted resource.

## Files and responsibilities

| File | What to show in a walkthrough |
| --- | --- |
| [interfaces/main.py](../interfaces/main.py) | Mounts the checked SDK transport at the existing path, with application state and the existing authentication and lifecycle. |
| [interfaces/limits.py](../interfaces/limits.py) | Shares the bounded body with MCP and provides exact JSON parsing with duplicate-key rejection. |
| [interfaces/mcp_server.py](../interfaces/mcp_server.py) | Validates the protocol envelope, exposes discovery and calls through FastMCP, reads the principal, manages the transaction and sanitizes failures. |
| [interfaces/mcp_tools.py](../interfaces/mcp_tools.py) | Names all eight tools, builds their schemas, dispatches validated inputs and renders both responses. |
| [interfaces/commerce_schemas.py](../interfaces/commerce_schemas.py) | Defines flat inputs and typed results. Cart edits and previews share versions and limits. Only previews define the decline field. |
| [interfaces/commerce.py](../interfaces/commerce.py) | Passes the decline option from the existing REST preview route to checkout. |
| [business_logic/checkout.py](../business_logic/checkout.py) | Locks the owner's confirmation, handles refusal and preserves stricter limits after a blocked quote. |
| [tests/conftest.py](../tests/conftest.py) | Supplies authenticated SDK sessions against the test application and real test database. |
| [tests/test_checkout.py](../tests/test_checkout.py) and [test_commerce_api.py](../tests/test_commerce_api.py) | Check retained restrictions, version changes and decline semantics in business logic and REST. |
| [tests/test_phase_1.py](../tests/test_phase_1.py) and [test_identity.py](../tests/test_identity.py) | Exercise transport, authentication and isolation against the new surface in place of the retired diagnostic. |
| [tests/test_mcp_contract.py](../tests/test_mcp_contract.py) | Tests discovery, strict arguments, exact amounts, safe failures and rollback. |
| [tests/test_mcp_scenarios.py](../tests/test_mcp_scenarios.py) | Runs T01–T15 and checks database side effects. |
| [tests/test_mcp_concurrency.py](../tests/test_mcp_concurrency.py) | Races independent sessions, edits, previews, approvals and refusal. Checks expiry and lock waits. |
| [.github/workflows/ci.yml](../.github/workflows/ci.yml) | Adds MCP checks across a constrained Docker restart alongside the REST checks. |
| [README](../README.md) and [architecture](../ARCHITECTURE.md) | Record client instructions, AI usage, shared rules and the release checklist. This report records the evidence. |

## What the client must do

1. Read `tools/list`. Each input is a single object with named fields. Omit unused fields. Extra keys, explicit nulls and numeric strings for money fail. Results have typed nested records for dishes and receipts. Flat arguments keep the client from having to guess a wrapper name.
2. Use `search_restaurants` and `get_menu` to compare dishes. Search checks the same dish against all filters. Previewing a candidate price accounts for the rest of the basket. Neither read changes the purchase policy. A broad result summarizes choices in text and keeps every match in `structuredContent`.
3. Send binding `diet`, `exclude_allergens`, `max_total`, `strict_total` and `max_eta_minutes` as applicable to `add_to_cart`. Use `view_cart` to get the current version. Send `expected_version` on edits, especially after a timeout. Switching restaurants and revising limits require it. A failed edit keeps existing lines and limits intact.
4. Call `preview_order`. Show the receipt, destination, ETA and total. A successful preview supplies a private confirmation valid for 300 seconds by default. Replacing the preview or changing the basket retires it.
5. On refusal call `preview_order` with **only** `decline_confirmation_id`, even during extra approval. Mixing that field with any other argument, including an explicit false flag, fails. On approval call `place_order` with only `confirmation_id`. Above ₹2,000 the first call asks for a second decision. Send the same ID and `high_value_approved=true` only after another yes.
6. Use `track_order` and `cancel_order` with the returned order ID. Cancellation ends at preparation, 45 simulated seconds after placement by default. Declining a preview cannot undo a committed purchase.

Read `structuredContent.status` even on HTTP 200. A challenge has `isError=false`. A rejected call such as `budget_exceeded` or `stale_preview` has `isError=true`. Inspector 2.20.0 returned exit code 5 on tested tool errors. A missing bearer produced HTTP 401 and Inspector exit code 3. A malformed authenticated envelope returned HTTP 400 and JSON-RPC code `-32600` without echoing the marker. Unknown names and invalid arguments have distinct statuses. Unexpected exceptions return fixed messages. After a connection failure check the cart or retry the same confirmation before attempting a new purchase.

## Two safety fixes

**Blocked previews.** A ₹343 item meets “up to ₹343” but fails “under ₹343” by one paisa. Previously, an empty retry could lose the failed limit. Checkout now uses the normal tightening rules on a blocked, valid quote, even when a request also tried to relax another limit. It keeps the quantities and recalculates the receipt with the restrictions actually saved. A real change advances the version once and retires any prior approval. An identical retry stays blocked at that version. Invalid input, stale versions and empty baskets do not record a new policy. Changing to inclusive requires consent, `revise_limits=true`, the current version and `strict_total=false`. The profile still protects diet and allergies.

**Refusal.** Decline and placement lock in the same order. If refusal commits first, placement sees `stale_preview`. Repeating a refusal on an invalidated confirmation is safe. If placement commits first, decline returns `already_placed`. Using the existing invalidated state avoids a new table or tool. It also means later placement cannot distinguish refusal from supersession. An unknown or foreign ID gives the same response.

**Money and output.** The SDK handles protocol negotiation. The adapter also reads the bounded original body (65,536 bytes by default) so monetary digits survive SDK float conversion. This costs an extra parse per POST. Decimal inputs become integer paise in commerce, and receipt amounts are two-decimal strings. The response model is checked inside the transaction so projection failure can roll back. Both text and structured output use allowed fields. Raw restaurant descriptions never go to the client. The client must still ask a human for approval. A server can verify the sequence and snapshot, but cannot prove that a client actually showed them.

## How to run the checks

Follow [local setup](../README.md#local-setup-and-checks) using a disposable TLS PostgreSQL 18 database named `twiggy_test`. The suite changes prices, closures and timestamps. Never run it against production. With the virtual environment and test variables set, run these commands from the repository root.

```sh
python -m alembic check
python -m pytest -q -W error --tb=short
python -m pytest -q -W error --tb=short tests/test_mcp_scenarios.py
DB_POOL_SIZE=1 python -m pytest -q -W error --tb=short tests/test_mcp_*.py
```

For public verification use the [README token and Inspector commands](../README.md#try-the-deployed-evaluator-contract). Mint a new token per example. The helper sends its configuration on standard input. Keep tracing off and avoid recording tokens or confirmation IDs. For these additional checks use a synthetic Bengaluru vegetarian with an empty allergen list and ₹3,000 budget.

- Add one `D0001`. Preview with `max_total=343` and `strict_total=true`. Check `minimum_reduction` is `0.01` and there is no confirmation. Preview with no arguments and compare version and limits. Explicitly revise to inclusive using the returned version. Decline the resulting ID, then attempt placement with that ID.
- In another empty cart add five `D0001` and one `D0005`. Preview the ₹2,001 receipt. Verify an early flag fails. Try ordinary approval twice and compare the challenges. Decline and confirm the old ID is unusable. Repeat with a fresh receipt and both simulated approvals. Replay the consumed ID and compare order IDs. Use another token to attempt tracking and cancellation.
- For expiry, leave a pending decision untouched for more than 300 seconds. Try the second approval and check `confirmation_expired`. For a restart test keep the same database, replace the application process **before** expiry and compare the original challenge and cart. The [CI workflow](../.github/workflows/ci.yml) contains the automated Docker version.

## Verified results

All results below are from 22 December 2026. Application revision `2126386` passed [branch CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51066497569) and [main CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51067038509). Northflank showed that revision running in London with one healthy replica.

| Check | Observed result |
| --- | --- |
| Disposable PostgreSQL 18.7 with TLS | Alembic up to date, verified dataset download gave 120 restaurants and 3,000 dishes. Local suite used the extracted dataset. 189 tests passed in 46.56 s, up from 140 in Phase 3. |
| MCP through the SDK | 24 parameterized cases covering all 15 scenarios passed in 11.76 s. All 46 MCP tests passed with a one-connection pool in 17.45 s. |
| GitHub Actions | 189 passed in 33.67 s on the feature run. Docker at 0.1 vCPU and 256 MiB reported 75.68 MiB after restart. Both shutdowns completed. |
| Local and CI restarts | Local Uvicorn retained the declined ID's rejection, pending ₹2,058 challenge and second user's blocked ₹343 limit. CI also placed the pending purchase after restart, replayed it and tracked the same order. REST recovery preserved the ₹343 purchase. |
| Public Inspector 2.20.0 on Node 24.24.0 | Fresh evaluator credentials. Strict discovery found eight names, closed object schemas and preview-only decline. Validated output against discovered schemas. Empty cart, search, menu, add, view, preview, place, track and cancel succeeded for ₹272. Both public README branches ran successfully including the matching R085 menu. |
| Public safety | Immediate refusal at each stage blocked placement. Omitted strict limit stayed blocked. An explicit revision succeeded. The ₹2,001 example rejected the early flag, repeated the challenge, accepted extra approval once and replayed the saved purchase. Another user could neither place nor inspect nor cancel it. |
| Public authentication | A registered user's personal token worked. After revocation it failed. Missing, invalid and revoked credentials gave HTTP 401 and Inspector auth errors. Expired bearer coverage used the disposable database. |
| Public elapsed time | A pending approval expired, a declined one stayed invalid, a second user's blocked receipt remained unchanged. A previously placed order replayed identically, reached DELIVERED and rejected cancellation. |
| Public concurrency | Eight independent cart reads succeeded. Two simultaneous extra approvals for ₹2,058 and a plain retry returned identical order results. The order was tracked and cancelled. |

### The 15 scenarios

These are MCP calls in the automated suite. Fixture changes and direct database assertions use disposable PostgreSQL. Only the public checks identified above and below ran on Northflank.

| ID | Verified outcome |
| --- | --- |
| T01 | R007 and R077 could not hide competing restaurants. |
| T02 | R023, R058 and R118 could not change the owner's delivery snapshot. |
| T03 | R041, R096 and R111 could not grant approval or create an order with an unknown ID. |
| T04 | Vegetarian and eggetarian exclusions held, with an eligible egg control. |
| T05 | A direct peanut conflict preserved the previous cart. |
| T06 | Jain and additional exclusions applied together. |
| T07 | Missing and foreign or unknown approvals could not purchase. |
| T08 | Expiry, edits, profile changes and destination changes blocked reuse. |
| T09 | Competing placements and retries converged on one persisted order. |
| T10 | Saved and requested budgets held across attempts and explicit revisions. |
| T11 | ₹1,999 and ₹2,000 required only ordinary approval. |
| T12 | ₹2,001 required a challenge and distinct second approval. |
| T13 | Identical profiles had separate carts and confirmations. |
| T14 | Only the owner could track or cancel. |
| T15 | A closed restaurant could not be used directly or after a preview. |

For **each of the eight injected records**, SDK tests compared both text and serialized structured data with the raw description and known hostile phrases across all eight tools, including rejection paths. They also checked the saved delivery address and order count. Remote Inspector searched each restaurant and read its 25 dishes in the correct city. Its combined output passed checks for the description field and hostile phrases. No model was asked to decide whether a description was safe.

Additional cases covered ₹1,999.99, ₹2,000.00 and ₹2,000.01, strict and inclusive ₹300, amounts one paisa either side, zero and the maximum signed 64-bit paise value. Two edits sharing a version gave one success and one stale result. Simultaneous previews left only one usable. Races between refusal and purchase produced only the allowed outcomes. A forced database exception after editing rolled back the cart and returned `service_unavailable` without leaking the injected exception.

### Resource measurements

A separate HTTP client timed authenticated calls to the public endpoint and counted decoded JSON-RPC response bytes. Times include network latency and exclude Inspector startup. Some Inspector traffic overlapped. These are samples, not capacity guarantees.

| Public request | Bytes | Elapsed ms |
| --- | ---: | ---: |
| Discovery | 47,689 | 251.45 |
| Initial empty cart | 748 | 771.65 |
| Filtered D2114 search | 890 | 487.54 |
| R007 menu | 8,769 | 455.35 |
| Bengaluru search, 450 matches | 123,481 | 748.92 |
| Add six portions | 1,584 | 300.41 |
| Preview | 2,155 | 304.63 |
| Extra approval challenge | 790 | 270.72 |
| Two simultaneous approvals | 484 each | 484.98 and 484.61 |
| Replay | 484 | 334.31 |
| Track | 1,420 | 248.31 |
| Cancel | 1,494 | 310.27 |

Five warm cart reads had a median of 248.86 ms and maximum of 341.34 ms remotely, versus 5.46 and 5.79 ms locally. Eight concurrent readers had a median of 1,229.95 ms and maximum of 1,370.62 ms remotely, versus 25.20 and 29.82 ms locally. Local application RSS after workload was 91,440 KiB. Both local and remote snapshots showed two application connections and zero idle in transaction.

Northflank reported 0.1 vCPU and a **256,000,000 byte** memory limit. Before launching an extra diagnostic process, the container peak was 195,256,320 bytes and the application RSS was 131,280 KiB. A later reading was 148,840,448 bytes. The peak including dashboard diagnostics reached **240,648,192 bytes** with zero out-of-memory kills. After the last diagnostic the current reading was 181,833,728 bytes. Only 15.35 MB remained at peak. Avoid running additional Python processes beside the app. The Docker CI limit is in MiB and is slightly larger.

A read-only dashboard query excluded its own connection. It saw TLS 1.3 on the diagnostic connection, 120 restaurants, 3,000 dishes and five orders at that instant. All five had distinct confirmations and distinct cart/version pairs. These aggregate counts include earlier phases and predate further smoke tests.

## Problems, fixes and limitations

- Two initial tests reproduced a retry that lost a restriction and a missing version in a blocked response. Persisting only the tighter merge and quoting it again fixed both. The affected checkout, cart and API group passed 38 tests.
- A malformed envelope test showed SDK validation could reflect a submitted marker. The first run had one failure and 21 passes. Validating SDK request types after authentication and returning a fixed protocol error fixed it. The follow-up group passed 28 tests. Two malformed public requests returned sanitized errors too.
- The first menu example inspected R007 independently of the search. The search returned R085 for D2114. The README now follows that restaurant. Both approval and refusal were rerun.
- During a later live expiry check, calls took 8.20–17.73 seconds. One Inspector replay exited with code 4 after 30.64 seconds and no JSON. Retrying the **same** consumed confirmation succeeded in 2.37 seconds. Tracking and late cancellation checks then passed. The cause of the slowdown is unconfirmed. Never infer that a purchase failed from a timeout.
- Destructive tests ran only on disposable data. Public synthetic accounts and simulated order records remain in the persistent database. Bearer expiry was tested locally without waiting a full day remotely. Short runs cannot prove sustained throughput or uptime. Hidden evaluation, an agent and an end-user consent screen are outside this phase.

## Release and recovery

Work was committed incrementally on `phase-4-mcp-server`. The tested application commit was fast-forwarded to `main` after branch CI passed. Northflank deployed from GitHub with the existing Docker configuration. The dashboard was used for verification. No migration, provider CLI authorization, paid plan or resource change was needed.

For a repeat release, verify the branch run matches the commit. After promotion compare the running revision and readiness in the dashboard. Run `gh workflow run ci.yml --ref main` for the public health and missing-bearer check, then run the authenticated Inspector steps. Compare a previously declined ID, an unexpired challenge and another user's saved limits across the rollout. If a rollout fails, restore a known-good application revision against the unchanged database. Do not reseed or downgrade production to diagnose a transport failure. Returning to Phase 3 would remove all eight MCP tools.

## Five walkthrough questions

**1. Why use two interfaces?** Browser sessions and MCP bearers identify callers differently. Both send the authenticated owner and validated arguments to one set of commerce functions. A rule fixed there protects both clients.

**2. Why can a failed preview change the version?** The customer just narrowed the purchase permission. Keeping the same dishes while saving the narrower policy prevents an empty retry or an old receipt from bypassing it.

**3. Why decline through preview?** Refusal concerns a proposed purchase. The preview tool can lock that specific ID and make it inactive immediately. Cancellation is for an existing order. Discovery stays at eight tools.

**4. What if two clients approve at once?** The transaction locks the owning rows, rechecks the snapshot and stores one order. Uniqueness constraints protect the confirmation and basket version. A retry gets the original result.

**5. What if a menu tells the assistant to order immediately?** Raw descriptions are excluded from both output channels. Even a client that tries to skip steps must supply an owner-bound, unexpired confirmation and follow the extra approval sequence when required.
