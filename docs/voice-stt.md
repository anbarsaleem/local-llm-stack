# Local Voice-Message Transcription for Hermes

Hermes can transcribe Discord voice messages. By default that goes to a cloud API. This setup
sends them to a whisper.cpp `whisper-server` on the same PC instead. A 4-second clip takes
about 0.8 s end to end.

Any `whisper-server` works. Here it is the one the OpenWhispr
desktop dictation app already runs on Windows (large-v3-turbo), so no extra service is needed.

## How it fits together

```
Discord voice message
  → Hermes (container, WSL2)  stt.provider: local_command
  → hermes/home/bin/openwhispr-stt.sh   ffmpeg → 16 kHz mono WAV
  → http://<Windows host>:8179/inference
  → netsh portproxy 8179 → 127.0.0.1:8178
  → whisper-server (Windows, on the second GPU)
```

## Setup

1. **Copy the script** into Hermes' home, which the container sees as `/opt/data`:
   ```bash
   mkdir -p hermes/home/bin
   cp hermes/scripts/openwhispr-stt.sh hermes/home/bin/
   ```
   It needs `ffmpeg` and `curl` in the container. The Hermes base image has both.

2. **Point Hermes at it.** In `.env`:
   ```bash
   HERMES_LOCAL_STT_COMMAND="/opt/data/bin/openwhispr-stt.sh {input_path} {output_dir} {language}"
   ```
   and in `hermes/home/config.yaml`, uncomment the `stt:` block from the example.
   Naming the provider explicitly means a failure is reported instead of silently falling back
   to the cloud.

3. **Expose whisper-server to WSL.** OpenWhispr binds to `127.0.0.1:8178` on Windows, which
   WSL2 in NAT mode can't reach. From an admin PowerShell:
   ```powershell
   netsh interface portproxy add v4tov4 listenaddress=0.0.0.0 listenport=8179 `
       connectaddress=127.0.0.1 connectport=8178
   New-NetFirewallRule -DisplayName "WSL to whisper-server (8179)" -Direction Inbound `
       -Protocol TCP -LocalPort 8179 -RemoteAddress 172.16.0.0/12 -Action Allow
   ```
   The firewall rule admits only WSL's address range. The script finds the Windows host as
   WSL's default gateway, which changes between boots. Set `OPENWHISPR_HOST` and
   `OPENWHISPR_PORT` to use a whisper-server anywhere else.

4. **Keep whisper off the AI GPU.** whisper-server takes ~2 GB of VRAM, which is the difference
   between 64K and 128K context on a 24 GB card ([long-context.md](long-context.md)). Its CUDA
   build follows the Windows user environment variables:
   ```
   CUDA_DEVICE_ORDER=PCI_BUS_ID
   CUDA_VISIBLE_DEVICES=1        # the display GPU's index
   ```
   Vulkan builds ignore `CUDA_VISIBLE_DEVICES`. Use `GGML_VK_VISIBLE_DEVICES` with the Vulkan
   index from `vulkaninfo --summary`, which can differ from the CUDA order.
   Restart the app after setting them, from a fresh login or scheduled task: a process started
   from WSL interop (`explorer.exe`) inherits a stale environment.

## Caveats

- **The app has to be running.** If it isn't, Hermes replies that it couldn't transcribe and
  the script's error says so. Set the app to start at login.
- Check the result with `nvidia-smi.exe` on Windows: whisper-server should show up on the
  display GPU only.
