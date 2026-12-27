# Handoff: set up and use Dead Drop on this Proxmox server

For the AI assistant on a Proxmox server. Dead Drop is a small website where the server's
owner types passwords, tokens and API keys, so they are never typed into an AI
conversation. You register the names a service needs; the owner types the values; the
values are delivered into a file in the service's container; you never see them.

Nothing here refers to any other server. Everything runs on this one.

## Part 1: install it (once, on the Proxmox host, as root)

    git clone https://github.com/carlborrelli/deaddrop.git
    cd deaddrop && ./install.sh

This creates a small container called `credentials` and a delivery job on the host. If a
container with that name already exists, pass `--name <other-name>`.

The installer prints the website address. Tell the owner to open it, accept the one-time
certificate warning, and create the account straight away: the first visitor becomes the
administrator. You can print the address again at any time with:

    credentials url

Wherever this document says `SITE`, use that address (it looks like `https://<address>`).
When you pass these instructions to an AI working inside a container, replace `SITE` with
the real address first: it cannot run `credentials url` itself.

## Part 2: the rule, for every AI on this server

- Do not ask the owner to type a credential into a conversation, and do not read, print or
  copy a credential's value. Refer to credentials by name only.
- When a project needs a credential, follow the four steps below.

### Step 1: register the names

From inside the project's container (no login needed):

    curl -sk SITE/api/request -d '{"service":"SERVICE","names":["FIRST_NAME","SECOND_NAME"]}'

Or on the Proxmox host:

    credentials request SERVICE FIRST_NAME SECOND_NAME

- `SERVICE`: a short name for the project, lowercase letters, digits and dashes (2 to 31
  characters). If the service runs as its own Unix user, use that user's name: the file is
  then readable by that user's group.
- Names: capital letters, digits and underscores, starting with a letter, for example
  `API_TOKEN`. System names such as `PATH`, `HOME`, `LD_*`, `PYTHON*`, `NODE_*` are refused.
- A request made from inside a container is assigned to that container; it cannot choose
  another. A request from the host is matched to a container named after the service. If
  the reply or the page says the container is not chosen yet, ask the owner to pick it on
  the page.
- `-k` is needed because the site uses its own local certificate.

### Step 2: tell the owner

> Go to SITE, sign in, and under **SERVICE** enter values for FIRST_NAME and SECOND_NAME,
> then press Save.

Do not ask to be told the values.

### Step 3: confirm, without seeing values

    curl -sk SITE/api/status/SERVICE        (or on the host: credentials status SERVICE)

Each name shows `requested` (not entered yet), `delivering`, `set` or `failed`. It never
shows a value. Continue when everything needed is `set`.

### Step 4: use them

The values are in `/etc/SERVICE/credentials.env` inside the service's container, one
`NAME='value'` per line.

- For a systemd service, add `EnvironmentFile=/etc/SERVICE/credentials.env` to the unit and
  restart it. systemd reads the file itself, so this works whatever user the service runs as.
- For anything else, load the file into the program's environment at startup (in a shell:
  `set -a; . /etc/SERVICE/credentials.env; set +a`), run by a user allowed to read it.
- The file is owned by root. If a Unix group named `SERVICE` exists in the container, that
  group can read it; otherwise only root can. An AI working as a non-root user cannot read
  it, and that is intended.
- Restart the service after a value changes.
- Never `cat` the file or run anything whose output would include a value.

## Credentials a project already has

If a project already keeps credentials somewhere (a `.env` file, a config file, the code),
do not move them yourself. Tell the owner which names exist and where, register the same
names, and let them re-enter the values. Once the service works from the new file, remove
the old copies and make sure none are in git. Recommend changing any credential that has
been typed into a chat.

## Limits

- Values are a single line, up to 8,000 characters. For a multi-line key or a file, stop
  and ask the owner.
- The site is reachable on the local network only. Reserve the container's address on the
  router so it does not change.
- Root on the Proxmox host can read every credential file. Dead Drop keeps credentials out
  of conversations; it is not a vault.
- If you see a credential by accident, stop, tell the owner which one, and recommend
  changing it.

To make these rules standing instructions for Claude Code, copy `instructions/CLAUDE.md`
from the repository to `~/.claude/CLAUDE.md`.
