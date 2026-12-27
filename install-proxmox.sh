#!/usr/bin/env bash
# On a Proxmox host: installs Dead Drop into containers.
#   ./install-proxmox.sh 101 102      into these containers
#   ./install-proxmox.sh --all        into every running container
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
command -v pct >/dev/null || { echo "this must run on a Proxmox host" >&2; exit 1; }
[ $# -gt 0 ] || { sed -n '2,4p' "$0"; exit 2; }
ids=("$@"); [ "$1" = --all ] && mapfile -t ids < <(pct list | awk 'NR>1 && $2=="running"{print $1}')
for id in "${ids[@]}"; do
  name=$(pct config "$id" 2>/dev/null | sed -n 's/^hostname: //p')
  if pct push "$id" "$here/deaddrop" /tmp/deaddrop >/dev/null 2>&1 && pct push "$id" "$here/install.sh" /tmp/deaddrop-install.sh >/dev/null 2>&1 \
     && pct exec "$id" -- sh -c 'command -v bash >/dev/null && bash /tmp/deaddrop-install.sh >/dev/null 2>&1; r=$?; rm -f /tmp/deaddrop /tmp/deaddrop-install.sh; exit $r'; then
    echo "installed   $id $name"
  else
    echo "FAILED      $id $name"
  fi
done
