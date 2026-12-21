# Twiggy Genie

India AI Open Round 2 · AI Engineer · Build

Phase 1 establishes an authenticated Streamable HTTP connection to a temporary
diagnostic MCP tool. The food ordering features are planned in later phases.
See [the architecture and release checks](ARCHITECTURE.md).

## Phase 1 status

The [health endpoint](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/health)
and [MCP endpoint](https://p01--twiggy-genie--p6hrmf4qrp8z.code.run/mcp)
are deployed on the Northflank free plan in London. Use Streamable HTTP
with a bearer token. Only the temporary `ping` tool is available. A plain
browser request to `/mcp` should receive HTTP 401. There is no home page yet.

Remote Inspector verified both schemas and received `pong` after restart
and after 305 seconds without test traffic. The development Mac needed
public DNS. A [GitHub-hosted runner](https://github.com/sreeram110909/twiggy-genie/actions/runs/50879856593)
reached the service with its normal resolver. See the [walkthrough and
recorded results](docs/PHASE_1.md#public-deployment-results).

## Check the public service

The following commands require no credentials. Expect HTTP 200 and
`{"status":"ok"}` on `/health`, then HTTP 401 on `/mcp`.

```sh
export PUBLIC_ORIGIN=https://p01--twiggy-genie--p6hrmf4qrp8z.code.run
curl -sS -i "$PUBLIC_ORIGIN/health"
curl -sS -i -X POST "$PUBLIC_ORIGIN/mcp"
```

With repository write access and an authenticated GitHub CLI, run the same
checks from GitHub's network using `gh workflow run ci.yml --ref main`.
The manual job uses no application credentials. It checks the live URL.
Pushes and pull requests run the Python tests and local container checks.

For an authenticated walkthrough, keep the public origin and use the current
operator-issued credential. In zsh, enter it privately with
`read -rs 'token?Temporary bearer token: '`. Then go straight to
[the Inspector commands](#verify-using-mcp-inspector). Skip the local server
start and stop steps. Run `unset token PUBLIC_ORIGIN` when finished.

The public service accepts only its configured credential until expiry.
Generating a local token does not update the running service. To rotate,
the operator generates a new token as shown below, updates only its digest
and expiry in Northflank runtime settings and restarts the service. Keep
the public HTTPS origin unchanged. Phase 1 has no public token issuer.

## Run the checks

Use Python 3.11 from the repository root. These commands are for macOS with
zsh. Pytest generates a fresh credential for each test. You do not need a
database, a dataset, an LLM key or a running server.

```sh
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python -m pytest -q
```

## Start the local server

Use one terminal for the following steps. Keep shell tracing off. The variable
`token` stays in this shell. Only its digest and expiry go to the server.
[.env.example](.env.example) lists the settings. The app reads its environment
directly and does not load a file.

```sh
export PUBLIC_ORIGIN=http://127.0.0.1:8000
token=$(python -c 'import secrets; print(secrets.token_urlsafe(32))')
export MCP_TOKEN_SHA256=$(printf '%s' "$token" | shasum -a 256 | cut -d' ' -f1)
export MCP_TOKEN_EXPIRES_AT=$(($(date +%s) + 86400))
python -m uvicorn interfaces.main:create_app --factory --no-access-log &
server_pid=$!
```

Wait for `Application startup complete`. Check health and missing credentials.

```sh
curl -fsS "$PUBLIC_ORIGIN/health"
curl -s -o /dev/null -w '%{http_code}\n' -X POST "$PUBLIC_ORIGIN/mcp"
```

Expect `{"status":"ok"}` and HTTP `401`. The launch command uses a 24-hour
expiry in UTC Unix seconds. Generate a new token and restart with the new
digest and expiry to rotate it. Avoid sharing any terminal output that
contains credentials.

## Verify using MCP Inspector

Use npm with Node.js. The command selects Node 24.24.0 and MCP Inspector 2.20.0
for this run. Inspector reads its configuration from standard input. The raw
credential stays out of the command arguments and repository.

```sh
twiggy_inspect() {
  printf '{"mcpServers":{"twiggy":{"type":"http","url":"%s/mcp","headers":{"Authorization":"Bearer %s"}}}}\n' "$PUBLIC_ORIGIN" "$token" |
    npx --yes --package=node@24.24.0 --package=@modelcontextprotocol/inspector@2.20.0 \
      mcp-inspector --cli --config /dev/stdin --server twiggy --stored-auth-only "$@"
}
twiggy_inspect --method tools/list --strict
twiggy_inspect --method tools/call --tool-name ping
```

Look for one tool named `ping`. The input schema is an object with no declared
properties. The output schema requires a string named `message`. The call
should return `{"message":"pong"}` in `structuredContent` with `isError` false.

Check a wrong token in a subshell. Inspector should exit with an authentication
error. Only stop a server that you started locally.

```sh
(token=$(python -c 'import secrets; print(secrets.token_urlsafe(32))'); twiggy_inspect --method tools/list)
if [ -n "${server_pid:-}" ]; then kill "$server_pid"; fi
unset token MCP_TOKEN_SHA256 MCP_TOKEN_EXPIRES_AT PUBLIC_ORIGIN server_pid
```

## Run with Docker

For a local Docker run, prepare the same three exported variables and token
above. Leave port 8000 free. Run the container in place of the Uvicorn command.

```sh
docker build -t twiggy-genie .
docker run --rm -d --name twiggy -p 127.0.0.1:8000:10000 \
  -e PORT=10000 -e PUBLIC_ORIGIN -e MCP_TOKEN_SHA256 -e MCP_TOKEN_EXPIRES_AT twiggy-genie
```

Run the same health and Inspector checks. Stop with `docker stop twiggy`.
See [the deployment checks](docs/PHASE_1.md#public-deployment-results) for Northflank Developer Sandbox.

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
