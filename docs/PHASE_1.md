# Phase 1 · Proving the MCP connection

**21 December 2026 · In progress.** The local server and GitHub Actions
container checks passed. The public HTTPS checks in section 12 of
[the architecture](../ARCHITECTURE.md#phase-1-mcp-deployment-gate) are still open.
There is no verified live endpoint yet.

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
| [.github/workflows/ci.yml](../.github/workflows/ci.yml) | Checks dependencies, runs Pytest, builds the image and exercises a running container. |
| [README.md](../README.md) | Reproducible setup, token generation, Inspector commands, current status and AI usage log. |
| [ARCHITECTURE.md](../ARCHITECTURE.md) | Original design, committed unchanged. |
| [docs/PHASE_1.md](PHASE_1.md) | This walkthrough, evidence and remaining checks. |

Only Layer 2, `interfaces/`, contains application code. The local folders
`presentation/`, `intelligence/`, `business_logic/` and `persistence/` are
empty. Git does not track empty folders. No placeholder implementation is needed.

## Follow a request

```text
MCP Inspector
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
- **Origin.** `PUBLIC_ORIGIN` takes precedence. If it is absent the app uses
  Render's `RENDER_EXTERNAL_URL`. Use a bare HTTPS origin without a path,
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
  direct HTTP call complements the SDK and Inspector sessions.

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

### Public deployment checklist

**Pending separate spending approval.** The following are steps to perform.
No Render resources have been created for this phase.

1. Confirm the [current compute plan](https://render.com/docs/compute-plans)
   and billing. Select a single web service in Singapore if available.
   Use the 0.5 CPU, 512 MB plan, formerly Starter. Leave databases and other
   paid resources out of Phase 1.
2. Connect the public GitHub repo to Render. Select the tested `main`
   revision, Docker runtime, root Dockerfile and `/health` health path.
   Keep the image's start command and Render's assigned port.
3. Generate a fresh token with the README commands in a private shell.
   Put only the digest and absolute expiry in the corresponding Render
   environment settings. Leave `PUBLIC_ORIGIN` unset so the app uses
   [Render's external URL](https://render.com/docs/default-environment-variables).
   Never send the raw value to the dashboard, source control or a chat.
4. In the Inspector shell set `PUBLIC_ORIGIN` to the actual HTTPS origin
   without a trailing slash. Keep the matching token in that shell. Verify
   health, hostname and forwarded HTTPS scheme on the deployed service.
   Repeat the README discovery, call and wrong-token commands against the
   exact public `/mcp` path. Check responses without following redirects.
5. Confirm missing and expired credentials fail remotely. Use a controlled
   short expiry and rotate back to a fresh 24-hour credential. Repeat
   discovery and execution after a restart and after inactivity. Record the
   revision, interval, public URL and sanitized outcomes before closing Phase 1.

## Known gaps

Public HTTPS, Render proxy behavior, remote Inspector access, restart and
inactivity still require verification. The loopback test and CI container do
not settle these checks. A single temporary credential cannot demonstrate
per-user isolation. User accounts, PostgreSQL and `POST /api/eval/token`
belong to Phase 2. Phase 4 removes `ping` and exposes the eight commerce tools.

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

Inspector runs as a separate Node process. It queried the running Uvicorn
server, displayed both schemas and returned the structured string field.
I can demonstrate that with `tools/list` followed by `tools/call`.

**5. What actually failed, and how did you fix it?**

The first Docker probe hit a connection reset before the application was
ready. I added a bounded retry only for readiness. The next run recorded
the same initial reset, reached health one second later, called the protected
tool and shut down cleanly. Incorrect credentials still fail immediately.
