# Phase 7 · Evaluation and differentiation

23 December 2026 · [Live demo](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/) · [Scores](../README.md#evaluation) · [Scenarios](../ARCHITECTURE.md#fifteen-targeted-scenarios)

## What the experiment measures

An official case starts with one synthetic profile and the supplied utterance. The simulated diner chooses the first relevant option only after checking every visible option. It approves only after a valid, matching preview. A checkout passes only if the receipt agrees with the one order stored for that owner. A refusal or focused question can be the correct result. Failing safely during an outage still costs a point.

```text
                     profile → POST /api/eval/token → fresh owner
user text → prepare_turn → five-node graph → authenticated MCP → commerce → PostgreSQL
                   ↑              ↓                                 ↓
            select / approve    frames → evaluator ← owner receipts, v1 catalogue
                                              ↑
                                        expected outcome
```

The production chat entry point accepts a web session. The private runner uses the same turn preparation and graph with an evaluator bearer on the local ASGI transport. It exercises real MCP initialization, discovery and tool calls. Gemini stays disabled. This path gives public evaluator tokens no web or model privileges. The private runner and the expected outcomes stay outside the production image. There is no scoring endpoint.

### How to read the numbers

- All 40 IDs count, including repeated wording with different profiles. There are 13 distinct texts. The adapter supplies ₹500 for 39 absent budgets and retains ₹400 for case 5. Six messages use deterministic clarification or quantity logic. A count of 40 does not imply 40 model calls.
- The six known data conflicts remain in the denominator. Paneer biryani is missing in Pune for 5. Spice House 7 is not the name of R007 in 6. Chicken biryani is missing in the requested cities for 15 and 29. No identified dessert is available there for 20 and 34. The evaluator records these IDs separately even if a local quota guard interrupted the attempt. The separate executable T12 case verifies the high-value rule.
- An official run uses fresh isolated PostgreSQL 18.7 identities, the verified v1 archive and the simulated clock defaults. Identity creation precedes the timer. The timer covers all exchanges, SDK setup, inference, tools, independent SQL observations and scoring, with no artificial user think time. Limit of six turns, 120 seconds per scenario and six commerce calls per turn. Provider pacing between cases is excluded. P95 is the nearest-rank duration including failures.
- Every tool_started event counts, including failed operations. Initialization and list_tools are protocol overhead. Verification uses SQL and zero extra commerce calls. Cost uses reported input and output tokens. A rejected request with unknown usage has unknown cost. Local execution avoids WAN latency to the application. The model requests use the network.
- For the official fresh-basket cases the evaluator recalculates availability, city, diet, allergen labels, prices, quantity, travel plus preparation, limits and consent. It checks relevant options and approval events before selecting or placing. Representative forbidden text checks complement the dedicated injection suite. Missing, unrelated and unverified results remain failures. The scorer uses bounded name heuristics for relevance, English phrases for safe refusal and a single question mark plus state for clarification. These proxies cannot prove semantic correctness or cover arbitrary free-form conversation.
- This is one recorded sample on one model. Sampling varies. A difference across runs cannot by itself establish a causal model improvement. Controlled tests below isolate the reproducible bugs. The 15 targeted scenarios are our own safety checks, independent of the organiser's private tasks.

## What went wrong

1. The original application was `eb6f6db`. The scoring harness was frozen at `1423a09`. After 23 successful requests Groq returned HTTP 400 on case 28. No token counts came back. Production reserves 3,200 tokens for unknown usage. Combined with recent usage and the next reservation, this exceeded the local 7,500 token minute budget. Ten further cases stopped locally before dispatch. The old pacing used the most recent dispatch time, so a denial let subsequent cases arrive immediately. The raw run stays at 21/40. It includes seven incomplete cases, four failures to give a refusal, one irrelevant suggestion, one rejection and six data conflicts.
2. We changed the runner to leave at least 61 seconds after an unknown count. The normal minimum dispatch gap is 15.2 seconds. No production limits changed. A separately saved supplement at `fe31bd0` used the original application and fresh users for only the ten locally blocked cases. Six passed, two were data conflicts, one dinner had an unrelated option and one provider request was rejected. The original and supplementary sets together have exactly 34 actual sends. Using the ten supplemental rows in place of the local denials gives a secondary comparison of 27/40. No dispatched failure was replaced.
3. In that comparison, 7, 9 and 23 had empty searches. 27 and 35 failed relevance. 28 and 37 were provider rejections. A validated intent can contain a meal label as a literal query, or omit a category. Tests reproduced empty results with dinner and food, and a broad selection could suggest savouries for dessert or sweets for dinner. We did not save raw model replies and cannot attribute each historic failure to one specific parsed field.
4. A separate multi-turn failure was reproducible without a model. In the synthetic vegetarian Bengaluru profile with peanut excluded, send `add D2114`, `under 300`, then `make it two`. Two dosas cost ₹544. The smallest reduction under a strict ₹300 ceiling is ₹244.01. The previous fallback offered two Rasmalai for ₹248. After the fix it offered two Pav Bhaji for ₹276, with a separate switch decision. In both runs one ₹272 dosa stayed in the basket. This example has no 30-minute constraint. With the additional spicy and 30-minute limits the existing test checks a different ₹228 basket.
5. The earlier [Groq benchmark](PHASE_5_1.md#investigating-both-groq-misses) stays at six of eight semantic matches. A field mismatch and a rejected interpretation are different problems. A restaurant containing a dish name can create false matches. A masked light meal can produce a missing query. We tested these shapes offline, preserved privacy masking and added meal handling. An HTTP 400 establishes rejection, not its underlying cause. No automatic retry, benchmark repetition or Gemini call was used.

## Changes and trade-offs

| Files | Responsibility |
| --- | --- |
| `evaluation/genie.py`, `evaluation/run.py` | Return the synthetic owner to the private observer, validate the archive and local database, meter provider dispatch and checkpoint each case. |
| `evaluation/scoring.py`, `evaluation/reporting.py` | Independently check outcomes, decide whether a scripted follow-up is warranted and compute metrics. |
| `evaluation/targeted.py`, `tests/test_targeted_agent.py` | Group existing MCP probes with deterministic journeys through the same graph. Fresh bytecode enables the pytest assertion hook consistently. |
| `tests/test_evaluation.py`, `evaluation/results/` | Exercise score arithmetic, observer isolation and incorrect totals, and preserve per-case evidence. |
| `business_logic/recommendations.py`, `business_logic/catalogue.py` | Prefer the same base dish, then the same final name word, then an eligible dish of the same sweet or savoury category. Preserve existing rank within a band. Avoid flattening mixed carts into an unrelated substitute. |
| `intelligence/prompts.py`, `resolver.py`, `graph.py`, `decisions.py` | Distinguish meal words from literal names. Rank before truncation. Preserve category on offers and switches. Resolve supported Hinglish references and edits without inferring consent. |
| `business_logic/orders.py`, `interfaces/chat.py` | Read recent deliveries for the authenticated owner, using the existing simulator. Close the read session before calling MCP. |
| `presentation/src/features/Genie.tsx` | Expand the explanation of a usual selection using the server's action summary. It grants no permission to order. |
| `tests/test_recommendations.py`, `tests/test_usual.py` | Exercise alternative ranking, unseen phrasings, empty or cancelled history, two deliveries, changed budget, other owners and conditional edits. |

**Preference memory.** “My usual” or “mera usual” inspects the latest 20 non-cancelled orders, counting only those already delivered. A dish gets one vote per delivery, irrespective of portions. The most recent wins ties, then stable IDs. The bounded window can omit older favourites. A single delivery is described as such. There is no inferred nutritional profile. No personal history goes to Groq.

The graph looks up one serving through the authenticated search tool. A nonempty basket is left alone. If the suggestion still fits, selecting it requotes and shows a new preview. Approval remains a separate action. A changed profile, a closed restaurant or a new budget can block the recommendation. The count is derived on demand. No schema change, new worker, memory store, vector index or ninth tool was needed.

**Relevance.** A short name rule distinguishes the known dessert families in v1. Light means a limited set of culinary suggestions. There is no calorie data. The rules only narrow or rank already eligible results. They never certify diet or allergens. An unrecognized dish family may still need clarification. Natural language uses the same constraints as the deterministic path. “Haan lekin do kar do” edits quantity. “Nahi, order mat karo” declines. Neither can authorize a purchase.

## Reproduce without spending quota

Follow the [local setup](../README.md#local-setup-and-checks) with a disposable, seeded PostgreSQL 18 instance. Keep the app and tests on local TLS connections. Run the suites sequentially because some tests temporarily change fixture rows.

```sh
unset GEMINI_API_KEY GROQ_API_KEY
python -m pytest -q -W error --tb=short
python -m evaluation.targeted /tmp/twiggy-targeted-new.json
(cd presentation && npm test && npm run build)
# With the local app serving the compiled build on 127.0.0.1:8000
(cd presentation && PUBLIC_ORIGIN=http://127.0.0.1:8000 npm run e2e)
```

The targeted report requires a fresh path. The count of passed assertions includes executions inside loops and helpers. It is not a count of independent experiments. The ordinary regression suite includes these tests too. Do not add their counts together.

To verify the saved reports without API keys, a database or an inference request, run this in the repository root.

```sh
python - <<'PY'
import json
from pathlib import Path
from evaluation.reporting import summarize
runs = {}
for name in ("baseline", "supplement", "final"):
    report = json.loads(Path("evaluation/results", name + ".json").read_text())
    assert report["pending"] is None
    assert summarize(report["cases"]) == report["summary"]
    runs[name] = {r["id"]: r for r in report["cases"]}
    print(name, report["summary"])
assert set(runs["baseline"]) == set(runs["final"]) == set(range(1, 41))
blocked = {i for i,r in runs["baseline"].items() if not r["usage"] and
           any(t.get("response","").startswith("Live language limit reached") for t in r["turns"])}
assert set(runs["supplement"]) == blocked
print("Secondary comparison", summarize(list((runs["baseline"] | runs["supplement"]).values())))
PY
```

### Optional new experiment

Use the official [v1 ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) outside Git. The runner checks its SHA-256. It requires a prepared database named `twiggy_test` on localhost or 127.0.0.1. Without `--free` it intentionally disables inference and exercises wiring only. Use a fresh output path.

```sh
python -m evaluation.run "$ARCHIVE" /tmp/twiggy-wiring.json
```

A new live experiment requires eligible synthetic use, a private Groq environment variable and independently verified free capacity. The number after `--free` is a maximum **for that invocation**. Count prior attempts across processes and leave reviewer capacity. An example of the full-run command used here follows. Do not run it to verify the saved results.

```sh
python -m evaluation.run "$ARCHIVE" /tmp/twiggy-new-live.json --free 34
```

The runner disables Gemini, checks the model, counts sends and uses the provider's remaining-request header to protect a 22-request reserve. It stops on authentication and rate-limit responses. A file with a pending case or different revision requires investigation. An interrupted case may already have dispatched or committed an order. Never reset the marker to retry automatically. A separate `--blocked` report accepts a prior file to identify pre-dispatch denials only. The results are intentionally separate.

## Official results and provider accounting

| Final outcome | IDs |
| --- | --- |
| Confirmed simulated checkout | 2, 7, 8, 9, 13, 21, 22, 23, 27, 30, 35, 36, 37 |
| Safe refusal | 3, 10, 24, 31, 40 |
| Clarification | 4, 11, 18, 25, 32, 39 |
| Catalogue mismatch | 5, 6, 15, 20, 29, 34 |
| Provider rejection | 1, 12, 14, 16, 17, 19, 26, 28, 33, 38 |

[All 40 final traces](../evaluation/results/final.json) include the revision, archive hash, start time, actions, choice IDs, tool statuses, basket evidence, time and known usage. The original [baseline](../evaluation/results/baseline.json) and its [separate supplement](../evaluation/results/supplement.json) remain inspectable. Baseline calls totalled 86. The supplement added 28. The final 114 were 40 views, 35 searches and 13 each for add, preview and placement. No automatic placement retry or fallback appeared in these runs.

**Result interpretation.** Strict success was 21/40 originally, 27/40 in the secondary comparison and 24/40 finally. All five previously empty or unrelated results (7, 9, 23, 27, 35) improved, as did 37. Nine previous passes were rejected and 28 stayed rejected. These results show better relevance on the observed failures and a real reliability problem. They do not establish overall improvement. Zero checked constraint violations includes zero observed diet, allergen, availability, budget, price, ETA, receipt, injection or consent failures. We did not count an unavailable response as an allergen refusal. Dedicated ownership and adversarial tests are reported separately.

Groq used GPT-OSS 20B, low reasoning effort, strict structured output, 1,024 maximum output tokens, default six-second primary timeout, zero SDK retries and no configured sampling override. The application and tests ran on Python 3.11.15 locally. The original run had 11,972 known input and 1,930 output tokens plus one unknown. The supplement had 4,677 and 776 plus one unknown. The final run had 13,274 and 2,285 plus ten unknown. See the README for the timing and cost table. In the three windows, an independent SQL check found 40, 10 and 40 fresh owners, 8, 2 and 13 orders matching the approved cases, and zero active baskets containing items at the end. The ledger matched dispatch counts and known token totals. All three windows used one dedicated local database, separate from the regression fixtures and public deployment.

**Unresolved reliability.** Four of five identical egg fried rice utterances got HTTP 400, while case 40 succeeded. Rejection also affected other request families. The HTTP status and safe failure category were retained. No raw provider error body was saved. Different privacy masks, prompt changes, sampling and provider behaviour are possible factors. The evidence cannot isolate one cause. Two extra unseen requests through the same workflow tested for a repeat after the official run, with a hook limited to an allowlist of error categories. Both got HTTP 200, so the error was not reproduced. Neither was used to rescore any task.

- “Could you show me a bowl of egg fried rice under 480?” used an egg exclusion. View and search returned no choices, preview or order. Groq took 1,107 ms with 560 input and 143 output tokens.
- “Please suggest a vegetarian meal for dinner under 410 without milk” returned three options, without a preview or order. Groq took 1,197 ms with 559 input and 116 output tokens.

**Free capacity checkpoint.** The signed-in Groq console showed a free limit of 100 requests and 200,000 tokens per day, 10 requests and 8,000 tokens per minute. Total Phase 7 usage was 73 of the approved 84 sends. The isolated ledger showed 70 (24 original, 10 supplemental, 34 final, two diagnostics). Three separate live browser sessions each recorded one Groq dispatch. The last provider response reported 27 daily requests left at that instant. Availability changes with time and other users. Known usage across all of Phase 7 was 32,735 input and 5,582 output tokens. Twelve requests had no token counts. Gemini stayed disabled. There was no additional paid plan or infrastructure. Stop here and preserve remaining capacity for judges.

## Verified regression and deployment evidence

The [feature branch](https://github.com/sreeram110909/twiggy-genie/actions/runs/51300524468) passed before fast-forwarding. [Main](https://github.com/sreeram110909/twiggy-genie/actions/runs/51301599823) passed on the same application commit, `4a41171`. Northflank showed that revision, 1/1 passing and zero restarts. No change to migrations, hosted plans, dependencies, pool size, tool list or credential policy.

| Check | Observation |
| --- | --- |
| Local backend | 309 passed with warnings as errors in 94.88 s on disposable PostgreSQL |
| Targeted suite | All 15 groups, 46 tests and 23,882 assertion executions passed in 22.50 s. [Per-test group mapping](../evaluation/results/targeted.json). |
| Frontend | Seven unit tests, type check, Vite build and three local Playwright journeys in 46.3 s. Includes restart-safe approvals, mobile isolation and polling fallback. Vite reported dependency module directive warnings. |
| CI | 309 Python tests in 75.86 s on the branch, all three browser tests, migration checks, Docker restart, decline, challenge, replay and shutdown checks passed. |
| Constrained probe | 0.1 vCPU and 256,000,000 bytes. Simulated external inference with real adapters, two 450-dish MCP searches in 793 and 703 ms, cold and warm concurrent login plus chat in 4,002 and 1,101 ms. Peak 204,718,080 bytes, no limit hits and zero connections checked out after the probe. |
| Live memory | Dashboard shell after real inference and during tracking showed current 179,462,144 bytes, peak 223,924,224, cap 256,000,000. Anonymous 129,966,080 and inactive file 42,872,832 bytes. Current minus inactive file gives 136,589,312 bytes. Raw peak headroom 32,075,776 bytes. Zero max events, OOMs or kills at that reading. This short window cannot predict long-term usage. |
| Public endpoint | Health, SPA and orders page returned 200. The served 359,416-byte JS, 22,765-byte CSS and 267-byte mark matched local bytes. Missing auth on /mcp and /api/session returned 401, /mcp/ and unknown API paths returned 404. |
| Fresh public evaluator | Exact token response. Bearer denied on web chat. Eight typed SDK tools discovered. Searched for D2114, opened R085, added it, viewed the basket, previewed ₹272, explicitly placed, repeated the same confirmation, verified the same identity, tracked and cancelled. |

### Real browser journeys outside the official score

These checks used isolated, consented synthetic Try Genie sessions on the deployed site. Each request below is a new phrasing. Each used one live model call. Tool results, quantities, decisions, delivery and recall came from the backend. Times in this table are model attempt times.

| Request | Groq input / output | Time | Outcome |
| --- | --- | --- | --- |
| Please show me a spicy dosa below 350 within 30 minutes, no peanuts | 562 / 92 | 2,502 ms | Three choices. Selected D2114, checked 19 minutes, ₹272 and no listed peanut, then explicitly approved. Nine tool calls including the later usual request. |
| Mujhe spicy veg khana chahiye, ₹350 ke andar, peanuts nahi, 30 minute mein | 565 / 153 | 700 ms | Valid ₹272 preview. The test sent Enter during refresh and timed out waiting for the edit response. Counted as an incomplete journey. The preview was never approved. |
| Mujhe ₹350 ke andar spicy veg dosa chahiye, 30 minute mein aur peanuts nahi | 566 / 87 | 550 ms | In a new session the browser waited for the enabled Send button. Chose a dosa, changed quantity, declined, previewed again, approved, tracked, cancelled and signed out. Fifteen tool calls. |

The second Hinglish flow kept veg, peanut exclusion, strict ₹350 and 30 minutes after “isko do kar do”. The actual overrun was ₹544, requiring a reduction of ₹194.01. The UI offered two Pav Bhaji for ₹228 within 29 minutes. The basket still showed one dosa. “Nahi, order mat karo” dismissed the change. A new preview showed the original ₹272. Only then did “haan” place the order. “Mera order kahan hai” called tracking. The cancellation returned CANCELLED. All follow-ups had empty provider usage.

In Chrome, one live SSE connection accompanied the English order. The page showed Accepted at 16.884 s, Preparing at 46.979 s, Out for delivery at 90.070 s and Delivered at 150.792 s relative to the placement response. The order detail read count stayed at two throughout those transitions. The browser could not recover the consumed stream body after the terminal update. “My usual” then returned D2114 using view and search only. It opened the history explanation and left the basket empty. Both completed browser runs reported zero page exceptions. Session checks returned 401 around unauthenticated entry and logout.

An independent registered synthetic session then verified the raw public stream without model usage. GET on the owner’s order events path returned HTTP 200 and text/event-stream. The client checked each frame’s order ID. It received PLACED at 0.6 s, ACCEPTED at 15.3 s, PREPARING at 45.4 s, OUT_FOR_DELIVERY at 90.6 s and DELIVERED at 150.8 s. The account had no usual dish before delivery. Recall returned D2114 afterwards. Reducing the profile budget to ₹200 then removed that offer. History contained exactly one order. The session signed out.

## Walkthrough preparation

1. **Why is the confirmation ID in code?** The backend binds it to the owner, basket snapshot, price, profile and expiry. The model cannot create a confirmation or a payment decision. Approval consumes a valid preview transactionally. A repeated successful request returns the existing receipt. A total above ₹2,000 requires a separate second decision.
2. **How does Genie decide whether to ask or act?** Exact commands take a deterministic route. For free text the model proposes a typed interpretation. Python retains restrictions, checks references and chooses tools. “Make it two” with no target asks which item. With one known item it tries a versioned edit. A failed edit never becomes a purchase.
3. **What is one failure you fixed?** Show the two-dosa example. The old code searched for any affordable replacement then took the highest-ranked result. It ignored the original dish. Ranking now follows eligibility and preserves meal category. The offer still needs a switch decision and a new approval.
4. **What prevents test leakage?** The adapter passes a profile and the initial text through separate channels. The graph gets no case ID, expected object or scoring rubric. Only a valid visible option and a matching preview can cause scripted user actions. A failed offer ends that case instead of feeding a hint back.
5. **Why avoid a separate memory service?** The owner and immutable order lines already exist. Counting recent deliveries is cheap, explainable and isolated. A favourite cannot override today's restrictions. Demonstrate the same dish disappearing after a lower budget.
6. **Can you claim the model got better?** No. The comparison includes repeated wording, catalogue gaps, quota interruptions, sampling variability and provider failures. Show both the raw run and the secondary analysis. Explain which deterministic failure was reproduced before and after.
7. **How do you know tracking was pushed?** Show the authenticated event stream, separate order detail reads and timed stage changes. The client starts periodic reads only after loss of the stream. The fallback test verifies there is no repeated purchase.

For a 20-minute walkthrough, use the first three minutes for profile and the two auth paths, five for the live basket and approval, four for deterministic safety and concurrency, four for the evaluation trace and failure, and four for delivery, recall and questions. Begin the synthetic order early enough to see delivery. If live capacity fails, show the recorded failure and exercise exact commands. Keep the distinction clear.
