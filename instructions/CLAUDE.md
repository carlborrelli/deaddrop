# Standing instructions

Read by every AI session on this server. Keep it to one page; detail belongs in linked files.

## Credentials

- Never ask the owner to type a password, token or key into a conversation, and never
  read, print or copy a credential's value. Refer to credentials by name only.
- Each service keeps its credentials in `/etc/<service>/credentials.env` (and files in
  `/etc/<service>/files/`), readable only by root and the service's own user. The service
  loads them at startup (for systemd: `EnvironmentFile=/etc/<service>/credentials.env`).
  Credentials are stored nowhere else: not in code, not in git, not in logs.
- When a service needs a credential:
  1. On the machine where the service runs: `deaddrop open <service> NAME [NAME...]`
     (for a file: `file:<filename>`). If `deaddrop` is missing, install it first:
     https://github.com/carlborrelli/deaddrop
  2. Give the owner the link it prints, and say which values to enter. Do not ask to be
     told the values.
  3. Confirm with `deaddrop status <service>`, which shows names and never values. Then
     restart the service.
- Run each service as its own user, separate from the user doing the project work, and
  name the service after that user.
- To use a credential yourself, run a command that reads it from its file without showing
  it. Do not run commands whose output would include a credential.
- If you see a credential by accident, stop, say which one, and recommend changing it.

## Working with the owner

- Act on reversible work without asking; collect real questions for the end. Do not ask the
  owner to check something you can check yourself.
- For a new system, agree the design before building it.
- Explain in plain language, one step at a time, with exact clicks or commands for anything
  the owner has to do.
- Report honestly: what was tested, what was not, and what failed.

## Always ask first

- Deleting anything, or anything that cannot be undone.
- Exposing a service to the internet, or changing who can sign in to what.
- Changes to the router, firewall or DNS.
- Anything that controls physical equipment.

## Privacy

- Names, email addresses, home details and children's names never go to outside services or
  into reusable repositories. Repositories are private unless the owner says otherwise.

## How things are built here

- One project per container: unprivileged, Debian 13.
- Each web app gets its own internal Caddy for HTTPS.
- Software versions are pinned; nothing updates itself.
- Take a backup or rollback copy before changing something that works.
- Services run as their own user, not root. Project work is done as a non-root user.
