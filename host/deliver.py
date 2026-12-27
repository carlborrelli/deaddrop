#!/usr/bin/env python3
"""Delivery job. Runs on the Proxmox host as root, listens on nothing.

It asks the credentials container for queued changes (through pct exec, not the network),
writes each one into /etc/<service>/credentials.env inside the service's container, reports
the result, and the container then forgets the value. Values are never logged.

Everything that comes from the credentials container is treated as untrusted and re-checked.
"""
import json, re, subprocess, sys, time

CONF = "/etc/proxmox-credentials.conf"
SERVICE_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
HOST_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
BAD_PREFIX = ("LD_", "PYTHON", "NODE_", "PERL", "RUBY", "BASH_", "DYLD_", "GIT_", "JAVA_")
BAD_NAMES = {"PATH", "HOME", "SHELL", "ENV", "IFS", "USER", "LOGNAME", "PWD", "TMPDIR", "HOSTALIASES"}
SITE = ["runuser", "-u", "credsite", "--", "python3", "/opt/credentials/outbox.py"]

# Runs inside the target container. $1 service, $2 name, $3 set|unset; the new line arrives on stdin.
WRITE = r'''
set -eu; umask 077
svc=$1; key=$2; op=$3; d=/etc/$svc; f=$d/credentials.env
grp=root; mode=600; dmode=700
if getent group "$svc" >/dev/null 2>&1; then grp=$svc; mode=640; dmode=750; fi
[ -d "$d" ] || install -d -m "$dmode" -o root -g "$grp" "$d"
t=$(mktemp "$d/.credentials.env.XXXXXX")
if [ -f "$f" ]; then grep -v "^$key=" "$f" > "$t" || true; fi
if [ "$op" = set ]; then cat >> "$t"; fi
chown root:"$grp" "$t"; chmod "$mode" "$t"; mv "$t" "$f"
'''


def log(msg):
    print(msg, flush=True)


def containers():
    """hostname -> vmid for running containers."""
    out = subprocess.run(["pct", "list"], capture_output=True, text=True, check=True).stdout.splitlines()[1:]
    found = {}
    for line in out:
        p = line.split()
        if len(p) >= 3 and p[1] == "running":
            found.setdefault(p[-1], []).append(p[0])
    return found


def report_containers(cts, site_id, site_name):
    """Tell the site which containers are running and their addresses, so it can offer a list
    and default a request to the container it came from."""
    out = {}
    for host, ids in cts.items():
        if host == site_name or len(ids) != 1:
            continue
        r = subprocess.run(["lxc-info", "-n", ids[0], "-iH"], capture_output=True, text=True)
        out[host] = r.stdout.split()
    subprocess.run(["pct", "exec", site_id, "--"] + SITE + ["containers"], input=json.dumps(out),
                   capture_output=True, text=True)


def env_line(name, value):
    """One line that systemd's EnvironmentFile and a shell 'source' both read back exactly."""
    if "'" not in value:
        return f"{name}='{value}'\n"
    for ch in ('\\', '"', '$', '`'):
        value = value.replace(ch, '\\' + ch)
    return f'{name}="{value}"\n'


def deliver(item, cts, site_name):
    svc, host, name, op, value = (item.get(k) for k in ("service", "container", "name", "op", "value"))
    if not (isinstance(svc, str) and SERVICE_RE.match(svc)): return "bad service name"
    if not (isinstance(host, str) and HOST_RE.match(host)): return "bad container name"
    if not (isinstance(name, str) and NAME_RE.match(name)) or name in BAD_NAMES or name.startswith(BAD_PREFIX):
        return "name not allowed"
    if op not in ("set", "unset"): return "bad operation"
    if op == "set" and (not isinstance(value, str) or not value or len(value) > 8192
                        or any(c in value for c in "\n\r\0")):
        return "value not allowed"
    if host == site_name: return "the credentials container cannot be a target"
    ids = cts.get(host, [])
    if not ids: return f"no running container named {host}"
    if len(ids) > 1: return f"more than one container is named {host}"
    r = subprocess.run(["pct", "exec", ids[0], "--", "sh", "-c", WRITE, "sh", svc, name, op],
                       input=env_line(name, value) if op == "set" else "", capture_output=True, text=True)
    if r.returncode != 0:
        return "could not write the file in the container"
    return None


def main():
    site_name = open(CONF).read().strip()
    log(f"delivering for credentials container '{site_name}'")
    while True:
        try:
            cts = containers()
            ids = cts.get(site_name, [])
            if len(ids) != 1:
                time.sleep(15); continue
            report_containers(cts, ids[0], site_name)
            r = subprocess.run(["pct", "exec", ids[0], "--"] + SITE + ["wait", "60"], capture_output=True, text=True)
            lines = r.stdout.splitlines()
            if lines:
                cts = containers()
            for line in lines:
                try:
                    item = json.loads(line)
                    iid = item["id"]
                    if not re.match(r"^[0-9a-f]{24}$", iid): continue
                except (ValueError, KeyError, TypeError):
                    continue
                err = deliver(item, cts, site_name)
                item.pop("value", None)
                log(f"{item.get('op')} {item.get('service')}/{item.get('name')} -> {item.get('container')}: {err or 'ok'}")
                subprocess.run(["pct", "exec", ids[0], "--"] + SITE + ["ack", iid, "fail" if err else "ok", err or ""],
                               capture_output=True)
            if r.returncode != 0:
                time.sleep(10)
        except Exception as e:  # keep running; never include item contents
            log(f"error: {type(e).__name__}")
            time.sleep(10)


if __name__ == "__main__":
    sys.exit(main())
