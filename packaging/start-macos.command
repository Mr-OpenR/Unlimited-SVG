#!/bin/bash
# Double-click to set up (first run only) and start Unlimited-SVG on macOS.
cd "$(dirname "$0")" || exit 1
PY=""
for candidate in python3.12 python3; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c "import sys" >/dev/null 2>&1; then
    PY="$candidate"; break
  fi
done
if [ -z "$PY" ]; then
  echo "Python 3 was not found. Install Python 3.12 from https://www.python.org/downloads/macos/"
  read -r -p "Press Enter to close..."
  exit 1
fi
"$PY" "app/bootstrap.py"
status=$?
if [ $status -ne 0 ]; then
  echo; echo "Unlimited-SVG stopped with an error. See the messages above."
  read -r -p "Press Enter to close..."
fi
exit $status
