#!/bin/sh
# Hermes STT (provider local_command): transcribe a voice message with a whisper.cpp
# whisper-server, e.g. the one OpenWhispr runs on Windows at 127.0.0.1:8178 while the app is open.
# From WSL2 (NAT mode) the Windows host is the default gateway, so Windows forwards
# 0.0.0.0:8179 -> 127.0.0.1:8178 (netsh portproxy) and a firewall rule admits only WSL's
# 172.16.0.0/12. Set OPENWHISPR_HOST / OPENWHISPR_PORT to point anywhere else. docs/voice-stt.md
# Usage: openwhispr-stt.sh INPUT OUTPUT_DIR [LANGUAGE]   -> writes OUTPUT_DIR/transcript.txt
set -eu
in="$1"; out="$2"; lang="${3:-en}"
# The Windows host is WSL's default gateway (it changes between boots in NAT mode).
host="${OPENWHISPR_HOST:-$(python3 -c '
import socket, struct
for l in open("/proc/net/route").read().splitlines()[1:]:
    f = l.split()
    if f[1] == "00000000":
        print(socket.inet_ntoa(struct.pack("<L", int(f[2], 16)))); break
')}"
url="http://$host:${OPENWHISPR_PORT:-8179}/inference"
ffmpeg -loglevel error -y -i "$in" -ar 16000 -ac 1 -c:a pcm_s16le "$out/in16k.wav"
if ! curl -sS -f --connect-timeout 5 -m 180 "$url" -F file=@"$out/in16k.wav" -F response_format=text \
     -F language="$lang" -F temperature=0 -o "$out/transcript.txt" 2>"$out/curl.err"; then
  echo "OpenWhispr whisper server not reachable at $url - is the OpenWhispr app open on the PC? ($(cat "$out/curl.err"))" >&2
  rm -f "$out/transcript.txt"; exit 1
fi
