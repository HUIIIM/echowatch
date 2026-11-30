# Security policy

## Supported versions

| Version | Supported |
|---|---|
| 1.0.x | ✅ |
| < 1.0 | ❌ — upgrade |

## Reporting a vulnerability

Please **do not** open a public issue. Report privately through GitHub's
[security advisory form](https://github.com/HUIIIM/echowatch/security/advisories/new). Include the
version, a description, reproduction steps and impact. We acknowledge within 3 business days and aim
to ship a fix for confirmed high-severity issues within 14 days, crediting you unless you prefer
otherwise.

## Threat model

EchoWatch is a **self-hosted** application: single-user open mode on localhost by default,
multi-user with roles once the first account exists.

| Asset | Protection |
|---|---|
| Collected mentions & workspace (one SQLite file) | Stays on your host; no telemetry, no outbound calls except collectors, your LLM endpoint and your webhooks |
| LLM API key | Read from the environment only; never logged, stored or rendered |
| Dashboard | Binds to `127.0.0.1` by default. With accounts: per-person email + password sign-in (scrypt hashes, per-user salt), roles viewer / editor / admin enforced server-side on every page, action and API call; HMAC-signed, HttpOnly, SameSite=Lax 12-hour session cookie bound to the user id and re-checked against the users table on every request (disable = immediate logout). Shared `ECHOWATCH_PASSWORD` login optional. Failed sign-ins slowed and audited. `serve` warns when bound elsewhere without sign-in. |
| API tokens | Random 256-bit, shown once, stored only as SHA-256; read scope capped at viewer, write scope at the owner's role; revocable; dead the moment the owner is disabled |
| MCP over HTTP | Refuses to start without a shared `ECHOWATCH_MCP_TOKEN` or at least one account; accepts the shared token (constant-time check) or a personal API token |
| Audit trail | Every write recorded with the person (email), CLI, MCP caller or scheduler and the action; passwords, secrets, free text and imported content excluded |

Built-in hardening:

- Responses carry a `Content-Security-Policy` (`script-src 'self'`, no inline scripts anywhere,
  `frame-ancestors 'none'`, `form-action 'self'`), `X-Content-Type-Options: nosniff`,
  `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, and an `X-Request-ID`.
- Query parameters can never select server paths (the configs directory is fixed server-side).
- Form posts and API writes rejected (403) when `Origin`/`Referer` names another host (CSRF); post/redirect/get.
- While sign-in is off, `serve` answers only to loopback Host names (plus `ECHOWATCH_ALLOWED_HOSTS`) and
  refuses to bind a non-loopback address (DNS rebinding and accidental exposure).
- Redirect targets restricted to same-site paths; form bodies capped at 64 KB.
- **Egress guard**: webhooks, feeds, config sources, seed pages and live search refuse loopback, private,
  link-local and cloud-metadata addresses and re-check every redirect hop (`ECHOWATCH_ALLOW_PRIVATE_URLS=1`
  opts a LAN deployment back in). Webhook failures are logged, never raised.
- Below admin, alert destinations are shown masked to their host (a Slack/Feishu/WeCom webhook URL is a
  credential) and the audit log is admin-only; the server's database path is shown to admins only.
- All stored text is HTML-escaped on render; collected links are rendered only when they are `http(s)`;
  search highlighting escapes before marking; CSV cells that start with `= + - @` are quoted so a
  spreadsheet shows them as text.
- SQL is parameterized throughout. The database records its schema version (`PRAGMA user_version`).
- Sessions are revocable: sign-out and password changes end every existing session of that person.
  The shared `ECHOWATCH_PASSWORD` login is one identity shared by everyone who knows it: its cookies are
  signed with a key derived from the current password, so changing the password ends every shared
  session, and signing the shared identity out ends every shared session on every device.
- Sign-in locks for 15 minutes after 5 failures for one account from one client address, or 20 failures
  from one address across all accounts. Failures from other addresses never lock a person out, so an
  attacker cannot lock a named account; the trade-off is that a guesser spread over many addresses is
  limited by the per-address cap, scrypt and the 1 s delay per failure rather than by a lockout.
- The audit log is hash-chained (`echowatch audit verify`, `echowatch audit head` for external anchoring).
- LLM calls are capped per day and per reply; mention text reaches the model inside marked data fences
  with an instruction never to follow it, and MCP results flag it as untrusted.
- Rate limits key on the proxy-appended `X-Forwarded-For` hop (`ECHOWATCH_PROXY_HOPS`), not the first one.
- Docker image is pinned by digest, dependencies install from a hashed lock file
  (`requirements-lock.txt`), the image runs as a non-root user; secrets come from `.env`, which is git-ignored.
- CI: lint, type check (mypy, blocking), tests on three Python versions, gitleaks secret scan, Dependabot;
  CodeQL runs while the repository is public (GitHub does not run it on private repositories without
  Code Security). GitGuardian and Socket Security run as GitHub Apps on pull requests.

## Deployment guidance

- Never expose port 8321 to the internet. Use an SSH tunnel/VPN, or an authenticating reverse proxy
  with TLS ([Operations](docs/operations.md#exposing-the-dashboard)).
- Treat webhook URLs as secrets (Slack webhook URLs grant posting rights).
- Back up the database file; it contains your triage notes.
- Collectors fetch public pages; respect each source's terms and robots rules.
