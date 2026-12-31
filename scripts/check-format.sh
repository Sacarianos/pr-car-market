#!/usr/bin/env bash
# Fails when the website's tables are not the ones in tests/website, which the upload is tested with.
# Then copy the website's files here, and make the upload match them.
set -euo pipefail
cd "$(dirname "$0")/.."

website="$(mktemp -d)"
trap 'rm -rf "$website"' EXIT
git clone --quiet --depth 1 https://github.com/Sacarianos/pr-car-market-web.git "$website/repo"
if ! diff -r "$website/repo/database" tests/website; then
  echo "the website's tables changed: copy its database/ to tests/website, and update public.py" >&2
  exit 1
fi
echo "the website and the upload agree on the tables"
