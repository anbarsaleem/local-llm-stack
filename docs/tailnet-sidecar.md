# A Separate Tailnet Identity for Hermes

Hermes runs with host networking. Without anything else, every SSH session it opens to another
machine on your [Tailscale](https://tailscale.com) network comes from the host's own identity,
with all the access your user has.

The `tailscale-hermes` sidecar gives the agent its own tailnet node, tagged `tag:hermes`. Your
tailnet policy can then decide exactly which machines and ports the agent may reach, and its
SSH sessions show up as the agent rather than as you.

## Design

- **Userspace networking plus SOCKS5.** No TUN device, no `NET_ADMIN`, and no routes on the host.
  Nothing goes through the sidecar unless a client explicitly uses its proxy.
- **Loopback only.** The SOCKS5 port is published on `127.0.0.1:1055`. Hermes shares the host's
  network namespace, so it dials it directly.
- **SSH through the proxy.** An `ssh_config` drop-in sends selected hosts through the sidecar
  with `nc -X 5`. Netcat (`netcat-openbsd`) is installed in the Hermes image for this.
- **Tailscale SSH for auth.** The tailnet policy grants `tag:hermes` SSH access. No SSH keys
  are copied anywhere.

## Setup

1. **Allow the tag and its SSH access** in your tailnet policy file. A minimal example:
   ```jsonc
   "tagOwners": { "tag:hermes": ["autogroup:admin"] },
   "ssh": [
     { "action": "accept", "src": ["tag:hermes"], "dst": ["tag:homelab"], "users": ["root"] }
   ]
   ```
   Add matching `grants` or `acls` so `tag:hermes` reaches port 22 on those machines and
   nothing else you don't intend.

2. **Mint an auth key** for `tag:hermes` (Admin console → Settings → Keys, tagged and reusable)
   and add it to `.env`:
   ```bash
   COMPOSE_PROFILES=tailscale
   TS_AUTHKEY=tskey-auth-...
   ```

3. **Write the SSH drop-in.** Copy `hermes/ssh/50-homelab.conf.example` to
   `hermes/ssh/50-homelab.conf` (gitignored) and fill in your hosts' tailnet IPs.

4. **Mount it** with a `docker-compose.override.yml` (gitignored, merged automatically):
   ```yaml
   services:
     hermes-agent:
       volumes:
         - ./hermes/ssh/50-homelab.conf:/etc/ssh/ssh_config.d/50-homelab.conf:ro
   ```

5. `docker compose up -d`, then check from inside Hermes: `ssh nas hostname`.

The node's state lives in `hermes/tailscale-state/` (gitignored), so it keeps the same identity
across restarts.
