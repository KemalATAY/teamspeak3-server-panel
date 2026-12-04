#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [ "$(id -u)" -ne 0 ]; then
  echo "sudo bash onar.sh kullanın."
  exit 1
fi
exec python3 -B install.py repair
