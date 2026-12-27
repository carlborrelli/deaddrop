#!/usr/bin/env python3
"""The credentials website. Standard library only, no JavaScript.

A person signs in and types values. Values are write-only: they are queued for the Proxmox
host to deliver into the service's own file, then forgotten. No page ever shows a value.
An AI (or anyone on the local network) can register which names a service needs and can
see whether each is set; that interface cannot read or write a value.
"""
import hashlib, hmac, html, json, os, secrets, time, urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import common

PORT = int(os.environ.get("CRED_PORT", "8081"))
SESSION_HOURS = 12
MAX_BODY = 65536

CSS = """
:root{color-scheme:light dark;--bg:#f6f7f9;--card:#fff;--line:#d9dde3;--text:#1c2430;--dim:#5d6878;--ok:#1a7f4b;--warn:#a15c00;--bad:#b3261e;--accent:#2457c5}
@media(prefers-color-scheme:dark){:root{--bg:#14171c;--card:#1d2128;--line:#343a44;--text:#e6e9ee;--dim:#9aa4b2;--ok:#5bd28f;--warn:#f0b35a;--bad:#ff8a80;--accent:#8fb0ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:16px/1.5 system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:24px 16px 64px}h1{font-size:1.4rem;margin:0}h2{font-size:1.15rem;margin:0}
header{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:20px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:0 0 16px}
.dim{color:var(--dim);font-size:.9rem}.row{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,.9fr) minmax(0,1.4fr) auto;gap:10px;align-items:center;padding:8px 0;border-top:1px solid var(--line)}
@media(max-width:640px){.row{grid-template-columns:1fr}}
code{font:0.92em ui-monospace,monospace;overflow-wrap:anywhere}
select,input[type=text],input[type=password]{width:100%;padding:8px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--text);font:inherit}
button{padding:8px 14px;border-radius:6px;border:1px solid var(--accent);background:var(--accent);color:#fff;font:inherit;cursor:pointer}
@media(prefers-color-scheme:dark){button{color:#10141a}}
button.plain{background:none;color:var(--dim);border-color:var(--line);padding:4px 10px;font-size:.85rem}
.set{color:var(--ok)}.wait{color:var(--warn)}.failed{color:var(--bad)}.msg{border-left:4px solid var(--bad);padding:8px 12px;margin:0 0 16px;background:var(--card)}
.inline{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:12px}.inline input,.inline select{flex:1;min-width:140px}
form.narrow{max-width:380px}label{display:block;margin:12px 0 4px}
"""


def page(title, body, refresh=False):
    r = '<meta http-equiv="refresh" content="2">' if refresh else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">{r}'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title>'
            f'<style>{CSS}</style></head><body><main>{body}</main></body></html>').encode()


def hash_pw(pw, salt):
    return hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, maxmem=2**26, dklen=32)


def when(ts):
    return time.strftime("%b %-d, %Y %H:%M", time.localtime(ts))


class H(BaseHTTPRequestHandler):
    server_version = "credentials"
    sys_version = ""

    def log_message(self, fmt, *a):  # request lines only; bodies are never logged
        print(f"{self.client()} {self.command} {self.path.split('?')[0]} {a[1] if len(a) > 1 else ''}", flush=True)

    def client(self):
        return (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[-1].strip()

    # ---- plumbing
    def send(self, code, body=b"", ctype="text/html; charset=utf-8", extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, to, extra=()):
        self.send(303, b"", extra=(("Location", to),) + tuple(extra))

    def api(self, code, obj):
        self.send(code, (json.dumps(obj) + "\n").encode(), "application/json")

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise ValueError("too large")
        return self.rfile.read(n)

    def form(self):
        return {k: v[0] for k, v in urllib.parse.parse_qs(self.body().decode(), keep_blank_values=True).items()}

    def session(self, c):
        ck = cookies.SimpleCookie(self.headers.get("Cookie") or "")
        if "s" not in ck:
            return None
        sid = hashlib.sha256(ck["s"].value.encode()).hexdigest()
        return c.execute("SELECT * FROM sessions WHERE id=? AND expires>?", (sid, int(time.time()))).fetchone()

    # ---- routes
    def do_GET(self):
        c = common.db()
        path = self.path.split("?")[0]
        if path.startswith("/api/status"):
            svc = path[len("/api/status"):].strip("/") or None
            return self.api(200, [{k: r[k] for k in ("service", "name", "status")} for r in common.status(c, svc)])
        has_user = c.execute("SELECT count(*) FROM users").fetchone()[0]
        if path == "/setup" and not has_user:
            return self.send(200, self.account_form("Create the administrator account", "/setup", new=True))
        if not has_user:
            return self.redirect("/setup")
        s = self.session(c)
        if path == "/login" and not s:
            return self.send(200, self.account_form("Sign in", "/login"))
        if not s:
            return self.redirect("/login")
        if path == "/":
            return self.send(200, self.dashboard(c, s, "w=1" in self.path))
        self.redirect("/")

    def do_POST(self):
        c = common.db()
        path = self.path.split("?")[0]
        try:
            if path == "/api/request":
                return self.api_request(c)
            f = self.form()
        except Exception:
            return self.send(400, page("Error", "<p>Bad request.</p>"))
        if path == "/setup":
            return self.create_account(c, f)
        if path == "/login":
            return self.login(c, f)
        s = self.session(c)
        if not s or not hmac.compare_digest(f.get("csrf", ""), s["csrf"]):
            return self.redirect("/login")
        if path == "/logout":
            c.execute("DELETE FROM sessions WHERE id=?", (s["id"],)); c.commit()
            return self.redirect("/login")
        err = self.change(c, path, f)
        self.redirect("/?" + urllib.parse.urlencode({"e": err} if err else {"w": "1"}))

    def api_request(self, c):
        try:
            d = json.loads(self.body())
            # A request can only be for the container it comes from; it cannot name another one.
            mine = common.guess_container(c, "", self.client())
            row = c.execute("SELECT container FROM services WHERE name=?", (d.get("service"),)).fetchone()
            if d.get("container") and d["container"] != mine:
                raise ValueError("a request cannot choose a container; it applies to the one it comes from")
            if row and row["container"] and row["container"] != mine:
                raise ValueError("that service belongs to another container")
            added = common.request_names(c, d.get("service"), list(d.get("names") or []), None, self.client(), self.client())
            target = c.execute("SELECT container FROM services WHERE name=?", (d["service"],)).fetchone()["container"]
        except (ValueError, TypeError, AttributeError) as e:
            return self.api(400, {"error": str(e)})
        self.api(200, {"service": d["service"], "added": added, "container": target or "not chosen yet",
                       "next": "ask the person to sign in to this site and enter the values"})

    # ---- accounts
    def account_form(self, title, action, new=False, err=""):
        e = f'<p class="msg">{html.escape(err)}</p>' if err else ""
        hint = ('<p class="dim">This is the only account. Choose a password of at least 8 characters '
                'and keep it in your password manager.</p>') if new else ""
        ac = "new-password" if new else "current-password"
        return page(title, f'<h1>Dead Drop</h1><div class="card" style="margin-top:20px"><h2>{title}</h2>{e}{hint}'
                    f'<form class="narrow" method="post" action="{action}"><label for="u">Username</label>'
                    f'<input id="u" type="text" name="username" autocomplete="username" required autofocus>'
                    f'<label for="p">Password</label><input id="p" type="password" name="password" autocomplete="{ac}" required>'
                    f'<div class="inline"><button>{"Create account" if new else "Sign in"}</button></div></form></div>')

    def start_session(self, c, username):
        tok, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        c.execute("DELETE FROM sessions WHERE expires<?", (int(time.time()),))
        c.execute("INSERT INTO sessions VALUES(?,?,?,?)", (hashlib.sha256(tok.encode()).hexdigest(), username, csrf,
                                                           int(time.time()) + SESSION_HOURS * 3600))
        c.commit()
        self.redirect("/", (("Set-Cookie", f"s={tok}; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age={SESSION_HOURS*3600}"),))

    def create_account(self, c, f):
        if c.execute("SELECT count(*) FROM users").fetchone()[0]:
            return self.redirect("/login")
        u, p = f.get("username", "").strip(), f.get("password", "")
        if not (1 <= len(u) <= 64) or len(p) < 8:
            return self.send(200, self.account_form("Create the administrator account", "/setup", True,
                                                    "Enter a username and a password of at least 8 characters."))
        salt = secrets.token_bytes(16)
        c.execute("INSERT INTO users VALUES(?,?,?)", (u, salt, hash_pw(p, salt))); c.commit()
        self.start_session(c, u)

    def login(self, c, f):
        now = int(time.time())
        c.execute("DELETE FROM fails WHERE ts<?", (now - 600,))
        if c.execute("SELECT count(*) FROM fails").fetchone()[0] >= 8:
            c.commit()
            return self.send(429, self.account_form("Sign in", "/login", err="Too many failed attempts. Wait ten minutes."))
        r = c.execute("SELECT * FROM users WHERE username=?", (f.get("username", "").strip(),)).fetchone()
        good = hmac.compare_digest(hash_pw(f.get("password", ""), r["salt"] if r else b"x" * 16), r["hash"] if r else b"")
        if not good:
            c.execute("INSERT INTO fails VALUES(?)", (now,)); c.commit()
            return self.send(401, self.account_form("Sign in", "/login", err="Wrong username or password."))
        self.start_session(c, r["username"])

    # ---- changes (signed in, CSRF checked)
    def change(self, c, path, f):
        parts = path.strip("/").split("/")
        if parts == ["service", "add"]:
            try:
                common.request_names(c, f.get("service", "").strip(), [], f.get("container", "").strip() or None, "you")
            except ValueError as e:
                return str(e)
            return None
        if len(parts) != 3 or parts[0] != "service":
            return "unknown action"
        svc, act = parts[1], parts[2]
        if not c.execute("SELECT 1 FROM services WHERE name=?", (svc,)).fetchone():
            return "no such service"
        if act == "container":
            h = f.get("container", "").strip()
            known = common.known_containers(c)
            if not common.HOST_RE.match(h) or (known and h not in known):
                return "choose one of the running containers"
            c.execute("UPDATE services SET container=? WHERE name=?", (h, svc)); c.commit()
        elif act == "save":
            new = f.get("new_name", "").strip().upper()
            if new:
                try:
                    common.request_names(c, svc, [new], None, "you")
                except ValueError as e:
                    return str(e)
            todo = [(k[2:], v) for k, v in f.items() if k.startswith("v_") and v]
            if new and f.get("new_value"):
                todo.append((new, f["new_value"]))
            if todo and not c.execute("SELECT container FROM services WHERE name=?", (svc,)).fetchone()["container"]:
                return f"{svc}: choose the container it runs in first"
            for name, value in todo:
                if not c.execute("SELECT 1 FROM names WHERE service=? AND name=?", (svc, name)).fetchone():
                    continue
                p = common.value_problem(value)
                if p:
                    return f"{name}: {p}"
                common.queue(c, svc, name, "set", value)
        elif act == "remove":
            r = c.execute("SELECT in_file FROM names WHERE service=? AND name=?", (svc, f.get("name", ""))).fetchone()
            if r and r["in_file"]:
                common.queue(c, svc, f["name"], "unset")
            elif r:
                c.execute("DELETE FROM names WHERE service=? AND name=?", (svc, f["name"])); c.commit()
        elif act == "delete":
            if c.execute("SELECT count(*) FROM names WHERE service=?", (svc,)).fetchone()[0]:
                return "remove the service's names first"
            c.execute("DELETE FROM services WHERE name=?", (svc,)); c.commit()
        else:
            return "unknown action"
        return None

    # ---- the one page
    def dashboard(self, c, s, watching):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
        csrf = f'<input type="hidden" name="csrf" value="{s["csrf"]}">'
        out = [f'<header><h1>Dead Drop <span class="dim">credentials</span></h1><form method="post" action="/logout">{csrf}'
               f'<button class="plain">Sign out {html.escape(s["username"])}</button></form></header>']
        if q.get("e"):
            out.append(f'<p class="msg">{html.escape(q["e"][0])}</p>')
        out.append('<p class="dim">Type a value and press Save. It is delivered to the service\'s own file on its '
                   'container and then forgotten here. Values are never shown again; to change one, enter it again.</p>')
        busy = False
        known = list(common.known_containers(c))

        def picker(current, label):
            if not known:  # the host has not reported yet: fall back to typing the name
                return (f'<input type="text" name="container" value="{html.escape(current)}" '
                        f'placeholder="container hostname" aria-label="{label}">')
            opts = ['<option value="">choose a container…</option>'] if current not in known else []
            if current and current not in known:
                opts.append(f'<option value="{html.escape(current)}" selected>{html.escape(current)} (not running)</option>')
            opts += [f'<option value="{html.escape(h)}"{" selected" if h == current else ""}>{html.escape(h)}</option>' for h in known]
            return f'<select name="container" aria-label="{label}" required>{"".join(opts)}</select>'

        for sv in c.execute("SELECT * FROM services ORDER BY name").fetchall():
            n = html.escape(sv["name"])
            rows = []
            for r in c.execute("SELECT * FROM names WHERE service=? ORDER BY name", (sv["name"],)).fetchall():
                st, cls = {"requested": ("Not set", "wait"), "delivering": ("Delivering…", "wait"),
                           "removing": ("Removing…", "wait"), "set": (f"Set {when(r['updated'])}", "set"),
                           "failed": ("Failed", "failed")}[r["status"]]
                busy = busy or r["status"] in ("delivering", "removing")
                detail = f'<br><span class="dim">{html.escape(r["detail"])}</span>' if r["detail"] else ""
                nm = html.escape(r["name"])
                rows.append(f'<div class="row"><code>{nm}</code><span class="{cls}">{st}{detail}</span>'
                            f'<input form="save-{n}" type="password" name="v_{nm}" autocomplete="off" '
                            f'placeholder="{"new value" if r["in_file"] else "value"}" aria-label="Value for {nm}">'
                            f'<form method="post" action="/service/{n}/remove">{csrf}<input type="hidden" name="name" value="{nm}">'
                            f'<button class="plain" aria-label="Remove {nm}">Remove</button></form></div>')
            by = f' · requested by {html.escape(sv["requested_by"] or "")}' if sv["requested_by"] not in (None, "you") else ""
            empty = (f'<form method="post" action="/service/{n}/delete">{csrf}<button class="plain">Delete service</button></form>'
                     if not rows else "")
            out.append(
                f'<section class="card"><header style="margin-bottom:8px"><h2>{n}</h2>{empty}</header>'
                + (f'<p class="dim">Delivered to <code>/etc/{n}/credentials.env</code> on container '
                   f'<code>{html.escape(sv["container"])}</code>{by}</p>' if sv["container"] else
                   f'<p class="failed">Choose the container this service runs in, below, before entering values.{by}</p>')
                + f'{"".join(rows)}'
                f'<form id="save-{n}" method="post" action="/service/{n}/save" autocomplete="off">{csrf}'
                f'<div class="inline"><input type="text" name="new_name" placeholder="ADD_A_NAME" aria-label="New name" autocapitalize="characters">'
                f'<input type="password" name="new_value" placeholder="its value (optional)" aria-label="Value for the new name" autocomplete="off">'
                f'<button>Save</button></div></form>'
                f'<form method="post" action="/service/{n}/container">{csrf}<div class="inline">'
                f'<span class="dim">Container:</span>{picker(sv["container"], "Container for " + n)}'
                f'<button class="plain">Change</button></div></form></section>')
        out.append(f'<section class="card"><h2>Add a service</h2><form method="post" action="/service/add">{csrf}'
                   f'<div class="inline"><input type="text" name="service" placeholder="service name, e.g. my-app" aria-label="Service name" required>'
                   f'{picker("", "Container the service runs in")}'
                   f'<button>Add</button></div></form></section>')
        if busy:
            out.append('<p class="dim">Waiting for the Proxmox host to deliver. If this does not clear within a few '
                       'seconds, the delivery service on the host is not running.</p>')
        return page("Credentials", "".join(out), refresh=busy and watching)


if __name__ == "__main__":
    common.recover(common.db())
    os.makedirs(common.OUTBOX, mode=0o700, exist_ok=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
