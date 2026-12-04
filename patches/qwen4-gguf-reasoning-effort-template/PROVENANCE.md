# qwen4-gguf-reasoning-effort-template

The chat template embedded in unsloth's `Qwen4-35B-A3B-UD-IQ4_XS` GGUF
(`tokenizer.chat_template`, downloaded 2026-12-04), served from a file with one inserted
block right after `reasoning_effort` is read. Mounted by the `llama-server` service in
`../../docker-compose.yml`.

## The defects

The stock template accepts exactly `xhigh`, `high`, `low`, `off` and raises on anything
else. It also raises when `enable_thinking` and `reasoning_effort` disagree
(`enable_thinking=false` with any effort, or `enable_thinking=true` with `off`).
llama-server turns a template raise into **HTTP 500**.

That breaks real clients here:

- Open WebUI's reasoning-effort control sends `low` / `medium` / `high`; `medium` raised.
- OpenAI-style clients (Hermes, OpenRouter-shaped) also send `minimal`, `max`, `none`.
- Hermes' compression auxiliary sends `chat_template_kwargs.enable_thinking=false`. Any
  server-wide default effort (llama-server `--reasoning-effort`, or
  `LLAMA_ARG_CHAT_TEMPLATE_KWARGS={"reasoning_effort": ...}`) would then conflict and 500.

## The change

| sent | becomes |
|---|---|
| `default` | template default (`high`) |
| `minimal` | `low` |
| `medium` | `high` |
| `max` | `xhigh` |
| `none` | `off` |
| `enable_thinking=false` + any effort | `off` |
| `enable_thinking=true` + `off` | `off` |

Everything else is byte-identical to the GGUF's embedded template. Re-extract and re-apply
if the GGUF is replaced by a newer upload.
