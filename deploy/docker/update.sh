#!/bin/sh
# Nightly job (run by the systemd user timer in this folder).
# 1. New commits on main: rebuild and restart the connector. When this clone has
#    gpg.ssh.allowedSignersFile set, new code is taken only if the newest commit is signed by a
#    key in that file, so a change pushed by anyone else never reaches this machine.
# 2. Read the towns' latest agendas and minutes into the cache (scripts/hosted_refresh.py).
# 3. Sundays, or with --force: rebuild on the latest base image (security updates) and recreate
#    the container, which clears its logs, so logs are kept for at most about a week. The cache
#    volume is kept.
# The commit the running container was built from is kept in .deployed-commit, so a build that
# failed is tried again the next night. A refused commit does not stop steps 2 and 3.
set -eu
cd "$(dirname "$0")"
before=$(git rev-parse HEAD)
refused=no
git fetch --quiet origin main
if [ "$(git rev-parse FETCH_HEAD)" != "$before" ]; then
  if git config --get gpg.ssh.allowedSignersFile >/dev/null; then
    if ! git -c gpg.format=ssh verify-commit FETCH_HEAD 2>/dev/null; then
      echo "REFUSED: the newest commit on main is not signed by an allowed key; keeping $before." >&2
      refused=yes
    fi
  else
    echo "WARNING: gpg.ssh.allowedSignersFile is not set; taking new code without a signature check." >&2
  fi
  if [ "$refused" = no ]; then git merge --quiet --ff-only FETCH_HEAD; fi
fi
after=$(git rev-parse HEAD)
deployed=$(cat .deployed-commit 2>/dev/null || echo none)
weekly=no
if [ "${1:-}" = "--force" ] || [ "$(date +%u)" = 7 ]; then weekly=yes; fi
if [ "$deployed" != "$after" ] || [ "$weekly" = yes ]; then
  if [ "$deployed" != "$after" ]; then echo "New code: $deployed -> $after"; fi
  docker compose build --pull connector
  docker compose up -d
  echo "$after" > .deployed-commit
  docker image prune -f >/dev/null
fi
echo "Refreshing town records"
docker compose exec -T connector python scripts/hosted_refresh.py || echo "Refresh had failures (see above)."
if [ "$weekly" = yes ]; then
  docker compose up -d --force-recreate
fi
if [ "$refused" = yes ]; then exit 1; fi
echo "Done."
