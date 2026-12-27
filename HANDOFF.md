# Handoff: Dead Drop (version 2)

For the AI assistant on a server. Dead Drop lets the owner type passwords, tokens and keys
straight into the machine that needs them, so they are never typed into an AI conversation.

**This replaces the earlier design.** Version 1 had a shared website in a `credentials`
container and a delivery job on the Proxmox host. Version 2 has neither: each machine opens
its own page for a few minutes when a credential is needed, then closes it. There is no
account, nothing central and nothing left running. If version 1 is installed here, see
"Moving from version 1" at the end.

Nothing here refers to any other server.

## Install

Dead Drop is installed on each machine where a project lives.

From the Proxmox host, into chosen containers (or `--all` for every running one):

    git clone https://github.com/carlborrelli/deaddrop.git && cd deaddrop
    ./install-proxmox.sh <container id> [<container id> ...]

Or from inside a container or virtual machine, as root:

    curl -fsSL https://raw.githubusercontent.com/carlborrelli/deaddrop/main/install.sh | bash

It installs one file, `/usr/local/bin/deaddrop`, and a sudo rule so that a non-root user on
that machine can open the page, list names and close it.

## The rule, for every AI on this server

- Do not ask the owner to type a credential into a conversation, and do not read, print or
  copy a credential's value. Refer to credentials by name only.
- When a project needs a credential, follow these steps on the machine where it runs.

### 1. Open the page

    deaddrop open SERVICE FIRST_NAME SECOND_NAME
    deaddrop open SERVICE file:session.json        (for a file, such as a saved sign-in)

- `SERVICE`: lowercase letters, digits and dashes, 2 to 31 characters. **Name it after the
  Unix user the service runs as.** That user's group can then read the result.
- Names: capital letters, digits and underscores, starting with a letter. System names such
  as `PATH`, `HOME`, `LD_*`, `PYTHON*`, `NODE_*` are refused.
- It refuses if you, the caller, belong to the service's group, because you could then read
  what is typed. The service must run as its own user, separate from the user doing the
  project work. If that user does not exist yet, creating it is a job for root.
- With no names (`deaddrop open SERVICE`) the page offers what the service already has, so
  the owner can change a value.

### 2. Give the owner the link

The command prints a link like `https://<address>:8444/<code>/`. Say:

> Open this link, accept the one-time certificate warning, type the values for FIRST_NAME
> and SECOND_NAME, and press Save.

Do not ask to be told the values. The owner must be on the same network as the machine (or
its VPN). The page closes once everything is saved, or after 15 minutes; if it has closed,
run the command again for a new link.

### 3. Confirm, without seeing values

    deaddrop status SERVICE

It lists the names and files that are set, never a value.

### 4. Use them

- Values: `/etc/SERVICE/credentials.env`, one `NAME='value'` per line. Files:
  `/etc/SERVICE/files/<filename>`.
- For a systemd service add `EnvironmentFile=/etc/SERVICE/credentials.env` and restart it.
  Otherwise load the file into the program's environment at startup, as a user allowed to
  read it.
- Owned by root; readable by the group named `SERVICE` if it exists, otherwise by root only.
  A non-root AI cannot read them. That is intended.
- Restart the service after a value changes.
- Never `cat` these files or run anything whose output would include a value.
- Removing a credential is a root command: `deaddrop remove SERVICE NAME`. Ask the owner first.

## Credentials a project already has

If a project keeps credentials somewhere else (a `.env` file, a config file, the code), do
not move them yourself. Tell the owner which names exist and where, open the page for the
same names, and let them re-enter the values. Once the service works from the new file,
remove the old copies and make sure none are in git. Recommend changing any credential
that has been typed into a chat.

## Limits

- Values are a single line, up to 8,000 characters. Anything longer or multi-line is a
  `file:` item, up to 5 MB.
- An AI running as root on the machine can read the files. Dead Drop keeps credentials out
  of conversations; it is not a vault.
- If you see a credential by accident, stop, tell the owner which one, and recommend
  changing it.

To make these rules standing instructions for Claude Code, copy `instructions/CLAUDE.md`
from the repository to `~/.claude/CLAUDE.md`, and give each project's AI the steps above.

## Moving from version 1

If this server has the `credentials` container and the host job from version 1:

1. Install version 2 into each project container (see Install).
2. Credentials already delivered stay where they are and stay valid: version 2 uses the
   same file, `/etc/SERVICE/credentials.env`, in the same format. Check with
   `deaddrop status` inside the container.
3. Replace the instructions you gave each project's AI (the steps that used
   `SITE/api/request` and the shared website) with the steps above. Remove the old site
   address everywhere it was written down.
4. Remove the host job, on the Proxmox host as root:

       systemctl disable --now credentials-deliver
       rm -f /etc/systemd/system/credentials-deliver.service /usr/local/bin/credentials /etc/proxmox-credentials.conf
       rm -rf /usr/local/lib/proxmox-credentials
       systemctl daemon-reload

5. The `credentials` container holds no credential values, only names. Ask the owner
   before destroying it, then stop and destroy it.
6. Test with a made-up value: open the page from a project container as its non-root user,
   save a fake value through the link, confirm `deaddrop status` lists it and that the
   non-root user cannot read the file, then remove it as root.
