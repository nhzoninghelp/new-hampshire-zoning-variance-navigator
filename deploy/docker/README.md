# Hosting the connector (Docker + Cloudflare Tunnel)

Runs the hosted connector on your own machine without opening any port. The server's existing
Cloudflare Tunnel container (`cloudflared`, in another Compose project) connects out to
Cloudflare; Cloudflare sends `mcp.nhzoninghelp.com` traffic through that connection to
this connector over an internal Docker network that only the two of them share.

## Files

- `Dockerfile`: the standard-library server plus the PDF reading packages, run as an
  unprivileged user with `NHZBA_HOSTED=1` (public records only, request limits, content-free
  logs).
- `compose.yaml`: the connector, read-only, without Linux capabilities, with memory and CPU
  limits, a `/tmp` that cannot run programs, on its own internal network shared only with the
  tunnel container (`nhzba-tunnel`, alias `nh-zoning-connector`) and an outbound network. The cache lives in the `nhzba-data` volume. The connector needs the
  internet to read the towns' websites; it refuses local and private addresses itself.
- `update.sh` with the systemd units: the nightly job.

## Seed the cache (once)

Indexing six towns from scratch takes many hours at the towns' crawl delays, so start from an
existing cache that holds public records only:

```sh
python3 scripts/export_public_cache.py <your data folder> /tmp/nhzba-seed /data
docker compose run --rm --no-deps -v /tmp/nhzba-seed:/seed:ro connector \
  python -c "import shutil; shutil.copytree('/seed', '/data', dirs_exist_ok=True)"
rm -rf /tmp/nhzba-seed
```

## Run

```sh
docker compose build --pull
docker compose up -d
docker compose ps                  # connector should become "healthy"
```

## Tunnel container

Add the network to the `cloudflared` service in its own Compose project, for example in a
`compose.override.yaml` next to that project's `compose.yaml`:

```yaml
services:
  tunnel:
    networks: [nhzba-tunnel]
networks:
  nhzba-tunnel:
    external: true
```

If that service already lists networks, keep them and add `nhzba-tunnel`. Start this project
first, since it creates the network.

## Nightly update

`update.sh` pulls `main` and rebuilds when there are new commits, then reads each town's
agendas and minutes for this year and last year into the cache, and deletes page images older
than a day. On Sundays (or with `--force`) it rebuilds on the latest base image and recreates the container, which clears its logs,
so logs are kept for at most about a week.

```sh
mkdir -p ~/.config/systemd/user
cp nh-zoning-navigator-update.service nh-zoning-navigator-update.timer ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now nh-zoning-navigator-update.timer
```

To accept only signed releases, put the release signing key in an allowed-signers file outside
the clone and point the clone at it; `update.sh` then refuses any newest commit not signed by it:

```sh
git config gpg.ssh.allowedSignersFile ~/.config/nhzba/allowed_signers
```

Check: `systemctl --user list-timers` and `journalctl --user -u nh-zoning-navigator-update`.

## Tunnel settings (Cloudflare dashboard, Zero Trust, Networks, Tunnels)

Public hostname `mcp.nhzoninghelp.com` to service `http://nh-zoning-connector:8789`. The server answers
only for its public name and only to browsers from Claude's own sites.
