# Remote Access via Cloudflare Tunnel

Access your local LLM stack from any device over HTTPS without exposing any ports to the public internet.

## How It Works

Cloudflare Tunnel creates an outbound-only connection from your machine to Cloudflare's network. No inbound ports are opened on your firewall. Traffic flows:

```
Phone/Laptop --> your-domain.com --> Cloudflare (TLS) --> Tunnel --> localhost:3000
```

## Prerequisites

- A domain managed by Cloudflare (free tier works)
- `cloudflared` installed in WSL2 or on your Linux host

## Setup

### 1. Install cloudflared

```bash
curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 \
  -o /usr/local/bin/cloudflared
chmod +x /usr/local/bin/cloudflared
```

### 2. Authenticate

```bash
cloudflared tunnel login
```

This opens a browser to authorize cloudflared with your Cloudflare account.

### 3. Create a tunnel

```bash
cloudflared tunnel create local-llm
```

Note the tunnel UUID printed in the output.

### 4. Configure the tunnel

Create `~/.cloudflared/config.yml`:

```yaml
tunnel: YOUR-TUNNEL-UUID
credentials-file: /home/YOUR-USER/.cloudflared/YOUR-TUNNEL-UUID.json

ingress:
  - hostname: ai.yourdomain.com
    service: http://localhost:3000
  - service: http_status:404
```

### 5. Create DNS record

```bash
cloudflared tunnel route dns local-llm ai.yourdomain.com
```

This creates a CNAME record pointing to `YOUR-TUNNEL-UUID.cfargotunnel.com` with Cloudflare proxy enabled.

### 6. Start the tunnel

```bash
nohup cloudflared tunnel run &
```

Your stack is now accessible at `https://ai.yourdomain.com`.

### 7. (Optional) Run as a systemd service

```bash
sudo cloudflared service install
sudo systemctl enable cloudflared
sudo systemctl start cloudflared
```

## Security

1. **Open WebUI authentication** is your first line of defense. The first registered account becomes admin. Disable public signups immediately.

2. **Cloudflare Access** (recommended) adds a second authentication layer. Create an Access policy on your subdomain to require email OTP or SSO before the tunnel is even reached.

3. **No exposed ports** - the tunnel is outbound-only. Nothing is listening on your public IP.

## Troubleshooting

**Domain not resolving**: Verify the CNAME record exists in your Cloudflare DNS dashboard. It should point to `YOUR-UUID.cfargotunnel.com` with the orange cloud (proxy) enabled.

**Connection refused**: Make sure Open WebUI is running on port 3000 and cloudflared can reach it: `curl http://localhost:3000`.

**Tunnel dies after closing terminal**: Use `nohup` or install as a systemd service (step 7 above).
