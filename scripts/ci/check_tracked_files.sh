#!/usr/bin/env bash
# Fails if git tracks .env files, databases or key files. Prints names only.
set -euo pipefail
tracked=$(git ls-files)
bad=$(printf '%s\n' "$tracked" \
  | grep -iE '(^|/)\.env(\.[^/]*)?$|\.(db|sqlite|sqlite3|key)$' \
  | grep -vE '(^|/)\.env\.example$' || true)
if [ -n "$bad" ]; then
  echo "FAIL: these files must not be committed:"
  printf '%s\n' "$bad"
  exit 1
fi
echo "OK: no .env, database or key files are tracked"
