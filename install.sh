#!/usr/bin/env bash
# Installs Dead Drop on THIS machine (a container, a virtual machine or a plain Linux box).
# Run as root. Safe to re-run; re-running updates it.
#
#   curl -fsSL https://raw.githubusercontent.com/carlborrelli/deaddrop/main/install.sh | bash
#   or, from a clone:  ./install.sh
set -euo pipefail
RAW=https://raw.githubusercontent.com/carlborrelli/deaddrop/main
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }

need=""
for c in python3 openssl sudo; do command -v "$c" >/dev/null 2>&1 || need="$need $c"; done
if [ -n "$need" ]; then
  if command -v apt-get >/dev/null 2>&1; then
    DEBIAN_FRONTEND=noninteractive apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq $need >/dev/null
  elif command -v apk >/dev/null 2>&1; then apk add --quiet $need
  elif command -v dnf >/dev/null 2>&1; then dnf install -y -q $need
  else echo "install these first:$need" >&2; exit 1; fi
fi

src=""; [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "$(dirname "${BASH_SOURCE[0]}")/deaddrop" ] && src="$(dirname "${BASH_SOURCE[0]}")/deaddrop"
tmp=$(mktemp)
if [ -n "$src" ]; then cp "$src" "$tmp"; else
  if command -v curl >/dev/null 2>&1; then curl -fsSL "$RAW/deaddrop" -o "$tmp"; else
    python3 -c "import urllib.request,sys; open(sys.argv[2],'wb').write(urllib.request.urlopen(sys.argv[1]).read())" "$RAW/deaddrop" "$tmp"; fi
fi
python3 -I -m py_compile "$tmp" 2>/dev/null || python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$tmp"
[ -x /usr/bin/python3 ] || sed -i "1s|.*|#!$(command -v python3) -I|" "$tmp"
install -o root -g root -m 755 "$tmp" /usr/local/bin/deaddrop; rm -f "$tmp"

# Any user may open the page, see names and close it. They cannot read what is typed,
# and they cannot remove anything. The program checks every argument itself.
s=$(mktemp)
cat > "$s" <<'SUDO'
ALL ALL=(root) NOPASSWD: /usr/local/bin/deaddrop open *, /usr/local/bin/deaddrop status, /usr/local/bin/deaddrop status *, /usr/local/bin/deaddrop close
SUDO
visudo -cf "$s" >/dev/null
install -o root -g root -m 440 "$s" /etc/sudoers.d/deaddrop; rm -f "$s"
grep -qE '^[@#]includedir /etc/sudoers.d' /etc/sudoers || echo '@includedir /etc/sudoers.d' >> /etc/sudoers

echo "Dead Drop is installed. Try: deaddrop status"
