#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "$0")" && pwd)"
language="${1:-en}"
action="${2:-install}"
case "$language" in en|tr) ;; *) echo 'Choose en or tr.'; exit 2 ;; esac
case "$action" in install|update|repair|rollback|audio|permissions) ;; *) echo 'Choose install, update, repair, rollback, audio or permissions.'; exit 2 ;; esac
if [[ "$(id -u)" != 0 || "$(uname -s)" != Linux ]]; then echo 'Ubuntu: sudo bash install.sh en (veya tr)'; exit 1; fi
if [[ -f /etc/ts3-panel/config.json ]] && ! python3 -c 'import json; assert json.load(open("/etc/ts3-panel/config.json")).get("community_edition") is True'; then
  echo 'Existing independent installation. Choose a different host.'; exit 1
fi
if [[ "$action" == install ]]; then
  apt-get update
  apt-get install -y python3 python3-venv tzdata openssl
fi
stage="$(mktemp -d)"
trap 'rm -rf -- "$stage"' EXIT
python3 -B "$root/tools/build.py" --lang "$language" --directory "$stage"
cd "$stage"
case "$action" in
  audio) python3 -B install_audio.py ;;
  permissions) python3 -B ozellik-yetkileri.py ;;
  *) python3 -B install.py "$action" ;;
esac
