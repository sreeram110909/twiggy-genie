# Phase 1 · Proving the MCP connection

**22 December 2026 · Remote Inspector verified.** The public service runs
on Northflank in London. It exposes [health](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/health)
and [authenticated MCP](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/mcp).
Inspector discovered and called a single diagnostic tool. Check the
[deployment evidence and DNS limitation](#public-deployment-results) before a demo.

## What was built and why

An MCP client can ask which tools exist, read their schemas and call a tool.
This phase gives the client one harmless tool, `ping`. It returns
`{"message":"pong"}`. That small response lets us check the network path,
authentication and tool contract before food ordering adds more ways to fail.

A **schema** describes the shape of a message. A **bearer token** is a secret
that grants access to whoever holds it. A **digest** is the value the server
computes from the token to check a match. The server only needs the digest.

## Files and responsibilities

| File | Job |
| --- | --- |
| [interfaces/main.py](../interfaces/main.py) | Creates FastAPI, runs the MCP session manager, serves health, registers the protected route and records request timing. |
| [interfaces/auth.py](../interfaces/auth.py) | Requires a token digest and expiry, checks each credential and rejects ambiguous Origin headers. |
| [interfaces/mcp_server.py](../interfaces/mcp_server.py) | Checks the configured origin, configures Streamable HTTP and defines `ping` and its response type. |
| [interfaces/__init__.py](../interfaces/__init__.py) | Marks the interface layer as a Python package. |
| [tests/test_phase_1.py](../tests/test_phase_1.py) | Tests startup, routes, authentication, host and origin validation, discovery and execution. |
| [requirements.txt](../requirements.txt) | Pins direct dependencies for the app and tests. |
| [.env.example](../.env.example) | Shows setting names and a loopback origin. Credential settings are blank. |
| [.gitignore](../.gitignore) | Excludes local configuration, key files, virtual environments, archives and the supplied dataset directory. |
| [.dockerignore](../.dockerignore) | Limits the build context to dependencies and the interface module. |
| [Dockerfile](../Dockerfile) | Packages the Python app and starts Uvicorn as an unprivileged user on the assigned port. |
| [.github/workflows/ci.yml](../.github/workflows/ci.yml) | Checks dependencies, runs Pytest, builds the image and exercises a running container. A separate manual job checks the live service. |
| [README.md](../README.md) | Reproducible setup, token generation, Inspector commands, current status and AI usage log. |
| [ARCHITECTURE.md](../ARCHITECTURE.md) | Original application design. The hosting choice was updated on 22 December. |
| [docs/PHASE_1.md](PHASE_1.md) | This walkthrough, evidence and remaining checks. |

Only Layer 2, `interfaces/`, contains application code. The local folders
`presentation/`, `intelligence/`, `business_logic/` and `persistence/` are
empty. Git does not track empty folders. No placeholder implementation is needed.

## Follow a request

```text
MCP Inspector
   | HTTPS
   v
Northflank public port -> container port 8000
   |
   v
Uvicorn -> FastAPI
             |-- GET /health ---------------------> 200 {"status":"ok"}
             |
             +-- /mcp -> BearerAuth --------------> 401 if token check fails
                            |
                            +-- Origin and Host --> 403 or 421 if invalid
                                     |
                                     v
                              Official MCP SDK
                                |-- tools/list --> ping schemas
                                +-- tools/call --> {"message":"pong"}
```

1. At startup, `create_app()` constructs the SDK HTTP app. This creates the
   session manager. FastAPI starts it before serving traffic and closes it
   during shutdown. Invalid or absent required settings stop startup.
2. The client initializes MCP. Each HTTP request to `/mcp`, including
   discovery and execution, passes through the same authentication wrapper.
3. The wrapper requires exactly one Authorization header. It checks the clock,
   token format and digest. Missing, incorrect and expired credentials get
   the same `401` response and a Bearer challenge.
4. The wrapper rejects a blank or repeated Origin. The SDK checks the Host and
   a supplied Origin against the configured address. A non-browser client
   may omit Origin.
5. The SDK reads the requested method. Discovery returns the contract. A call
   runs `ping()` and serializes the Pydantic result into structured and text
   content. No database or model is involved.

## Implementation decisions and trade-offs

- **One exact route.** FastAPI passes `/mcp` unchanged to the protected SDK
  application. Both routers see the same path. Automatic slash redirects
  and the unused OpenAPI endpoints are off. The public health response says
  only that the process is serving HTTP. It does not prove a token works.
- **Temporary credential.** The setup command generates 32 random bytes as
  43 URL-safe characters. Only the lowercase SHA-256 digest and an absolute
  UTC expiry reach the server. The check uses `hmac.compare_digest`. The
  high-entropy random token is distinct from a human password. Never use this
  method as password storage. The raw token stays with the operator.
- **Expiry.** The suggested lifetime is 86,400 seconds. The configured
  ten-digit Unix timestamp is checked on every request, including equality.
  An expired credential leaves health available and blocks MCP. Rotation
  requires changing the settings and restarting. A restart alone never
  extends access.
- **Origin.** Northflank needs an explicit `PUBLIC_ORIGIN`. The existing
  `RENDER_EXTERNAL_URL` fallback is unused. Use a bare HTTPS origin without a path,
  credentials, query, fragment or trailing slash. Only local loopback names
  may use HTTP. The server never derives its allowlist from the incoming Host.
- **Transport.** The pinned official Python SDK is `mcp==1.30.0`. The
  `stateless_http=True` setting avoids tying the diagnostic call to a
  stored transport session. `json_response=True` makes the small response
  easy to inspect over Streamable HTTP. This setting does not provide user
  accounts or durable state.
- **Typed contract.** The SDK infers an object with no declared fields from
  the zero-argument function. `PingResult` requires a string `message`.
  An empty property list makes no promise that every extra key is rejected.
- **Logs.** The app records a generated request reference, known route or
  `other`, status and elapsed milliseconds. It omits query strings, headers
  and bodies. Uvicorn's default access log is off in the documented commands
  and container. SDK logging is set to error level to reduce raw header logs.
- **Delivery.** The image copies only the pinned dependency list and Python
  files. The process runs as UID 10001. `exec` lets Uvicorn receive shutdown
  signals. It uses `PORT` or 8000. One dependency file keeps setup simple
  and includes Pytest in the image. Direct dependencies are pinned.
  Transitive packages and the Python 3.11 slim base can change between builds.
- **CI.** GitHub Actions uses read-only repository permissions and pinned
  checkout and Python setup actions. The container test generates its own
  short-lived token and passes only the digest and expiry to Docker. Its
  direct HTTP call complements the SDK and Inspector sessions. The approved
  manual check uses a fresh GitHub runner, no repository permissions and no
  app token. It checks the fixed public URL without following redirects.
  Keeping this separate lets us test the live deployment without making a
  pull request depend on the current host or sending it a credential.

## Problems encountered and fixes

| Observation | What changed and how it was checked |
| --- | --- |
| No Git repository existed and the dataset ZIP was in the working folder. | Added exclusions before staging files. Confirmed ignored paths with `git check-ignore` and reviewed the tracked file list. Created a new public repository using the GitHub CLI. |
| The system Node 24.12.0 was outside Inspector 2.20.0's declared runtime range. | Used Node 24.24.0 for Inspector, without replacing the system installation. Ran discovery and execution again with the README commands. |
| Starlette's TestClient warned that its HTTPX integration was deprecated. | Used HTTPX's ASGI transport with explicit app startup and shutdown. The suite passed with warnings treated as errors. |
| Inspector initially attempted interactive OAuth on a missing token. | Used `--stored-auth-only` and checked the raw HTTP status separately. Inspector reported `auth_required` and HTTP returned 401. |
| Docker was unavailable on the development Mac. | Built and exercised the container on the GitHub-hosted Linux runner. Local testing used Uvicorn. |
| [First CI run](https://github.com/sreeram110909/twiggy-genie/actions/runs/50862937501) built the image but the first health probe received a connection reset. | Allowed up to 15 one-second retries during startup. [The rerun](https://github.com/sreeram110909/twiggy-genie/actions/runs/50863175871) saw the initial reset, then passed health, authentication, the tool call and shutdown. |
| An authenticated request with a blank Origin or a valid Origin followed by an invalid second one returned 200. | Reproduced the failure in the host test. Added a guard before the SDK. Both cases now return 403. A client with no Origin still succeeds. |
| Northflank required account verification and the nearby regions required upgrades. | The owner handled verification. Used the existing free project in London and confirmed the service showed no accrued costs. |
| The Mac's default DNS reported that the public hostname did not exist. | Compared three public resolvers, used public DNS for the test processes and repeated the public checks on GitHub's network. The Mac's normal resolver still failed at the last check. |
| The existing local environment was created with uv, so `python -m pip check` could not find pip in it. | Ran `python3.11 -m pip --python .venv/bin/python check` from the repository root. It reported no broken requirements. `uv pip check --python .venv/bin/python` also confirmed 37 compatible packages. |
| The public responses could not show the forwarded scheme. The first client run during rollout reached the previous instance. | With approval, added two temporary yes/no values to the request log. Matched the instance and request times in Chrome, repeated the tests after readiness, then removed the values. The results are below. |

## How to run and verify

From the repository root, follow [the setup commands](../README.md#run-the-checks).
After installing dependencies, these commands run the automated checks.

```sh
source .venv/bin/activate
python -m pip check
python -m pytest -q -W error
```

Use [Start the local server](../README.md#start-the-local-server) and
[Verify using MCP Inspector](../README.md#verify-using-mcp-inspector) in
the same shell. The Inspector helper sends the configuration over standard
input. The two operations to show in the walkthrough are below.

```sh
twiggy_inspect --method tools/list --strict
twiggy_inspect --method tools/call --tool-name ping
```

For the deployed service, use the [public test instructions](../README.md#check-the-public-service).
An operator with GitHub Actions access can run the public check from a
second network without the test token. The first command starts a run.
The second lists the latest manual run and its status. Open its link in
GitHub Actions to see the two HTTP results.

```sh
gh workflow run ci.yml --ref main
gh run list --workflow ci.yml --event workflow_dispatch --limit 1
```

To repeat the restart test, choose **Restart** on the Northflank service,
wait for the replacement instance to show **1/1 passing** and run both
Inspector commands. Then leave the test client quiet for the measured
interval. Call the tool first so a manual health request cannot warm it up.

```sh
sleep 305
twiggy_inspect --method tools/call --tool-name ping
twiggy_inspect --method tools/list --strict
```

### Recorded results

Verified on 21 December 2026 IST against application revision
[9b8d1e9](https://github.com/sreeram110909/twiggy-genie/commit/9b8d1e9aafff4b1c0ad2f4ffa20299b335b2b8de).

| Check | Observed result |
| --- | --- |
| Clean copy of Git-tracked files, Python 3.11 | `pip check` reported no broken requirements. Pytest passed 16 cases. |
| Local regression suite with warnings as errors | 16 passed. |
| Missing origin, digest or expiry, one setting at a time | Each Uvicorn process stopped with exit code 1. No fallback credential was issued. |
| Routes | Health returned 200. Unauthenticated GET, POST and DELETE at `/mcp` returned 401. `/mcp/` and `/mcp/mcp` returned 404. |
| Origin and Host using a simulated Render environment | Allowed origin or no Origin returned 200. Wrong, blank and repeated origins returned 403. Wrong Host returned 421. |
| Python SDK client | Initialized, discovered only `ping`, asserted both schemas and received the expected structured object. |
| MCP Inspector CLI 2.20.0 over local HTTP | Strict discovery exited 0. Input was an object with zero declared properties. Output required `message` of type string. The call returned `{"message":"pong"}` with `isError: false`. |
| Inspector with no token, a different random token and an expired token | All three returned an authentication error with CLI exit code 3. Separate direct requests returned HTTP 401 for all three. |
| Local restart and short inactivity | After restart and 20 seconds idle, Inspector received `pong` again. Uvicorn logged completed shutdown. |
| [GitHub Actions](https://github.com/sreeram110909/twiggy-genie/actions/runs/50863360894) | Dependency checks, tests, image build, Docker health, missing-token rejection, authenticated call and clean shutdown passed. |
| Repository checks | Gitleaks 8.30.1 reported no findings across the six commits through this application revision. Neither dataset files nor archives were tracked. |

### Northflank hosting review

On 22 December the deployment target changed to **Northflank Developer
Sandbox**. The Python application and Dockerfile already accept the needed
settings. Both remain unchanged.

| Area | Finding and effect on Twiggy |
| --- | --- |
| Service capacity | [Sandbox pricing](https://northflank.com/pricing) advertises always-on compute, up to US$20 per month in included resources, two services, two jobs and one database. Phase 1 needs one combined service. |
| Project count | The pricing table lists two projects. The signed-in verification form says one free project, matching the [project setup guide](https://northflank.com/docs/v1/application/getting-started/create-a-project). Twiggy uses the existing Default project. |
| Region | The free team offered London and Council Bluffs. Both Singapore and Delhi required a paid upgrade. London was selected because it is closer to India. One remote health request took 0.90 seconds after restart. This sample includes network time and is not an agent benchmark. |
| Service resources | The free form selected one `nf-compute-10` instance with 0.1 shared vCPU, 256 MB RAM and 1 GB ephemeral storage. Autoscaling was unavailable. See the [compute catalog](https://northflank.com/docs/v1/application/billing/resource-plans-and-quotas). The form did not confirm database disk, retention, monthly build or egress allowances. |
| Billing | [Northflank requires a valid payment method](https://northflank.com/pricing) for verification. Its [card policy](https://northflank.com/docs/v1/application/billing/add-a-card) says paid services trigger charges and replacing the default card requires another method. Only the owner should handle verification. Use the free plan on Northflank Cloud. Do not enable metered billing, paid resources or an external cloud cluster. |
| Availability | [Northflank describes Sandbox as a test environment](https://northflank.com/docs/v1/application/billing/pricing-on-northflank). Always-on hosting alone cannot guarantee availability through 31 January 2027. Confirm the account remains active and monitor the live service during evaluation. |
| Later database | Northflank [supports PostgreSQL](https://northflank.com/docs/v1/application/databases-and-persistence/deploy-databases-on-northflank/deploy-postgresql-on-northflank). Confirm its Sandbox options, storage and retention in Phase 2. No database is needed or provisioned here. |

**Local verification on 22 December.** All 16 tests passed with warnings
treated as errors. An additional in-process check used a simulated HTTPS
origin in `PUBLIC_ORIGIN` without any Render setting. Health returned 200,
missing authentication 401, wrong Origin 403 and wrong Host 421. The official
Python client initialized, inspected both schemas and received `pong`. This
check used HTTPX's in-process transport. It did not exercise external DNS,
TLS, a Northflank proxy or a remote container.

### Public deployment results

The initial deployment used
[25c30bf](https://github.com/sreeram110909/twiggy-genie/commit/25c30bf6e1796275710e72a866fdbe4adc753526).
[GitHub Actions](https://github.com/sreeram110909/twiggy-genie/actions/runs/50873304319)
passed on that revision. All times below are on 22 December 2026, IST.

**Configuration.** After owner verification, the
[combined service](https://northflank.com/docs/v1/application/getting-started/build-and-deploy-your-code)
built the existing root Dockerfile on `main`. The dashboard showed Free,
one instance in London and no accrued service costs at inspection time.
The [public HTTP port](https://northflank.com/docs/v1/application/network/configure-ports)
maps to port 8000. Northflank handles TLS. The [readiness probe](https://northflank.com/docs/v1/application/observe/configure-health-checks)
uses `GET /health`. The [runtime settings](https://northflank.com/docs/v1/application/secure/inject-secrets)
are `PORT=8000`, the exact HTTPS `PUBLIC_ORIGIN`, the test token's SHA-256
digest and an expiry in UTC Unix seconds. No raw bearer was sent to the
configuration form. The diagnostic container used about 101 MB of 256 MB
in a dashboard snapshot. This does not estimate the later agent workload.

| Check | What happened |
| --- | --- |
| Expired credential, 00:44 | The initial runtime digest matched the test token and the configured expiry had already passed. HTTP returned 401. Inspector refused discovery with exit code 3. Health remained available. |
| Rotation, 00:45 | Updated the digest and absolute expiry together. Northflank replaced the instance. The 24-hour diagnostic credential expires on **23 December 2026 at 00:44:17 IST**. The previous token remained invalid. |
| Exact public routes | HTTP on `/health` returned 301 to the same host and path over HTTPS. HTTPS returned 200 and `{"status":"ok"}`. Requests to `/mcp` required no redirect. Both `/mcp/` and `/mcp/mcp` returned 404 on POST. |
| Authentication | GET, POST and DELETE without a token returned 401. A wrong random token and the expired token each returned 401 on POST. The server sent the Bearer challenge. Inspector returned `auth_required` and exit code 3 for all three discovery failures. |
| Remote Inspector, 00:46 | MCP Inspector CLI 2.20.0 on Node 24.24.0 completed strict discovery and execution with exit code 0. Only `ping` appeared. Its input was an object with no declared properties. Output required a string `message`. Structured and text results both held `{"message":"pong"}`, with `isError` false. |
| Host and Origin | The SDK accepted the exact public hostname. An authenticated request using the service origin returned 200. A different Origin returned 403. Inspector also worked with no Origin. TLS verification stayed enabled. |
| Explicit restart, 00:46:41 | Northflank recorded a separate restart after the credential rotation. The replacement pod passed readiness and the service returned to 1/1. At 00:48:16 the repeat route, authorization, discovery, call and Origin checks had passed on the replacement. |
| Inactivity, 00:48:16–00:53:21 | The test client waited 305 seconds. Northflank readiness probes stayed enabled. The first operation was an authenticated Inspector call, with no manual health warm-up. Both text and structured output returned `pong`. Repeat HTTP checks, discovery, a second call and both Origin checks passed by 00:53:37. |
| [Independent network check](https://github.com/sreeram110909/twiggy-genie/actions/runs/50879856593), 00:53:56 | The manually triggered job used GitHub's normal DNS and TLS validation. GET `/health` returned 200 and exactly `{"status":"ok"}`. POST `/mcp` without a bearer returned 401. This job does not test authenticated tool calls. |
| [Push checks](https://github.com/sreeram110909/twiggy-genie/actions/runs/50879856098) | The regular CI job passed on `95ef60f`, the workflow-only change. The local suite passed all 16 tests with warnings treated as errors. Gitleaks 8.30.1 found no leaks across the ten commits through this revision. The tracked history contained no dataset archives. |
| Redeployment, 00:57:50 | Chrome showed `95ef60f` deployed with 1/1 passing. Remote Inspector again rejected all three invalid cases, verified both schemas and returned `pong` with the valid token. Health, route and Origin checks also passed. |
| Forwarding, 01:01:17–01:01:38 | On [the temporary diagnostic revision](https://github.com/sreeram110909/twiggy-genie/commit/1adaf0abf00ced23bc630e6693c03606297f7e35), all 20 public requests logged `forwarded_https=True` and `app_https=False`. These included the public health check, accepted and rejected MCP requests and both 404s. The internal readiness request showed both flags false. [CI passed](https://github.com/sreeram110909/twiggy-genie/actions/runs/50880902312) and the full remote suite passed. |
| Diagnostic removal | [Removed both flags](https://github.com/sreeram110909/twiggy-genie/commit/427e51e). A Git comparison with `25c30bf` showed identical application code, Dockerfile, dependencies and tests. All 16 local tests passed again with warnings treated as errors. |

**What the two flags meant.** The first checked for one
`X-Forwarded-Proto` header equal to `https`. The second checked whether
FastAPI saw HTTPS on its own connection. A local check covered three
combinations and confirmed the test bearer and raw test header were absent
from the captured log. No public debugging route was added.

[Northflank terminates public TLS at the edge](https://northflank.com/docs/v1/application/network/networking-on-northflank).
The service received the original HTTPS scheme in the header and saw HTTP
on the internal connection. [Uvicorn restricts proxy trust](https://uvicorn.dev/settings/#http)
by default. The allowlist here comes from the configured HTTPS origin.
Phase 1 does not generate redirects or cookies from the internal scheme.
We kept the existing proxy trust settings. Trusting every sender would
also affect how the server interprets client addresses.

**DNS troubleshooting.** The development Mac's default resolver returned
`NXDOMAIN` for the generated hostname. Chrome on that network also failed
to find it. Cloudflare, Google and Quad9 returned the same public address.
For the remote run, curl used that lookup for this hostname only. Inspector
used a process-local Node DNS lookup for the same host. Both clients used
the public HTTPS URL, retained certificate validation and reached Northflank.
No machine-wide DNS settings changed. The failure occurred before TLS and
before the application could return an HTTP status.

To reproduce a lookup problem, compare these two answers and try the normal
[public checks](../README.md#check-the-public-service) on another network.
Do not paste a bearer into a command line or share the test credential.

```sh
host=p01--twiggy-genie--p6hrmf4qrp8z.code.run
dig "$host" A
dig @1.1.1.1 "$host" A
ip=$(dig @1.1.1.1 +short "$host" A | tail -1)
curl -fsS --max-time 20 --resolve "$host:443:$ip" "https://$host/health"
```

## Known gaps

FastAPI sees the internal HTTP connection. Recheck proxy trust before using
the request scheme to construct absolute URLs or set cookies. On this
Mac, Chrome still failed to resolve the public URL. Five minutes of client
inactivity does not establish long-term uptime or exclude unrelated traffic.
Availability through 31 January 2027 still needs ongoing checks.
One temporary credential cannot demonstrate per-user isolation.
User accounts, PostgreSQL and `POST /api/eval/token` belong to Phase 2.
Phase 4 removes `ping` and exposes the eight commerce tools.

## Five likely walkthrough questions

**1. Why start with a tool that just says pong?**

It lets me prove routing, authentication, discovery and execution independently.
If the client fails before it lists tools, I can investigate the connection
without debugging a cart, database or model.

**2. Why put the bearer check around the SDK app?**

The SDK handles its own requests. A dependency on a separate FastAPI route
would leave the SDK outside that check. Here the wrapper runs before the SDK
can process initialization, discovery or execution.

**3. What happens if the token expires after initialization?**

The next request fails with 401. I check the absolute expiry on every request.
The test succeeds once, advances the clock to the exact expiry and repeats
the same request to demonstrate the rejection.

**4. How do you know the tool is typed and works outside Python?**

Inspector runs as a separate Node process. It called the public HTTPS
endpoint, displayed both schemas and returned the structured string field.
I can demonstrate that with `tools/list` followed by `tools/call`.

**5. What actually failed, and how did you fix it?**

The first Docker probe hit a connection reset before the application was
ready. I added a bounded retry only for readiness. The next run recorded
the same initial reset, reached health one second later, called the protected
tool and shut down cleanly. Incorrect credentials still fail immediately.
