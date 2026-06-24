# Benchmark Report

Tested on RTX 3090 Ti (24GB), AMD Ryzen 5 3600, WSL2. Engine: Ollama 0.18.2 (llama.cpp backend).

## Candidates

| Model | Params | Quant | GGUF Size | Architecture |
|-------|--------|-------|-----------|-------------|
| Qwen3-32B | 32B dense | Q4_K_M | 20 GB | Standard transformer, 64 layers, 8 KV heads |
| Qwen3-14B | 14B dense | Q8_0 | 15 GB | Standard transformer, 40 layers, 8 KV heads |
| **Qwen3.6-27B** | **27B dense** | **Q4_K_M** | **17 GB** | **Hybrid DeltaNet + full attention, 64 layers, only 16 full-attn layers** |

## Software Engineering Quality

| Task | Category | Qwen3-32B | Qwen3-14B Q8_0 | Qwen3.6-27B |
|------|----------|-----------|----------------|-------------|
| Debug flatten_dict | Debugging | 100% | 100% | **100%** |
| Design rate limiter | Design | 83% | 83% | **100%** |
| Troubleshoot memory leak | Troubleshooting | 50% | 50% | **75%** |
| **Average keyword coverage** | | **78%** | **78%** | **92%** |
| Code blocks in output | | No | No | **Yes** |
| Structured reasoning | | Freeform | Freeform | **Numbered steps + markdown** |

Qwen3.6-27B produced significantly more comprehensive, better-structured responses across all three SE categories. It was the only model to include formatted code blocks and structured diagnostic steps.

## Token Generation Speed

| Metric | Qwen3-32B Q4_K_M | Qwen3-14B Q8_0 | Qwen3.6-27B |
|--------|-------------------|----------------|-------------|
| Avg Generation TPS | 20.2 | 52.7 | **37.0** |
| Avg TTFT (first token) | 190.9ms | 140.7ms | **280.6ms** |
| Avg Prompt Processing TPS | 661.9 | 1,611.1 | **513.8** |

## Context Window Capacity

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

## KV Cache Efficiency

This is why Qwen3.6-27B can handle 98K context on 24GB when larger models cannot:

| Model | KV cache per token (FP16) | Why |
|-------|--------------------------|-----|
| Qwen3-32B | 256 KB | 64 full-attention layers, 8 KV heads, 128 dim |
| Qwen3-14B | 160 KB | 40 full-attention layers, 8 KV heads, 128 dim |
| **Qwen3.6-27B** | **64 KB** | Only 16 full-attention layers (every 4th); 48 layers use DeltaNet linear attention with fixed-size state |

The hybrid architecture gives Qwen3.6-27B **4x more context-per-GB** than Qwen3-32B and **2.5x more** than Qwen3-14B.

## Dual-GPU Benchmark (llama.cpp + MTP)

After adding the RTX 2080 for display and dedicating the 3090 Ti entirely to AI, the full 24GB became available for inference. Tested with llama.cpp server, Qwen3.6-27B Q4_K_M, MTP n=2, q4_0 KV cache:

| Context | Base VRAM | Peak VRAM (90% fill) | Headroom | tok/s (short) | tok/s (90% fill) | Verdict |
|---------|-----------|---------------------|----------|---------------|-------------------|---------|
| 65,536 | 18,136 MiB | 18,492 MiB | 6,072 MiB | 62 | 35 | Wastes capacity |
| **98,304** | **18,748 MiB** | **19,256 MiB** | **5,308 MiB** | **62** | **29** | **Sweet spot** |
| 82,944 | 18,462 MiB | 18,898 MiB | 5,666 MiB | 57 | 31 | Good, but less context for similar speed |
| 131,072 | 19,360 MiB | 20,014 MiB | 4,550 MiB | 62 | 25 | Works but 28% slower at high fill |

### Quality Validation at 98K Context

| Test | tok/s | Time | Result |
|------|-------|------|--------|
| General knowledge | 57.8 | 25s | Accurate fission/fusion explanation |
| Python binary search | 58.0 | 36s | Correct code with type hints, edge cases handled |
| Tool calling | 54.3 | 8s | Proper JSON tool calls |
| Latency reasoning | 53.3 | 75s | Correct step-by-step analysis |
| SE debugging | 55.5 | 50s | Found all 3 bugs in test code |

## Winner: Qwen3.6-27B Q4_K_M

1. **Best SE quality by a wide margin** - 92% keyword coverage vs 78% for both alternatives
2. **98K usable context with successful recall** - paste entire multi-file codebases and long stack traces
3. **34-37 TPS at practical context sizes** (4K-32K) - fully interactive for day-to-day work
4. **27B dense parameters** - nearly 2x the reasoning depth of the 14B
5. **Vision + tool calling** - supports screenshots, diagrams, and function calling
