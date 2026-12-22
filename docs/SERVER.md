# The always-on live-test server

DWELLGROUND's private live test runs on one DigitalOcean server (decisions 186-187). It is reachable at **https://dwellground.com** through a Cloudflare tunnel. Sign-up is open to real people (decision 197) while the Brevo relay is configured; `live_test.py signup closed` closes it. Invited made-up `tester-NN@example.org` accounts still work. No real personal data until off-server backups (done, decision 195) and a real email provider are in place; the founder approved real users on 23 November 2026. Google sign-in is on (24 November 2026): the founder created the "DWELLGROUND website" client in the business Google account (project DWELLGROUND, published "In production", basic name/email scopes only, no logo so no Google review) and entered the client ID and secret into `live-test.env` directly.

## What runs where

| Part | Where | Notes |
|---|---|---|
| Server | DigitalOcean `dwellground-1`, London, 1 vCPU / 2 GB / 50 GB, Ubuntu 24.04, 178.62.31.93 | USD 12 a month |
| Login | `ssh -i ~/.ssh/dwellground ops@178.62.31.93` | Key only; no passwords, no root login, repeated failures blocked |
| Firewall | Only SSH (port 22) is open | The website has no open port; it goes out through the tunnel |
| App | `/srv/dwellground/app`, owned by the `dwellground` service account | Same code and live-test settings as `live_test.py` (decision 168) |
| Photo checker | ClamAV 1.5 (`clamav-daemon`, `clamav-freshclam`) on 127.0.0.1:3310 only (decision 202) | Socket override `/etc/systemd/system/clamav-daemon.socket.d/dwellground.conf`; `clamd.conf` adds loopback TCP, `ConcurrentDatabaseReload no` and `EnableVersionCommand true` (original kept as `clamd.conf.orig`). Turn on or off with `live_test.py scanner on|off`, then rerun `server_units.py` and restart the API and photo worker |
| Database | Project-owned PostgreSQL 18 cluster on 127.0.0.1:15432 | Separate `dwellground_live_test` database and restricted app role |
| Services | `dwellground-database`, `-api`, `-web`, `-media`, `-notices`, `-tunnel` | Restart after a failure and after a reboot |
| Timers | `dwellground-retention.timer` (boot + 04:15), `dwellground-backup.timer` (02:30) | Backups are checked by restoring them into a fresh database |
| Updates | Ubuntu, PostgreSQL, Node, Python and cloudflared security updates install daily | The server restarts at 03:30 when an update needs it |

Cloudflare settings (19 November 2026): Always Use HTTPS is on, so `http://` forwards to `https://`. `www.dwellground.com` is a proxied CNAME, and the redirect rule "www to main site" sends `https://www.dwellground.com/*` to `https://dwellground.com/${1}` with a 301 that keeps the query string. The app runs only on `dwellground.com`, the one allowed sign-in origin with a host-only cookie; the tunnel answers 404 for any other name.

The services are written by `scripts/server_units.py` from the same command lines `live_test.py start` uses, and run unprivileged with read-only code.

## Everyday commands (from the laptop, in Git Bash)

```
# Is everything running?
ssh -i ~/.ssh/dwellground ops@178.62.31.93 'systemctl is-active dwellground-{database,api,web,media,notices,tunnel}'

# Health check (counts only)
ssh -i ~/.ssh/dwellground ops@178.62.31.93 'sudo -u dwellground -H bash -c "cd /srv/dwellground/app && .venv/bin/python scripts/live_test.py health"'

# Watch the website or API log live (Ctrl+C to stop watching)
ssh -i ~/.ssh/dwellground ops@178.62.31.93 'sudo journalctl -u dwellground-web -u dwellground-api -f -o cat'

# More testers (logins go to the server's ignored testers.txt; copy to .local/server/testers.txt)
ssh -i ~/.ssh/dwellground ops@178.62.31.93 'sudo -u dwellground -H bash -c "cd /srv/dwellground/app && .venv/bin/python scripts/live_test.py testers 3"'
ssh -i ~/.ssh/dwellground ops@178.62.31.93 'sudo cat /srv/dwellground/app/.local/live-test/testers.txt' > .local/server/testers.txt
```

## Updating the code on the server

Only verified commits go to the server. From the laptop:

```
git bundle create /tmp/dg.bundle wip/f30-live-test
scp -i ~/.ssh/dwellground /tmp/dg.bundle ops@178.62.31.93:/tmp/dwellground.bundle
ssh -i ~/.ssh/dwellground ops@178.62.31.93 'sudo install -m 644 -o dwellground -g dwellground /tmp/dwellground.bundle /srv/dwellground/dwellground.bundle && rm /tmp/dwellground.bundle'
```

Then on the server as `dwellground`: `git pull --ff-only`; if Python or Node packages changed, reinstall them; if the website changed, `npx next build` in `frontend/`; if a migration was added, run `live_test.py backup` **before pulling** (the backup locks every table the code knows, so new code fails on a table that does not exist yet; 22 December 2026), then pull, stop the API and run `live_test.py setup` (it migrates and keeps keys); rerun `server_units.py --user dwellground`, copy the units into `/etc/systemd/system` as root and restart the services.

## Stopping the public site at once

```
ssh -i ~/.ssh/dwellground ops@178.62.31.93 'sudo systemctl stop dwellground-tunnel'
```

The address stops working immediately; the app keeps running inside the server. Start it again with `start` instead of `stop`.

## Before any real person's data

1. The privacy review is done (NDPA).
2. Done (decision 195, free): each nightly snapshot is sealed to the laptop's backup key in `.local/live-test/offsite/` (7 days); the laptop's task "DWELLGROUND backup download" runs `scripts/pull_backups.py pull` daily at 10:00 and at sign-in, checks each copy opens and keeps 35 days in `.local/server-backups/`. Keep a USB copy of `.local/server-backup-key/`.
3. Done: Brevo email (decision 196) and the free ClamAV photo checker on the server (decision 202).
