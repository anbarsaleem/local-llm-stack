# 128K Context on One 24 GB Card

The default config runs Qwen4-35B-A3B at 131,072 tokens of context with an f16 KV cache on a
single RTX 3090 Ti. This page is the VRAM budget behind that number, what else was tried, and
what to change if your card has less room.

## The budget

| Item | VRAM |
|---|---|
| Model weights (UD-IQ4_XS shard 1) | 18.7 GB |
| KV cache, 128K at f16 | 3.3 GB |
| Compute buffers (`-ub 1024`) | 1.0 GB |
| **Peak, 115K-token prompt** | **22.9 GB of 24.0 GB** |

Two Qwen4 architecture details make this fit:

- **Only 10 of 40 layers hold a KV cache.** The rest are linear attention with a fixed-size
  state. KV costs ~26 KiB per token at f16, so 64K is 1.7 GB and 128K is 3.3 GB.
- **The 20B-parameter engram table never touches VRAM.** `-ot per_layer_token_embd=CPU` keeps it
  on the CPU, and llama.cpp reads it lazily from SSD.

The vision projector also runs on the CPU (`LLAMA_ARG_MMPROJ_OFFLOAD=false`). On the GPU it
pushed idle use to 24.25 GB.

## It only fits if nothing else is on the card

1.1 GB of headroom is not much. In this build the card is dedicated:

- The displays run on a second GPU ([dual-gpu-setup.md](dual-gpu-setup.md)).
- A desktop whisper app, which took ~2.1 GB of the 3090 Ti, was moved to that second GPU too
  ([voice-stt.md](voice-stt.md)).

With either one back on the AI card, 128K no longer fits. Set `LLAMA_CTX_SIZE=65536` in `.env`
and the matching `context_length` in Hermes' config. That config peaked at 23.2 GB with the
whisper app sharing the card.

## What was tried

Measured with a needle-in-a-haystack harness: four facts plus four near-duplicate decoys hidden
in real Python source, thinking off, temperature 0. A watchdog killed the run if the 3090 Ti
passed 24,100 MiB.

| Config | ctx | KV | Recall | Decode at ~54K / deepest | Prefill | Peak VRAM |
|---|---|---|---|---|---|---|
| Whisper app on the AI card | 64K | f16 | 24/24 to 54K | 73 / 73 t/s | 2.7K t/s | 23.2 GB |
| Whisper app on the AI card | 128K | q8_0 | 24/24 to 115K | 67 / 54 t/s at 113K | 3.5K t/s | 23.8 GB |
| Whisper app on the AI card, 4 expert layers on the 2nd GPU | 128K | f16 | 20/20 | 61 / 57 t/s | 2.5K t/s | 23.4 GB |
| **AI card dedicated (adopted)** | **128K** | **f16** | **20/20** | **84 / 77 t/s at 113K** | **3.6K t/s** | **22.9 GB** |
| AI card dedicated | 256K | q8_0 | CUDA OOM on the first 113K prefill | - | - | 24.1 GB |
| AI card dedicated, 3 expert layers on the 2nd GPU | 192K | f16 | 8/8 to 169K | 60 / 60 t/s at 169K | 2.4K t/s | 23.5 GB |

The f16 configs also refused one 113K prompt ("I cannot provide the requested deploy tokens"),
the same prompt every time. That is a safety-style refusal, not a recall miss.

A full-context check on the running server afterwards: 4/4 recall at 114,729 and at 128,861
tokens, prefill 2.96K t/s, 61 s to first token at 128K, and decode at that depth 74 t/s.

## Findings

- **q8_0 KV is not free here.** It decodes ~9% slower at 54K and ~30% slower at 113K, because
  dequantizing hurts the sparse-attention layers. Its CUDA pool also grows during long prefills,
  so its *peak* was higher than f16's, and at 256K it ran out of memory.
- **Splitting experts onto a second GPU works but costs ~16-20% decode.** It also makes the first
  request after a load very slow (150-200 s of one-time warm-up). 192K is possible this way and
  was not adopted.
- **Don't trust free-memory figures under WSL2.** CUDA's view of free memory inside WSL is
  virtualized, so llama.cpp's `--fit` can't guard the budget. Measure with Windows'
  `nvidia-smi.exe`.
- **Windows spills instead of failing.** An over-budget allocation goes to system RAM
  ("sysmem fallback"), so the symptom is a halved prompt speed, not a crash. Watch the *peak*
  during a long prompt, not idle use.
