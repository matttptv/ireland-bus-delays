#!/usr/bin/env bash
# Runs each test file at the same time, each with its own database.
# Usage: PYTHON=path/to/python ./run_tests.sh
set -u
cd "$(dirname "$0")"
password=$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2)
logs=$(mktemp -d); status=0; declare -A jobs
for file in tests/test_*.py; do
  name=$(basename "$file" .py)
  TEST_REDIS_URL="redis://127.0.0.1:6381/15" TEST_DATABASE_URL="postgresql://bus:$password@127.0.0.1:5441/bus_${name}_test" \
    "${PYTHON:-python}" -m pytest -q -p no:cacheprovider --tb=short "$file" >"$logs/$name" 2>&1 &
  jobs[$name]=$!
done
for name in "${!jobs[@]}"; do
  if wait "${jobs[$name]}"; then echo "$name: $(tail -n 1 "$logs/$name")"
  else status=1; echo "== $name"; tail -n 60 "$logs/$name"; fi
done
exit $status
