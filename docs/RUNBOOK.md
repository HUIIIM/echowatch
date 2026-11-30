# EchoWatch runbook

What to do, step by step, for each routine and emergency operation. Background and configuration
are in [operations.md](operations.md) and [configuration.md](configuration.md); this page is the
checklist. Two deployments exist:

| Deployment | What | Who operates it |
|---|---|---|
| Self-hosted install | Docker Compose or systemd + one SQLite file (`ECHOWATCH_DB_PATH`) | whoever installed it |
| Public demo `demo.vertciti.com` | Vercel project `echowatch`, sandbox mode, snapshot rebuilt daily | the repository owner (Jarvis); Claude sessions never deploy |

## 1. Deploy

**Self-hosted, Docker Compose**

```bash
git pull
docker compose build && docker compose up -d
docker compose ps                                  # STATUS shows (healthy) after ~30 s
curl -fsS http://127.0.0.1:8321/healthz            # {"status":"ok",...}
docker compose run --rm cli version                # the version you expect
```

**Self-hosted, systemd**

```bash
cd /srv/echowatch && git pull && .venv/bin/pip install -e ".[web,mcp]"
sudo systemctl restart echowatch && systemctl status echowatch
curl -fsS http://127.0.0.1:8321/healthz
```

**Demo (owner only):** merging to `main` deploys to production through Vercel's Git integration. Check
`https://demo.vertciti.com/healthz` returns 200 afterwards. A manual rebuild is the **Demo refresh**
workflow (Actions → Demo refresh → Run workflow) or Vercel Cron at 21:17 UTC daily. After a deploy:

- Wait 1–2 minutes for every instance to pick up the new build, then run the layout gate against the
  live site; it must report 0 problems:
  `python3 deploy/static/check_layout.py --url https://demo.vertciti.com --shots /tmp/shots`.
  A run in the first seconds after promotion can catch an instance serving the old CSS with the new
  HTML (a false failure); re-run before acting on it.
- Check that the `/healthz` `items` count did not drop sharply. A drop means the snapshot carry-over
  failed and the build started empty: look for `demo snapshot: no carry-over (...)` in the build log.

## 2. Roll back

Back up first (section 3) when the rollback crosses a database change: migrations are forward-only and
an older version may not read a newer schema.

- **Docker:** check out the previous release, rebuild, restart:
  `git checkout <previous tag or commit> && docker compose build && docker compose up -d`.
  With images from GHCR: set `image: ghcr.io/huiiim/echowatch:<previous tag>` and `docker compose up -d`.
- **systemd:** `git checkout <previous>` then the deploy steps above.
- **Demo (owner only):** Vercel dashboard → Deployments → the last good deployment → **Promote to
  Production** (Instant Rollback). Confirm `/healthz` is 200, then revert the bad merge on `main` (or fix
  forward) so the next nightly rebuild does not bring the bad commit back.
- If the database is the problem, restore the backup taken before the change (section 4).

## 3. Back up

```bash
echowatch backup --to backups/echowatch-$(date +%F).db    # online, consistent, integrity-checked
```

- Or download from **Settings → Backup & retention** (`/backup.db`, admins only).
- Schedule it nightly and keep 14 (cron recipe in [operations.md](operations.md#scheduling)).
- **Keep a copy off the machine** (another host, object storage). A backup on the same disk does not
  survive the disk.
- One file holds everything: mentions, subscriptions, triage, alert rules and logs, users, API token
  hashes, the session signing key and the audit log. Treat backups as secrets.

## 4. Restore

1. Stop the dashboard: `docker compose stop echowatch` (or `systemctl stop echowatch`).
2. Keep the current file aside: `mv data/echowatch.db data/echowatch.db.broken-$(date +%F)`, and remove
   any `echowatch.db-wal` / `echowatch.db-shm` next to it (they belong to the damaged file).
3. Copy the backup into place: `cp backups/echowatch-YYYY-MM-DD.db data/echowatch.db`
   (in Docker the file lives in `./data` on the host, owned by uid 10001: `chown 10001 data/echowatch.db`).
4. Start again and check: `/healthz` returns 200 with the item count you expect, and
   `echowatch --db data/echowatch.db stats` matches.
5. Everything after the backup is lost: re-run collection (`echowatch collect`) to refill mentions.

**Restore drill (quarterly).** Restore last night's backup into a scratch path and time it:

```bash
time (cp backups/echowatch-$(date +%F).db /tmp/drill.db && echowatch --db /tmp/drill.db stats)
```

Record the date, the duration (RTO) and the age of the newest backup (RPO) in the table below. A backup
that has never been restored is not known to be a backup.

| Date | Backup age (RPO) | Time to restore (RTO) | Result | By |
|---|---|---|---|---|
| 2026-11-03 | 0 (online backup taken during the drill; 24 h with the nightly cron) | **1.0 s** from copy to `/healthz` 200 | pass: 866 mentions / 4 subscriptions before and after; the drill's own subscription visible on `/subscriptions` | Claude session (#58), `main` at `b5d2bdf` |

Drill detail (2026-11-03): online backup while `echowatch serve` was running took 0.35 s, `integrity=ok`,
2,686,976 bytes; the live database was then overwritten with garbage (simulated corruption) and restored
with the steps above. At this size recovery time is dominated by noticing the failure and copying the
file. Re-run after any change to the schema or to `cmd_backup` as well as quarterly.

## 5. Rotate keys and secrets

Rotate on a schedule (yearly) and at once when one may have leaked or someone with access leaves.

| Secret | Where | How to rotate | Effect |
|---|---|---|---|
| Session signing key | `ECHOWATCH_SESSION_SECRET`, else a key generated into the workspace | Set `ECHOWATCH_SESSION_SECRET` to a new long random value and restart | Everyone signs in again; demo pseudonyms change |
| Shared password | `ECHOWATCH_PASSWORD` | Set a new value and restart | Old sessions from the shared login end once #66 is in; on a build without it, also rotate the session signing key (row above), or old shared cookies stay valid |
| A person's password | Settings → People, or `echowatch users set --email … --reset-password` | Set a new one | Ends that person's sign-ins |
| Personal API tokens | Settings → API tokens, or `echowatch tokens revoke --id N` / `tokens create --email … --name …` | Revoke, create, update the client | The old token stops at once |
| MCP HTTP token | `ECHOWATCH_MCP_TOKEN` (or `--token`) | New value, restart `echowatch-mcp --http`, update agent configs | Agents with the old token get 401 |
| LLM key | `ECHOWATCH_LLM_API_KEY` (and the GitHub secret of the same name for `llm-proof`) | Issue a new key at the provider, revoke the old one | None, if the new key works |
| SMTP password | `ECHOWATCH_SMTP_PASSWORD` | Change at the mail provider, set, restart | None |
| Alert webhooks and signing secrets | Each alert rule (Alerts page) | Regenerate the bot URL/secret in Slack/Feishu/DingTalk/WeCom, edit the rule, **Send test** | The old URL stops receiving |
| Demo deployment secrets (owner) | Vercel project: `CRON_SECRET`, `ECHOWATCH_SNAPSHOT_TOKEN`, `ECHOWATCH_DEPLOY_HOOK`; GitHub: `VERCEL_DEMO_DEPLOY_HOOK` | New random values (32+ chars) / a new Deploy Hook, then redeploy | The nightly refresh uses the new ones. Change `ECHOWATCH_SNAPSHOT_TOKEN` once for both build and runtime: if only one side changes, the next build cannot read the previous snapshot and starts empty |

## 6. Incidents

- **Dashboard down:** `curl -i /healthz`. 200 means the app is fine and the problem is in front of it
  (proxy, DNS, TLS). 503 or 500: read the logs (`docker compose logs --tail 200 echowatch` or
  `journalctl -u echowatch`). A corrupt database is a restore (section 4).
- **Demo down (owner):** Vercel → Logs for the production deployment. A redeploy gives the function a
  fresh `/tmp`. History: [#49](https://github.com/HUIIIM/echowatch/issues/49) (sandbox copies filled `/tmp`).
- **Disk full on a self-hosted install:** delete old backups first, then `echowatch prune --days N`
  (retention). SQLite reuses the freed pages; run `sqlite3 data/echowatch.db VACUUM` with the dashboard
  stopped if the file itself must shrink.
- **Credential leak:** rotate the secret (section 5), check **Settings → Audit log** for what it was
  used for, and file an issue labelled `P0`.
