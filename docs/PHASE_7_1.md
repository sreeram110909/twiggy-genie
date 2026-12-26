# Phase 7.1 · Agent reliability and evaluation quality

The frontend design, the public evaluation token endpoint, all eight MCP tools,
the five graph nodes and the checkout transaction remain in place. No new
dependency, model, service or catalogue correction was needed.

## What a request does

```text
Authenticated user → claim conversation revision → store tighter limits
    → exact trusted command, or privacy-filtered text to Groq
        → validated intent, or a narrow read-only search after failure
    → authenticated MCP → server eligibility → local taste ranking
    → user selects → current basket quote → preview → explicit approval
        → second approval if total > ₹2,000 → one order and receipt
```

The model receives no saved taste strings, address, history, credential or
purchase authorization. Search recovery may offer a dish. It cannot change
a basket, switch restaurants, approve, replay or place an order. A subsequent
selection is a fresh authenticated event. A pending checkout or uncertain
operation must first use existing recovery rules. Ambiguous messages can
still require a clarification or a manual Explore selection.

## Catalogue investigation

I compared the supplied folder to all six files of the pinned ZIP. They
matched byte for byte. The private evaluator checks five data file hashes
and reads the extracted JSON directly. On the folder path, it independently
compares all database columns to the validated JSON/CSV values before a run.
Integer rupees become paise, coordinates keep seven decimals and raw restaurant
descriptions stay private. Dataset files stay outside Git and Docker.

In a read-only transaction on Northflank revision fc0920c I fingerprinted
the two catalogue tables and compared them with the disposable PostgreSQL
import. No user tables are needed for this comparison.

| Table | Rows | SHA-256 over ordered PostgreSQL JSONB, identical on both |
|---|---:|---|
| restaurants | 120 | 90f4dc5bd8c46b53ed2e337e8df76b0f6ff58519f70f52f4842269cd8f7b67cd |
| dishes | 3000 | 30fc1f3ee2b733abab52115de5d8ee24b4691500fddcb94a7116167dd877c16a |

```sql
BEGIN READ ONLY;
SELECT count(*), encode(sha256(convert_to(jsonb_agg(to_jsonb(t) ORDER BY id)::text, 'UTF8')), 'hex')
FROM restaurants t;
SELECT count(*), encode(sha256(convert_to(jsonb_agg(to_jsonb(t) ORDER BY id)::text, 'UTF8')), 'hex')
FROM dishes t;
ROLLBACK;
```

Pune has no listed biryani for cases 5 and 29, Delhi has none for 15.
R007 is Dosa Junction 7 and there is no exact Spice House 7 for 6.
I found no named dessert among Mumbai and Hyderabad dishes for 20 and 34.
These are catalogue limitations, not permission to fabricate a replacement,
move a customer or relax a budget. All 40 IDs remain in the denominator.
The separate high-value and injection tests remain necessary.

## Live diagnostics

[Eight recorded dispatches](../evaluation/results/phase_7_1/diagnostics.json)
used synthetic prompts, the installed LangChain adapter, openai/gpt-oss-20b,
strict JSON Schema, low reasoning effort, temperature 0.7 and no retries.
Each pair used the same text and IDLE state, control first. Control is the
prompt at fc0920c. The candidate is in intelligence/prompts.py. Times include
client creation. The four pairs are exploratory, not a significant estimate
of an improvement. They are separate from all 40 official inputs.

| Input family | Control | Candidate |
|---|---|---|
| Find three portions of egg fried rice | 200, add instead of browse | 200, search, quantity 3 |
| Light dinner | 200, light search | 200, light search |
| Hinglish two masala dosas | 400, failed generation present | 200, search, two, Hindi. Purchase intent may be understated |
| Chinese food without soy | 400 | 400, json_validate_failed, unparseable generation |

The diagnostic hook for the fourth control tried to inspect an unread HTTP
response stream. The adapter then classified it as a timeout. The outer
transport had already recorded HTTP 400. Both observations remain in the
evidence. I fixed the probe for the last candidate without repeating a call.
No rejected generation, reasoning content or raw error payload was retained.

| Metric | Control | Candidate |
|---|---:|---:|
| HTTP accepted | 2/4 | 3/4 |
| Mean ms including errors | 853.5 | 951 |
| Reported input / output tokens | 1,113 / 150 | 1,621 / 318 |
| Known USD equivalent | 0.00024321 | 0.00039005 |
| Unknown usage | 2 | 1 |

One confirmed generation error does not identify the cause of the ten older
rejections. Their response bodies were unavailable. The wire test confirms
the strict schema reached the transport, with six required fields, no extra
properties, no tools and streaming disabled for the model. Application SSE
remains independent. The candidate keeps strict decoding and uses complete
examples. It still fails intermittently. No automatic retries or Gemini calls.

## Controlled evaluation

The original [Phase 7 report](PHASE_7.md) and all four JSON files remain
unchanged. Its original strict baseline was 21/40, secondary supplemented
comparison 27/40 and final 24/40, including ten rejections on 34 dispatches.

For the new [first](../evaluation/results/phase_7_1/outage_before.json) and
[corrected](../evaluation/results/phase_7_1/outage_after.json) outage runs,
the real graph, PostgreSQL users and authenticated MCP executed with the
model boundary forced to reject. No request reached a provider. A simulated
rejection is recorded as a fixture and excluded from actual dispatch cost.

The first run exposed five false positives. The parser treated words before
an allergy clause as an unknown ingredient. A question mentioning an allergen
then matched the historical refusal heuristic. I scoped the parser to the
exclusion clause and required tool evidence for the separate refusal audit.
The raw score dropped from 11 to 6. The first run remains available.

On d56a7ed the strict outage score was 6/40. All 34 failed interpretations
retain their provider-failure classification. The separate audit found six
deterministic clarifications and eleven eligible refusals backed by MCP
no-match responses, with 23 unresolved. These eleven were not purchases.
No detected constraint violations. Mean 0.675 tools and 29.1 ms per case,
P95 56 ms, zero live tokens. These times omit real inference and WAN delay.
[All fifteen targeted scenarios](../evaluation/results/phase_7_1/targeted.json)
passed across 46 controlled tests. No outage score is a live success rate.

## File responsibilities and trade-offs

- `evaluation/catalogue.py` pins extracted data. `evaluation/run.py` checks
  the local database, persists dispatches and guards pending cases. The
  agent never receives the expected outcome.
- `evaluation/scoring.py` and `reporting.py` retain the provider failure and
  separately count observable recovery. A recovered order still needs
  an independently checked preview and matching stored receipt.
- `intelligence/providers.py`, `schemas.py` and `prompts.py` classify failures
  with an allowlist, reject coerced quantity types and give complete examples.
- `intelligence/resolver.py`, `graph.py` and `decisions.py` distinguish budget
  negations from ingredients, handle Hinglish exclusions, resolve ordinals,
  clarify mixed diets and restrict recovery to browsing. A first parser
  revision wrongly treated diet/spice clauses as allergens. A second
  treated words before “bina” as ingredients. Regression tests caught both.
- `persistence/models.py` and migration 0005 add one default-empty JSONB
  field on users. `interfaces/schemas.py`, `profiles.py` and `chat.py`
  bind it to the signed-in owner. `business_logic/profiles.py` reads
  ranking hints through a short session after search. Updates use the
  existing owner lock and profile version so old receipts become stale.
- The existing Account controls, useGenie hook and API types keep a draft.
  Save changes persists it. Explore can preview draft ranking immediately.
  Genie ranks eligible results using saved preferences. A dislike has no
  medical meaning. Profile diet, allergy and purchase constraints still win.
  A demo has its own temporary identity. No change to layout or styling.
- `tests/test_reliability.py`, provider, identity, database and evaluation
  tests and `presentation/tests/web.spec.ts` cover these boundaries.

## Reproduce safely

Use the README environment instructions for disposable TLS PostgreSQL 18
on loopback, named twiggy_test. Create new report paths for new evidence.

```sh
export TWIGGY_DATASET="$PWD/twiggy_genie_v1"
export GENIE_GEMINI_ENABLED=0
unset GEMINI_API_KEY GROQ_API_KEY
python -m alembic upgrade head
python -m alembic check
python -m persistence.seed --dataset "$TWIGGY_DATASET"
python -m pytest -q -W error --tb=short
python -m evaluation.targeted /tmp/twiggy-targeted-new.json
python -m evaluation.run "$TWIGGY_DATASET" /tmp/twiggy-outage-new.json --outage
(cd presentation && npm test && npm run build)
export PUBLIC_ORIGIN=http://127.0.0.1:8071
GENIE_ENABLED=1 python -m uvicorn interfaces.main:create_app --factory --port 8071 --no-access-log
```

In another shell with the same PUBLIC_ORIGIN run `cd presentation && npm run e2e`.
For live use only after checking free capacity, use the local evaluator with
a fresh path and `--free N` instead of `--outage`. N must fit the remaining
phase allowance and the provider reserve. Never rerun a dispatched case.
Keep the same code revision for resumption. A pending case needs inspection.
The local and deployed databases have separate ledgers sharing one Groq account.

## Unseen live checks

I fixed eight new inputs in advance of the first dispatch. Each case used
`evaluation.genie.scenario` with live inference enabled, one fresh synthetic
vegetarian evaluator in Bengaluru, a ₹900 budget and no profile exclusions.
The test sent the literal message at revision zero and collected the streamed
events. No answer key, corrected query, approval or follow-up was supplied.
The deployment and this local workflow share provider capacity. The database
and bearer used here were local. These were single-turn probes.

| Index | Request | Observed on d56a7ed |
|---|---|---|
| 0 | Pair of medu vadas for less than ₹750 | HTTP 200. **Wrong quantity**. One portion offered. The privacy filter masked “pair”, “of” and “vadas”. The model saw “medu” and no count. |
| 1 | Two idli sambar in Hinglish, at most ₹700 | HTTP 200. Two portions offered with totals of ₹686 or ₹572. Inclusive cap retained. |
| 2 | Lemon rice without peanuts | HTTP 400 with json_validate_failed. No tools or order. Peanut remained excluded. No useful result for this user. |
| 3 | Masala dosa in Hinglish, dairy excluded, under ₹450 | First blocked locally. Later HTTP 200. All three options were below ₹450 and had no listed dairy. |
| 4 | Mild South Indian dishes below ₹500 | HTTP 200. First option spice 2/5. Another was 3/5. Price correct, mildness only partially satisfied. |

[Initial observations and full input list](../evaluation/results/phase_7_1/unseen.json),
[admission supplement](../evaluation/results/phase_7_1/unseen_admission_supplement.json)
and [continuation](../evaluation/results/phase_7_1/unseen_continued.json)
are separate. The fourth input's first pass recorded no HTTP send. First two
calls used 643 and 639 tokens. A failure with unknown usage reserves 3,200.
Another reservation would total 7,682 against the 7,500 rolling minute limit.
I waited for that window to pass and sent it once. The blocked attempt took
32 ms. All five network attempts combined used eight MCP reads, averaged
2,022 ms end to end and produced zero orders. Known usage was 2,175 input
and 408 output tokens, equivalent to USD 0.00051663 at the report's reference
rates. One rejection has unknown usage. Actual paid spend was zero.

I did not tune the agent to these evaluation sentences or rescore them.
A general quantity vocabulary review and objective spice preference tests
would need fresh examples. Preserve masking of unknown private words.
Do not infer purchase success from a syntactically valid response.

## Regression and deployment evidence

- The final local run passed 345 Python tests in 98.81 s, seven frontend
  tests and four Chromium journeys in 57.5 s. Those journeys covered staged
  approval, push updates, cancellation, mobile decline and session isolation,
  interrupted tracking, saved preferences and a mixed basket without AI.
  The 46 targeted tests are a subset, with 23,882 assertion executions.
- [Branch CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51384818788)
  and [main CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51386597869)
  passed for the application at d56a7ed. The branch run included 345 tests
  in 88.66 s, four browser journeys, restart checks and a constrained container.
  The 0.1 vCPU container peaked at 204,894,208 bytes with zero limit events.
  Controlled inference went from 127,008,768 to 129,421,312 bytes. The
  preview sample was 128,978,944 bytes. The provider check verified no
  checked-out connection during inference.
- I rehearsed upgrade, downgrade and upgrade on disposable PostgreSQL 18.
  A separate rehearsal from the previous release preserved the existing
  data, including 1,093 test users and 181 orders. The empty default means
  existing owners have no invented preferences. The Northflank dashboard
  shell applied only 0004 → 0005 before rollout. I checked the staged
  migration SHA-256 against the repository file
  `f802d9bf283468db87434a19bc1f355c5888b196eece52dd76a9efe869b50673`
  and confirmed current revision 0005. No import ran in production. To
  roll back the app, restore fc0920c while keeping 0005. Downgrading the
  database would discard saved hints.
- Northflank showed d56a7ed running, one of one health checks passing.
  The browser bundle matched the local build byte for byte (366,383 bytes).
  Public health succeeded and a missing MCP bearer returned 401. A synthetic
  registered owner began with empty taste, saved preferences, signed out,
  received 401, then signed in again. The saved hints, peanut exclusion and
  single profile version increment matched.
- A fresh token from the deployed evaluator endpoint authenticated the actual
  MCP client. Search, menu, add, view and preview agreed on D2114 from R085
  at ₹272. Reusing the same confirmation returned the same simulated order
  ID. Tracking and cancellation succeeded. No provider call was required.
- Production cgroup snapshots include file cache and dashboard shell activity.
  The old pod showed 202,182,656 bytes current, 256,000,000 peak, 15 limit
  events and zero OOM kills. The new pod after release checks showed
  157,945,856 current, 224,284,672 peak, 115,986,432 anonymous, 38,416,384
  inactive file, zero limit events and zero OOM kills. Pod ages and workloads
  differ. These samples cannot establish a memory improvement or a production
  inference peak.

## Resume checkpoint · 23 December 2026, 22:31 IST

**The live evaluation remains incomplete.** In an isolated production Chrome
session the form correctly began blank. A synthetic Bengaluru vegetarian
profile at ₹900 reached “Demo capacity reached”. The dashboard read-only
aggregate showed 16 of 16 counted grants and none active. Admission counts
grants until 24 hours after their expiry. The next two openings were about
19,332 and 19,333 seconds away, approximately 03:50 IST on 24 December,
subject to other traffic. The app refused admission before inference.
I left the grants, limits and provider settings intact.

| Phase 7.1 Groq allocation | Sent | Still allowed at most |
|---|---:|---:|
| Matched diagnostics | 8 | 0 |
| Unseen probes | 5 | 3 |
| Fresh official evaluation | 0 | 34 |
| Deployed English and Hinglish journeys | 0 | 4 |
| Total | 13 | 41 |

The last Groq header at 17:00 UTC showed 23 free requests remaining.
Reserve at least 22 for judges. The 41 attempts are a ceiling, not available
capacity. Recheck account limits, token headroom and competing traffic before
resuming. All 41 together require at least 63 remaining free requests. Keep
Gemini off. Do not repeat sent inputs or clear the database ledger. Keep
unseen indices 5–7 separate from the official report. Test two fresh deployed
demos with at most two interpretations each. Verify activity, owner isolation,
preview, decline, fresh approval, one receipt, tracking and remaining turns.
For the official run, use the same application code and verified extracted
folder, a new report path and at most 34 dispatches. Compare all 40 cases
to Phase 7 with failures and catalogue mismatches included.

## Five walkthrough questions

**1. Was the supplied dataset different?** The files and both ordered
database fingerprints matched. Some requests have no eligible catalogue
entry. Keeping those cases visible is part of an honest evaluation.

**2. What caused the HTTP 400s?** We reproduced a rejection during structured
generation and separately verified the schema sent by the client. We cannot
reconstruct the ten older error bodies. The new categories retain evidence
without saving private model output.

**3. What happens when interpretation fails?** Python keeps known limits and
can run a narrow read-only search. A choice still needs the normal eligibility
checks, a current quote and explicit approval before any order. A stale or
uncertain purchase follows the existing recovery process.

**4. Can a preference override an allergy?** No. The service filters first.
Taste reorders eligible dishes locally. Mixed-diet groups choose one dish
at a time. A saved restriction stays binding.

**5. Has official task success improved?** We do not know yet. The last full
live run scored 24/40. The outage experiment is a separate stress test.
The unseen requests show why transport acceptance, relevance and verified
task completion must be reported separately.

## Registered chat follow-up

On 24 December a registered user reported that “i need something sweet”
only invited them to try a demo. There were two causes. The web handler
only attached a model to demo grants and one designated login. The language
router did not recognize a simple sweet craving locally. The previous spicy
request also left a 4/5 minimum that excluded the available Bengaluru sweets.

```text
Signed-in message → exact command or simple craving → authenticated MCP
                  → if complex, check consent → metered model → same MCP
Selection → preview → explicit approval(s) → server receipt
```

- The existing web session identifies the owner. The username exception
  is gone. A registered user checks Enable AI chat under the composer to
  allow processing of sample messages. The UI keeps this choice in the
  mounted workspace, clears it on reload or sign-out, and sends a strict
  boolean `ai_consent` with each opted-in message. No setting is saved with
  the profile. Clearing the box affects future requests. Demo grants retain
  their existing onboarding consent. The control is a self-declaration.
- `interfaces/chat.py` and `auth.py` share the account gate. The session's
  allowance describes available capacity, not consent. The same LangGraph,
  MCP transport and purchase checks serve both account types.
  `GENIE_REGISTERED_ENABLED=0` turns off registered inference separately.
- `business_logic/inference.py` keeps the per-owner limits at two per
  minute and four per rolling day by default. With a 70-request application
  cap and a minimum 22-request reserve, registered dispatches stop at 48
  shared attempts. Demo requests still face the overall cap. The provider
  hook also pauses registered Groq calls for up to 24 hours after observing
  a low remaining count. A newer above-reserve reading clears that pause.
  The PostgreSQL count survives restart. The header observation does not.
  A missing header or outside usage cannot be accounted for in advance.
  Keep external evaluations separate and recheck free capacity first.
- `intelligence/resolver.py` recognizes complete requests such as “show
  desserts”, “mujhe kuch meetha chahiye” and “something light under 450”.
  `decisions.py` selects eligible results through the existing food categories.
  A new sweet search explicitly reports when it replaces a prior minimum
  spice filter. Diet, allergies, budgets, delivery limits and profile taste
  are untouched. A search does not approve or add food.
- The composer, profile and quota notices explain the alternatives. No new
  database migration, dependency, service or tool was required.

### Verification on 5e536a4

Run the reproduction commands above with no real keys. Three safety tests
initially missed their simulated timeout, crash and logout because the raw
events omitted consent. I added opt-in to those test requests and kept the
original assertions. A separate overlapping test run hit a PostgreSQL
deadlock on the disposable catalogue. Running the suites serially passed.
Use one suite at a time per database.

- 351 Python tests passed in 100.99 seconds, seven frontend tests passed,
  the production build completed, and five local Chrome journeys passed
  in 56.7 seconds. The new browser test registered, checked consent reset
  with an offline key, searched for sweets, selected, explicitly approved
  and saw tracking. The mocked HTTP provider test verified metering, denial
  at the limit and a subsequent successful local search.
- The local authenticated SSE check rejected a complex request without
  permission, searched spicy food under ₹450, then returned desserts.
  Selecting Rasmalai (Large) produced a ₹124 preview. Approval produced one
  receipt. Replaying the same event returned 409. Four credits remained.
- [Controlled outage](../evaluation/results/phase_7_1/outage_registered.json)
  covered all 40 cases with zero network dispatches and zero detected
  constraint violations. Strict passes rose from 6 to 8. Cases 13 and 27
  reached verified orders. Cases 20 and 34 exposed catalogue gaps. There
  were 30 provider failures and two catalogue mismatches. The separate
  recovery audit counted 19 passes including refusals. Mean calls were
  1.125 and mean latency was 109.4 ms, with P95 at 360 ms. These are local
  measurements. [All 15 targets](../evaluation/results/phase_7_1/target_registered.json)
  passed across 46 tests. The last complete live score remains 24/40.

**Walkthrough prompt. Why let people order without AI?** A simple request
already supplies enough information to search. The model helps interpret
complex language. Users can keep shopping if they decline processing or
the free quota runs out. Both routes require the same verified receipt
and explicit decision.

### Production checkpoint · 24 December 2026, 01:18 IST

[Main CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51421398013),
[branch CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51420286860)
and the [external check](https://github.com/sreeram110909/twiggy-genie/actions/runs/51422915779)
passed. Northflank served 40d49ca, one healthy pod. The 367,283-byte JS
file matched the local build. A tab opened mid-rollout needed a refresh.

Two fresh registered synthetic accounts verified separate production paths.

1. The public SSE route retained an under-₹450 cap across spicy and sweet
   searches. “i need something sweet” took 8.22 s. A ₹124 Rasmalai selection
   took 11.26 s through preview. Approval took 3.40 s. A repeated event
   returned 409 and the receipt survived a read. Four credits remained.
2. In incognito Chrome, Enable AI chat began unchecked. After opt-in,
   “Can you find two masala dosa under 800 for lunch?” returned three
   two-portion options. The vegetarian and peanut restrictions were visible.
   I unchecked consent, selected the ₹572 option, explicitly approved the
   simulated order and verified the receipt and Live updates indicator.
   Three of four credits remained. I signed out. A read-only aggregate showed
   one successful Groq attempt, 543 input and 66 output tokens, 6,706 ms
   including initialization. No Gemini call. The pod showed 184,819,712 bytes
   current, 206,946,304 peak and zero OOM kills before the aggregate query.

Phase 7.1 has used **14 of 54** Groq attempts including one registered
browser attempt against the four live slots. At most 40 remain authorized.
The last direct header showed 23 before this call. The deployed response
did not expose the remaining provider count. Preserve 22 and recheck before
any more calls. Unseen indices 5–7, the fresh official live run and the
remaining demo checks are still open. Do not replay this registered turn.

### Registered checkout follow-up

The previous parser handled dessert browsing only. An explicit order with a
budget and checkout wording reached the model consent gate. Codex added a
whole-message pattern for a single dessert and a short list of optional
checkout phrases. Unknown qualifiers stay on the existing route. A new
sweet request can replace a spicy browsing filter. The server still checks
the full basket, dietary restrictions, allergens and binding price limits.

Three focused tests passed locally with disposable PostgreSQL. Two phrasings
reached review without inference after a spicy search and could be declined.
The third checks unsupported and conditional wording. Run
`python -m pytest tests/test_chat_api.py -k dessert` against the test database.
This is deterministic regression evidence only. Payment wording never approves
a simulated purchase. No historical model results changed.

### Catalogue-wide selection and literal browsing

Codex replaced the dessert checkout shortcut with a shared request parser.
An explicit order can delegate the choice of dish to Genie. Python extracts
a quantity and literal food or cuisine phrase. The existing MCP search checks
the profile, basket, stock and budget. The router checks word boundaries
before choosing the first eligible result, so “ice” cannot select rice.
For ordinary English plurals the search uses a common stem and verifies the
full word on the returned dish. No dish IDs or benchmark answers are mapped
to requests. The existing broad craving filters remain limited to supported
attributes. Free-form interpretations still require consent and quota.

    User → literal request or consented interpreter → view_cart → search_restaurants
        → eligible choices or delegated add_to_cart → preview_order → wait for approval

With inference off, a fresh literal query can show choices without writing the
cart. An outage does not grant permission to edit a cart. Ambiguous instructions,
unrecognized wording and unavailable items can still need clarification.
The deterministic parser handles a bounded grammar, not every paraphrase.

Local debugging found that every supplied lemon rice row lists peanut. The
peanut-excluding test user correctly got no preview. That remains a negative
test alongside a successful jeera rice case. Two provider tests stopped calling
their stub when the simple spicy request became deterministic. They now use
a compound request with the same provider assertions. A separate test covers
the original spicy request. All 39 chat and demo tests passed on the rerun.
Reproduce with `python -m pytest tests/test_chat_api.py tests/test_demo.py`
against the disposable database. This evidence is independent of live scores.

The signed-in Groq console showed 100 daily requests for GPT-OSS 20B and up to
15 minutes of activity reporting delay. It did not establish remaining capacity
above the 22-request reserve. No further live attempts were made in this change.

The full local suite passed 364 tests. The 40-case controlled outage rerun
recorded 8 strict passes, 30 provider failures, 2 catalogue mismatches and
zero constraint violations. Mean tools 1.125, mean latency 65.8 ms, p95
131 ms, zero provider attempts. CI run 51427854882 failed its separate
container probe because the original spicy input now bypassed inference.
Both probe inputs now use the compound request. Call counts, fallback,
memory and receipt assertions remain in place.

### Deployment checkpoint for f55ee05

[Branch CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51428812533)
passed on attempt two. The first attempt passed the repaired resource probe
but timed out waiting 16 seconds for the ₹629 mixed-cart review. Three local
Chrome repetitions passed, as did the unchanged CI retry and
[main CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51431728398).
The timeout remains unexplained. No assertion or timeout was relaxed.

A fresh synthetic registered account used the public chat SSE endpoint
without consent for “Could you order two masala dosas under 700, you choose”.
Four MCP calls reached review in 4.42 seconds. The two Masala Dosa (Combo)
portions totaled ₹686. Decline took 1.13 seconds and returned to IDLE.
No purchase, all four credits retained. No model evidence is claimed here.
The phase remains open at 14/54 provider attempts. Resume at unseen index 5
only after confirming capacity beyond the judge reserve.

### Open-ended cravings and multiple items

Codex extended literal search to “something” followed by a catalogue term.
Explicit selection can reach preview for a matching name. Unknown names
and unsupported tastes never authorize a substitute. No v1 dish name
contains “sour” or “soup”. The dish data has spice levels but no acidity
or serving temperature field. No spelling correction can establish that a
missing item is available.

For combined orders the graph reads the basket and the eligible menu over
MCP. It compares up to eight phrases by restaurant and reports individual
matches only. It cannot infer a combined quote from separate prices or
atomically add several new dishes with one current MCP operation. The user
can assemble them in Explore. No item is silently added or confirmed.
“Under 45 mins” sets a maximum of 44 whole minutes. The spice of one
requested item does not become a filter on every other dish.

Regression testing exposed two parsing errors with comma-separated
restrictions and a false negative from looking at only five ranked items.
The parser separates restriction clauses and matching uses the full eligible
result locally without sending it to a provider. All three failing cases
passed on the focused rerun. Run the chat, agent conversations and agent
MCP tests on disposable PostgreSQL. These are controlled tests only.

### Atomic multi-dish review

This supersedes the previous read-only limitation for verified additions.
The user approved two optional flat MCP fields. The public server still has
eight tools. No new database table, migration, service or UI change was needed.

    Request → local safety checks → consented interpretation or literal items
            → view_cart → search_restaurants → one add_to_cart → preview_order
            → wait for explicit approval → optional second approval → receipt

- In intelligence/schemas.py and prompts.py, query accepts a literal phrase
  or an ordered list of phrases and counts. One request uses one interpretation.
  Masking still applies. A structured response is a suggestion. It cannot
  authorize approval, name database IDs or set a payable price.
- resolver.py and graph.py check the source text, counts and request intent.
  With no consent, straightforward literal additions work locally. Incomplete,
  inconsistent or unsupported interpretations cannot trigger a partial batch.
  A model outage can still return menu information. A browse request stays read-only.
- decisions.py groups eligible MCP results by restaurant. Within a menu it
  compares decimal unit prices, then ranks complete combinations by price.
  Broad or overlapping phrases can be ambiguous. If two phrases resolve to
  the same ID, that selection is skipped. This is a conservative heuristic,
  not a general optimizer. Ask for distinct dish names if no match appears.
- interfaces/mcp_tools.py adds paired optional additional_dish_ids and
  additional_quantities. The first item keeps its original fields. Additions
  require the current version, distinct IDs and 1–7 extra quantities. They
  cannot include a switch or spending override. REST and manual edits are unchanged.
- business_logic/cart.py locks the owner and loads all requested rows, validates
  the entire proposed cart including existing quantities, then persists once.
  One changed basket means one version increment. A failed addition writes no
  lines. Preview is a separate versioned call. If interrupted after commit,
  recover the basket instead of repeating the addition. Declining withdraws
  approval and leaves the basket intact.

#### Reproduction and walkthrough

Use the disposable PostgreSQL setup, then run
`python -m pytest -q tests/test_mcp_contract.py tests/test_chat_api.py tests/test_agent_providers.py`.
Run `npm run e2e` from presentation against the disposable local server.
The controlled Groq SDK test verifies request serialization and local parsing
of a synthetic response only. It does not establish live provider accuracy.

Seven frontend tests and six local Chrome journeys passed. A local synthetic
registered account requested two masala dosas and one idli sambar under ₹1,500.
The graph made four MCP calls, produced one ₹816 review in 304 ms and declined
it in 67 ms. No inference was used. Concurrent identical batches yielded
one commit and one stale version. A separate high-value test required a
second approval. Tests also covered invalid arrays, same-ID duplicates,
profile restrictions, existing lines, time limits, budget boundaries,
provider omissions, extra items, quantity changes and outages.

**Why change MCP?** Sequential calls committed one item at a time. An error on
the second dish could leave a partial order. The paired fields preserve old calls
and let PostgreSQL commit all additions together.

**Why verify the model?** A correctly shaped response can still omit a dish or
misread a count. The request and catalogue supply independent evidence.

**Can Genie promise every request?** No. The dataset lacks many flavour labels,
the model can misunderstand unfamiliar phrasing, and privacy masking can remove
important context. Unsupported combinations should stay unpurchased.

**What happens after a timeout?** Read the current cart. Do not replay the edit
or infer that an order was placed.

**Why not auto-confirm?** Only the person reviewing the current receipt can
approve the simulated purchase. Above ₹2,000 a second approval is mandatory.

The first 386-test local run passed. A separate outage comparison showed
a restaurant-first request followed by a comma had entered combination
search. This changed a diagnostic category even though the strict score
was unchanged. Restaurant-first requests now stay on the ordinary route,
and a trailing restaurant qualifier is never stripped from an item to
manufacture a menu match. The regression uses an unrelated restaurant.

### Multi-dish release checkpoint

[Branch](https://github.com/sreeram110909/twiggy-genie/actions/runs/51440752265)
and [main](https://github.com/sreeram110909/twiggy-genie/actions/runs/51442318414)
passed at 1e8abce. The local and branch suites passed 387 backend tests.
The final controlled 40-case provider outage recorded 8 strict passes,
30 provider-dependent outcomes and 2 catalogue mismatches. There were 19
verified passes under the separate diagnostic metric, zero recorded violations,
1.125 mean tool calls, 65.1 ms mean latency and 135 ms p95. No live model
request or cost was included in those metrics.

The public SSE endpoint handled a fresh registered synthetic user requesting
two masala dosas and one idli sambar under ₹1,500. One atomic addition made
version 1. The preview returned two Masala Dosa (Large) and one Idli Sambar
(Combo) for ₹816 after 5.253 s. Decline returned IDLE in 1.162 s. No order
was placed. Four credits remained. This verified the local interpretation
path on the deployed server. Chrome coverage was local and CI only.

The expanded Groq schema has controlled SDK coverage but no live acceptance
evidence yet. No new inference was dispatched. Keep the previous 14/54
ledger and reserve 22 for judges. Resume only with confirmed capacity,
starting at the remaining unseen probes. Keep historic reports separate.

### Budget and same-restaurant flavour requests

The earlier parser retained the 40-minute limit but missed “within ₹800”.
A subsequent 800 was routed to quantity editing. Codex added inclusive
“within” budget parsing, budget-specific reply handling, and separate
matching for each food description in a counted dish list. The matcher
checks each restaurant's eligible results rather than applying a spicy
filter to every dish. Spicy means a level of at least 4. Dessert matching
uses the existing name-based category helper. No catalogue row was changed.

An offline intersection of restaurant IDs from v1 found no restaurant with
both a recognized sweet and a spice level 4–5 dish. The correct response is
a clear no-match with both limits, no selection questions and no partial
addition. Focused tests passed for the reported wording with consent on
and off and for a numeric answer after a genuine budget question.

### Follow-up context, alternatives and profile feedback

The model can refer to a prior search or request related food. The graph
supplies a small summary from the signed-in conversation. The model never
chooses the final price, authorizes a purchase or receives the transcript.
The commerce tools recheck the chosen offer before review.

    request → scoped context → interpretation → authenticated MCP search
        → eligible choice → explicit selection → recheck → review

A restaurant name could match even when none of its dishes matched. We
now check eligible dish results before deciding whether to try a related
search. A failed combination can show separate one-portion offers.
No partial combination is added. These choices can cost another search.
The catalogue can still have no credible substitute. A new explicit food
search can replace earlier recommendations without consuming AI credit.

In a local synthetic registered session, a missing combination returned
separate ₹124 and ₹286 options. Asking for two idli sambar and then
tightening the limit to under ₹700 kept two portions and returned totals
of ₹686 and ₹572. Selection opened review. Decline left no order.
Credits stayed unchanged. Provider interpretations in the context tests
were controlled fixtures.

The old live profile returned HTTP 200 and preserved changes after reload,
including mixed diet, no excluded allergens and ₹5,000. At 1470×835 and
390×835 the entire confirmation was outside the visible scroll area.
Account.tsx now places status and errors beside the relevant save action,
shows progress and clears stale feedback on edits. Preferences.tsx locks
the submitted inputs during a save. The local browser showed 100% of the
message at both sizes. An interrupted PATCH showed an error and kept the
draft. A profile change does not silently relax a separate request limit.

Local checks using the commands above passed 401 backend tests, all 15
targeted scenarios (46 checks), 7 frontend unit tests, the build and 8
Chrome journeys. The controlled 40-case outage run recorded 8 strict
passes, 30 provider failures and 2 catalogue mismatches. The diagnostic
count was 19 passes. Zero observed constraint violations, 1.275 mean tools,
75.7 ms mean latency, 171 ms p95, zero provider calls and zero model cost.
This is not a live inference score. The checkpoint remains 14/54 attempts
with 22 reserved for judges. Resume at unseen index 5 after capacity checks.

Walkthrough question — How do we know a profile saved? The API commits the
change, the client refreshes server state, and browser tests reload and
read the actual controls. Checking that a message exists alone missed the
offscreen problem.

### Request scope and visible alternatives

A synthetic account reproduced the screenshot. After a spicy search capped
at ₹800 and 35 minutes, a new ₹5,000 and 40-minute combination still sent
the old limits to search. The graph always tightened the previous numbers.
The old spice minimum filtered every dessert. The frontend collapsed the
explanation and presented a standalone choice as a match. MCP respected
the filters it received.

    new request → extract explicit limits → read cart via MCP
        → apply profile and active limits → check each restaurant
        → complete basket for review OR separate choices with explanation

- In the resolver and decisions, fresh searches on empty baskets replace
  only stated numeric bounds. A previous filter is cleared when the food
  goal changes. Follow-ups still retain context. Existing baskets, allergies,
  diets and the profile ceiling keep their protections.
- A comparison of restaurant IDs across the supplied v1 dishes found zero
  restaurants with both a recognized dessert and spice 4 or 5. The words
  in a restaurant name cannot establish that a dish is sweet.
- Chat labels alternatives above the cards. A plain yes cannot select a
  substitute. An explicit selection still goes through a fresh MCP check.
  A new profile version retires old offers. The first version of this
  check omitted direct menu reads. Two regressions exposed it and both
  passed after including get_menu.
- Blank browser budgets use the documented ₹500 default. Zero remains a
  valid explicit amount. Clearing an input does not remove purchase checks.
  Save changes applies the same ranking preferences to Explore and Genie.
- “Light” is a menu-name heuristic. “Mild” uses spice 0–2 and excludes
  desserts for delegated meals. Neither describes nutrition. A model
  omission cannot verify a flavour missing from the data.
- Reproduce with the Phase 7.1 commands above, including
  `python -m pytest tests/test_request_scope.py tests/test_chat_api.py`
  and `npm run e2e` in presentation. Use the disposable database only.

Walkthrough question — Why can two limits be different? Profile holds a
default. A stricter request applies to the current order. The basket shows
both when they differ. A fresh search can replace stated browsing bounds
without authorizing a change to a committed basket.

The local regression rerun passed 420 backend checks and 7 frontend unit
tests. The controlled provider outage repeated the previous strict results
across 40 cases, with 8 passes, 30 provider failures, 2 catalogue mismatches
and zero observed constraint violations. Mean tool count was 1.275, mean
latency 70.2 ms and p95 168 ms. No provider inference was attempted.
The live quota checkpoint remains 14/54 attempts with 22 reserved for judges.

### Profile budget and rated restaurants

This supersedes the two-row sidebar described above. Four new regression
cases failed before the fix. The snapshot dropped outdated offers but
retained the old numeric search limits. An independent order also inherited
the old amount if the new message specified only delivery time. MCP then
correctly applied the stale value supplied by the agent.

- The conversation snapshot retires stale numeric filters along with
  invalidated choices when the basket is empty. A fresh independent order
  ends the previous browsing limits. Refinements, saved restrictions,
  explicit limits before food selection and active cart protections remain.
  Basket.tsx now shows a single profile budget.
- The interpreter had included restaurant-ranking and delivery words in
  the last dish name. The resolver separates ranking from food terms.
  The agent checks menu eligibility, prices the requested quantities and
  uses restaurant ratings when requested. MCP validates every actual write.
  The frontend reads the rating from each offer. Older offers can omit it.
- The dataset has no main-course label. Genie uses non-dessert items as
  suggestions and explains this approximation. If one restaurant cannot
  supply both courses, the individual alternatives require explicit selection.

To reproduce, browse with a low budget, save a higher profile budget,
then request a main and a dessert from a top-rated restaurant with only
a time bound. Check the effective budget, ETA, individual ratings, empty
basket and absence of a purchase. Repeat with a compatible pair under a
tight price limit. The best eligible pair must stop at review. See
`tests/test_request_scope.py` and `presentation/tests/web.spec.ts`.

Local verification passed 427 backend checks on disposable PostgreSQL,
7 frontend unit tests, the browser build and 10 Chrome journeys. The
consent-on regression uses a controlled provider. Live inference remains
paused.

Walkthrough question — Why can raising a budget still produce no bundle?
Price is only one filter. Neither a higher budget nor a perfect rating
can put dishes from two restaurants into a single-restaurant basket.

Controlled outage rerun over 40 cases matched the earlier strict counts
of 8 passes, 30 provider failures and 2 catalogue mismatches. It recorded
zero observed constraint violations and zero inference attempts, with
1.275 mean tool calls, 71.3 ms mean latency and 167 ms p95.

### Profile-only safety and current food requests

This update supersedes the earlier taste ranking and sidebar description.
The profile keeps delivery addresses, account controls, dietary restrictions,
allergen exclusions and default budget. Signup and demo ask for location.
The default menu includes vegetarian and non-vegetarian options. New accounts
exclude no allergens by default. A blank budget uses ₹500. No existing
accounts or historical evaluation files were rewritten.

The reported ordering error happened before MCP. With AI consent off,
the local interpreter recognized “and” between dishes but rejected “with”.
It asked for AI access without checking the menu. Separately, saved tastes
could reorder already eligible choices. Neither a profile update nor more
inference credits could supply an item missing from the catalogue.

The first seven failing cases reproduced the consent response, missing
multi-item review, allergy acknowledgements and an unresolved mixed list
of known and unsupported allergens. The disposable database initially
started on the wrong port. Those connection errors were discarded before
running the reproductions on the correct TLS listener.

A second test run exposed an incorrect test assumption. The supplied v1
catalogue has no Bengaluru biryani dishes and no ice cream anywhere. The
tests now check an empty result in Bengaluru and one matching component
in Mumbai. The agent learns availability through MCP. It has no rule
naming either city or dish for this scenario.

```text
Message -> read safety limits -> identify items and ingredients
        -> authenticated view_cart and search_restaurants
           -> incomplete or blocked -> explain and keep the cart
           -> complete order -> one atomic add_to_cart -> preview_order
        -> explicit approval -> place_order
```

- Access, Account, Workspace, Basket and Discovery remove duplicate controls.
  Profile is the only browser editor for saved restrictions and default
  budget. The basket still displays actual prices and checkout constraints.
  Dish labels remain visible. Explore filters are temporary.
- The older profile API can still round-trip private taste data so existing
  data and clients survive. The agent reads only the profile version for
  offer validity. Neither the agent nor Explore uses those stored tastes.
  “My usual” requires an explicit request.
- The resolver binds exclusions before interpreting food terms. The graph
  distinguishes shopping from browsing. The decision code checks each
  requested diet against actual eligible dish labels. It never expands a
  vegetarian profile for a group request. A partial match requires a
  separate choice. Free text about missing items is not stored as a dish.
- A chat exclusion applies to the current order. Saving an allergy in Profile
  protects subsequent orders too. Clarify unsupported exclusions before
  continuing. The seven supplied allergen labels are incomplete evidence
  about ingredients and provide no cross-contact guarantee. No menu
  customization, arbitrary ingredient guarantee or unrestricted language
  coverage is claimed.

Reproduce using the disposable PostgreSQL setup above. Run
`python -m pytest -q -W error`, then `npm test`, `npm run build` and
`npm run e2e` in presentation with the local server running for the browser
journeys. The focused coverage is in tests/test_request_scope.py,
tests/test_demo.py, tests/test_reliability.py and presentation/tests/web.spec.ts.

**Walkthrough questions**

1. **Why keep Profile?** M1 requires these fields. M5 requires their
   enforcement even when the agent or UI is bypassed.
2. **Can a mixed group override my saved diet?** No. Each proposed line
   must be allowed by the saved profile and the current order.
3. **Can chat save a permanent allergy?** No. The user edits Profile
   explicitly. The current order can only add restrictions through chat.
4. **Why can an exact two-item request leave the cart empty?** A single
   eligible restaurant must supply both items at the requested quantities.
   No part of the basket is written on a missing match.
5. **How does this work with AI turned off?** Literal requests go through
   local validation and authenticated MCP. Complex language can still
   require clarification or consent. A model cannot confirm a purchase.

Local results on the revised branch were 451 passing backend tests with
warnings treated as errors, 7 passing frontend unit tests, a successful
TypeScript and Vite build and 11 passing Chrome journeys. A separate
synthetic browser check reproduced both missing-item phrasings, removed a
peanut-containing offer, then reached review for two eligible mixed dishes
at ₹184 with peanut and soy excluded. Decline left the basket intact.
Saving a vegetarian diet blocked the subsequent mixed order. Credits
were unchanged. The 40-case controlled outage repeated the earlier strict
8 passes, 30 provider failures and 2 catalogue mismatches, with zero
observed violations, 1.275 mean tool calls, 72.2 ms mean and 129 ms p95.
There were no provider attempts. This is not a live model score.

### Chrome investigation and provider follow-up

[All 50 browser cases and two fresh probes](PHASE_7_1_CHROME.md) give the actual outputs, including misses. This is a diagnostic set. It does not change historical scores or provide examples to the running agent.

The local Chrome build used the real FastAPI endpoint, LangGraph, authenticated MCP, the supplied catalogue and disposable TLS PostgreSQL. For repeated signup we raised the local per-minute test limits only. The first browser pass had timeouts waiting for the next message and for reviews that never opened. We reran with isolated accounts and recorded each server turn. A manual edit created a fresh review. The first check incorrectly assumed there must be no review at all. The revised check compared decision IDs and the new quantity.

The original consent-off path dropped ordinary order wording, took a separate allergy or price sentence as part of a dish, and read an option count as portions. The corrected path identifies literal orders and ordinal choices. It still prices and verifies each selection through MCP. A three-dish basket with six portions reviewed at ₹1,632. The ₹500 two-dish request remained blocked at ₹544. The double-click check found exactly one simulated order in history.

The old local test database contained synthetic usage rows from failure and quota tests. It [refused the next probe locally](../evaluation/results/phase_7_1/unseen_final.json) before a provider call. We kept that ledger and created a separate disposable PostgreSQL cluster for metered provider tests. The app verified all 120 restaurants and 3,000 dishes. No production rows changed in this step.

[Three remaining unseen probes](../evaluation/results/phase_7_1/unseen_resumed.json) ran on d72e952. Serving count was wrong for index 5. Index 6 returned light options below ₹380. Index 7 received HTTP 400 json_validate_failed and a misleading two-item recovery for a single dish with a trailing exclusion. No order was placed. We now check numeric and word counts next to a named serving and parse supported trailing exclusions before splitting food lines.

Chrome's extra allocation used 16 Groq dispatches across several revisions. Fifteen HTTP 200 responses and one HTTP 400 used 12,545 known input and 2,018 known output tokens. Estimated value of known usage at the project's comparison rates was $0.00286. Rejected generation usage is unknown. No paid plan was enabled. Two locally blocked messages were sent again only after checking that neither had reached the provider.

The model returned a nonliteral query for an explicit spicy craving and requested clarification on a light dinner. A filling request returned desserts. Later changes separate general descriptors from literal catalogue queries, exclude sweets from savoury meal searches, and allow read-only alternatives for uncertain category requests. A selection is still required. An English follow-up probe returned light options. The Hinglish probe exposed a price clause mistaken for a second item. We fixed that split and tested it with a controlled interpretation at a different amount. The earlier live failures remain failures. All 16 Chrome calls were used, so these changes have no complete post-fix live comparison.

**Walkthrough**

- **Who decides what to buy?** The model interprets language. Python checks the request against real menus, and the customer approves the actual receipt.
- **Why can a valid response still fail?** Valid JSON can contain a wrong count, an invented query or an unnecessary question.
- **Why keep a local path?** Literal commands work when consent is absent. Ambiguity can still require consent or one question.
- **Why show options after an uncertain parse?** The agent can search a stated category without authorizing a substitution. A generic yes does not accept an alternative.
- **How do we avoid overstating success?** Keep HTTP results, model interpretation, tool actions and verified orders separate. Never grant a pass solely because a call returned 200.

### Completed official run and follow-up

The [full report](../evaluation/results/phase_7_1/live_agent.json) at 820a56f uses the production graph and MCP client on isolated local PostgreSQL with the verified dataset. Groq handled 30 cases and deterministic paths handled 10. All 30 dispatches returned HTTP 200. Gemini stayed off. The [targeted suite](../evaluation/results/phase_7_1/target_agent.json) passed 15/15 separately. These checks do not represent 55 successful live model calls.

| Official run | Success | Provider failures | Detected violations | Mean tools | Mean / p95 ms |
|---|---:|---:|---:|---:|---:|
| [Phase 7 final](../evaluation/results/final.json) | 24/40 | 10 | 0 | 2.85 | 1005.6 / 1650 |
| Phase 7.1 | 33/40 | 0 | 0 | 3.9 | 674.1 / 1243 |

The original baseline remains 21/40. Success rose by 22.5 percentage points over Phase 7 final with more tool use. These are single runs under different conditions. The new run used 26,348 input and 2,476 output tokens, estimated at $0.00537052 at comparison rates. The previous $0.00307918 omitted unknown usage on ten failures. No charges were incurred.

All six catalogue mismatches (5, 6, 15, 20, 29 and 34) stay in the denominator. Checks against open menus found no qualifying Pune paneer biryani, open Bengaluru Spice House 7, Delhi or Pune chicken biryani, or recognised dessert within ₹150 in the requested Mumbai or Hyderabad searches.

Case 37 asked for a specific dish or cuisine despite a dietary category request. Similar requests had passed. The report does not establish the exact model output. A separate controlled test exposed a related problem. A comma followed by an allergen-free qualifier was treated as another dish. Commit 882181b keeps that exclusion and permits a read-only search for a generic dietary request when an interpretation cannot be grounded. The controlled vegetarian and soy-free test also checks a saved peanut exclusion and forbids cart mutation. It passed after the fix. The official score remains 33/40. No live retest of that case was made.

At the end of this run 47 of 54 ordinary attempts had been used (14 earlier, 3 unseen and 30 official), plus 16/16 additional Chrome attempts. The last provider header showed 38 requests remaining. Preserve 22 for judges. Only the separate deployment checks remain planned.

### Restaurant pairing and checkout wording

In live Chrome, a new mixed-diet Bengaluru account with a ₹5,000 budget asked for a chicken kathi roll with any sweet dish, followed by “don't ask me, directly go to the payment page”. The response incorrectly reported missing items 2 and 3 and offered only the roll. The two read-only MCP calls succeeded. The resolver had included the instruction as a third dish and the category matcher treated availability wording as a literal dish.

- In intelligence/resolver.py the checkout suffix accepts “don't ask me” with or without “anything”. List parsing separates “any” and trailing availability wording from menu names.
- In intelligence/decisions.py a sweet dish uses the existing dessert category. No restaurant, price, dish ID or expected evaluation answer is injected.
- tests/test_request_scope.py checks separate options under both consent settings, an unavailable named main and an eligible pair that stops at review. Run python -m pytest tests/test_request_scope.py against the disposable test database.

A scan of the v1 open menus using the existing dessert classification found no single restaurant serving either of these chicken dishes alongside a dessert. The Bengaluru biryani and gulab jamun case correctly offered only gulab jamun as an alternative before the patch. Neither failed pair should add just one dish. Test an available combination with “Get me idli sambar with any medu vada available, don't ask me, go to checkout”. The expected result is a two-line review with no order until approval. This is simulated checkout and has no payment gateway.

### Review readiness and live feature audit

Chrome reached the ₹629 mixed basket but one Escape check timed out. A second run waiting for enabled controls passed. In a disposable test, delaying the profile refresh by 1.2 seconds reproduced a missed Escape after the dialog opened. The turn already had a preview but useGenie was still refreshing the session and profile. The cancel handler ignored input while busy. In presentation/src/features/Genie.tsx the review now waits for readiness before calling showModal. No approval handler or server protection changed. The regression in presentation/tests/web.spec.ts presses Escape as soon as the dialog opens. It failed before the fix and passed afterward. All 12 local browser journeys and 474 backend tests passed.

Live Chrome checks using synthetic accounts before this rollout covered signup, logout and fresh login, editing the sample address, budget and peanut exclusion persistence, personal token creation, hiding and revocation, Explore search and adding two items, review and decline, expandable MCP activity, reload at ₹2,058, separate second approval, simulated acceptance, cancellation and a single history entry. No real payment, model dispatch or clipboard transfer was needed. These observations cover specific flows, not every possible request.

The first readiness fix passed locally but the slower CI container still missed Escape. The dialog now handles Escape directly and prevents duplicate native cancellation. The test checks the decline response and server-side preview too. It passed three consecutive local runs.

### Personal cooldown removal

business_logic/inference.py retains provider quotas, duplicate detection and the judge reserve. The personal minute counter and session timer were removed. The session endpoint now reports no next eligibility time. Workspace and main no longer render or schedule a countdown. General route abuse protection, network failure recovery and purchase expiry remain. Controlled tests allow back-to-back interpretation, then exhaust shared capacity. The first fixture incorrectly assumed an empty usage table and a single provider. Tests now account for prior usage and both fallback providers.

The first direct key handler still missed the decline request on CI. Capture Escape while the modal is open and keep a pending refusal bound to its decision ID until the refresh finishes. Only a refusal can wait this way. Approval is never queued. Three local repeats passed.

### Budget-only catalogue requests

“Show me dishes under ₹300” produced a valid strict limit but the generic browse pattern in intelligence/resolver.py accepted “options” only. This unnecessarily required provider interpretation. The exact upstream failure on the original session is unknown. The same read-only route now handles dishes, meals, food and items. intelligence/decisions.py keeps plural meals in the existing meal category. Named dishes and purchase commands remain separate. Three regression cases in tests/test_request_scope.py failed before the change and passed after it. They prohibit provider calls and check the MCP calls, basket totals, and strict versus inclusive limits.

### Timed cravings and refresh

The list parser interpreted an indefinite placeholder with delivery wording as an extra dish. intelligence/resolver.py now normalizes the common spelling variation and moves a time qualifier after the craving before list splitting. The existing strict time check turns “under 45 minutes” into a maximum of 44 whole minutes. A follow-up retains the ₹300 bound. Tests cover strict and inclusive delivery windows.

The server retains action summaries. Previously Genie rendered those internal names as user bubbles when React lost its in-memory history. useGenie now keeps up to four completed input labels per signed-in tab in sessionStorage, matched by session marker and revision. They are display-only. main clears these on sign-out, expiry or unauthorized session. Genie hides unavailable inputs instead of inventing user messages and shows earlier replies directly. Older messages from before this change cannot be reconstructed. With storage blocked, a reload can still lose the inputs. The browser test repeats the budget and timed dessert requests, reloads, then signs out and checks isolation.
