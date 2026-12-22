# Phase 5 · Intelligence

**22–23 December 2026** · [Architecture](../ARCHITECTURE.md#8-agent-architecture) · [API](../README.md#genie-chat) · [Verification](#verified-results)

Genie turns a food request into a short conversation. A model can suggest what the diner meant. Python decides what can happen next. The existing authenticated MCP service is the only way the agent reads a menu, changes a basket or submits a simulated order. Prices, eligibility, approvals and order status come from that service.

## Follow a turn

```text
registered browser session
   │ POST /api/chat + origin, CSRF, event UUID and expected revision
   ▼
claim one owner's conversation in PostgreSQL, then release the connection
   │
understand → resolve → decide ───────→ respond → save → SSE receipt and text
                          │    ▲
                          ▼    │   at most six calls
                       execute ┘
                          │ save the proposed write before dispatch
                          ▼
              authenticated SDK → /mcp → commerce → PostgreSQL
```

1. **Understand** recognizes decisions, refusals, explicit edits and literal restrictions first. For remaining natural language, the demo account can ask Gemini Flash to extract a small intent. One eligible fallback can use Groq. Both adapters validate the same schema. A model cannot supply a confirmation, execute a tool or grant approval.
2. **Resolve** combines prior constraints and the new ones. The code verifies that proposed food names occur in the request, checks quantities and relates references to current options or basket lines. A missing target triggers one question. Important restrictions are saved before slow interpretation. For an uncertain allergy, a new dish name alone cannot answer the pending safety question.
3. **Decide** checks the state, current decision and customer event. It can show choices, ask a question or construct one tool call. A price revision only changes the proposed monetary fields. A switch means replacing the whole basket. Both require a separate decision. The service rechecks selected dishes, quantities, live cart version and applicable limits.
4. **Execute** saves the intended mutation first, checks that the web login is still active and uses the official MCP client. The graph sends tool start and finish events. No model is involved in a checkout decision.
5. **Respond** builds a receipt or explanation from verified fields. It saves the bounded conversation before exposing the new approval button. Text streams by line. Event timing reflects actual work. There is no artificial typing delay or model reasoning stream.

### Decisions a diner can see

| Situation | What Genie does |
| --- | --- |
| `IDLE` and “something nice” | Ask one preference question. An unsolicited “yes” cannot buy anything. |
| `AWAITING_CLARIFICATION` | Resolve the pending line, quantity or restriction. “Make it two” needs an identifiable line. |
| `AWAITING_SELECTION` | A number chooses an option. A single proposal can be accepted explicitly. A switch, replacement or revision still needs a new purchase preview. |
| `AWAITING_CONFIRMATION` | A standalone affirmative event calls `place_order` using the private ID. An edit first withdraws the prior preview. “No” invalidates it immediately. |
| `AWAITING_HIGH_VALUE_APPROVAL` | Only the server's challenge above ₹2,000 permits asking again. A fresh affirmative event uses the same confirmation with the high-value flag. The first button is stale. |
| `ORDER_PLACED` | Track or request cancellation for the verified order. The commerce simulator enforces the cutoff. A repeat “yes” cannot create a second order. |

**Worked example.** At the synthetic Bengaluru location, the ₹272 dosa fits the strict ₹300 limit. Doubling would cost ₹544. It exceeds the boundary by ₹244 and needs a ₹244.01 reduction to fall strictly below it. The rejected edit leaves the original cart intact. Two eligible Pav Bhaji cost ₹228. Accepting the restaurant switch creates a new receipt. Only the next approval places the order.

### Data, ownership and recovery

- Revision `0003` adds one `conversations` row per participating user. A unique owner key, six-state check, nonnegative revision and optional foreign key to the pending confirmation make the database enforce the basic shape. Cart and order data stay in commerce.
- An event claim takes a short row lock, checks the last 32 IDs and the expected revision, and advances the revision. An older client gets HTTP 409. Even an event outside the 32-ID history carries its original expected revision. Clients must preserve both on a retry. Saves check the active event and revision again. A live claim expires after 65 seconds without an update. The turn deadline defaults to 30 seconds and cannot exceed 50.
- Store up to eight action or response entries, the selected options, restrictions, order reference and outstanding question or receipt. A user entry records the action category. Raw user messages, model prompts and credentials are excluded. The private mutation record may contain the commerce confirmation ID. Public events use a separate decision UUID.
- Each turn or refresh gets a random bearer bound to that web principal. Only its digest is stored. It expires at the earliest of web expiry, normal token expiry and 60 seconds. Shielded cleanup deletes that specific temporary row. A process kill can leave an expired row. Personal credentials remain independent.
- Refresh uses `view_cart` and, when known, `track_order`. It suppresses expired or mismatched receipts. If a write was interrupted, the app reconciles an edit against the cart and checks cancellation against the order. A pending decline is safe to repeat. An uncertain purchase is never automatically replayed. The diner may explicitly request “retry same order” for the original confirmation. The database can return an existing receipt. An ordinary yes is insufficient.
- The SSE stream starts with `turn_started`. Optional `progress`, `tool_started`, `tool_finished`, `cart_updated` and `order_changed` describe actual work. A verified pending purchase adds `preview_ready` and `approval_required`. The last events are `message_delta` and `turn_completed`, or `recoverable_error` on interruption. Reconnect with GET. There is no event replay queue.

## Files and responsibilities

| Files | Purpose |
| --- | --- |
| `requirements.txt`, `Dockerfile`, `.dockerignore`, `.env.example` | Four pinned framework and provider packages, application-only image, allocator limits and disabled-by-default configuration. |
| `persistence/models.py`, `persistence/migrations/versions/0003_conversations.py` | Conversation model and one additive migration. |
| `persistence/conversations.py` | Read, claim, deduplicate and save using short owner-scoped transactions. |
| `business_logic/identity.py` | Bind the demo permission to a registered login and delegate a short-lived MCP credential. |
| `intelligence/__init__.py`, `schemas.py` | Python package, validated intent, six states, bounded memory and write record. |
| `intelligence/prompts.py`, `providers.py` | Minimize input, initialize clients off the event loop, validate replies, classify failures and record safe usage metrics. |
| `intelligence/graph.py` | Compile the five nodes and stream real progress from a bounded execution loop. |
| `intelligence/resolver.py`, `decisions.py`, `responses.py` | Parse explicit limits, relate references to items, route approvals and edits, render verified outputs. |
| `intelligence/mcp_client.py` | Authenticate, initialize, discover eight tools and execute over Streamable HTTP. |
| `interfaces/main.py`, `chat.py`, `chat_schemas.py`, `limits.py` | Activate chat, require the web session, validate event shape, throttle, stream and refresh. |
| `tests/conftest.py`, `tests/test_agent_conversations.py`, `tests/test_agent_safety.py` | Disposable authenticated fixtures, decision boundaries, multi-turn edits, failures, logout and concurrent recovery. |
| `tests/test_agent_mcp.py`, `tests/test_agent_providers.py`, `tests/test_chat_api.py` | Official intent families, injected records, provider substitutes, SSE, consent, isolation and the demo gate. |
| `tests/test_database.py`, `tests/stack_probe.py`, `.github/workflows/ci.yml` | Check the new schema, exercise the full stack at the sandbox limit and restart the service with a pending decision. |
| `README.md`, `ARCHITECTURE.md`, this report | Public contracts, AI usage log, implemented choices, evidence and limitations. |

## Provider decisions and privacy

The demo uses Gemini `gemini-3.6-flash` first and Groq `openai/gpt-oss-20b` second. One model slot avoids parallel cold client initialization. A busy slot fails fast. Timeout, temporary server failure and rate limiting can trigger fallback. A 429 starts an in-process cooldown using numeric Retry-After or 60 seconds. Invalid output, configuration errors and safety rejections stop interpretation. The route can still handle exact commands. The service accepts up to 30 chat posts per minute by default across this single worker. Default network budgets are 10 seconds for Gemini and 7 for Groq, within the overall deadline.

The provider sees a short food vocabulary, short numbers, masked unknown terms and the current state. It gets no catalogue dump, previous transcript, login, address record, profile, bearer, confirmation or checkout permissions. Tool results return to Python. Only a small set of eligible options reaches the browser. The filter is lossy and cannot guarantee anonymity. Never enter real private details. Prompt tracing is disabled.

The owner confirmed free-only accounts, replacement keys and eligibility for a synthetic adult hackathon demo. The signed-in dashboards showed 5 RPM, 250,000 TPM and 20 RPD for Gemini 3.6 Flash, and 10 RPM, 8,000 TPM, 100 RPD and 200,000 TPD for Groq GPT-OSS 20B at organization level. These limits can change and are shared. Groq's global and inference zero-retention settings were disabled. The dashboard warned of possible storage up to 30 days. No account settings were changed. Only one configured synthetic login can invoke models. Other authenticated users retain deterministic chat and the standard REST and MCP interfaces.

Review [Gemini terms](https://ai.google.dev/gemini-api/docs/terms), [Gemini quotas](https://ai.google.dev/gemini-api/docs/rate-limits), [Groq data handling](https://console.groq.com/docs/your-data) and [Groq quotas](https://console.groq.com/docs/rate-limits) before extending access. Free Gemini requests can be reviewed or used to improve services. Limit this demo to eligible adults and permitted regions. London is the host location. It does not determine a diner's eligibility.
## Run and reproduce

Follow [local setup](../README.md#local-setup-and-checks) with the disposable TLS database. Tests can change or remove test rows. Never run them against the live database. They use local model fixtures. CI downloads the verified dataset separately and uses no actual provider credentials.

```sh
python -m alembic upgrade head
python -m alembic check
python -m pytest -q -W error --tb=short
DB_POOL_SIZE=1 python -m pytest -q -W error tests/test_agent*.py tests/test_chat_api.py
export GENIE_ENABLED=1
python -m uvicorn interfaces.main:create_app --factory --no-access-log
```

With no demo setting, exact commands still work. For real inference, first register a synthetic account. Set its normalized login as `GENIE_DEMO_USERNAME` and configure the two provider keys privately in the server environment. For local development only, Uvicorn can load an ignored `.env` using `--env-file .env`. Keep the file private, outside builds and version control. Only the client needs its login password. Never send a real address or any private information.

Here is a read, preview and refusal exercise using a fresh vegetarian Bengaluru test account with a budget above ₹272. Run it with the server running and `PUBLIC_ORIGIN` set in the client shell. It sends one event at a time and prints only event types, tool statuses and the verified total.

```sh
python - <<'PY'
import getpass, httpx, json, os, uuid
url = os.environ["PUBLIC_ORIGIN"]
headers = {"Origin": url, "X-Twiggy-CSRF": "1"}
with httpx.Client(base_url=url, headers=headers, timeout=55) as client:
    credentials = dict(username=getpass.getpass("Demo login "), password=getpass.getpass("Password "))
    assert client.post("/api/auth/login", json=credentials).status_code == 204
    try:
        for message in ["add D2114", "no"]:
            current = client.get("/api/chat").raise_for_status().json()["conversation"]
            event = dict(message=message, event_id=str(uuid.uuid4()), expected_revision=current["revision"])
            with client.stream("POST", "/api/chat", json=event) as stream:
                stream.raise_for_status()
                for line in stream.iter_lines():
                    if line.startswith("data: "):
                        item = json.loads(line[6:])
                        print(item["type"], item.get("tool", ""), item.get("status", ""), item.get("total", ""))
    finally:
        client.post("/api/auth/logout").raise_for_status()
PY
```

For a real inference check, use a fresh eligible demo basket and change the first message to “order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian”. Read `turn_completed.usage`. A fallback response does not prove a successful primary call. For the public endpoint, run [the independent Inspector exercise](../README.md#verify-using-mcp-inspector). Its token is separate from the browser login.

## Verified results

| Check | Evidence |
| --- | --- |
| Dependency gate before the full agent | [Initial run](https://github.com/sreeram110909/twiggy-genie/actions/runs/51090149989) passed all 189 prior tests. With 0.1 CPU and a 256,000,000-byte cgroup cap, graph and both adapters loaded. Two 450-dish calls took 809 and 801 ms. Peak with password hashing was 199,663,616 bytes. No network inference in this probe. |
| Transport choice | Three SDK sessions each initialized, listed tools, read the cart, searched D2114 and opened R085. Median 116.3 ms via local ASGI and 2,300.2 ms via public HTTPS from this Mac. Different networks and databases make this a deployment comparison, not an isolated transport benchmark. ASGI avoids a network round trip while retaining authentication and the protocol. |
| PostgreSQL 18.7 | Disposable TLS upgrade, rollback to 0002, re-upgrade and schema check succeeded. All 255 local tests passed with warnings treated as errors in 84.84 s. A separate earlier run of 62 chat tests with one pool connection passed in 28.11 s. |
| Real MCP integration with model fixtures | Thirteen official intent families and eight malicious records ran through the graph and SDK. This does not report a 40-intent live score. Prior Phase 4 tests remain in the suite. |
| Faults and concurrency | Tests covered an acknowledgement lost after placement, explicit same-ID recovery with one database order, two tabs, duplicate events, expiry, interrupted edit, logout during inference, two distinct owners, an invalid old high-value button, provider outage and an unanswered allergy question. |
| Container restart | [Earlier 244-test run](https://github.com/sreeram110909/twiggy-genie/actions/runs/51096397615) preserved a chat receipt and accepted refusal after Docker restart. The separate MCP challenge, decline and replay checks passed. Overlapping login and offline chat took 2,699 and 1,102 ms, peaking at 202,219,520 bytes. |
| Real model diagnostics | Gemini 3.6 Flash produced a validated intent in a 28-second diagnostic window, taking 26.94 s and 294 input / 26 output tokens. The 10-second application timeout often expired. A 35-second Hinglish diagnostic also timed out, then real Groq returned a validated result in 1,009 ms with 531 / 122 tokens. The ₹272 preview was followed by a blocked quantity edit and a declined alternative. |
| Controlled failover | A deliberately injected primary timeout reached real Groq in 602 ms with 531 / 58 tokens. Four real local MCP calls yielded the ₹272 preview in 838 ms. Decline took 67 ms. The pool reported zero checked-out connections after each measured turn. This is a fault test with real fallback inference. |
| Real local HTTP stream | Uvicorn sent the first event at 52 ms. A real Gemini timeout then Groq success took the turn to 12,255 ms, 5,619 bytes, four tool calls. The quantity edit, switch, separate approval, tracking and cancellation took 175, 194, 62, 56 and 60 ms with 4, 4, 1, 1 and 1 tools. The largest of these six streams was 6,230 bytes. GET matched each saved result. Logout blocked further reads. No provider key was found in the local server log. |

**Estimated cost.** For a comparison at the USD list prices checked on 22 December 2026, multiply input and output counts separately by the per-million rates. [Gemini Flash](https://ai.google.dev/gemini-api/docs/pricing) at $0.75 and $3.75 gives $0.000318 for 294 / 26. [GPT-OSS 20B on Groq](https://console.groq.com/docs/models) at $0.17 and $0.36 gives $0.00011115 for 531 / 58 and $0.00011403 for 531 / 66. These are estimates for successful calls with usage metadata. Timed-out provider usage is unknown. No billing or infrastructure upgrade was enabled. Do not treat these estimates as an invoice.

**Local rerun on 23 December.** After the search correction at [2fb2ca8](https://github.com/sreeram110909/twiggy-genie/commit/2fb2ca8), all 258 tests passed in 41.74 seconds. All 69 agent and chat API tests passed again using one database connection in 16.49 seconds. This includes the original 189 tests. The Python example above also ran against local Uvicorn using a disposable login, reached the ₹272 receipt and returned `confirmation_declined`. The login prompt was supplied programmatically in that test.

### Northflank and GitHub evidence

These are observations from the restricted release `ded7d8d`. All timing samples include the path from the test Mac to London. An HTTPX client read SSE events as they arrived. It compared the completed state to an authenticated GET after each turn, then logged out and checked for 401. A separate synthetic evaluator used the public MCP server. All purchases were simulations.

| Check | What happened |
| --- | --- |
| CI and restart | [Branch](https://github.com/sreeram110909/twiggy-genie/actions/runs/51101045319) passed 255 tests in 50.68 s and [main](https://github.com/sreeram110909/twiggy-genie/actions/runs/51101969382) passed. After a Docker restart the client recovered a pending chat receipt and declined it. The independent MCP tests recovered an existing challenge, refusal and completed order. |
| Resource probe | The 0.1 CPU container with no extra swap used 114,032,640 bytes after loading the graph and 172,355,584 with both clients. The two 450-dish searches took 602 and 597 ms. Simultaneous login and chat took 2,404 and 1,011 ms. Peak 202,461,184 bytes. CI mocked network inference at the vendor SDK boundary. |
| Live service | Northflank showed one running pod, 1/1 passing, zero restarts. Public health returned 200. Missing bearer on `/mcp` and missing session on `/api/chat` each returned 401 once the rollout completed. |
| Live memory | The dashboard shell reported `memory.current` 240,365,568 bytes and `memory.peak` **256,000,000 bytes, equal to the cap**. There were 35 max events, zero OOM events and zero kills. A follow-up sample reported 183,799,808 anonymous bytes, 55,918,592 file bytes and 26,492,928 inactive file bytes. Python RSS was 207,376 KiB and peak RSS 226,240 KiB. The cgroup includes file cache and other processes. There is real memory pressure, even though the pod stayed healthy. |
| Database | Two established sockets to the configured PostgreSQL port in the pod. This is a point sample of connections. A separate local run of all 66 then-current chat tests with a single pool connection passed in 42.45 s. |
| Public MCP | Inspector CLI used a fresh evaluator bearer. Discovery returned eight typed contracts. The run viewed the cart, searched D2114, read R085, added the dish, verified the ₹272 preview, placed, tracked and cancelled the simulated order. No personal bearer was needed for this test. |
| Natural language | The first public event arrived in 411 ms. Gemini returned a temporary failure after 13,960 ms including cold initialization. Groq succeeded in 1,724 ms with 531 input and 104 output tokens. The full turn took 21,049 ms and 5,607 bytes. It used four MCP calls and showed ₹272. Estimated successful Groq call cost at the rates above was $0.00012771. |
| Follow-up decisions | A new login restored the pending receipt. Doubling hit the budget. The switch produced ₹228. Separate approval, tracking and cancellation succeeded. Those five turns took 4,902, 3,218, 1,433, 1,151 and 1,257 ms, using 4, 4, 1, 1 and 1 calls, with no model calls. The largest response in the sequence was 6,214 bytes. An exact duplicate approval returned 409. |
| High value | “Something nice” led to clarification with zero tool calls. Six D0001 cost ₹2,058. First approval returned a challenge. Refusal withdrew it. A new preview, first approval and distinct second approval placed one order. Exact replay returned 409. The order was cancelled. |
| Hinglish | The primary timed out. Groq succeeded in 813 ms with 533 / 96 tokens. The ₹272 preview, “do kar do”, budget block and “nahi, order mat karo” left the proposal dismissed. A separate fresh preview and “haan” placed the original basket. Duplicate returned 409. Cancellation succeeded. |
| Other login | An independent Hyderabad account received no live interpretation and no model usage. It could still add D0079, propose a milder alternative, accept the change without placement, and decline the new receipt. The test checked the spice level fell below 4. |
| Reconnect | A read-only dosa request used two tools and showed choices. Dismissal left the conversation idle. More than three hours later another authenticated GET recovered revision 22 in `IDLE`. The service returned 200 for health. This verifies state at two points in time. |

### Release verification on 23 December

Northflank showed [a0e13a7](https://github.com/sreeram110909/twiggy-genie/commit/a0e13a7) running on the existing free service, with one of one checks passing and zero restarts. This revision includes the spice search correction.

- The [branch run](https://github.com/sreeram110909/twiggy-genie/actions/runs/51148097707) passed 258 tests in 56.66 s. The [main run](https://github.com/sreeram110909/twiggy-genie/actions/runs/51148902083) passed 258 in 71.16 s. Both restart checks passed. The main CI probe peaked at 202,350,592 bytes under the 256,000,000-byte cap. The live memory figures above are a separate measurement.
- A live client held a ₹272 preview across the release interval. After 249.51 s the full saved conversation, including the receipt and decision, matched. “No” returned `confirmation_declined`. “Yes” then ran no tool. The client reached its scheduled read before the dashboard confirmation, so the test cannot identify which pod served that read. The Docker restart check explicitly stops and starts the container.
- After the dashboard confirmed the rollout, a fresh evaluator token passed discovery and all eight Inspector calls again, including tracking and cancelling the simulated order. A [separate runner](https://github.com/sreeram110909/twiggy-genie/actions/runs/51150024520) got HTTP 200 for health and 401 for unauthenticated MCP. Anonymous chat also returned 401.
- The first “show me a spicy dosa” search overlapped Inspector traffic. It streamed an event after 284 ms and returned `recoverable_error` at 30,492 ms with no completed tool event. The dashboard log viewer was inaccessible during diagnosis. The exact cause and provider usage for this attempt are unknown. A fresh authenticated GET showed revision 25 in `IDLE`, with no preview or unresolved operation.
- A deliberate new search took 13,477 ms and 3,833 bytes. Gemini timed out at 10,002 ms. Groq returned a validated intent in 1,581 ms with 519 input and 108 output tokens (estimated $0.00012711). Only `view_cart` and `search_restaurants` ran. All three choices were dosas rated at least 4/5 for spice. “No” returned to `IDLE` in 612 ms with no model or tool call. The saved state matched both completed turns. Logout blocked further reads.

To exercise the timeout without using provider quota, run `python -m pytest -q tests/test_agent_safety.py -k turn_deadline` against the disposable database. This test stalls the interpreter and shortens the deadline to two seconds for that test only. It checks release of the temporary MCP credential and conversation claim, unchanged empty basket, no order, duplicate rejection and a successful fresh cart read. It tests recovery without assuming the live timeout had the same cause.

After adding the deadline regression, all **259 tests** passed locally in 44.42 seconds with warnings treated as errors. All **70 agent and chat checks** passed again with a single pooled database connection in 18.10 seconds. Only tests and documentation changed after the verified release above.

### Problems, fixes and trade-offs

- [An early CI run](https://github.com/sreeram110909/twiggy-genie/actions/runs/51094124663) still asserted ten tables and revision 0002. Updated the inventory and kept the PostgreSQL version, TLS and schema checks. The [next run](https://github.com/sreeram110909/twiggy-genie/actions/runs/51094676921) passed 211 tests.
- The first memory probe with the integrated workflow reached 222,760,960 bytes after a separate password hash. Limited glibc allocator arenas and the threshold for returning large allocations, then measured a real concurrent login. This changed the workload too. It does not isolate the allocator's effect. No password hashing settings were weakened.
- Mixed approvals such as “yes, make it two” initially failed the edit case. Exact decisions now take a different route from edits. Conditional approvals withdraw the previous receipt. An interrupted interpretation cannot leave a newly tightened restriction unrecorded. A budget proposal merges the stronger basket and conversation safety restrictions. A changed option quantity needs a fresh quote.
- Google was slow or temporarily unavailable across multiple attempts. A long diagnostic succeeded, while the recorded public requests needed Groq. Genuine Groq responses also varied and a validation or request rejection could stop a turn. Keep deadlines finite. No silent provider switch on safety or malformed results. The successful long Gemini diagnostic does not establish reliable primary inference inside ten seconds.
- A live “show me a spicy dosa” search returned no matches. A diagnostic using a personal token found no match for literal `spicy dosa` and 12 options including D2114 for `dosa` with minimum spice 4. The token was revoked. Because raw model output was never logged, the original model field remains unknown. Two of three injected query variants failed before the fix. The router now removes a leading spice modifier when the numeric filter is present. All three variants passed against PostgreSQL. No dish ID is hardcoded into the search.
- The pre-migration count command called `connect()` on a context manager. Revision 0002 was visible, but the count was unavailable. After migration, entering the context manager correctly verified the table inventory. A before/after equality claim for all tables would be unsupported.

## Release and recovery

1. [Migration-only check](https://github.com/sreeram110909/twiggy-genie/actions/runs/51098546836) passed on `7bce382`. Promoted that revision while the old handlers still served requests. Used the existing Northflank dashboard shell only. No CLI sign-in, public database connection, new service, paid resource or production re-import.
2. Checked `python -m alembic current`, ran `python -m alembic upgrade head`, then checked `python -m alembic current` and `python -m alembic check`. Observed `0003 (head)` with no pending operations. Eleven application tables plus Alembic metadata were present, including 120 restaurants, 3,000 dishes and zero initial conversations. The ten prior tables were present.
3. For future releases, register the synthetic demo login first. Enter only the two provider keys, `GENIE_ENABLED=1` and `GENIE_DEMO_USERNAME` in the existing runtime settings. Preserve database and origin settings. The owner entered the four runtime values privately. Never store the login password on the service as an environment variable.
4. Promote a green branch commit. Check readiness, anonymous rejection, a new public Inspector token, a demo session, a restricted session and the current and peak cgroup counters. Use the dashboard after a rollout to check the active revision and restart count. The manual `gh workflow run ci.yml --ref main` also runs the public probe from a separate network.
5. Remove the demo setting to stop model calls or disable chat to preserve REST and MCP. For an application rollback use a previously healthy compatible build and keep the additive table. Never downgrade the live database to diagnose a model or network problem. Recover an uncertain order through the saved decision before requesting a new one.

## Known gaps

- The free service has little margin at peak. The tests cover short bursts and two tabs. They do not establish sustained capacity. Do not run imports or an extra copy of the application beside a warmed service. Recheck usage before adding workloads.
- The free quota and variable Gemini availability can extend response time. Abuse limits are single-process counters and reset with the worker. The synthetic-login restriction limits exposure. The vocabulary mask may miss sensitive combinations and discard legitimate names. Only synthetic inputs are appropriate.
- The language layer supports bounded edits and a limited set of explicit approvals. It cannot resolve every paraphrase, invent missing nutrition facts or recall a complete order history. A low-spice replacement is a lower catalogue spice rating. A “light” item has no verified calorie guarantee.
- One current conversation and one recent order reference per user. Reconnect returns current state and bounded summaries. A hard crash can delay another turn until the claim expires. Arbitrary new event IDs with new revisions are new inputs.
- No React interface, continuous order push, “my usual” history feature or official 40 plus 15 evaluation score was attempted. The interactive client belongs to a later phase.

## Five walkthrough questions

**1. Why use LangGraph for a short task?** Each node has one job. I can point to the exact decision that asked a question, proposed a switch or blocked payment. The graph ends while the diner thinks. A database row is sufficient to resume.

**2. Can a model or malicious menu approve an order?** The schema has no approval field. The model never receives catalogue descriptions or a bearer. Python requires a current decision and calls the authenticated service, which checks ownership, expiry, pricing and uniqueness again.

**3. Why use MCP inside one process?** I measured the public route and the in-process HTTP transport. The latter keeps initialization, discovery, authentication, schema validation and all eight tools while avoiding public network latency. Inspector independently exercises the public path.

**4. What if the network fails just after payment?** In this simulator the confirmation and write intent are persisted before dispatch. A reconnect reads state. A deliberate same-ID retry can recover the committed result. Uniqueness on the confirmation and source cart prevents a second order.

**5. How would you demonstrate reliability in two minutes?** Show the ₹272 basket, ask for two, explain the budget block and accept the ₹228 switch. Pause at the new receipt. Decline it and show that a later yes cannot buy anything. Then open the tests for a lost placement response, the second high-value approval and real provider fallback. Explain the observed memory cap and primary-model failures.
