# Twiggy Genie

India AI Open Round 2 · AI Engineer · Build

**Phase 2 is live.** FastAPI serves account and profile APIs and a Streamable
HTTP MCP server. Private PostgreSQL stores the official v1 catalogue and
separate identities for diners and evaluators. The only tool is currently
`ping`. Ordering, the eight commerce tools, the app UI and the agent are
later phases. There is no home page or end-to-end ordering score yet.

See the [architecture](ARCHITECTURE.md), [Phase 2 walkthrough and test evidence](docs/PHASE_2.md)
and [historical Phase 1 checks](docs/PHASE_1.md). Phase 1 shared credentials
have been retired.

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
  -d '{"diet":"veg","allergens":["peanut"],"city":"Pune","budget":500}' \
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
twiggy_inspect --method tools/list --strict
twiggy_inspect --method tools/call --tool-name ping
unset token
```

Check an object input with no declared fields, an object output requiring a
string `message`, `isError: false` and `structuredContent` of `{"message":"pong"}`.
Repeat the POST and Inspector calls to exercise a different user. The isolated
ownership check is in `tests/test_eval_token.py` and `tests/test_identity.py`.

## Registered users

Send JSON to the same origin. Browser writes, including signup and login,
require both `Origin` equal to `PUBLIC_ORIGIN` and `X-Twiggy-CSRF: 1`.
Keep the session cookie in the browser. Production sets `Secure`, `HttpOnly`,
`SameSite=Strict` and `Path=/` on `__Host-twiggy_session`. Only local HTTP
uses the non-Secure `twiggy_session` cookie.

| Method and path | Input and result |
| --- | --- |
| `POST /api/auth/signup` | Username, password, diet, allergens, budget and an `address` object. 201 created, 409 duplicate. |
| `POST /api/auth/login` | Username and password. 204 sets a fresh web session. |
| `GET /api/profile` | Signed-in user's preferences, addresses and version. Budget and coordinates are decimal strings on reads to preserve precision. |
| `PATCH /api/profile` | Send any of diet, allergens and numeric budget. Returns the current `profile_version`. |
| `POST /api/addresses` | Address fields and optional `is_default`. Returns the saved address and its ID with 201. |
| `PATCH /api/addresses/{address_id}` | Change address fields, or set `is_default` to true to switch. Include both numeric coordinates when changing cities. |
| `POST /api/auth/mcp-token` | Authenticated, empty body. 201 returns `token_id` and `token`. Save both privately. The raw token is returned once. |
| `DELETE /api/auth/mcp-token/{token_id}` | Revoke your own personal bearer. 204 on success and 404 if unavailable. |
| `POST /api/auth/logout` | 204 revokes the current web session and clears the cookie. Personal tokens stay independent until revoked or expired. |

Usernames use 3–64 letters from A–Z or a–z, digits, dots, underscores or
hyphens and are stored lowercase. Passwords require 15–128 characters.
A saved address looks like the following fictional example.

```json
{"label":"Home","address_text":"Example building","city":"Pune","latitude":18.52,"longitude":73.8}
```

## Local setup and checks

Use Python 3.11 and a **disposable PostgreSQL 18 database named `twiggy_test`**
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
python -m uvicorn interfaces.main:create_app --factory --no-access-log
```

Each seed run should report 120 restaurants and 3,000 dishes. The default test
fixture downloads and verifies the official ZIP in temporary storage. For an
already extracted local copy set `TWIGGY_DATASET` to the directory containing
the five data files and use `python -m persistence.seed --dataset "$TWIGGY_DATASET"`
in place of each download. This local option skips archive verification.
The supplied ZIP and data stay outside Git and Docker.

From another shell use `export PUBLIC_ORIGIN=http://127.0.0.1:8000` and run
the health, token and Inspector commands without resetting the public origin.
Stop Uvicorn with Ctrl+C. Clear sensitive variables with
`unset TEST_DATABASE_URL DATABASE_URL PGSSLROOTCERT token`.

Pushes and pull requests exercise migrations, PostgreSQL tests and the Docker
container. The manual `gh workflow run ci.yml --ref main` check tests public
readiness and missing-bearer rejection from GitHub without credentials.
See [deployment and recovery](docs/PHASE_2.md#deployment-and-recovery) for
the dashboard steps.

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
