#!/usr/bin/env bash
# Installs the credentials website on a Proxmox host: a small container for the site, and a
# delivery job on the host. Safe to re-run: an existing container is updated in place.
#
# Usage: install.sh [--name credentials] [--id N] [--storage NAME] [--bridge vmbr0]
set -euo pipefail
umask 022   # a restrictive umask leaks into a new container's /etc and breaks DNS
here=$(cd "$(dirname "$0")" && pwd)
die()  { echo "ERROR: $*" >&2; exit 1; }
note() { echo "==> $*"; }
command -v pct >/dev/null || die "this must run on a Proxmox host"
[ "$(id -u)" = 0 ] || die "run as root"

name=credentials; id=""; storage=""; bridge=vmbr0
while [ $# -gt 0 ]; do case $1 in
  --name) name=$2; shift 2;; --id) id=$2; shift 2;; --storage) storage=$2; shift 2;; --bridge) bridge=$2; shift 2;;
  *) die "unknown option $1";; esac; done
[[ $name =~ ^[a-z0-9][a-z0-9-]{0,62}$ ]] || die "--name must be a hostname"

existing=$(pct list | awk -v n="$name" 'NR>1 && $NF==n {print $1}')
if [ -n "$existing" ]; then
  id=$existing
  pct exec "$id" -- test -d /opt/credentials || die "a container named '$name' exists (ID $id) but is not this credentials site; pass --name"
  note "updating existing container $id '$name'"
else
  id=${id:-$(pvesh get /cluster/nextid)}
  storage=${storage:-$(pvesm status --content rootdir | awk 'NR>1 && $3=="active"{print $1; exit}')}
  [ -n "$storage" ] || die "no storage for containers found; pass --storage"
  tmpl=$(pveam list local | awk '/debian-13-standard/{print $1}' | sort -V | tail -1)
  if [ -z "$tmpl" ]; then
    pveam update >/dev/null
    t=$(pveam available --section system | awk '/debian-13-standard/{print $2}' | sort -V | tail -1)
    [ -n "$t" ] || die "no Debian 13 template available"
    pveam download local "$t" >/dev/null; tmpl="local:vztmpl/$t"
  fi
  note "creating container $id '$name' on $storage"
  pct create "$id" "$tmpl" --hostname "$name" --unprivileged 1 --features nesting=1 \
    --cores 1 --memory 512 --swap 256 --rootfs "$storage:4" \
    --net0 "name=eth0,bridge=$bridge,ip=dhcp" --onboot 1 --startup order=2 \
    --description "Credentials website (Dead Drop). Holds names and status only; values are delivered to each service and forgotten." >/dev/null
  pct start "$id"
fi

ip=""
for i in $(seq 1 60); do
  ip=$(pct exec "$id" -- sh -c "ip -4 -o addr show eth0 2>/dev/null | awk '{print \$4}' | cut -d/ -f1" || true)
  [ -n "$ip" ] && pct exec "$id" -- getent hosts deb.debian.org >/dev/null 2>&1 && break
  read -r -t 2 <> <(:) || true
done
[ -n "$ip" ] || die "container $id did not get a working network"

note "installing the website"
pct exec "$id" -- bash -c 'export DEBIAN_FRONTEND=noninteractive
  command -v caddy >/dev/null && command -v python3 >/dev/null || { apt-get update -qq && apt-get install -y -qq python3 caddy >/dev/null 2>&1; }
  id credsite >/dev/null 2>&1 || useradd --system --home /var/lib/credentials --shell /usr/sbin/nologin credsite
  install -d -m 755 /opt/credentials'
for f in common.py outbox.py server.py; do pct push "$id" "$here/app/$f" "/opt/credentials/$f" --perms 644 >/dev/null; done
pct exec "$id" -- env IP="$ip" NAME="$name" bash -c '
set -e
cat > /etc/systemd/system/credentials-site.service <<UNIT
[Unit]
Description=Credentials website
After=network.target

[Service]
User=credsite
ExecStart=/usr/bin/python3 /opt/credentials/server.py
# /run is memory: values waiting for delivery never reach the disk and vanish on restart.
RuntimeDirectory=credsite
RuntimeDirectoryMode=0700
StateDirectory=credentials
StateDirectoryMode=0700
NoNewPrivileges=yes
Restart=always

[Install]
WantedBy=multi-user.target
UNIT
# HTTPS is required: the session cookie is marked Secure. The certificate comes from a local
# authority inside this container, so browsers show a one-time warning.
cat > /etc/caddy/Caddyfile <<CADDY
https://$IP, https://$NAME {
	tls internal
	reverse_proxy 127.0.0.1:8081
}
CADDY
systemctl daemon-reload; systemctl enable -q credentials-site caddy; systemctl restart credentials-site caddy'

note "installing the delivery job on this host"
install -d /usr/local/lib/proxmox-credentials
install -m 644 "$here/host/deliver.py" /usr/local/lib/proxmox-credentials/deliver.py
install -m 755 "$here/host/credentials" /usr/local/bin/credentials
install -m 644 "$here/host/credentials-deliver.service" /etc/systemd/system/credentials-deliver.service
echo "$name" > /etc/proxmox-credentials.conf
systemctl daemon-reload; systemctl enable -q credentials-deliver; systemctl restart credentials-deliver

ok=""
for i in $(seq 1 30); do
  [ "$(curl -sk -o /dev/null -w "%{http_code}" "https://$ip/api/status" 2>/dev/null || true)" = 200 ] && { ok=1; break; }
  read -r -t 2 <> <(:) || true
done
[ -n "$ok" ] || die "the website did not start; look at: pct exec $id -- journalctl -u credentials-site -u caddy"

cat <<MSG

Credentials website is running.
  Container: $id ($name)
  Website:   https://$ip     (local network only)

Next, by a person in a browser: open the website, accept the one-time certificate warning,
and create the account. The first visitor becomes the administrator, so do it now.
Reserve this container's address on the router so it does not change.
MSG
