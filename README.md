# local-llm-stack

A fully self-hosted AI assistant running on consumer GPUs with Docker Compose. Runs Qwen4-35B-A3B (a 35B mixture-of-experts model with vision and thinking) at ~75 tokens/second with 64K context, web search, multi-device access, and an autonomous AI agent.

Built on a Ryzen 5 3600 + RTX 3090 Ti (24GB) with a secondary RTX 2080 for display. The entire stack runs in Docker on WSL2 and is accessible from any device via Cloudflare Tunnel.

**[Read the full build story](blog/building-my-local-ai-stack.md)**

## Architecture

```mermaid
flowchart TD
    A["Browser (any device)"] --> B["Cloudflare Tunnel (HTTPS)"]
    B --> C["Open WebUI :3000"]
    C --> L["llama.cpp llama-server :8020<br/>Qwen4-35B-A3B"]
    L --> E["RTX 3090 Ti 24GB - Dedicated AI"]
    L -.->|"engram table, lazy from SSD"| S["CPU / NVMe"]
    C --> F["SearXNG :8080"]
    F --> G["Redis (cache)"]
    H["Hermes Agent (Discord bot)"] --> L
    I["RTX 2080 8GB - Display only"] -.->|"no AI workloads"| I
```

## Hardware

| Component | Spec | Role |
|-----------|------|------|
| AI GPU (CUDA 0) | NVIDIA RTX 3090 Ti, 24GB VRAM | AI inference only (`CUDA_VISIBLE_DEVICES=0`, no display) |
| Display GPU (CUDA 1) | NVIDIA RTX 2080, 8GB VRAM | Display + gaming only |
| CPU | AMD Ryzen 5 3600, 6c/12t | Prompt processing, Docker, networking |
| RAM | 24GB allocated to WSL2 | Open WebUI, SearXNG, system services |
| Storage | NVMe, ext4 inside WSL2 | GGUF model files (~33GB for Qwen4 IQ4_XS) |
| OS | Windows + WSL2 (Ubuntu 24.04) | Split workload across both environments |

## Stack Components

| Service | Image | Purpose |
|---------|-------|---------|
| **llama-server** | `ghcr.io/ggml-org/llama.cpp` (pinned) | OpenAI-compatible inference for Qwen4-35B-A3B |
| **Open WebUI** | `ghcr.io/open-webui/open-webui:latest` | ChatGPT-like web frontend with conversation history |
| **SearXNG** | `searxng/searxng:latest` | Privacy-respecting meta-search for web search |
| **Redis** | `valkey/valkey:8-alpine` | SearXNG result cache |
| **Hermes Agent** | Custom (Nous Research base) | Autonomous AI agent with Discord, GitHub, and calendar integration |
| **MCPO** | Custom | MCP-to-OpenAPI proxy for tool integrations |

## Quick Start

### Prerequisites

- NVIDIA GPU with 24GB VRAM (the default config peaks at ~21GB)
- ~16GB system RAM free and ~35GB of SSD for the model
- Docker + Docker Compose with NVIDIA Container Toolkit
- WSL2 (if on Windows) or native Linux

### Setup

```bash
git clone https://github.com/anbarsaleem/local-llm-stack.git
cd local-llm-stack

# Configure your environment
cp .env.example .env
# Edit .env with your API keys and tokens

# Generate SearXNG secret key
sed -i "s/change-me-generate-a-random-hex-string/$(openssl rand -hex 32)/" \
  searxng/settings.yml

# Download the model (~33GB): weights + engram shard, and the vision projector
hf download unsloth/Qwen4-35B-A3B-GGUF --include "UD-IQ4_XS/*" \
  --local-dir ~/models/qwen4-35b-a3b-gguf
hf download unsloth/Qwen4-35B-A3B-GGUF mmproj-F16.gguf \
  --local-dir ~/models/qwen4-35b-a3b-gguf
echo "MODELS_DIR=$HOME/models" >> .env

# Start the stack (llama-server takes a few minutes to load on first start)
docker compose up -d

# Access the UI
open http://localhost:3000
```

The first registered account becomes admin. Disable public signups after creating your account in Admin Panel > Settings > General.

### Model Storage

Models are read from `MODELS_DIR` (set in `.env`, default `./models`) and mounted read-only at `/models`. Keep them on the ext4 filesystem, not a Windows drive mount.

## Model: Qwen4-35B-A3B

A 35B mixture-of-experts model with only 3B parameters active per token, vision, tool calling and adjustable thinking. Three architecture details make it a good fit for a single 24GB card:

- **Few active parameters:** decode runs at ~75 t/s with thinking off and ~90 t/s with thinking on, on a 3090 Ti.
- **Hybrid attention:** 30 of 40 layers are linear attention (fixed-size state), and the other 10 use sparse attention over at most 2,048 tokens. The KV cache is small, and decode only drops from 74 to 68 t/s between 8K and 60K of context.
- **Engram table:** 20B parameters of n-gram embeddings that are looked up, not computed. They live on the CPU and are read lazily from SSD, so they cost no VRAM.

Compared with the previous default, Qwen3.8-27B (dense, with MTP), on the same card:

| | Qwen3.8-27B | Qwen4-35B-A3B |
|---|---|---|
| Decode, thinking tasks | 67-72 t/s | 89-94 t/s |
| Decode, prose | 45 t/s | 73 t/s |
| Prompt processing at 32K | 1,037 t/s | 3,751 t/s |
| Time to first token, 32K prompt | 31.5 s | 8.7 s |
| Graded task checks passed | 34/42 | 35/41 |
| Max context (this config) | 128K | 64K |

Full results and method: [docs/benchmarks.md](docs/benchmarks.md). The harness is in [bench/](bench/).

## Dual-GPU Setup

If your AI GPU also drives your displays, you will hit OOM crashes during heavy inference because VRAM is shared between the display framebuffer and model weights. The fix: add a cheap second GPU for display only.

See [docs/dual-gpu-setup.md](docs/dual-gpu-setup.md) for the full guide.

## Thinking and Reasoning Effort

Thinking is on by default at Qwen4's `high` effort. Per request:

- Turn it off: `"chat_template_kwargs": {"enable_thinking": false}` (or `"reasoning_effort": "off"`)
- Pick a level: `"reasoning_effort": "low" | "high" | "xhigh"`

The bundled template patch maps other common values (`minimal`, `medium`, `max`, `none`) onto those levels and stops thinking-switch conflicts from returning HTTP 500. Don't set a server-wide effort: see [patches/qwen4-gguf-reasoning-effort-template/PROVENANCE.md](patches/qwen4-gguf-reasoning-effort-template/PROVENANCE.md).

The earlier Qwen3.6-27B + MTP setup is documented in [docs/club-3090.md](docs/club-3090.md).

## Remote Access via Cloudflare Tunnel

Expose your local stack securely over HTTPS without opening any ports.

See [docs/cloudflare-tunnel.md](docs/cloudflare-tunnel.md) for the setup guide.

## Hermes Agent

The stack includes an autonomous AI agent ([Hermes by Nous Research](https://github.com/NousResearch/hermes-agent)) that runs as a Discord bot with access to:

- Local LLM inference (llama.cpp, Qwen4-35B-A3B)
- GitHub (PRs, issues, repos via MCP)
- Google Calendar and Gmail
- Web search via SearXNG
- Full host filesystem access (for workspace management)

See [hermes/config.yaml.example](hermes/config.yaml.example) and [hermes/SOUL.md.example](hermes/SOUL.md.example) for configuration.

## Troubleshooting

**Open WebUI shows "No models available"**
Check that llama-server is healthy: `docker compose ps llama-server`. It takes a few minutes to load on first start. Then verify the connection: `docker exec open-webui curl http://llama-server:8080/v1/models`.

**OOM errors, or prompts suddenly much slower**
On Windows the driver spills over-budget VRAM into system RAM instead of failing, so the symptom is often halved speed rather than a crash. Check peak `nvidia-smi` usage during a long prompt. To free VRAM: lower `-c`, use `--cache-type-k q8_0 --cache-type-v q8_0` (halves the KV cache, ~20% slower decode at 64K), or lower `-ub` to 512 (~15% slower prompt processing).

**Model lands on the wrong GPU under WSL2**
`--gpus device=0` and `device_ids` don't isolate GPUs in WSL2. Keep `CUDA_VISIBLE_DEVICES` set (it is in `docker-compose.yml`) and go by `nvidia-smi` names, since Task Manager numbers GPUs differently.

**Docker won't start in WSL**
If you see `fork/exec docker-credential-desktop.exe: exec format error`, overwrite `~/.docker/config.json` with `{}` to remove the Windows Docker Desktop credential helper reference. Then: `sudo service docker restart`.

**Slow model loading from Windows drives**
WSL2's 9P bridge (DrvFs) is too slow for large model files. Copy your GGUF files to the ext4 filesystem (`/home/` or similar) for ~10x faster load times.

## License

MIT
