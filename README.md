# Dead Drop

A dead drop is a place to leave a secret for someone else to collect, without the two of you
ever meeting. This is one for a home server: a page that opens for a few minutes so you can
type a password, token or key straight into the machine that needs it, without typing it
into an AI conversation.

1. The AI working on a project runs `deaddrop open my-app API_TOKEN DB_PASSWORD`.
2. It gives you a link. You open it, type the values, press Save.
3. The values are written to `/etc/my-app/credentials.env` on that machine, readable by
   root and the service's own user, and the page closes.

There is no account, no central store and nothing left running. The link is the login: it
contains a one-time code and stops working when the page closes (when everything is saved,
or after 15 minutes).

## Install

On the machine where the project lives (a container, a virtual machine, any Linux box), as root:

    curl -fsSL https://raw.githubusercontent.com/carlborrelli/deaddrop/main/install.sh | bash

On a Proxmox host, to install into containers from outside:

    git clone https://github.com/carlborrelli/deaddrop.git && cd deaddrop
    ./install-proxmox.sh 101 102        # these containers
    ./install-proxmox.sh --all          # every running container

It installs one file, `/usr/local/bin/deaddrop` (Python, standard library only), and a sudo
rule that lets any user on that machine open the page, list names and close it.

## Use

    deaddrop open my-app API_TOKEN DB_PASSWORD      # values
    deaddrop open my-app file:session.json          # a file (upload or paste)
    deaddrop open my-app                            # change what my-app already has
    deaddrop status my-app                          # names that are set; never values
    deaddrop close                                  # close the page now
    deaddrop remove my-app API_TOKEN                # root only

Values land in `/etc/my-app/credentials.env`, one `NAME='value'` per line, in a form both
systemd and a shell read back exactly. Files land in `/etc/my-app/files/`. For a systemd
service:

    EnvironmentFile=/etc/my-app/credentials.env

Restart the service after a value changes.

## What it protects, and what it does not

- Values are never shown on a page, printed or logged. The log (`journalctl -t deaddrop`)
  records names only.
- The page runs as root, so the user who opened it (the AI) cannot read what is typed or
  inspect the page's process.
- Files are owned by root. If a Unix group named after the service exists, that group can
  read them; otherwise only root can. Name the service after the user it runs as.
- It refuses to open for a service whose group the caller belongs to, since the caller
  could then read the result. Run the service as its own user, not as the user doing the work.
- Removing a credential cannot be done through the sudo rule or from the page.
- **An AI running as root on the machine can read the files.** Dead Drop keeps credentials
  out of conversations; it is not a vault.
- Whoever has the link can write values while the page is open. They cannot read any.
- The page uses a certificate the machine issues to itself, so the browser warns once per
  machine. It listens on port 8444 (or another free port) only while open.
- Values are single-line, up to 8,000 characters. Anything longer or multi-line is a file
  item (up to 5 MB).

## Files

    deaddrop                   the program
    install.sh                 installs it on this machine
    install-proxmox.sh         installs it into Proxmox containers from the host
    HANDOFF.md                 what to give an AI assistant: install and use
    instructions/CLAUDE.md     standing instructions for AI sessions
