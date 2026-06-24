# Building My Local AI Stack: From a Used 3090 to a Self-Hosted AI Assistant

I bought a used RTX 3090 Ti off Facebook Marketplace. A few weeks later, I had a self-hosted AI assistant accessible from any device, running 27B parameter models at 60 tokens per second with 98K context. This is the story of how I got there, every wrong turn included.

## The Starting Point

I was already running a Ryzen 5 3600 build with an RTX 2080. Decent for gaming, but I wanted to run large language models locally. Cloud APIs are great, but I wanted something I owned, something I could experiment with without worrying about per-token costs, rate limits, or sending my data to someone else's server.

The 3090 Ti with its 24GB of VRAM hit the sweet spot: enough memory to run serious models (27B+ parameters at Q4 quantization), available used for a fraction of retail, and compatible with my existing AM4 motherboard. I found one on Facebook Marketplace, tested it, and installed it.

## Chapter 1: Getting Ollama Running

The first thing I installed was [Ollama](https://ollama.com). It wraps llama.cpp with a clean CLI and an OpenAI-compatible API, so you can `ollama pull` a model and start chatting in seconds.

My setup runs on Windows with WSL2 (Ubuntu 24.04). Ollama runs inside Docker with full GPU passthrough via the NVIDIA Container Toolkit. Models are stored on my D: drive and mounted into the container.

The initial config was straightforward:

```yaml
ollama:
  image: ollama/ollama:latest
  environment:
    - OLLAMA_FLASH_ATTENTION=1
    - OLLAMA_NUM_GPU=999       # offload all layers to GPU
    - OLLAMA_KEEP_ALIVE=-1     # keep model in VRAM forever
  volumes:
    - /mnt/d/ollama-models:/root/.ollama
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            capabilities: [gpu]
```

That first `ollama run llama3` moment was genuinely exciting. A 70B-class model running on hardware sitting under my desk, no API key required.

## Chapter 2: Open WebUI and the ChatGPT Experience

Running models from the terminal was fine for testing, but I wanted something closer to the ChatGPT experience: conversation history, markdown rendering, model switching, and access from my phone.

[Open WebUI](https://github.com/open-webui/open-webui) provided exactly that. It connects to Ollama's API and gives you a polished web frontend. I added it to my Docker Compose stack alongside Ollama:

```yaml
open-webui:
  image: ghcr.io/open-webui/open-webui:latest
  environment:
    OLLAMA_BASE_URL: "http://ollama:11434"
    ENABLE_WEB_SEARCH: "true"
    WEB_SEARCH_ENGINE: searxng
  ports:
    - "3000:8080"
```

I also added [SearXNG](https://github.com/searxng/searxng) (a privacy-respecting meta-search engine) and Redis for caching, giving the LLM web search capabilities. The model can search the web, pull in results, and synthesize answers with real-time information.

One gotcha with Open WebUI: many settings are stored in SQLite (`/app/backend/data/webui.db`), not environment variables. Once a value exists in the DB, env vars are ignored on restart. I learned this the hard way when changing `DEFAULT_MODELS` in docker-compose had no effect. The fix is either the Admin UI or updating the DB directly.

## Chapter 3: Model Profiling - Finding the Right Model

With the infrastructure in place, I needed to figure out which model to actually run. I set up a benchmark suite and tested three candidates:

| Model | Size | Quant | GGUF |
|-------|------|-------|------|
| Qwen3-32B | 32B dense | Q4_K_M | 20 GB |
| Qwen3-14B | 14B dense | Q8_0 | 15 GB |
| Qwen3.6-27B | 27B dense | Q4_K_M | 17 GB |

I tested them across three dimensions: software engineering quality (debugging, system design, troubleshooting), token generation speed, and maximum usable context window.

### The Results Surprised Me

Qwen3.6-27B won decisively on quality, scoring 92% keyword coverage on SE tasks versus 78% for both alternatives. It was the only model that produced structured markdown with code blocks in its responses.

But the real revelation was its context window. Despite being a 27B model with 17GB weights, it handled 98K tokens of context on my 24GB card. The 32B model (20GB weights) maxed out around 32K before OOMing.

The secret is Qwen3.6-27B's hybrid architecture. It uses a mix of standard attention and DeltaNet linear attention. Only 16 of its 64 layers use full attention with KV cache growth. The other 48 layers use linear attention with a fixed-size state that doesn't grow with context length. This gives it **4x more context-per-GB** than a standard transformer:

| Model | KV cache per token | Max context on 24GB |
|-------|-------------------|-------------------|
| Qwen3-32B | 256 KB | ~32K |
| Qwen3-14B | 160 KB | ~65K |
| **Qwen3.6-27B** | **64 KB** | **~98K** |

At practical context sizes (4K-32K), it runs at 34-37 tokens per second, which is fully interactive. Even at 65K context it's still usable at 15 TPS.

## Chapter 4: The OOM Wars

This is where things got painful. My stack would crash randomly during long conversations. The `llama-server` process would get killed by the OOM killer, sometimes taking the entire WSL2 instance with it.

Digging through syslog, I found the root cause: WSL2 was capped at 16GB of RAM (50% of my 32GB host). During long multi-turn conversations, the Ollama container would consume 9-13GB of system RAM alongside the GPU memory, hitting the WSL2 memory ceiling and getting killed.

The fixes were layered:

1. **Increased WSL2 memory allocation** - Created `.wslconfig` with `memory=24GB` (up from the default 16GB)
2. **Set Docker container memory limits** - Capped the Ollama container at 20GB instead of the unrestricted 30GB+ it was trying to use
3. **Tuned KV cache quantization** - Switched from FP16 to q4_0 KV cache, trading a tiny bit of attention quality for dramatically less VRAM usage per token

The KV cache quantization was the biggest lever. At q4_0, each token's KV cache entry uses roughly 4x less memory than FP16, which directly translates to either more context or more VRAM headroom.

Later I upgraded to q8_0 KV cache after adding the second GPU freed up enough VRAM to afford it. The quality difference between q4_0 and q8_0 is noticeable in long-context tasks where attention precision matters.

## Chapter 5: The Display Problem

Even after fixing the OOM issues, I had another problem: my monitors would go black during heavy inference.

The RTX 3090 Ti was doing double duty: driving two monitors and running AI inference. When a large context request pushed VRAM usage near the limit, the GPU would deprioritize the display framebuffer. The result: both screens go dark for 5-30 seconds. Sometimes they'd come back on their own. Sometimes I'd have to force a GPU reset.

This happened most often when:
- Loading a new model (17GB GGUF being copied into VRAM)
- Processing a long prompt (KV cache allocation spike)
- Hitting 131K context (which needed essentially all 24GB)

I tried mitigating with Ollama's `OLLAMA_GPU_OVERHEAD=2147483648` (2GB reserve), which tells Ollama to leave 2GB of VRAM free for non-inference use. It helped with the smaller spikes but ate into my usable context window and didn't prevent the larger ones.

## Chapter 6: The Dual-GPU Solution

The real fix was simple: buy a second GPU for display and let the 3090 Ti run headless.

I already had my RTX 2080 from before the 3090 Ti upgrade. I installed both GPUs, connected all monitors to the 2080, and used `CUDA_VISIBLE_DEVICES=0` to pin all AI workloads to the 3090 Ti.

The results were immediate:

| Metric | Before (single GPU) | After (dual GPU) |
|--------|-------------------|-----------------|
| 131K context | OOM crash, displays die | Works (25 tok/s at high fill) |
| 98K context | Risky, occasional display flicker | 62 tok/s short, 29 tok/s at 90% fill |
| GPU overhead reserve | 2GB (required) | 0GB (unnecessary) |
| Available VRAM | ~22GB effective | Full 24GB |
| Display stability | Unpredictable | Never affected |

The 2GB overhead reserve was no longer needed, and the extra VRAM let me comfortably run 98K context with 5.3GB of headroom. Even 131K context now fits, though speed drops to 25 tok/s at high fill.

If you're building a local AI rig and have a spare GPU of any kind (even a GT 1030), use it for display. The difference in stability is night and day.

## Chapter 7: Beyond Ollama - llama.cpp and MTP

Once the dual-GPU setup was stable, I started looking for more speed. I found the [club-3090](https://github.com/noonghunna/club-3090) community, a group of people optimizing local AI specifically for RTX 3090 hardware.

Their key insight: llama.cpp supports Multi-Token Prediction (MTP) speculative decoding, but Ollama doesn't expose it. MTP lets the model predict 2-3 tokens per forward pass using lightweight draft heads, boosting throughput by roughly 60%.

I set up a llama.cpp server alongside Ollama on a different port:

```bash
docker run --rm --gpus '"device=0"' \
  -v ~/models:/models:ro \
  -p 8020:8080 \
  ghcr.io/ggml-org/llama.cpp:server-cuda-b9246 \
  -m /models/Qwen3.6-27B-Q4_K_M.gguf \
  -c 98304 -ngl 99 -fa on \
  --cache-type-k q4_0 --cache-type-v q4_0 \
  --spec-type draft-mtp --spec-draft-n-max 2 \
  -fit off
```

The speed difference was significant:

| Backend | tok/s (short context) | tok/s (98K, 90% fill) |
|---------|----------------------|----------------------|
| Ollama | ~37 | ~15 |
| llama.cpp + MTP | ~62 | ~29 |

A few hard-won lessons from this setup:

**DrvFs is too slow for large model files.** WSL2 accesses Windows drives through a 9P protocol bridge. Loading a 17GB GGUF from `/mnt/d/` was painfully slow. Copying the model to the ext4 filesystem (`~/models/`) cut load time to ~22 seconds.

**The fitting solver will eat all your RAM.** llama.cpp's `-fit` flag runs a solver to optimize layer placement across GPU/CPU. On my Ryzen 3600 at 200K context, it consumed 15+ GB of RAM and ran for 2+ minutes without finishing. `-fit off` bypasses it entirely with no practical downside when you're offloading all layers to GPU anyway.

**Pre-allocated KV cache is a feature.** Unlike Ollama (which grows KV cache dynamically and can OOM mid-conversation), llama.cpp pre-allocates the full KV cache at startup. VRAM usage is constant. You either fit at startup or you don't. No surprises during inference.

## Chapter 8: The Full Stack

Here's what the final architecture looks like. Everything runs in Docker Compose on WSL2:

```
Browser (any device)
    |
    v
Cloudflare Tunnel (HTTPS, no open ports)
    |
    v
Open WebUI (:3000)
    |--- Ollama (:11434)     --> RTX 3090 Ti (24GB, AI only)
    |--- llama.cpp (:8020)   --> RTX 3090 Ti
    |--- SearXNG (:8080)     --> Redis (cache)
    
Hermes Agent (Discord bot, host network)
    |--- Ollama / llama.cpp
    |--- GitHub (via MCP)
    |--- Google Calendar, Gmail
    
RTX 2080 (8GB, display only, no AI workloads)
```

### Cloudflare Tunnel

The stack is accessible at a custom subdomain via Cloudflare Tunnel. This creates an outbound-only connection to Cloudflare's network, so no ports are exposed on my firewall. I can access my AI assistant from my phone, laptop, or any browser.

### Hermes Agent

[Hermes](https://github.com/NousResearch/hermes-agent) by Nous Research is an autonomous AI agent that runs as a Discord bot. It connects to my local LLM (Ollama or llama.cpp), has access to GitHub via MCP (Model Context Protocol), can manage my Google Calendar and Gmail, and has full visibility into the host system.

It runs as a privileged Docker container with host networking (needed for Tailscale access and host process visibility). The agent handles morning briefings, job search automation, and general-purpose tasks through Discord.

### MCPO (MCP Proxy)

MCPO converts MCP (Model Context Protocol) servers into OpenAPI endpoints, making tool integrations accessible to the LLM through Open WebUI's function calling interface.

## Chapter 9: What I'd Do Differently

**Start with the dual-GPU setup from day one.** If you have any spare GPU lying around, use it for display. The stability improvement is worth more than the PCIe slot.

**Use ext4 for model storage, not Windows drives.** The WSL2 DrvFs performance penalty on large files is brutal. If you're on WSL2, store your models on the Linux filesystem.

**Benchmark before committing to a model.** I assumed bigger = better and almost went with Qwen3-32B. The 27B model with its hybrid architecture ended up being better in every dimension that mattered: quality, context window, and speed.

**Set WSL2 memory limits explicitly.** The default 50% allocation will bite you eventually. Create `.wslconfig` early and give WSL2 as much RAM as you can spare.

**Don't ignore KV cache quantization.** Going from FP16 to q4_0 KV cache roughly quadruples your usable context window at the cost of marginal attention quality loss. For most conversational use, you won't notice the difference.

## The Numbers

Total hardware cost for the AI-specific parts:
- RTX 3090 Ti (used, Facebook Marketplace): varies, but significantly less than retail
- RTX 2080: already had it (repurposed from gaming to display duty)
- Everything else (CPU, RAM, motherboard, storage): already had it

Software cost: $0. Ollama, Open WebUI, SearXNG, llama.cpp, Hermes, Cloudflare Tunnel (free tier) - all open source or free.

Monthly operating cost: electricity only. No API fees, no subscriptions, no per-token charges.

What I get: a private, fully-featured AI assistant accessible from any device, running 27B parameter models at 60 tok/s with 98K context, web search, conversation history, and an autonomous agent on Discord. No data leaves my network unless I want it to.

---

*The full Docker Compose stack, configuration files, and benchmark data are available in this repo. If you have questions or want to share your own setup, open an issue.*
