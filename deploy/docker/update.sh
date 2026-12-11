#!/bin/sh
# Nightly job (run by the systemd user timer in this folder).
# 1. New commits on main: rebuild and restart the connector. When this clone has
#    gpg.ssh.allowedSignersFile set, new code is taken only if the newest commit is signed by a
#    key in that file, so a change pushed by anyone else never reaches this machine.
# 2. Read the towns' latest agendas and minutes into the cache (scripts/hosted_refresh.py).
# 3. Sundays, or with --force: rebuild on the latest base image (security updates) and recreate
#    the container, which clears its logs, so logs are kept for at most about a week. The cache
#    volume is kept.
set -eu
cd "$(dirname "$0")"
before=$(git rev-parse HEAD)
git fetch --quiet origin main
if [ "$(git rev-parse FETCH_HEAD)" != "$before" ]; then
  if git config --get gpg.ssh.allowedSignersFile >/dev/null; then
    if ! git -c gpg.format=ssh verify-commit FETCH_HEAD 2>/dev/null; then
      echo "REFUSED: the newest commit on main is not signed by an allowed key; keeping $before." >&2
      exit 1
    fi
  fi
  git merge --quiet --ff-only FETCH_HEAD
fi
after=$(git rev-parse HEAD)
weekly=no
if [ "${1:-}" = "--force" ] || [ "$(date +%u)" = 7 ]; then weekly=yes; fi
if [ "$before" != "$after" ] || [ "$weekly" = yes ]; then
  [ "$before" != "$after" ] && echo "New code: $before -> $after"
  docker compose build --pull connector
  docker compose up -d
  docker image prune -f >/dev/null
fi
echo "Refreshing town records"
docker compose exec -T connector python scripts/hosted_refresh.py || echo "Refresh had failures (see above)."
if [ "$weekly" = yes ]; then
  docker compose up -d --force-recreate
fi
echo "Done."
