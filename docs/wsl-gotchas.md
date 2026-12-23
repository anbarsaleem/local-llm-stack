# WSL2 Gotchas

Running a GPU stack in Docker inside WSL2 works well, but these cost real time to find.

## GPUs

- **`--gpus device=N` and `device_ids` do not isolate GPUs.** WSL2 exposes every card through
  `/dev/dxg`. Set `CUDA_VISIBLE_DEVICES` in each container, or llama.cpp will split layers
  across all cards.
- **Free-memory numbers are virtualized.** CUDA's free-memory figure inside WSL doesn't match
  reality, so tools that size themselves from it (llama.cpp's `--fit`) can't be trusted.
  Measure with Windows' `nvidia-smi.exe`, which WSL can call directly.
- **Over-budget VRAM spills instead of failing.** The Windows driver moves the excess into system
  RAM, so the symptom is prompts running at half speed, not an out-of-memory error.
- **Task Manager numbers GPUs differently from CUDA.** Go by the names `nvidia-smi` prints.
- **Expect CUDA errors right after the PC wakes from sleep.** llama-server can crash with a CUDA
  out-of-memory error a minute or two after a resume, even though nothing else changed.
  `restart: unless-stopped` brings it back, but clients see `503 Loading model` for a few minutes.
  One mitigation being tried here: a Windows scheduled task that fires on wake (System log:
  Power-Troubleshooter event 1 or Kernel-Power 107) and restarts the container 20 s later.
- **A healthy `/v1/models` doesn't mean a healthy GPU.** The compose healthcheck runs a real
  1-token completion and `nvidia-smi`, because a card can drop off the bus while the server
  keeps answering metadata requests.

## Disk

- **Keep model files on ext4, not `/mnt/c` or `/mnt/d`.** The 9P bridge to Windows drives is
  about 10x slower to load from.
- **Don't keep the WSL virtual disk sparse.** Microsoft flags sparse VHDX files as a corruption
  risk, and with unclean shutdowns this build saw repeated ext4 corruption: read-only root,
  damaged packages, even damaged container image layers. From an admin prompt:
  ```powershell
  wsl --shutdown
  wsl --manage <distro> --set-sparse false
  powercfg /h off        # hibernate and Fast Startup make unclean WSL shutdowns more likely
  ```
- **If container images are damaged, re-pulling may not fix them.** containerd can reuse an
  already unpacked, damaged snapshot after `docker rmi`. Compare the snapshot's files with
  their layer checksums, or remove the snapshot, then drop the page cache and restart the
  container.

## Windows interop

- **`.exe` launched from WSL inherits a stale environment.** A Windows app started through
  `explorer.exe` from WSL doesn't see Windows user environment variables changed since login.
  Start it from a scheduled task or a fresh login instead.
- **Reaching Windows services from WSL (NAT mode).** The Windows host is WSL's default gateway,
  and its address changes between boots, so look it up at runtime rather than hard-coding it.
  A service bound to `127.0.0.1` on Windows needs a `netsh interface portproxy` rule and a
  firewall rule; see [voice-stt.md](voice-stt.md).
- **Docker won't start in WSL** with `fork/exec docker-credential-desktop.exe: exec format
  error`: replace `~/.docker/config.json` with `{}` and restart Docker.
