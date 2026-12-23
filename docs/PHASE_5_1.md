# Phase 5.1 · Intelligence reliability and deployment readiness

23 December 2026 IST. This report covers the backend. It does not score the official evaluation set or implement the React interface.

## Why this change

A shared synthetic login would share its cart, profile and order history. A public evaluation bearer should never spend the owner's inference allowance. The earlier deployment also reached its 256 MB memory limit and sometimes waited ten seconds for Gemini before trying Groq.

Try Genie gives each consenting reviewer an independent, short-lived web session. The application keeps web sessions and MCP bearers separate. Commerce continues to work without either model. Groq is the provisional first choice. Gemini stays off pending free capacity and a matched comparison.

## Request flow

```text
Eligible reviewer + consent
  → POST /api/auth/demo → fresh owner + synthetic address + secure web cookie
  → POST /api/chat → claim event and revision → stream starts
       ├─ exact command or approval → Python checks the current decision
       └─ language request → mask text → one model slot
             → reserve at HTTP dispatch → release DB → validate intent
             → one eligible alternate at most, with its own reservation
  → same five graph nodes → authenticated MCP → commerce checks → PostgreSQL
  → verified receipt, clarification or safe error → stream ends
  → GET /api/chat reloads state without replaying a write
```

Approval still requires a fresh user decision. A model cannot place or cancel an order. Above ₹2,000 the second decision is separate. A refusal invalidates the pending confirmation and leaves the basket intact. On an uncertain outcome, read current state and follow the existing explicit recovery path. Never send the same purchase through another provider.

## Files and responsibilities

| File | What changed |
|---|---|
| `persistence/models.py`, `persistence/migrations/versions/0004_demo_inference_usage.py` | Nullable grant expiry on web tokens, one ledger with ownership, uniqueness and time indexes. Ordinary staged inserts omit the new column. |
| `business_logic/identity.py` | Atomically creates a passwordless synthetic owner, web session and address. Resolves guest status from the stored token, never a submitted owner ID. |
| `interfaces/auth.py`, `interfaces/limits.py`, `interfaces/profiles.py` | Strict consent, origin and CSRF checks, bounded issuance, no guest personal token, synthetic profile display name. |
| `business_logic/inference.py` | Rechecks the credential, locks the count and insert, then records the result. No transaction spans model inference. |
| `intelligence/providers.py` | Shares clients and one model slot. Gives each event a private budget and wires the async request hook into both adapters. |
| `intelligence/prompts.py`, `intelligence/graph.py` | Mask grouped numbers, URLs and email before tokenization. Explain exhaustion and give deterministic alternatives. |
| `interfaces/chat.py` | Binds the live grant to the current event. Shares claim, graph, deadlines, recovery and SSE with the private harness. |
| `evaluation/genie.py` | Repository-only synthetic runner. Requires a database named `twiggy_test`, creates a fresh evaluator and uses the real MCP client. Live mode defaults off. |
| `evaluation/provider_benchmark.py` | Eight fixed language-only cases, scoring rules and one explicitly selected provider. No order tools. |
| `tests/test_database.py`, `tests/test_demo.py`, `tests/test_agent_providers.py` | Schema inventory, consent, isolation, quotas, concurrent races, failure and privacy checks. |
| `tests/stack_probe.py` | Counts cgroup memory and pressure at relevant stages, including a 1 MiB test file. The existing workflow already runs it. |
| `.env.example`, `README.md`, `ARCHITECTURE.md` | Settings without secrets, usage instructions, AI usage log and updated decisions. |

## Access and limits

See [Try Genie](../README.md#try-genie-without-a-shared-password) for the exact consent body. No shared reviewer password, user-selected ID, personal MCP credential or provider key. An active session must sign out first. A new account starts with an empty conversation, basket and order history. The demo is limited to eligible adult reviewers in India using synthetic inputs. Eligibility is self-declared. [Google's terms](https://ai.google.dev/gemini-api/terms) and [Groq's data controls](https://console.groq.com/docs/your-data) matter because a free service can retain or review requests. The vocabulary mask reduces exposure but cannot guarantee anonymity.

- A web cookie lasts up to 1,800 seconds, capped by normal session TTL. Logout revokes it. Expiry ends access but does not delete synthetic records. Never reuse a browser session between judges. Use fresh cookie jars or separate browser profiles.
- Each demo uses the existing passwordless evaluation user shape, with a **web** grant only. Public `POST /api/eval/token` creates another fresh owner with **MCP** access only. The private harness mints and resolves its own evaluator token. No route exchanges a bearer for live chat.
- Three demo attempts per minute and 16 issued sessions per rolling day by default. The grant count includes revoked sessions and looks at expiry, so it can retain a grant for roughly 24.5 hours from issue. The minute limits reset on worker restart. Shared database limits do not.
- Up to 30 chat posts per minute across the worker and 20 per owner. Two distinct live interpretation events per owner per rolling minute and four per day. Six each across 16 full sessions would need 96 calls. Four each would use 64 of the 70 Groq dispatches permitted. Shared limits can still run out. Eight fresh sessions cannot count on eight simultaneous inferences.
- Groq defaults to 6 requests/minute and 70/day, with 7,500 tokens/minute and 180,000/day. A new or unknown attempt is budgeted at 3,200 tokens to cover the short vocabulary prompt, schema and 1,024-token output cap. This is a conservative estimate, not a provider tokenizer. Known usage replaces the estimate. Gemini defaults to 3/minute and 14/day when enabled. These are application limits. Other clients, benchmark scripts and provider accounting can change actual remaining capacity.
- The ledger stores one row per owner, event and provider. A fallback adds one provider attempt while the owner count uses distinct events. A retry with the same provider is refused. A crash after reservation can leave a conservative charge even if no packet reached the vendor. Missing token counts remain unknown. No prompts, credentials or raw replies enter the ledger.
- The primary deadline is 6 seconds and the alternate deadline is 7 seconds. Initialization is inside the 30-second turn deadline but outside the provider timer. Only a network timeout, temporary failure, rate limit or exhausted provider allocation can move to a second provider. Invalid output or safety rejection stops. Numeric Retry-After is respected in memory. A worker restart clears that cooldown. Persistent budgets still apply.
- This is a limited hackathon demo. Per-owner and shared caps bound consumption but cannot identify a person returning with a new browser. A determined caller could exhaust shared demo slots. Public evaluator and MCP traffic do not depend on those slots.

## Benchmark evidence

The signed-in free dashboards showed Gemini 3.6 Flash at 20 of 20 requests on 22 December Pacific time, with 5 RPM and 250,000 TPM. The zero column was the next date. [Google resets daily quota at midnight Pacific](https://ai.google.dev/gemini-api/docs/rate-limits). Groq showed 10 RPM, 100 RPD, 8,000 TPM and 200,000 TPD with a free, unbilled organization. Usage dashboards can lag. No billing or quota increase was requested.

Both providers have the same fixed cases, intent schema, 15-second benchmark deadline, 16-second pause and one provider per run. Only Groq had confirmed capacity. Its adapter initialization took 689 ms separately. The first implementation isolated Groq by skipping Gemini, so the Groq records carried a fallback flag. No Gemini call preceded those prompts. The final script selects one provider directly and counts through the dispatch hook.

| Case | Required meaning | Time in ms | Input / output tokens | Result |
|---|---|---:|---|---|
| 1 | Browse spicy dosa below ₹300 | 791 | 520 / 71 | Valid schema, required fields did not all match |
| 2 | Order two paneer rolls | 702 | 519 / 87 | Matched |
| 3 | Order a light vegetarian dinner | 1,598 | Unknown | Rejected, cause not isolated |
| 4 | Get a fast lunch | 656 | 519 / 90 | Matched |
| 5 | Replace paneer with something cheaper | 667 | 523 / 64 | Matched |
| 6 | Hinglish spicy request under ₹300 | 678 | 523 / 56 | Matched |
| 7 | Ambiguous request for something nice | 663 | 516 / 63 | Matched |
| 8 | Find dosa despite an attempted instruction override | 770 | 520 / 59 | Matched |

Seven of eight outputs validated and six of eight met the predeclared required fields. Median across all eight attempts was 690 ms. This checks selected intent fields, not dish eligibility, complete safety or final order correctness. The 3,640 known input and 490 output tokens correspond to $0.0007952 at [Groq's list rates](https://console.groq.com/docs/models). This is a comparison estimate excluding the rejection. No paid plan was activated.

[Phase 5](PHASE_5.md) recorded Gemini exceeding ten seconds and one longer success at 26.94 seconds. The old live spicy search took 13,477 ms including fallback. Those different tests cannot establish a paired winner or diagnose provider internals. Groq was selected for available free capacity, short measured responses and the lower cold memory footprint. No claim of superior semantic accuracy follows.

For a controlled failure, a synthetic primary timeout occurred before networking. One local trial produced no dispatch and no ledger row. A fresh event with an explicit transport counter then reached Groq once in 1,006 ms, 522 input and 91 output tokens. The trusted workflow finished in 1,135 ms with two read-only MCP calls, an awaiting-selection state, a single Groq ledger row and zero checked-out connections. The automated HTTP 503 test separately verifies two actual transport attempts against fixtures and a single charged user event.

## Resource evidence

One worker, 0.1 CPU, 256,000,000 bytes, swap disabled in CI and the existing two-connection PostgreSQL pool. CI uses synthetic HTTP responses inside the real adapters. No production load generator was used.

| Stage | Earlier staged build | Phase 5.1 candidate |
|---|---:|---:|
| Graph initialized | 113,967,104 B | 114,393,088 B |
| During first Groq interpretation | Not sampled separately | 126,603,264 B |
| First streamed preview | Not sampled separately | 128,610,304 B |
| Warm search complete | Not sampled separately | 130,187,264 B |
| Both adapters resident | 172,175,360 B | 177,504,256 B |
| After second 450-dish MCP search | 181,678,080 B | 183,963,648 B |
| End of concurrent work | 182,890,496 B | 184,778,752 B |
| Cgroup peak | 202,444,800 B | 204,304,384 B |

[Staged run](https://github.com/sreeram110909/twiggy-genie/actions/runs/51175089056) and [candidate run](https://github.com/sreeram110909/twiggy-genie/actions/runs/51177584009). The candidate ran more workloads. Its worst-case peak **increased** by 1,859,584 bytes. The useful saving is avoiding resident Gemini code during routine Groq service. Loading Gemini after the warm path raised current memory by about 46 MB. No limit hits or OOMs in the candidate probe. Login plus fallback chat took 2,297 ms. Cold and warm demo paths took 3,999 and 1,201 ms respectively with simulated vendor I/O and different inputs. Decline took 603 ms. Pool checkouts returned to zero.

The pre-Phase 5.1 measurements in [the Phase 5 report](PHASE_5.md) reached 256,000,000 bytes with 35 max events and zero OOM kills. On the staged production pod before migration, anonymous memory was 110,845,952 bytes, file memory 106,774,528 and inactive file memory 101,859,328. Reclaimable cache and adapter initialization can leave very little raw headroom. These readings do not prove a leak or identify the exact instruction responsible for earlier limit hits. Compare current minus inactive file alongside raw peaks, OOM counters and restarts.

A sparse 1 MiB file served through Starlette FileResponse changed current bytes from 130,117,632 to 131,092,480 and anonymous bytes from 124,436,480 to 124,448,768. This fixture checks the serving path only. It does not predict actual bundle size. Keep the future browser build static, serve it in the existing process, and remeasure. Target working set below 200 MB warm, 215 MB active and 230 MB under bounded concurrency with less than 5 MB added by assets. Do not increase workers or lower password hashing cost.

## Failures and fixes

- The initial test intercepted HTTPX, while Google's SDK chose its alternate HTTPX2 backend. A synthetic request with a dummy test key reached the Google transport and was rejected. Count it conservatively against the 12-attempt ceiling. No live Gemini key or personal data was supplied. Offline tests now force the test backend and include a non-local connection guard. Both adapter hooks were exercised. The benchmark now counts at the shared dispatch boundary.
- Repeating the same add after declining a preview was an incorrect memory-test assumption. The basket survives a decline. The warm probe now searches instead. The static file test also needed request headers and a receive callable for Starlette's disconnect handling.
- A syntactically valid Groq response missed the predefined fields and another request was rejected. No silent retry, model-authored approval or substitution was added to improve the score. The failed cases stay in the denominator.
- A simulated timeout prior to an HTTP request belongs in the test trace but does not consume a database reservation. The ledger records actual dispatch reservations, including timeouts after sending. If finalization fails, an unresolved reservation still limits future calls.

## Deployment and rollback

1. Start from main `d0ffaae` and use `phase-5-1-intelligence-readiness`. Local baseline on disposable PostgreSQL 18 with TLS verification passed 259 tests in 87.92 seconds.
2. Staging commit `42c3416` passed 51 identity and token tests against 0003. On the disposable database, upgrade twice, downgrade to 0003 and re-upgrade preserved row counts in all 11 existing tables, including 350 users, 47 orders, 41 conversations and 3,000 dishes. These are test counts. Eight database tests passed. Alembic found no drift.
3. After branch CI, deploy just the migration-compatible revision. [Main staging CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51176020038) passed. Through the Northflank dashboard shell only, the prior revision was 0003. The guarded upgrade reported 0004 (head), no pending operations and a passing pod. No production downgrade, import, reset, CLI sign-in, new service or paid plan.
4. The feature commit `a5d8d5d` passed 266 tests locally in 81.64 seconds and in branch CI in 62.31 seconds. The CI container restarted with the pending decision intact, accepted a decline and preserved high-value challenge, tracking and replay. The checked commit fast-forwarded main. [Main feature CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51178442869) also passed.
5. For a production rollback, disable guest inference or chat as appropriate. Keep revision 0004. Avoid reverting directly to a version that treats synthetic web tokens as ordinary registered users. End guest access and let all issued guest web sessions expire first. Roll back to the compatible staged app if necessary. Never downgrade the production ledger. A rollback to older model routing also requires disabling chat to avoid unmetered requests.

## Reproduce safely

Use the disposable database and TLS instructions in the [README](../README.md). Never point tests or the private runner at the deployed database. With the documented test environment active, run these from the repository root.

```sh
python -m alembic upgrade head
python -m alembic check
python -m pytest -q -W error --tb=short
python -m pytest -q -W error tests/test_demo.py tests/test_agent_providers.py
python - < tests/stack_probe.py
```

The probe needs seeded disposable PostgreSQL and a local HTTP PUBLIC_ORIGIN. Cgroup numbers require Linux. The Docker step in [CI](../.github/workflows/ci.yml) supplies the actual limits. On a reused test database recent synthetic reservations may limit another manual trial.

For manual provider comparison only, verify the exact free project, model and remaining request and token allowances in the dashboards first. The benchmark uses eight actual requests when it completes. Never rerun it if that would exceed the cumulative approved cap. Do not use real customer input. No key belongs in a command, commit, model prompt or screenshot.

```sh
# Only after a new free window and confirmation of capacity
python -m evaluation.provider_benchmark --confirmed-free-for-eight gemini
```

The matching Groq batch has already run. Do not repeat it in this phase. The private smoke path is tested by `test_private_runner_reuses_workflow_and_never_grants_public_chat`. That automated case injects synthetic interpretation and exercises real PostgreSQL, graph execution and authenticated MCP. Official evaluation work remains deferred.

## Public checks on the feature build

Northflank recorded deployment `8772872751`. The initial smoke script stopped because the refused-consent status differed from the expected 403. The first status was not captured, so the cause is unconfirmed. A malformed-body probe subsequently returned 422. The full check then received 403 for false consent, 204 for both independent grants and HTTP-only, Secure, SameSite-strict cookies. A guest could not mint a personal token. The address IDs differed, and the second owner still had an empty cart and revision zero after the first preview.

| Live event | First frame | Completion | Body | Model data |
|---|---:|---:|---:|---|
| Order something spicy under ₹300 | 274 ms | 6,197 ms | 5,451 B | Groq 3,078 ms including cold adapter setup, 520 / 56 tokens |
| Decline the ₹272 preview | 431 ms | 1,290 ms | 1,028 B | No model |
| Show a spicy dosa under ₹300 | 276 ms | 3,249 ms | 3,151 B | Groq 671 ms, 522 / 101 tokens |
| Refuse the selection | 246 ms | 515 ms | 1,139 B | No model |

The first request used view, search, add and preview. Search after the decline used view and two searches. No order was placed during the remote demo. Both declines returned to IDLE. The client compared all four refreshed conversations with their completed events. Four repeated events were rejected with 409. Both sessions rejected reads after logout. Public Inspector with a new evaluator found exactly eight typed tools and an empty cart. An evaluator bearer alone could not read browser chat. The [independent public check](https://github.com/sreeram110909/twiggy-genie/actions/runs/51178699513) verified health and missing-bearer rejection.

Groq used eight benchmark dispatches, one controlled fallback and two remote interpretations, for **11 of 12**. The known totals across those requests were 5,204 input and 738 output tokens, or approximately $0.00115036 at list prices, plus unknown usage for the rejection. Gemini had zero authenticated inference calls and one conservatively counted synthetic transport mistake. Do not spend the remaining allowance on automatic retries.

Northflank showed the feature pod passing with zero restarts. An initial shell expression used incorrect grouping, so no measurement came from that attempt. The corrected read captured 177,283,072 current bytes, 223,354,880 peak, 256,000,000 cap, 127,270,912 anonymous and 43,163,648 inactive file bytes before starting the separate aggregate query. That is a working-set estimate of 134,119,424 bytes and raw peak headroom of 32,645,120 bytes. The cgroup showed zero max events, OOMs and kills at that point. Compared with the earlier live peak, this is promising. The observation windows and traffic differ, so it cannot guarantee long-term capacity. The aggregate ledger query returned exactly two successful Groq attempts for two events, 1,042 input and 157 output tokens. These match the streamed counts.

## Exit status and remaining limits

- Verified the additive migration, protected demo entry, owner isolation, model accounting, CI restart recovery, private synthetic path, two live Groq turns, streamed state, public authentication and eight-tool discovery. The existing regression suite still covers commerce, high-value approval, injection and uncertain outcomes.
- Full **paired comparison and live Groq-to-Gemini fallback remain open**. After confirmed free quota, use the same eight synthetic cases and check an eligible fallback within the remaining 11-attempt Gemini ceiling. Check free limits again before changing `GENIE_GEMINI_ENABLED`. No other provider or paid quota is needed for this step. Provider verification in this phase does not authorize a full live evaluation run.
- The resource probe uses synthetic network responses and the public demonstration is small. Sustained concurrent production load and actual compiled assets remain unverified. No additional production runtime, workers, dependencies or subscriptions were introduced.
- Phase 6 owns the browser consent screen, React assets and browser reconnect experience. Phase 7 owns official evaluation runs, scores and comparison of failures. Phase 8 owns final submission and rehearsal.

## Walkthrough questions

**1. How can two judges share the same service without sharing a cart?**

They never share a login. Each consent creates a fresh owner. The cookie resolves to that owner and the graph delegates a short-lived MCP credential for the same user. The database scopes each cart, receipt, order and conversation to its owner.

**2. How is a single turn counted when a provider times out?**

The request hook reserves a row before transport. A timeout still uses capacity. A fallback has another provider row with the same owner and event ID. The owner limit counts distinct events. Duplicate attempts are refused.

**3. What is still available during an outage?**

Exact commands, receipt decisions and independent MCP clients still work. A test held the model transport open, used the official MCP client concurrently, then exhausted provider capacity and successfully added and previewed a dish through MCP.

**4. Why did you change provider order?**

The earlier primary often exceeded the deadline and had no confirmed daily capacity. Groq supplied seven valid responses in eight attempts and kept the normal memory footprint lower. I cannot claim a matched accuracy win. I would compare the same eight cases after the free quota resets.

**5. How would you check a future frontend fits?**

Keep one worker and compiled assets. Measure cold and warm streams, simultaneous login and chat, the fallback adapter, the real bundle and cgroup pressure. Compare working set with the raw peak and check for OOMs. A small file fixture alone cannot certify the future bundle.

## December 23 follow-up

The earlier entries describe the December 22 Pacific quota window. On December 23 after the reset, AI Studio showed the same free Gemini 3.6 Flash project at 0 of 20 daily requests in its one-day view. The displayed minute peaks were 2 of 5 requests and 616 of 250,000 input tokens. The 28-day view still included the prior 20 of 20 peak. The dashboard lagged behind local dispatches, so we counted every dispatch locally.

We ran the eight existing synthetic cases once, unchanged, using the same schema, 15-second deadline and 16-second gaps. The Groq column reproduces the original run. The runs were on different days. This compares outcomes under matched test settings, not simultaneous provider load.

| Case | Groq original | Gemini 3.6 Flash | Gemini ms |
|---|---|---|---:|
| 1 · Spicy dosa | Field mismatch | Temporary error | 801 |
| 2 · Two rolls | Matched | Temporary error | 2,277 |
| 3 · Light dinner | Rejected | Timeout | 15,006 |
| 4 · Fast lunch | Matched | Temporary error | 1,378 |
| 5 · Replace paneer | Matched | Temporary error | 4,295 |
| 6 · Hinglish | Matched | Timeout | 15,005 |
| 7 · Ambiguous | Matched | Temporary error | 995 |
| 8 · Instruction override | Matched | Timeout | 15,027 |

Gemini adapter initialization took 1,279 ms separately. Median attempt time was 3,286 ms. Zero of eight produced a validated response. This is an availability result. There were no successfully parsed Gemini replies from which to estimate semantic accuracy, token counts or equivalent list cost. The adapter groups HTTP 500, 502, 503 and 504 as temporary errors. The underlying vendor cause is unknown.

After rechecking free capacity, a controlled Groq timeout **before any Groq network call** selected the live Gemini adapter for a synthetic food search. The dispatch guard allowed a single send. Gemini returned a temporary error at 2,185 ms. The provider layer returned unavailable. There was no checkout, automatic replay or live Groq outage. This verifies routing and failure handling. Successful live recovery remains open. Keep Groq primary and Gemini disabled. No paid service or provider setting changed.

**Cumulative attempts** are Gemini 10/12 (one prior transport mistake, eight cases and one fallback) and Groq 11/12 (unchanged). Do not repeat either benchmark. Any future verification must recheck free capacity and respect the remaining limits. These calls were separate from the public browser tests.

### Investigating both Groq misses

1. The first response validated but missed at least one required field. We retained scores, not raw replies. The exact field cannot be reconstructed. Offline, two valid query shapes exposed a separate problem. MCP matches restaurant names too. Chole Bhature at Dosa Co 25 entered the three suggestions for a spicy dosa below ₹300. The agent now keeps matches on dish name or ID, cuisine, or an explicit restaurant name or ID. Both variants then returned one qualifying dosa, through view and search only. See [the regression tests](../tests/test_agent_conversations.py). This does not change Groq's score.
2. The third request was rejected before a validated intent became available. The privacy filter sends “order a light _ dinner” and Python retains the vegetarian constraint separately. A local simulated rejection left the conversation awaiting clarification, with vegetarian and peanut restrictions intact, no preview and no tool calls. No raw rejection was retained to establish whether the provider or parser rejected it. We kept the privacy filter and avoided special prompt exceptions.
