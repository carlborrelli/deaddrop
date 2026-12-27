"""Shared by the website (server.py) and the host-facing tool (outbox.py).

The database holds names and status only. A submitted value lives in one file under
OUTBOX (on /run, which is memory, not disk) until the Proxmox host has delivered it,
and is then deleted. Nothing in here ever returns a value to a web page.
"""
import json, os, re, secrets, sqlite3, time

DATA = os.environ.get("CRED_DATA", "/var/lib/credentials")
OUTBOX = os.environ.get("CRED_OUTBOX", "/run/credsite/outbox")
DB = os.path.join(DATA, "site.db")

SERVICE_RE = re.compile(r"^[a-z][a-z0-9-]{1,30}$")
HOST_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
NAME_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,63}$")
# Names that change how a program runs rather than what it knows. Never deliverable.
BAD_PREFIX = ("LD_", "PYTHON", "NODE_", "PERL", "RUBY", "BASH_", "DYLD_", "GIT_", "JAVA_")
BAD_NAMES = {"PATH", "HOME", "SHELL", "ENV", "IFS", "USER", "LOGNAME", "PWD", "TMPDIR", "HOSTALIASES"}
MAX_VALUE = 8192
MAX_NAMES = 500


def name_problem(name):
    if not NAME_RE.match(name or ""):
        return "names are capital letters, digits and underscores, starting with a letter"
    if name in BAD_NAMES or name.startswith(BAD_PREFIX):
        return "that name is reserved by the system"
    return None


def value_problem(value):
    if not value:
        return "empty value"
    if len(value) > MAX_VALUE:
        return "value is too long"
    if any(c in value for c in "\n\r\0"):
        return "value must be a single line"
    return None


def db():
    os.makedirs(DATA, mode=0o700, exist_ok=True)
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(username TEXT PRIMARY KEY, salt BLOB, hash BLOB);
    CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, username TEXT, csrf TEXT, expires INTEGER);
    CREATE TABLE IF NOT EXISTS fails(ts INTEGER);
    CREATE TABLE IF NOT EXISTS services(name TEXT PRIMARY KEY, container TEXT, created INTEGER, requested_by TEXT);
    CREATE TABLE IF NOT EXISTS names(service TEXT, name TEXT, status TEXT, detail TEXT, item TEXT,
        in_file INTEGER DEFAULT 0, updated INTEGER, PRIMARY KEY(service, name));
    CREATE TABLE IF NOT EXISTS containers(hostname TEXT PRIMARY KEY, ips TEXT);
    """)
    return c


def known_containers(c):
    """Running containers as last reported by the Proxmox host: {hostname: [addresses]}."""
    return {r["hostname"]: json.loads(r["ips"]) for r in c.execute("SELECT * FROM containers ORDER BY hostname")}


def guess_container(c, service, source_ip=None):
    """The container a request came from, else one named after the service, else unknown ('')."""
    known = known_containers(c)
    for host, ips in known.items():
        if source_ip and source_ip in ips:
            return host
    return service if service in known else ""


def request_names(c, service, names, container=None, source="unknown", source_ip=None):
    """Register that a service needs these names. Adds; never reads or changes a value."""
    if not SERVICE_RE.match(service or ""):
        raise ValueError("service names are lowercase letters, digits and dashes")
    if container and not HOST_RE.match(container):
        raise ValueError("container must be a container hostname")
    if not container:
        container = guess_container(c, service, source_ip)
    for n in names:
        p = name_problem(n)
        if p:
            raise ValueError(f"{n}: {p}")
    if c.execute("SELECT count(*) FROM names").fetchone()[0] + len(names) > MAX_NAMES:
        raise ValueError("too many names registered")
    now = int(time.time())
    c.execute("INSERT OR IGNORE INTO services VALUES(?,?,?,?)", (service, container, now, source))
    added = []
    for n in names:
        cur = c.execute("INSERT OR IGNORE INTO names(service,name,status,detail,updated) VALUES(?,?,?,?,?)",
                        (service, n, "requested", "", now))
        if cur.rowcount:
            added.append(n)
    c.commit()
    return added


def status(c, service=None):
    q = "SELECT n.service, s.container, n.name, n.status, n.detail, n.updated FROM names n JOIN services s ON s.name=n.service"
    rows = c.execute(q + (" WHERE n.service=?" if service else "") + " ORDER BY n.service, n.name",
                     (service,) if service else ()).fetchall()
    return [dict(r) for r in rows]


def queue(c, service, name, op, value=None):
    """Hand one change to the host. The value goes to a memory-backed file, never the database."""
    row = c.execute("SELECT container FROM services WHERE name=?", (service,)).fetchone()
    item = secrets.token_hex(12)
    os.makedirs(OUTBOX, mode=0o700, exist_ok=True)
    old = c.execute("SELECT item FROM names WHERE service=? AND name=?", (service, name)).fetchone()
    if old and old["item"]:
        drop(old["item"])
    path = os.path.join(OUTBOX, item + ".json")
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({"id": item, "service": service, "container": row["container"], "name": name,
                   "op": op, "value": value}, f)
    os.rename(path + ".tmp", path)
    c.execute("UPDATE names SET status=?, detail='', item=?, updated=? WHERE service=? AND name=?",
              ("delivering" if op == "set" else "removing", item, int(time.time()), service, name))
    c.commit()


def drop(item):
    try:
        os.unlink(os.path.join(OUTBOX, item + ".json"))
    except FileNotFoundError:
        pass


def recover(c):
    """After a restart the memory-backed outbox is empty: anything in flight was lost."""
    for r in c.execute("SELECT service,name,item,status,in_file FROM names WHERE status IN ('delivering','removing')").fetchall():
        if not os.path.exists(os.path.join(OUTBOX, (r["item"] or "x") + ".json")):
            c.execute("UPDATE names SET status=?, detail=?, item=NULL WHERE service=? AND name=?",
                      ("set" if r["in_file"] else "requested",
                       "the last change was lost in a restart; enter it again", r["service"], r["name"]))
    c.commit()
