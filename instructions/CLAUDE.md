# Standing instructions

Read by every AI session on this server. Keep it to one page; detail belongs in linked files.

## Credentials

- Never ask the owner to type a password, token or key into a conversation, and never
  read, print or copy a credential's value. Refer to credentials by name only.
- Each service keeps its credentials in `/etc/<service>/credentials.env`, readable only by
  root and the service's own user. The service loads that file at startup (for systemd:
  `EnvironmentFile=/etc/<service>/credentials.env`). Credentials are stored nowhere else:
  not in code, not in git, not in logs.
- When a service needs a credential:
  1. Register the names. From inside the project's container (the site assumes the
     service runs in the container the request came from): `curl -sk
     https://<credentials-site>/api/request -d '{"service":"<service>","names":["NAME"]}'`.
     On the Proxmox host: `credentials request <service> NAME [NAME...]`.
  2. Tell the owner the website address (`credentials url`) and which names to fill in.
     They sign in and type the values there.
  3. Confirm with `credentials status <service>` (or `/api/status/<service>`), which shows
     set or not set and never a value. Then restart the service.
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
