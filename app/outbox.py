#!/usr/bin/env python3
"""Run inside the credentials container by the Proxmox host (through pct exec), as the site's user.

  outbox.py wait [seconds]         print queued changes as JSON lines (values included) and exit
  outbox.py ack ID ok|fail [text]  record the result of a delivery and forget the value
  outbox.py request SERVICE [--container H] NAME...   register names a service needs
  outbox.py status [SERVICE]       names and their state as JSON; never values
  outbox.py containers             read {hostname: [addresses]} on stdin: the running containers
"""
import glob, json, os, sys, time
import common


def main(a):
    c = common.db()
    if a[:1] == ["wait"]:
        end = time.time() + (int(a[1]) if len(a) > 1 else 0)
        while True:
            files = sorted(glob.glob(os.path.join(common.OUTBOX, "*.json")))
            if files or time.time() >= end:
                break
            time.sleep(0.5)
        for f in files:
            try:
                sys.stdout.write(open(f).read().replace("\n", " ") + "\n")
            except OSError:
                pass
    elif a[:1] == ["ack"] and len(a) >= 3:
        item, ok, text = a[1], a[2] == "ok", " ".join(a[3:])[:200]
        common.drop(item)
        r = c.execute("SELECT service,name,status,in_file FROM names WHERE item=?", (item,)).fetchone()
        if not r:
            return 0
        now = int(time.time())
        if ok and r["status"] == "removing":
            c.execute("DELETE FROM names WHERE item=?", (item,))
        elif ok:
            c.execute("UPDATE names SET status='set', detail='', in_file=1, item=NULL, updated=? WHERE item=?", (now, item))
        else:
            c.execute("UPDATE names SET status='failed', detail=?, item=NULL, updated=? WHERE item=?", (text, now, item))
        c.commit()
    elif a[:1] == ["request"] and len(a) >= 3:
        rest, container = a[2:], None
        if rest[0] == "--container":
            container, rest = rest[1], rest[2:]
        try:
            added = common.request_names(c, a[1], rest, container, "the Proxmox host")
        except ValueError as e:
            print(f"refused: {e}", file=sys.stderr)
            return 2
        print(json.dumps({"service": a[1], "added": added}))
    elif a[:1] == ["containers"]:
        try:
            d = json.load(sys.stdin)
            rows = [(h, json.dumps([str(i) for i in ips][:16])) for h, ips in d.items() if common.HOST_RE.match(h)][:500]
        except (ValueError, AttributeError, TypeError):
            return 2
        c.execute("DELETE FROM containers")
        c.executemany("INSERT OR REPLACE INTO containers VALUES(?,?)", rows)
        c.commit()
    elif a[:1] == ["status"]:
        print(json.dumps(common.status(c, a[1] if len(a) > 1 else None)))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
