# Phase 2 · Data and identity

22 December 2026 IST · [API instructions](../README.md) · [Architecture](../ARCHITECTURE.md) · [Tested service code](https://github.com/sreeram110909/twiggy-genie/commit/d08c0f8d86d5b06cc7f5d94f1b387efe71958a31)

## What was built and why

The previous shared test credential could prove a connection. A food ordering
system also needs to know who owns each preference and delivery address.
Phase 2 gives every registered diner and every evaluator request a separate
database identity. It imports the official catalogue while keeping its IDs
stable. PostgreSQL preserves both identity and catalogue across web restarts.

**Exit check met.** The live import ran twice. Both runs verified the exact
120 restaurant IDs and 3,000 dish IDs. Two identical evaluator requests
produced two distinct users, two default addresses and two token records.
A registered user's personal bearer also worked with Inspector.

The web process is still a single FastAPI application with embedded MCP.
This phase uses the interfaces, business logic and persistence layers. The
presentation and intelligence layers stay empty. The offline profile adapter
and tests sit outside the serving application. Only `ping` is exposed.
There are no carts, orders, model calls or new commerce tools in this phase.

## A walkthrough in one minute

1. Show the public `POST /api/eval/token` in the README. Send the same profile
   twice. Keep both secrets out of the screen recording.
2. Open `Identity.provision`. Each call inserts a fresh user, a default city
   estimate and an MCP token digest together. An error rolls back the group.
3. Follow `BearerAuth` to `Identity.resolve`. Each request gets its owner from
   the digest, scope, expiry and revocation checks. The query finishes before
   the tool starts. The client cannot assign its own user ID.
4. Show the real Inspector schema and `pong`. Then show the concurrent owner
   test. The two pongs alone could never tell you whether owners were mixed.
5. Point to the lock on the user row and the tests for simultaneous edits.
   This prepares later checkout code to detect changed preferences. End here
   before discussing any features still on the roadmap.

## How a request flows

```text
Evaluator POST /api/eval/token
  -> byte limit, exact JSON, validated profile, evaluator rate limit
  -> average 20 locations -> user + address + token digest in one transaction
  <- fresh raw bearer once

Browser signup -> Argon2id -> user + saved address
Browser login  -> read hash -> release connection -> verify -> new web cookie
  -> cookie lookup -> owner -> profile, addresses or personal token issuance
  -> logout revokes web session       DELETE revokes an owned personal token

MCP client -> /mcp -> one Bearer header -> database check -> release connection
  -> request principal -> SDK host and origin checks -> typed ping -> pong
```

On browser writes the API checks the exact configured origin and
`X-Twiggy-CSRF: 1`. A different site cannot submit an ordinary HTML form with
that custom header. The app grants no cross-origin browser access. The SDK
still accepts clients that omit Origin. A supplied MCP origin must match.
The API uses no-store responses. Request logs use a random reference,
route template or `other`, status and elapsed time. Validation failures list
known fields and omit submitted values.

## Files and responsibilities

| File | Responsibility |
| --- | --- |
| [interfaces/main.py](../interfaces/main.py) | Creates the shared pool and services, starts and closes MCP, mounts the routes, checks readiness and handles validation and database errors. |
| [interfaces/auth.py](../interfaces/auth.py) | Browser request checks, session cookie, signup, login, logout, personal issue/revoke and MCP bearer middleware. |
| [interfaces/mcp_server.py](../interfaces/mcp_server.py) | Validates the configured origin, sets SDK transport rules and requires a resolved principal in `ping`. The injected SDK context adds no client input. |
| [interfaces/evaluation.py](../interfaces/evaluation.py) | Exposes the exact public token contract with a separate issuance limit. |
| [interfaces/profiles.py](../interfaces/profiles.py) | Reads the signed-in profile, applies edits, and creates or changes owned addresses. |
| [interfaces/schemas.py](../interfaces/schemas.py) | Defines typed request and response models, allowed fields, coordinate bounds, normalization and conversion to paise. |
| [interfaces/limits.py](../interfaces/limits.py) | Counts actual streamed bytes, limits body read time, parses exact decimals, rejects duplicate fields and counts requests per minute. |
| [business_logic/identity.py](../business_logic/identity.py) | Hashes and checks passwords, creates accounts, estimates destinations and issues, resolves and revokes scoped credentials. |
| [business_logic/profiles.py](../business_logic/profiles.py) | Locks the owner, changes preferences or addresses and advances the version when needed. |
| [persistence/database.py](../persistence/database.py) | Validates configuration, forces verified TLS and creates runtime and maintenance engines. |
| [persistence/models.py](../persistence/models.py) | Five SQLAlchemy models, canonical values, database checks and indexes. |
| [alembic.ini](../alembic.ini), [env.py](../persistence/migrations/env.py), [script template](../persistence/migrations/script.py.mako), [0001](../persistence/migrations/versions/0001_identity_catalogue.py) | Configure Alembic, reuse connection settings, define the revision template and create or drop the five tables. |
| [persistence/seed.py](../persistence/seed.py) | Downloads and checks v1, compares CSV with JSON, validates values and imports one complete catalogue. |
| [Package markers](../business_logic/__init__.py) and [persistence package](../persistence/__init__.py) | Keep the layer imports explicit. |
| [evaluation/profiles.py](../evaluation/profiles.py) | Copies a sample profile and supplies only the missing budget. Expectations never enter the serving path. |
| [tests/conftest.py](../tests/conftest.py) | Sets up temporary data, the disposable database, app lifespan and HTTP client. |
| [test_database.py](../tests/test_database.py), [test_seed.py](../tests/test_seed.py) | Check the real schema, TLS, constraints, source parity, checksum rejection, exact IDs, import rollback, prices and sample fallback. |
| [test_phase_1.py](../tests/test_phase_1.py) | Keeps the routing, credential, expiry, origin and SDK contract regressions using database credentials. |
| [test_eval_token.py](../tests/test_eval_token.py), [test_identity.py](../tests/test_identity.py) | Exercise official profiles, exact amounts, owner isolation, expiry, revocation, throttling, simultaneous edits and connection pressure. |
| [requirements.txt](../requirements.txt), [.env.example](../.env.example) | Pin direct dependencies and list public configuration defaults without credentials. |
| [Dockerfile](../Dockerfile), [.dockerignore](../.dockerignore) | Package the non-root web app, migration and import code, and set the trusted CA path. Exclude archives, extracted data, tests and the harness. |
| [ci.yml](../.github/workflows/ci.yml) | Run PostgreSQL 18 with a temporary TLS certificate, exercise migrations, test the downloaded data and smoke test the constrained Docker image. The separate manual check uses no credentials. |
| [README](../README.md), [architecture](../ARCHITECTURE.md), this report | Current client instructions, AI usage log, phase status, design decisions and evidence. |

## Database and import decisions

Only five tables hold application data. Alembic's `alembic_version` records
the migration revision separately. PostgreSQL uses UUIDs for new identities,
addresses and credentials. The supplied restaurant and dish IDs remain text.

| Table | Relationships and safeguards |
| --- | --- |
| `users` | Unique lowercase login for registered accounts with a password hash. Evaluators have neither. Diet and allergen checks, non-negative bigint paise, positive version starting at 1. |
| `addresses` | Indexed user foreign key. Coordinate ranges and source checks distinguish saved addresses from estimates. A partial unique index allows at most one default per owner. Creation and switching maintain a default in application transactions. |
| `auth_tokens` | Indexed user foreign key, unique 64-character lowercase hex digest, checked `web` or `mcp` scope and timezone-aware expiry and revocation. |
| `restaurants` | `R001` through `R120` in v1. Index on city and open flag. Coordinates, rating and price band have constraints. Raw descriptions remain untrusted data. |
| `dishes` | `D0001` through `D3000` with indexed restaurant foreign key. Type, Jain flag, allergen labels, spice, rating, integer paise and prep time have checks. |

The [official ZIP](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip)
matched the supplied archive. The pinned SHA-256 is
`c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`.
The downloader reads at most 2,000,000 bytes and verifies the digest before
extraction. A changed archive needs review. CI uses temporary storage and
has no production database secret.

The importer compares every CSV record to JSON by ID, including booleans and
semicolon-separated allergen lists. It checks all expected IDs, 20 restaurants
per city, 25 dishes per restaurant, relationships, ranges and labels. The data
contains 430 zero-spice dishes despite the published 1–5 description. The
validated range is 0–5. Nine restaurants are closed. Their locations still
count toward a city estimate. Raw description text stays separate from facts
such as availability. No model consumes it here.

One transaction inserts or updates batches of 250 records by primary key.
The importer compares the stored ID sets with the validated source before
commit. Unexpected extra IDs cause a rollback. A rerun restores catalogue
values and preserves users. Updating existing rows costs writes even on an
unchanged import. There is no background importer or automatic startup migration.

## Identity, limits and trade-offs

- **Password work.** Argon2id uses 19 MiB, two passes and one lane. One worker
  thread at a time may hash or verify. Unknown usernames verify a dummy hash.
  This controls memory at the cost of queuing logins. See [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
- **Tokens.** Generate 32 random bytes, return a URL-safe value once and store
  its SHA-256 digest. Both scopes default to 86,400 seconds. Database time
  decides expiry on every request. A revocation affects subsequent requests.
  A database lookup costs latency but avoids a revocation cache. The old digest
  and expiry environment variables grant no access.
- **Browser protection.** The HTTPS session cookie has no Domain attribute,
  uses the `__Host-` prefix, and is Secure, HttpOnly and Strict. Plain HTTP
  is limited to local development. The explicit origin and header check follows
  the [OWASP guidance on custom request headers](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).
- **Profile safety.** A user row lock serializes edits to that owner's preferences
  and addresses. A changed diet, canonical allergen set, budget, active address
  or its destination bumps the version once. An identical update, label-only edit
  or inactive addition does not. Switching defaults clears the old flag first.
  A read holds a short shared lock for a consistent profile and address list.
  Other owners' address and token IDs return 404.
- **Money.** Read JSON decimals directly, validate at most two places and store
  integer paise. Reads expose budget and coordinates as decimal strings. Inputs
  require JSON numbers. The API requires `budget`. The sample adapter copies
  the profile and fills only an absent key. Unknown allergens are rejected.
  Case, spaces, hyphens and known variants such as `peanuts`, `tree nuts`,
  `eggs` and `soya` normalize to the supported labels.
- **Abuse limits.** One 60-second window allows 60 login attempts overall,
  eight per normalized account, 20 signups, 60 personal issues and 180 evaluator
  requests. Each cap is configurable. The global login check bounds the account
  counter map. These are in-memory, single-worker counters. They reset on restart
  and heavy traffic can consume the shared quota. Body size defaults to 65,536
  bytes, including chunked uploads, with a ten-second body read deadline.
- **Pool and readiness.** One process uses two pooled connections with zero
  overflow, five seconds for checkout, four seconds for connection and a
  five-second statement timeout. Each checkout checks the connection. The
  lookup session closes before password work or a second database operation.
  Import and Alembic use separate short-lived synchronous connections.
  `GET /health` has a two-second application deadline, checks three identity
  tables and both catalogue counts. A full count is affordable at this size.
  Readiness does not repeat full content validation. Database exceptions
  return a generic 503. Bad origin, missing database URI or invalid limits
  fail startup. A validly formatted but unreachable database fails readiness.

## Deployment and recovery

The existing Northflank Developer Sandbox in London runs one combined service
at 0.1 shared CPU and 256 MB. The free project included one unused add-on
slot. The selected private PostgreSQL 18 add-on was labeled Free, with
one primary, 0.2 shared CPU, 512 MB and 6 GB NVMe. Billing still reported
no accrued costs on refresh after the overnight run. The dashboard displayed the Free label and did
not show a separate INR quote. No paid plan, backup schedule,
extra job, public database endpoint or upgrade was enabled. Persistence is
independent of the web container. This does not establish disaster recovery.

1. On the development branch, run CI and review the migration. For first
   deployment the migration tools shipped in `0c31336` with the existing
   Phase 1 handlers still serving traffic.
2. In the dashboard, link the add-on's standard `POSTGRES_URI` to
   `DATABASE_URL` at runtime for this service only. Keep `PUBLIC_ORIGIN` at
   the exact public HTTPS origin. The service uses port 8000. Avoid printing
   the environment. The runtime secret group stays outside the repository.
3. Use the existing service's dashboard shell for the following migration and
   import commands. The current image sets the verified CA path. Never run
   `downgrade base` on the live database.

```sh
python -m alembic upgrade head
python -m alembic current
python -m persistence.seed --download
python -m persistence.seed --download
python -m alembic check
```

4. Promote the tested branch to `main`. The existing service builds the Docker
   image automatically. Wait for a single passing instance. Run the README
   health, token and Inspector checks. After database authentication worked,
   the old Phase 1 digest and expiry were removed and the service restarted.
   The original web session and personal and evaluator bearers survived.
5. On failure check the release, CA path, linked variable, migration revision
   and readiness. Keep the database private. Roll back only to a compatible
   tested database-authenticated image. The Phase 1 service depends on retired
   settings. Re-seeding restores the catalogue only. It cannot restore accounts.

### Issues encountered and what changed

| Observation | Attempt and outcome |
| --- | --- |
| A CLI login request carried wider team access than needed. | Sign-in completed while the dashboard-only decision was pending. The temporary local context was removed without using it for project operations. The dashboard showed session expiry controls but no verified server-side revocation. Migration, imports, verification and restart used the dashboard. No local database forward was needed. |
| The initial container connection failed certificate verification. | The bundled client using `system` failed. Explicitly setting `PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt` in the migration shell succeeded. The Dockerfile now sets that path. The [PostgreSQL verification mode](https://www.postgresql.org/docs/18/libpq-ssl.html) stayed `verify-full`. A deliberately wrong hostname failed in the disposable environment. |
| The official ZIP is excluded from Git. | Downloaded the supplied URL into temporary storage and pinned its verified digest. A corrupted download test fails before extraction. The local extracted-directory option still checks CSV/JSON parity and field values. |
| The samples omit budget in 39 profiles, and the official request includes it. | Added a harness-only default. Tested all 40 profiles, preserving ₹400 on intent 5. No public contract change. |
| The initial local stop/start recovery check stayed at 503. | The disposable server restarted on port 5432 after losing command-line options. Saved the TLS and port 55748 settings in the temporary local cluster and repeated the entire outage check. Recovery then succeeded with the same credentials. |
| One live concurrent call took 6.14 seconds. | Repeated the eight-call burst after restart. All eight passed again, with a 2.14-second maximum. The samples include client and network time. They do not establish a cause or latency guarantee. |
| Phase 1 required a DNS workaround on the development Mac. | The Phase 2 public runs used the operating system resolver. The independent GitHub runner also reached both public paths. |

## Run and test

Use the [local setup](../README.md#local-setup-and-checks) to activate Python
3.11, configure the private environment variables and migrate an isolated
`twiggy_test` PostgreSQL 18 database. The tests write to that database. They
do not need Northflank credentials. From the project root run the following.

```sh
python -m alembic current
python -m alembic check
python -m persistence.seed --download
python -m persistence.seed --download
python -m pytest -q -W error --tb=short
python -m pytest -q tests/test_eval_token.py -k same_profile
python -m pytest -q tests/test_identity.py -k 'concurrent_bearers or atomic_preference or one_connection'
```

Use [the public token example](../README.md#try-the-deployed-evaluator-contract)
and [Inspector commands](../README.md#verify-using-mcp-inspector) for the
remote check. A successful fresh POST returns only a token. Keep the code
that saves it in a shell variable. A second POST is a new account. To test a
personal token use the same Inspector function with the value issued by an
authenticated `POST /api/auth/mcp-token`. Revoke by its returned ID and try
discovery again. Do not put a bearer in the URL or save a live config in Git.

## Verified results

22 December 2026 IST. These results describe the tested service code at
`d08c0f8` and the additional regression coverage at `028cd07`. The branch
`phase-2-data-identity` contains the implementation history. The two focused
Pytest commands above passed four and three selected tests respectively.

| Check | Observed result |
| --- | --- |
| Local Python 3.11.15, real PostgreSQL 18.7 with TLS | 84 passed in 12.91 seconds with warnings treated as errors. Revision `0001 (head)`. Alembic reported no schema changes. |
| [Migration build](https://github.com/sreeram110909/twiggy-genie/actions/runs/50889019731) | 35 tests passed with the Phase 1 handlers. On the disposable database CI applied head twice, checked for drift, downgraded and upgraded again. |
| [Service branch CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/50891482104) and [main CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/50891763903) | Passed. The branch run reported 79 tests in 8.66 seconds. The Docker worker used 75.45 MiB at the sample point. |
| [Expanded PostgreSQL and Docker CI](https://github.com/sreeram110909/twiggy-genie/actions/runs/51025284413) | 84 passed in 10.05 seconds. Docker at 0.1 CPU and 256 MiB started, returned health, rejected missing credentials, issued an evaluator bearer, returned structured pong and logged clean shutdown. Snapshot 75.44 MiB. |
| Live dashboard migration | Revision 0001. Both runs printed `Verified 120 restaurants and 3000 dishes`. Alembic found no drift. The read-only check returned TLS 1.3, 120 and 3,000. |
| Catalogue correctness | Exact ID sets, foreign keys, prices, nine closures, zero-spice records and the original untrusted description checked. Interrupted imports rolled back and repeat imports preserved the test user. |
| Public provisioning | Identical Jain, Pune, peanut, ₹500 requests returned 200 with distinct bearers. A read-only join counted two rows, two distinct users, two distinct addresses and two distinct tokens for this test profile. Negative budget returned 422. |
| Ownership and expiry | Local tests checked all four diets, all 40 supplied profiles, per-request owners across eight concurrent MCP calls, web/MCP separation, expiry, revoked session replay, cross-owner address edits and revocation, and refusal of a configured legacy bearer. |
| Atomic changes | Concurrent budget, diet and allergy updates produced versions 2, 3 and 4. Two identical changes both returned version 5. Changing two defaults concurrently left exactly one default. |
| Money | Accepted ₹0, ₹0.01, one paise below, at and above ₹400, ₹500 and ₹2,000, ₹1,999, ₹2,001 and maximum bigint paise. Rejected negative, excess precision, overflow, non-finite, boolean, quoted, null and missing values. Verified catalogue combinations total ₹1,999, ₹2,000 and ₹2,001. Checkout approval is outside this phase. |
| Browser API over HTTPS | Signup 201, three successful logins 204, logout 204, profile budget change to ₹400.01 at version 2, personal issue 201 and revoke 204. Missing browser protection returned 403 and missing session with correct headers returned 401. |
| MCP Inspector 2.20.0 | Both evaluator bearers and a personal bearer discovered only `ping` with no declared input fields and one required string output. All three returned structured and text pong. Missing, wrong and revoked credentials failed with Inspector exit 3. |
| Public route regressions | Missing bearer on GET, POST and DELETE, wrong, legacy and revoked bearers returned 401. Extra slash and doubled path returned 404. Matching origin returned 200 and foreign origin 403. [GitHub's public check](https://github.com/sreeram110909/twiggy-genie/actions/runs/51025285531) recorded health 200 and missing bearer 401. |
| Persistence | After about 13 hours 8 minutes without traffic from the test client, the first personal Inspector call returned pong. The same web session, profile, two evaluator tokens and personal token worked after the gap and again on the replacement instance. The revoked bearer stayed rejected. Platform readiness probes could still run. |
| README | Ran both public shell blocks in zsh. Health returned ok, anonymous MCP returned 401, discovery included both schemas and the call returned pong with `isError` false. |

### Measurements and their limits

These are small manual snapshots and timed requests, with no new monitoring
service. Local timings used a separate Uvicorn process or a direct identity
call. HTTP timings include the client and transport. The live tests ran
against London. Local and cloud memory counters measure different things.

| Measurement | Result |
| --- | --- |
| Local token resolution, 100 warm calls using a monotonic timer | Median 0.96 ms and p95 1.50 ms. The pool had zero connections checked out after each call. |
| Local HTTP | Five login calls took 17.62–23.15 ms. For 30 warm authenticated pings the median was 2.68 ms and p95 was 3.20 ms. For 24 simultaneous pings all succeeded, median 34.20 ms and maximum 48.47 ms. |
| Local memory and PostgreSQL | Uvicorn RSS rose from 115,936 to 118,400 KiB. Sampling `pg_stat_activity` found at most two app connections during the burst and zero idle in transaction at the end. |
| One-connection test | Eight profile reads, eight personal token issues and eight MCP calls completed together. Holding the only connection made readiness return 503 within the three-second test bound. Releasing it restored 200. |
| Disposable database interruption | Stopping PostgreSQL yielded 503 on health, profile, evaluator and authenticated MCP within 3–6 ms on loopback. Restoring PostgreSQL restored the old session and bearer without restarting the web server. No live database was stopped. |
| Live container | Before running the read-only SQL client, cgroup `memory.current` was 142,123,008 bytes, `memory.peak` 185,454,592 and `memory.max` 256,000,000. The Python process reported 125,560 KiB RSS. The cgroup peak covers the pod's lifetime to that point. |
| Live PostgreSQL | Two app connections open and zero idle in transaction when sampled, excluding the measurement connection. This is a snapshot. A rolling deployment may briefly run two web instances. |
| Live HTTPS authentication | Signup 1,329.5 ms. Login times 425.9, 486.4 and 496.1 ms. The two evaluator requests took 279.1 and 212.7 ms. |
| Live HTTP ping | Ten warm calls had a median of 226.6 ms. Eight concurrent calls all passed, median 948.0 ms and maximum 6,142.5 ms. The repeat had a 238.0 ms warm median and eight successful concurrent calls, median 828.1 ms, maximum 2,135.7 ms. |

## Known gaps

- The anonymous evaluator creates real records. Expired or revoked rows and
  synthetic test accounts remain. There is no purge job, token-list endpoint,
  password recovery, browser UI or separate administrator interface.
- The standard linked database role ran both migrations and the service.
  Separate runtime and migration privileges were not verified. No backup,
  failover or recovery from loss of the add-on was tested.
- The per-process counters and memory measurements apply to this single-worker
  configuration. They cannot guarantee availability through January or the
  performance of later model, streaming or ordering workloads.
- The manual outage used a stopped local server. Network partitions and
  production database failure were not simulated. The 40 sample profiles
  exercised provisioning only. No end-to-end intent score is claimed.
- Validation rejects missing public budgets and unknown allergen labels. A
  client using the raw sample profiles must first apply the documented adapter.
  A future client must convert decimal strings from reads to JSON numbers on
  writes without losing paise.

## Five likely walkthrough questions

**1. How do you prove the two users are isolated if both calls say pong?**

Compare the two authenticated request principals with the database owners in
the concurrent test. Then try changing another user's address or revoking
their token. Both return 404. The live aggregate query separately confirmed
two owners and two default addresses.

**2. Why use two different kinds of credentials?**

The web cookie identifies a signed-in browser. An MCP client gets a separate
bearer with its own lifetime. A user can revoke one MCP credential while
staying signed in. Each entry point checks its own scope.

**3. How can a small pool avoid a deadlock?**

The lookup returns the two IDs and releases its connection before any handler
opens another session. Password verification runs after releasing the read
connection. The one-connection test exercises that sequence under contention.

**4. What stops two changes from overwriting one another?**

Every writer locks the same owner row before reading current preferences or
switching defaults. The next writer sees the committed values. A real change
increments the version once. The partial unique index protects the default.

**5. Why do you supply ₹500 in the harness and use integer paise?**

The public contract requires budget. Thirty-nine samples omit it, so the
adapter supplies a reproducible default only there. Decimal input and integer
storage preserve the difference between ₹1,999.99, ₹2,000 and ₹2,000.01.
