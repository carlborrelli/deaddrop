# Dead Drop

A dead drop is a place to leave a secret for someone else to collect, without the two of you
ever meeting. This is one for a home Proxmox server: a small website where you type passwords and tokens,
so they never have to be typed into an AI conversation.

- An AI (or you) registers the **names** a service needs, e.g. `API_PASSWORD`.
- You sign in to the website and type the **values**.
- A job on the Proxmox host writes each value into `/etc/<service>/credentials.env` inside
  that service's container, readable only by root and the service's own user.
- The website then forgets the value. It keeps names and "set / not set" only, so there is
  no central store of secrets, and its backups contain none.

## Install

On the Proxmox host, as root:

    git clone https://github.com/carlborrelli/deaddrop.git
    cd deaddrop
    ./install.sh

This creates a container called `credentials` (1 core, 512 MB, 4 GB) and installs the
delivery job on the host. Open the address it prints, accept the one-time certificate
warning, and create the account straight away: the first visitor becomes the administrator.
Re-running `install.sh` updates an existing install in place.

To make every AI session on the server follow the rules, copy `instructions/CLAUDE.md` to
`~/.claude/CLAUDE.md` (Claude Code) or to `AGENTS.md` in a project (most other tools).

## Using it

    credentials request my-app API_USERNAME API_PASSWORD   # on the host
    credentials status my-app
    credentials url

From inside a container, with no login (it can add names and see status, never values).
The service is assumed to run in the container the request came from, so there is nothing
to choose:

    curl -sk https://<site>/api/request -d '{"service":"my-app","names":["API_PASSWORD"]}'
    curl -sk https://<site>/api/status/my-app

A systemd service picks the values up with:

    EnvironmentFile=/etc/my-app/credentials.env

Restart the service after a value changes.

## What it does and does not protect

- Values are not shown on any page, not written to the site's database or disk, and not logged.
  Between "Save" and delivery (about a second) they sit in a memory-backed folder.
- An AI working as a non-root user inside a project container cannot read the file.
- **Root on the Proxmox host, human or AI, can read every credential file.** This tool keeps
  credentials out of conversations; it is not a vault.
- Anyone on the local network can register names and see which are set. They cannot read or
  write values. Look at the container a service delivers to before filling in values for a
  service you did not create.
- Values are single-line, up to 8 KB. Multi-line keys are not supported.
- Names that alter how programs run (`PATH`, `LD_*`, `PYTHON*`, ...) are refused.
- The site is plain Python with no third-party packages and no JavaScript.

## Layout

    install.sh                 installer (run on the Proxmox host)
    app/                       the website (runs in the container as user credsite)
    host/deliver.py            delivery job (runs on the host, listens on nothing)
    host/credentials           helper command for the host
    instructions/CLAUDE.md     standing instructions for AI sessions
    HANDOFF.md                 what to give the AI assistant on a server: install and use
