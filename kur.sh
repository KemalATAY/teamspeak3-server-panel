#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [ "$(id -u)" -ne 0 ]; then
  echo "Bu dosyayı sudo bash kur.sh ile çalıştırın."
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import venv' >/dev/null 2>&1 || ! dpkg-query -W python3-venv >/dev/null 2>&1; then
  apt-get update
  apt-get install -y python3 python3-venv tzdata
fi
exec python3 -B install.py install
