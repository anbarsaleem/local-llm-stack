# Benchmark Report

## Qwen4-35B-A3B vs Qwen3.8-27B (December 2026)

RTX 3090 Ti (24GB, all inference), Ryzen 5 3600, WSL2. llama.cpp llama-server, one slot, each
model in its tuned config. Speeds come from llama-server's per-request timings. Reproduce with
`bench/bench.py` and `bench/report.py`.

| | Qwen3.8-27B | Qwen4-35B-A3B |
|---|---|---|
| Quant | unsloth UD-IQ4_XS (14.3 GB) | unsloth UD-IQ4_XS (20.5 GB GPU + 11.5 GB engram on SSD) |
| KV cache / context | q8_0, 128K | f16, 64K (now 128K: see below) |
| Speculative decoding | MTP, 2 drafts | off |
| Thinking default | on, medium | on, high |

### Speed and quality by task

Time = median server time per request (whole task for agentic). Pass = graded checks
(unit tests, exact answers, tool outcomes).

| Task | 27B decode t/s | Qwen4 decode t/s | 27B time s | Qwen4 time s | 27B pass | Qwen4 pass |
|---|---|---|---|---|---|---|
| Chat / prose (think off) | 44.8 | 73.2 | 15.3 | 7.8 | 3/3 | 3/3 |
| Code generation (think off) | 62.7 | 75.3 | 31.5 | 60.1* | 3/3 | 1/3* |
| Coding, unit-tested (think on) | 67.2 | 89.0 | 27.8 | 17.3 | 8/10 | 8/10 |
| Debugging (think on) | 70.7 | 93.1 | 29.7 | 16.2 | 3/3 | 2/3 |
| Math / reasoning (think on) | 72.3 | 94.1 | 9.4 | 4.6 | 6/6 | 6/6 |
| JSON extraction (think off) | 54.4 | 65.6 | 3.6 | 2.8 | 0/3 | 3/3 |
| RAG, ~6K-token doc (think off) | 59.2 | 70.6 | 6.4 | 2.6 | 3/3 | 3/3 |
| Vision, chart reading (think off) | 64.5 | 66.9 | 1.0 | 4.2** | 0/3 | 3/3 |
| Agentic: repo bug fix (tools) | 68.8 | 86.2 | 22.1 | 12.4 | 2/2 | 2/2 |
| Agentic: ops triage (tools) | 63.0 | 88.5 | 26.7 | 19.4 | 2/2 | 2/2 |

\* Qwen4 wrote a much longer module and was still adding tests at the 4,500-token cap, so the
truncated file failed; it was not looping.
\** The vision projector runs on the CPU in this config to save VRAM.

Qwen4 also thinks about half as long for the same task: 858 vs 1,492 reasoning tokens on
coding, 885 vs 1,679 on debugging, 140 vs 342 on math.

### Long context (needle recall, thinking off)

| Depth | 27B prefill | Qwen4 prefill | 27B decode at depth | Qwen4 decode at depth | Recall (27B / Qwen4) |
|---|---|---|---|---|---|
| 8K | 1,146 t/s | 3,814 t/s | 46.9 t/s | 73.8 t/s | yes / yes |
| 32K | 1,037 t/s | 3,751 t/s | 44.1 t/s | 70.1 t/s | yes / yes |
| 60-65K | 877 t/s | 3,769 t/s | 38.8 t/s | 68.2 t/s | yes / 3 of 4 |
| 119K | 688 t/s | over 64K limit* | 32.4 t/s | - | yes / - |

\* Since raised to 128K. At 113K Qwen4 decodes at 77 t/s with full recall to 129K; see
[long-context.md](long-context.md).

### Raw engine throughput (llama bench, no speculative decoding)

| Test | 27B (q8_0 KV, ub 512) | Qwen4 (f16 KV, ub 1024) |
|---|---|---|
| Prefill 4K | 1,372 t/s | 3,259 t/s |
| Decode, empty context | 39.4 t/s | 94.3 t/s |
| Decode at 32K | 32.2 t/s | 86.6 t/s |
| Decode at 64K | 26.6 t/s | 83.2 t/s |

### Why each flag

Measured on the 3090 Ti while ~2 GB was still held by a desktop whisper app. That app has since
moved to the second GPU, which is what made 128K context fit ([long-context.md](long-context.md)).

| Setting | Choice | Measurement |
|---|---|---|
| KV cache | f16 | q8_0 decode at 64K: 66 t/s vs 83 |
| `-ub` | 1024 | Prefill 3.3K t/s vs 2.5K at 512; 2048 does not fit |
| MTP | off | Costs 1.1 GB VRAM; only short code got faster (92 vs 75 t/s), 55K decode got slower (62 vs 69) |
| Vision projector | CPU | On the GPU, idle VRAM reached 24.25 GB |
| Engram table | lazy from SSD | Keeping it in RAM gained 4% decode for 11.5 GB of RAM |

Peak VRAM in this config: 23.2 GB of 24.6 GB, including the whisper app.

## Earlier: Qwen3.6-27B on Ollama (May 2026)

Tested on RTX 3090 Ti (24GB), AMD Ryzen 5 3600, WSL2. Engine: Ollama 0.18.2 (llama.cpp backend).

### Candidates

| Model | Params | Quant | GGUF Size | Architecture |
|-------|--------|-------|-----------|-------------|
| Qwen3-32B | 32B dense | Q4_K_M | 20 GB | Standard transformer, 64 layers, 8 KV heads |
| Qwen3-14B | 14B dense | Q8_0 | 15 GB | Standard transformer, 40 layers, 8 KV heads |
| **Qwen3.6-27B** | **27B dense** | **Q4_K_M** | **17 GB** | **Hybrid DeltaNet + full attention, 64 layers, only 16 full-attn layers** |

### Software Engineering Quality

| Task | Category | Qwen3-32B | Qwen3-14B Q8_0 | Qwen3.6-27B |
|------|----------|-----------|----------------|-------------|
| Debug flatten_dict | Debugging | 100% | 100% | **100%** |
| Design rate limiter | Design | 83% | 83% | **100%** |
| Troubleshoot memory leak | Troubleshooting | 50% | 50% | **75%** |
| **Average keyword coverage** | | **78%** | **78%** | **92%** |
| Code blocks in output | | No | No | **Yes** |
| Structured reasoning | | Freeform | Freeform | **Numbered steps + markdown** |

Qwen3.6-27B produced significantly more comprehensive, better-structured responses across all three SE categories. It was the only model to include formatted code blocks and structured diagnostic steps.

### Token Generation Speed

| Metric | Qwen3-32B Q4_K_M | Qwen3-14B Q8_0 | Qwen3.6-27B |
|--------|-------------------|----------------|-------------|
| Avg Generation TPS | 20.2 | 52.7 | **37.0** |
| Avg TTFT (first token) | 190.9ms | 140.7ms | **280.6ms** |
| Avg Prompt Processing TPS | 661.9 | 1,611.1 | **513.8** |

### Context Window Capacity

| Context Size | Qwen3-32B | Qwen3-14B Q8_0 | Qwen3.6-27B |
|-------------|-----------|----------------|-------------|
| 4K tokens | 36.1 TPS | 54.8 TPS | **36.9 TPS** |
| 16K tokens | 30.3 TPS | 46.7 TPS | **36.1 TPS** |
| 32K tokens | 16.0 TPS | 41.6 TPS | **34.3 TPS** |
| 49K tokens | 2.6 TPS (OOM) | - | - |
| 65K tokens | OOM | 41.9 TPS | **14.7 TPS** |
| 98K tokens | OOM | 32.2 TPS* | **13.6 TPS** |
| 131K tokens | OOM | - | OOM (killed) |
| **Max usable context** | **~32K** | **~65K** | **~98K** |

*Qwen3-14B recall failed at 98K despite tokens generating; Qwen3.6-27B recalled successfully at 98K.

### KV Cache Efficiency

This is why Qwen3.6-27B can handle 98K context on 24GB when larger models cannot:

| Model | KV cache per token (FP16) | Why |
|-------|--------------------------|-----|
| Qwen3-32B | 256 KB | 64 full-attention layers, 8 KV heads, 128 dim |
| Qwen3-14B | 160 KB | 40 full-attention layers, 8 KV heads, 128 dim |
| **Qwen3.6-27B** | **64 KB** | Only 16 full-attention layers (every 4th); 48 layers use DeltaNet linear attention with fixed-size state |

The hybrid architecture gives Qwen3.6-27B **4x more context-per-GB** than Qwen3-32B and **2.5x more** than Qwen3-14B.

### Dual-GPU Benchmark (llama.cpp + MTP)

After adding the RTX 2080 for display and dedicating the 3090 Ti entirely to AI, the full 24GB became available for inference. Tested with llama.cpp server, Qwen3.6-27B Q4_K_M, MTP n=2, q4_0 KV cache:

| Context | Base VRAM | Peak VRAM (90% fill) | Headroom | tok/s (short) | tok/s (90% fill) | Verdict |
|---------|-----------|---------------------|----------|---------------|-------------------|---------|
| 65,536 | 18,136 MiB | 18,492 MiB | 6,072 MiB | 62 | 35 | Wastes capacity |
| **98,304** | **18,748 MiB** | **19,256 MiB** | **5,308 MiB** | **62** | **29** | **Sweet spot** |
| 82,944 | 18,462 MiB | 18,898 MiB | 5,666 MiB | 57 | 31 | Good, but less context for similar speed |
| 131,072 | 19,360 MiB | 20,014 MiB | 4,550 MiB | 62 | 25 | Works but 28% slower at high fill |

#### Quality Validation at 98K Context

| Test | tok/s | Time | Result |
|------|-------|------|--------|
| General knowledge | 57.8 | 25s | Accurate fission/fusion explanation |
| Python binary search | 58.0 | 36s | Correct code with type hints, edge cases handled |
| Tool calling | 54.3 | 8s | Proper JSON tool calls |
| Latency reasoning | 53.3 | 75s | Correct step-by-step analysis |
| SE debugging | 55.5 | 50s | Found all 3 bugs in test code |

### Winner: Qwen3.6-27B Q4_K_M

1. **Best SE quality by a wide margin** - 92% keyword coverage vs 78% for both alternatives
2. **98K usable context with successful recall** - paste entire multi-file codebases and long stack traces
3. **34-37 TPS at practical context sizes** (4K-32K) - fully interactive for day-to-day work
4. **27B dense parameters** - nearly 2x the reasoning depth of the 14B
5. **Vision + tool calling** - supports screenshots, diagrams, and function calling
