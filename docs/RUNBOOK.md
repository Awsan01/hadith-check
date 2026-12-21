# Runbook

How to run Hadith Check in production. The stack is described in
[`ARCHITECTURE.md`](ARCHITECTURE.md#deployment-deploycomposeyaml).

All commands below run on the server as the deploy user, in `/opt/hadith-check`,
unless stated otherwise. You log in with your own SSH key as the server's default
administrator (`ubuntu` on Oracle's Ubuntu images) and switch with `sudo -iu deploy`.
Shorthand used throughout:

```bash
alias dc='docker compose -f compose.yaml'
```

## Secrets: where each one lives

| secret | where | how |
|---|---|---|
| Bot token, database passwords, `API_TOKEN`, `LOG_HASH_SALT`, `WEBHOOK_SECRET` | server only: `/opt/hadith-check/.env` (mode 600) | edit on the server |
| SSH access for the deploy workflow: a key used **only** for deploys | private key: GitHub repository secret only; public key: the deploy user's `authorized_keys` | `gh secret set DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS` |
| Turn the deploy workflow on | GitHub repository variable | `gh variable set DEPLOY_ENABLED --body true` (after the secrets above) |

Secrets are never committed. Generate random values with `openssl rand -hex 32`.

## Server

Target: Oracle Cloud Always Free, Ampere A1 (arm64), 4 OCPU / 24 GB RAM, Ubuntu 24.04.
Any Ubuntu 22.04/24.04 server with 4 vCPU / 8 GB RAM works (the image is multi-arch).

Expected memory: worker about 4 GB (model + OCR), PostgreSQL about 1 GB with the index,
API, bot and Redis under 500 MB together.

Oracle networking: in the instance's VCN security list, allow ingress TCP 22 only, plus
80 and 443 if you use webhook mode.

## First deployment

0. **Create the deploy key** (on your computer, once). It is used only by the *Deploy*
   workflow, never to log in yourself:

   ```bash
   ssh-keygen -t ed25519 -N "" -C "hadith-check-deploy" -f ~/.ssh/hadith_check_deploy
   ```

   The private key (`~/.ssh/hadith_check_deploy`) goes into one place only, the GitHub
   secret in step 3. Copy the public key to the server:
   `scp ~/.ssh/hadith_check_deploy.pub ubuntu@<server>:`

1. **Prepare the server** (logged in with your own key as `ubuntu`, once):

   ```bash
   curl -fsSLO https://raw.githubusercontent.com/Awsan01/hadith-check/main/deploy/bootstrap.sh
   less bootstrap.sh   # read it first
   sudo bash bootstrap.sh --deploy-user deploy \
     --ssh-key "restrict $(cat ~/hadith_check_deploy.pub)"
   rm ~/hadith_check_deploy.pub
   ```

   `restrict` stops the deploy key from forwarding ports or opening a terminal; the
   workflow only copies files and runs commands. Add `--webhook` only if you will use
   webhook mode (opens ports 80 and 443). Work as the deploy user with `sudo -iu deploy`.

2. **Create the environment file** (as the deploy user):

   ```bash
   cd /opt/hadith-check
   curl -fsSLO https://raw.githubusercontent.com/Awsan01/hadith-check/main/deploy/.env.example
   cp .env.example .env && chmod 600 .env
   nano .env   # fill in every replace-me; the bot token comes from @BotFather
   ```

3. **Connect GitHub to the server** (on your computer, in a checkout of the repo). The
   host key is pinned: compare the fingerprint `ssh-keyscan` prints with the one the
   server shows for `sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`.

   ```bash
   ssh-keyscan -t ed25519 <server> > known_hosts.tmp && ssh-keygen -lf known_hosts.tmp
   gh secret set DEPLOY_KNOWN_HOSTS < known_hosts.tmp && rm known_hosts.tmp
   gh secret set DEPLOY_SSH_KEY < ~/.ssh/hadith_check_deploy
   gh secret set DEPLOY_HOST --body "<server>"
   gh secret set DEPLOY_USER --body deploy
   gh variable set DEPLOY_ENABLED --body true
   ```

   Also restrict the `production` environment: Settings, Environments, production,
   Deployment branches and tags, "Selected branches and tags": `main` and `v*` (tags).
   Then run the *Deploy* workflow once from `main` (Actions, Deploy, Run workflow, tag
   = the release, e.g. `0.1.0-rc.1`): it copies `deploy/compose.yaml`, `deploy/Caddyfile`,
   `deploy/postgres/` and `deploy/backup.sh` and starts the stack. The first run's smoke
   test fails until steps 4 to 7 are done; that is expected.

4. **Start the database and run the migrations:**

   ```bash
   dc pull
   dc up -d postgres redis migrate
   dc logs migrate          # ends with the alembic upgrade to head
   ```

5. **Download the model** into the shared cache (the worker itself has no internet):

   ```bash
   dc run --rm cli python -m hadith_check.embed
   ```

6. **Load the hadith data** (pinned, SHA-256 verified; about 3 minutes):

   ```bash
   dc run --rm cli python -m hadith_check.ingest.cli all
   ```

7. **Load the search index.** Building it on a small CPU takes hours, so it is built once
   and attached to the GitHub Release as `hadith-check-index-BAAI_bge-m3-5617a9f6.tar`,
   with its SHA-256 in `SHA256SUMS`: run the *Build index* workflow (Actions, Build index,
   Run workflow, tag = the release tag; 8 parallel jobs, about 40 minutes), or use
   `notebooks/build_index_kaggle.ipynb` on a free Kaggle GPU and upload the file. Then:

   ```bash
   dc run --rm cli python -m hadith_check.index.cli fetch \
     --url https://github.com/Awsan01/hadith-check/releases/download/<tag>/hadith-check-index-BAAI_bge-m3-5617a9f6.tar \
     --sha256 <sha256 from SHA256SUMS>
   dc run --rm cli python -m hadith_check.index.cli import
   ```

   (Alternative, slow: `dc run --rm cli python -m hadith_check.index.cli encode` on the
   server, then `import`.)

8. **Start everything and check it:**

   ```bash
   dc up -d
   dc ps                                            # all healthy
   dc exec -T api python -m hadith_check.smoke      # ends with SMOKE OK
   dc run --rm cli python -m hadith_check.bot.profile   # commands, description, about (AR/TR/EN)
   ```

9. **Try it in Telegram:** open https://t.me/CheckHadithBot and send a hadith, a screenshot,
   and an everyday message. Check `/sources` and `/privacy`.

10. **Set up the uptime monitor** (below) and confirm the first nightly backup the next day.

## Deploy a new version

Push a tag `vX.Y.Z` on `main`. The *Release* workflow builds the multi-arch image and
publishes the release, and the *Deploy* workflow then updates the server and runs the
smoke test. To deploy by hand: Actions, Deploy, Run workflow, tag `X.Y.Z`.

Database migrations run automatically (`migrate` runs before the API and the worker
start).

## Roll back

The deploy workflow saves the previously running image in `.previous-image`:

```bash
cat .previous-image                       # HADITH_CHECK_IMAGE=ghcr.io/...:0.1.0
sed -i "s|^HADITH_CHECK_IMAGE=.*|$(cat .previous-image)|" .env
dc up -d
dc exec -T api python -m hadith_check.smoke
```

If the bad release included a database migration, restore the last backup taken before
it (below) before starting the old image.

## Backups and restore

`backup.sh` runs nightly at 02:17 (cron, installed by `bootstrap.sh`) and keeps the
last 7 dumps in `backups/`. The database holds only public hadith data and the index,
with no user data. Run a backup by hand with `./backup.sh`.

Restore into the running database:

```bash
dc stop api worker bot
dc exec -T postgres pg_restore -U postgres -d hadith_check --clean --if-exists \
  < backups/hadith_check-<stamp>.dump
dc up -d
dc exec -T api python -m hadith_check.smoke
```

Copies outside the server: the data can always be rebuilt from the pinned sources
(`ingest` + index `fetch`/`import`), so off-site copies are optional.

## Rotate the bot token

1. In Telegram, @BotFather, `/revoke`, choose the bot: it shows a new token. The old
   one stops working immediately.
2. Put the new token in `.env` (`TELEGRAM_BOT_TOKEN=`).
3. `dc up -d bot` (recreates the bot container with the new token).
4. Send `/start` to the bot.

Other secrets: change `API_TOKEN`, then `dc up -d api bot`. Change `LOG_HASH_SALT`, then
`dc up -d api worker bot` (old log hashes can no longer be linked to new ones).

## Rebuild the index

Needed when the corpus changes (for example a new HadeethEnc version: the daily
*Data source updates* workflow then opens an issue labelled `data-update`) or when the
model revision changes.

1. Update the pinned manifest in a commit (`scripts/pin_hadeethenc.py` or
   `scripts/pin_hadith_api.py <commit>`), push, and wait for CI.
2. Tag a release on that commit, then run the *Build index* workflow with that tag (or
   `notebooks/build_index_kaggle.ipynb` on Kaggle with `REF` set to the commit).
3. The tarball and its SHA-256 (`SHA256SUMS`) are attached to the release.
4. On the server: `dc run --rm cli python -m hadith_check.ingest.cli all`, then index
   `fetch` and `import` as in *First deployment* step 7, then `dc restart worker`.

## Upgrade pgvector (0.8 to 1.0)

pgvector 1.0's image is built on Debian 13 (glibc 2.41) instead of Debian 12 (glibc
2.36). The database files are reused as they are, but PostgreSQL then warns about a
collation version mismatch ("created using collation version 2.36, but the operating
system provides version 2.41"), and indexes must be rebuilt once. The extension's
SQL objects are updated with `ALTER EXTENSION`. All steps as the deploy user:

1. Back up: `./backup.sh` (and keep the dump until the upgrade is confirmed).
2. Deploy the release with the new image (it changes `compose.yaml`), or by hand:
   `dc pull postgres && dc up -d postgres`.
3. Update the extension and rebuild the indexes (about 4 minutes on 4 CPUs; the bot
   answers "service not available" meanwhile):

   ```bash
   dc stop api worker bot
   dc exec -T postgres psql -U postgres -d hadith_check -v ON_ERROR_STOP=1 <<'SQL'
   ALTER EXTENSION vector UPDATE;
   SET maintenance_work_mem = '1GB';
   REINDEX DATABASE hadith_check;
   ALTER DATABASE hadith_check REFRESH COLLATION VERSION;
   SQL
   dc exec -T postgres psql -U postgres -d postgres -c "ALTER DATABASE postgres REFRESH COLLATION VERSION; ALTER DATABASE template1 REFRESH COLLATION VERSION;"
   dc up -d
   dc exec -T api python -m hadith_check.smoke
   ```

4. Check: `dc exec -T postgres psql -U postgres -d hadith_check -Atc "select extversion from pg_extension where extname = 'vector'"`
   prints `1.0.0`, and `dc logs postgres` shows no collation warning.

Rollback: restore the backup into the old image (see *Backups and restore*); the 1.0
extension cannot be downgraded in place.

## Logs and metrics

```bash
dc logs -f --tail=200 api worker bot      # JSON lines: event, ms, statuses, user hash
dc logs --since 1h bot | grep '"level": "warning"'
dc exec -T api python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8000/metrics').read().decode())" | grep hadith_
```

Logs never contain message text or user IDs, only a salted hash. Docker keeps at most
3 x 10 MB per container.

## Uptime monitor

With long polling there is no public URL to probe, so the API reports in instead.

1. Create a free check at https://healthchecks.io: period 5 minutes, grace 10 minutes,
   with e-mail or Telegram notifications.
2. Put its ping URL in `.env`: `HEARTBEAT_URL=https://hc-ping.com/<uuid>`.
3. `dc up -d api`. The API pings every 5 minutes while it is ready (index loaded and a
   worker alive), so a stopped worker, database or API makes the check go red.

## Webhook mode (optional)

Only with a domain name pointing at the server:

1. In `.env`: `BOT_MODE=webhook`, `DOMAIN=bot.example.org`, `WEBHOOK_SECRET=<random>`.
2. Make sure ports 80 and 443 are open (ufw and the cloud firewall).
3. `dc --profile webhook up -d`. Caddy obtains the certificate and the bot registers its
   webhook. To go back, set `BOT_MODE=polling` and run `dc up -d bot` (polling clears the
   webhook on start), then `dc stop caddy`.

## Troubleshooting

| symptom | check |
|---|---|
| bot answers "service not available" | `dc ps`; `curl` `/readyz` inside api; `dc logs worker` |
| `/readyz` 503 | index imported? (`text_chunks` rows); worker healthy? (`dc ps worker`) |
| worker restarts | memory (`docker stats`); model cache present (`dc run --rm cli python -m hadith_check.embed`) |
| slow answers | `/metrics` latency; `API_CONCURRENCY` and `MODEL_THREADS` vs CPU count |
| images rejected | JPEG/PNG/WEBP up to 5 MB only |
