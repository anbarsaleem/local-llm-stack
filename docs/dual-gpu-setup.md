# Dual-GPU Setup Guide

## The Problem

When a single GPU handles both display output and AI inference, you lose VRAM to the display framebuffer and risk OOM crashes during heavy inference. On an RTX 3090 Ti with displays connected:

- ~2GB of VRAM is reserved for display (framebuffers, window compositor)
- Heavy inference at high context lengths can cause the GPU to run out of memory
- When the GPU OOMs during inference, your displays go black because the display driver crashes alongside the compute workload
- Ollama's `OLLAMA_GPU_OVERHEAD` reserve (2GB by default) exists to mitigate this, but it reduces your available context window

## The Fix

Add a cheap second GPU dedicated to display output. The AI GPU runs headless with its full VRAM available for inference.

### Hardware

| GPU | Role | VRAM |
|-----|------|------|
| RTX 3090 Ti | AI inference only (`CUDA_VISIBLE_DEVICES=0`) | 24,564 MiB (all available) |
| RTX 2080 | Display, gaming, and small GPU apps (a whisper server) | 8,192 MiB |

Any GPU that can drive your monitors works as the display card. A used GTX 1060/1070 or similar is fine. You just need it to handle the desktop compositor and any display output.

### Setup Steps

1. **Install the second GPU** physically in your PCIe slot

2. **Connect all monitors to the display GPU** (the non-AI card)

3. **Verify both GPUs are detected**:
   ```bash
   nvidia-smi
   ```
   You should see both GPUs listed. Note which index (0 or 1) corresponds to which card.
   Go by the names `nvidia-smi` prints, not Windows Task Manager: Task Manager numbers the
   display adapter first, so its "GPU 0" / "GPU 1" can be the reverse of the CUDA indices.

4. **Pin AI workloads to the dedicated GPU** using `CUDA_VISIBLE_DEVICES`:
   ```yaml
   # In docker-compose.yml, for the llama-server service:
   environment:
     - CUDA_VISIBLE_DEVICES=0  # Your AI GPU's index
   deploy:
     resources:
       reservations:
         devices:
           - driver: nvidia
             device_ids: ['0']  # Same index
             capabilities: [gpu]
   ```

   On WSL2, `CUDA_VISIBLE_DEVICES` is the setting that matters. Docker's `--gpus device=0`
   and `device_ids` do not isolate GPUs there (every card is exposed through `/dev/dxg`), so
   without the variable llama.cpp will split layers across both cards. Set it on ad-hoc
   runs too: `docker run --gpus device=0 -e CUDA_VISIBLE_DEVICES=0 ...`

5. **Leave headroom for anything else on the AI GPU.** On Windows the driver does not fail
   an over-budget allocation; it silently spills to system RAM ("sysmem fallback"), which
   halves prompt speed and can page other apps' VRAM (e.g. a desktop whisper app) out.
   Watch peak `nvidia-smi` usage under a long prompt, not just idle usage.

6. **Move other GPU apps to the display card too.** Anything else using CUDA on Windows lands on
   GPU 0 by default. For CUDA apps set the Windows user environment variables
   `CUDA_DEVICE_ORDER=PCI_BUS_ID` and `CUDA_VISIBLE_DEVICES=<display GPU index>`. Vulkan apps
   ignore those and need `GGML_VK_VISIBLE_DEVICES` instead. Moving a desktop whisper app off the
   AI card freed 2.1 GB, enough to double the context ([long-context.md](long-context.md)).

7. **Increase context length** now that the full VRAM is available. The current config runs
   Qwen4-35B-A3B at 128K context with a 1.1 GB margin.

### Results

Before (single GPU with display):
- 131K context: OOM crash, displays go black
- Needed 2GB overhead reserve, limiting usable VRAM to ~22GB
- Conservative context limits to avoid display disruption

After (dual GPU, measured with the earlier Qwen3.6-27B setup):
- 131K context: Works (25 tok/s at high fill)
- 98K context: Sweet spot (62 tok/s short prompts, 29 tok/s at 90% fill)
- Full 24GB available for model + KV cache
- Displays never affected by AI workload

### Windows Display Settings

After installing the second GPU, go to Windows Display Settings and make sure your monitors are assigned to the display GPU (not the AI GPU). Windows usually handles this automatically based on which GPU the monitors are physically connected to.

### WSL2 Note

WSL2 sees GPUs through the Windows driver. `nvidia-smi` inside WSL will show both GPUs. Use `CUDA_VISIBLE_DEVICES` in your Docker containers to pin workloads to the correct GPU.
