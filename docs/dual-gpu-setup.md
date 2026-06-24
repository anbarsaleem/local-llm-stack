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
| RTX 2080 | Display + gaming only | 8,192 MiB |

Any GPU that can drive your monitors works as the display card. A used GTX 1060/1070 or similar is fine. You just need it to handle the desktop compositor and any display output.

### Setup Steps

1. **Install the second GPU** physically in your PCIe slot

2. **Connect all monitors to the display GPU** (the non-AI card)

3. **Verify both GPUs are detected**:
   ```bash
   nvidia-smi
   ```
   You should see both GPUs listed. Note which index (0 or 1) corresponds to which card.

4. **Pin AI workloads to the dedicated GPU** using `CUDA_VISIBLE_DEVICES`:
   ```yaml
   # In docker-compose.yml, for the ollama service:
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

5. **Remove the GPU overhead reserve** (no longer needed since no display shares this GPU):
   ```yaml
   # You can remove or set to 0:
   - OLLAMA_GPU_OVERHEAD=0
   ```

6. **Increase context length** now that the full VRAM is available. With a 17GB model on 24GB VRAM, you can comfortably run 98K context with 5.3GB headroom.

### Results

Before (single GPU with display):
- 131K context: OOM crash, displays go black
- Needed 2GB overhead reserve, limiting usable VRAM to ~22GB
- Conservative context limits to avoid display disruption

After (dual GPU):
- 131K context: Works (25 tok/s at high fill)
- 98K context: Sweet spot (62 tok/s short prompts, 29 tok/s at 90% fill)
- Full 24GB available for model + KV cache
- Displays never affected by AI workload

### Windows Display Settings

After installing the second GPU, go to Windows Display Settings and make sure your monitors are assigned to the display GPU (not the AI GPU). Windows usually handles this automatically based on which GPU the monitors are physically connected to.

### WSL2 Note

WSL2 sees GPUs through the Windows driver. `nvidia-smi` inside WSL will show both GPUs. Use `CUDA_VISIBLE_DEVICES` in your Docker containers to pin workloads to the correct GPU.
