#!/bin/bash
# Run to set up (first run only) and start Unlimited-SVG on Linux.
cd "$(dirname "$0")" || exit 1
PY=""
for candidate in python3.12 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import sys" >/dev/null 2>&1; then
    PY="$candidate"; break
  fi
done
if [ -z "$PY" ]; then
  echo "Python 3 was not found. Install it with your package manager, e.g. 'sudo apt install python3 python3-venv'."
  exit 1
fi
exec "$PY" "app/bootstrap.py" "$@"
