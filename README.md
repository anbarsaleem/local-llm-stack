# local-llm-stack

A fully self-hosted AI assistant running on consumer GPUs with Docker Compose. Runs 27B parameter models at 60 tokens/second with 98K context, web search, multi-device access, and an autonomous AI agent.

Built on a Ryzen 5 3600 + RTX 3090 Ti (24GB) with a secondary RTX 2080 for display. The entire stack runs in Docker on WSL2 and is accessible from any device via Cloudflare Tunnel.

**[Read the full build story](blog/building-my-local-ai-stack.md)**

## Architecture

```mermaid
flowchart TD
    A["Browser (any device)"] --> B["Cloudflare Tunnel (HTTPS)"]
    B --> C["Open WebUI :3000"]
    C --> D["Ollama :11434"]
    C --> L["llama.cpp + MTP :8020"]
    D --> E["RTX 3090 Ti 24GB - Dedicated AI"]
    L --> E
    C --> F["SearXNG :8080"]
    F --> G["Redis (cache)"]
    H["Hermes Agent (Discord bot)"] --> L
    H --> D
    I["RTX 2080 8GB - Display only"] -.->|"no AI workloads"| I
```

## Hardware

| Component | Spec | Role |
|-----------|------|------|
| GPU 0 | NVIDIA RTX 3090 Ti, 24GB VRAM | AI inference only (`CUDA_VISIBLE_DEVICES=0`, no display) |
| GPU 1 | NVIDIA RTX 2080, 8GB VRAM | Display + gaming only |
| CPU | AMD Ryzen 5 3600, 6c/12t | Prompt processing, Docker, networking |
| RAM | 24GB allocated to WSL2 | Open WebUI, SearXNG, system services |
| Storage | D: drive (436GB) | GGUF model files |
| OS | Windows + WSL2 (Ubuntu 24.04) | Split workload across both environments |

## Stack Components

| Service | Image | Purpose |
|---------|-------|---------|
| **Ollama** | `ollama/ollama:latest` | Primary inference engine with GPU passthrough |
| **Open WebUI** | `ghcr.io/open-webui/open-webui:latest` | ChatGPT-like web frontend with conversation history |
| **SearXNG** | `searxng/searxng:latest` | Privacy-respecting meta-search for web search |
| **Redis** | `valkey/valkey:8-alpine` | SearXNG result cache |
| **Hermes Agent** | Custom (Nous Research base) | Autonomous AI agent with Discord, GitHub, and calendar integration |
| **MCPO** | Custom | MCP-to-OpenAPI proxy for tool integrations |

## Quick Start

### Prerequisites

- NVIDIA GPU with 16GB+ VRAM (24GB recommended for 27B models)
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

# Start the stack
docker compose up -d

# Pull a model
docker exec ollama ollama pull qwen3.6:27b

# Access the UI
open http://localhost:3000
```

The first registered account becomes admin. Disable public signups after creating your account in Admin Panel > Settings > General.

### Model Storage

By default, models are stored at `/mnt/d/ollama-models` (a Windows D: drive mount). Change this path in `docker-compose.yml` under the `ollama` service volumes to match your setup:

```yaml
volumes:
  - /path/to/your/models:/root/.ollama
```

## Model Recommendations

Benchmarked on RTX 3090 Ti (24GB). Only one model runs at a time; Ollama swaps automatically with a 30-90s cold load.

| Task | Model | Speed | Why |
|------|-------|-------|-----|
| Web search, quick Q&A | `gemma4:26b` | ~70 TPS (MoE) | 26B-class intelligence at 4B-class speed |
| Software engineering | `devstral-small-2:24b` | ~25 TPS | Purpose-built for agentic coding, 68% SWE-bench |
| Deep reasoning | `qwq:32b` | ~20 TPS | Matches DeepSeek-R1 671B on math at 1/20th the size |
| General purpose | `qwen3.6:27b-82k` | ~37 TPS | Hybrid DeltaNet, 98K usable context on 24GB |

### Why Qwen3.6-27B for General Purpose

The hybrid DeltaNet + standard attention architecture is the key insight. Only 16 of 64 layers use full attention with KV cache growth. The other 48 use linear attention with fixed-size state. This gives it **4x more context-per-GB** than a standard 32B model:

| Model | KV cache per token | Max usable context on 24GB |
|-------|-------------------|---------------------------|
| Qwen3-32B | 256 KB | ~32K |
| Qwen3-14B | 160 KB | ~65K |
| **Qwen3.6-27B** | **64 KB** | **~98K** |

Full benchmark data: [docs/benchmarks.md](docs/benchmarks.md)

## Dual-GPU Setup

If your AI GPU also drives your displays, you will hit OOM crashes during heavy inference because VRAM is shared between the display framebuffer and model weights. The fix: add a cheap second GPU for display only.

See [docs/dual-gpu-setup.md](docs/dual-gpu-setup.md) for the full guide.

## Alternative Backend: llama.cpp + MTP

For ~60% faster decode speed, you can run [llama.cpp](https://github.com/ggerganov/llama.cpp) with Multi-Token Prediction (MTP) speculative decoding alongside or instead of Ollama.

See [docs/club-3090.md](docs/club-3090.md) for setup instructions.

## Remote Access via Cloudflare Tunnel

Expose your local stack securely over HTTPS without opening any ports.

See [docs/cloudflare-tunnel.md](docs/cloudflare-tunnel.md) for the setup guide.

## Hermes Agent

The stack includes an autonomous AI agent ([Hermes by Nous Research](https://github.com/NousResearch/hermes-agent)) that runs as a Discord bot with access to:

- Local LLM inference (Ollama or llama.cpp)
- GitHub (PRs, issues, repos via MCP)
- Google Calendar and Gmail
- Web search via SearXNG
- Full host filesystem access (for workspace management)

See [hermes/config.yaml.example](hermes/config.yaml.example) and [hermes/SOUL.md.example](hermes/SOUL.md.example) for configuration.

## Troubleshooting

**Open WebUI shows "No models available"**
Check that Ollama is healthy: `docker exec ollama ollama list`. If it shows models, verify the connection: `docker exec open-webui curl http://ollama:11434/v1/models`.

**OOM errors during inference**
Reduce `OLLAMA_CONTEXT_LENGTH` in docker-compose.yml or switch to a smaller model. At 32K context, Qwen3.6 runs at 34 TPS; above 65K it drops to ~15 TPS. If using a single GPU for both display and AI, see the [dual-GPU guide](docs/dual-gpu-setup.md).

**Docker won't start in WSL**
If you see `fork/exec docker-credential-desktop.exe: exec format error`, overwrite `~/.docker/config.json` with `{}` to remove the Windows Docker Desktop credential helper reference. Then: `sudo service docker restart`.

**Slow model loading from Windows drives**
WSL2's 9P bridge (DrvFs) is too slow for large model files. Copy your GGUF files to the ext4 filesystem (`/home/` or similar) for ~10x faster load times.

## License

MIT
