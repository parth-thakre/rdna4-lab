# RX 9070 XT speed checks · 27 December 2026

Native Fedora Linux, Radeon RX 9070 XT 16 GB, Ryzen 7 9700X and 32 GB DDR5.
All rates are tokens per second. Context is configured capacity. The short prompts
do not measure speed at the end of the window. For graded multi-turn agentic results
and coding/prose speeds across all profiles, see [opencode-eval.md](opencode-eval.md).

- **Low** and **Direct** are medians for the same three Python prompts. Low includes reasoning. Direct minimizes it using the [settings below](#direct-answers). **Visible** counts low-effort replies that reached answer text within 512 tokens. We measured throughput without grading the answers.
- **Prefill** is the total prompt tokens divided by combined time to first streamed text for one code and one documentation input. This includes local API overhead.
- **Prose** uses one greedy essay prompt. **Parallel** divides total generated tokens by wall time for one simultaneous request per slot, including first-token latency. A dash means the preset has one slot.

## EXL3 · Full GPU

| Model | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Glimmer 3.0 bpw | 256k / 2 | 95.6 | 112.5 | 90.5–137.3 | 3/3 | 1,321 | 60.9 | 151.0 |
| Glimmer 3.5 bpw | 128k / 2 | 101.0 | 128.0 | 86.7–106.8 | 3/3 | 1,314 | 59.3 | 130.1 |
| Qwen3.8 | 128k / 3 | 117.2 | 140.1 | 105.3–146.1 | 2/3 | 1,413 | 79.9 | 174.9 |
| Inkling 2 Mini | 128k / 3 | 170.8 | 214.2 | 159.1–199.1 | 2/3 | 3,313 | 101.8 | 199.0 |
| Qwen4 256k | 256k / 4 | 115.2 | 160.5 | 101.4–130.8 | 1/3 | 3,198 | 56.8 | 173.6 |
| Qwen4 1M | 1M / 1 | 67.6 | 97.6 | 59.4–88.4 | 0/3 | 2,318 | 46.0 | — |
| NemoChonk 95B | 256k / 2 | 120.6 | 126.4 | 115.4–123.3 | 0/3 | 2,955 | 106.9 | 172.7 |

## Radiance · Full GPU

| Model | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen4 IQ4R | 256k / 1 | 200.4 | 224.6 | 190.0–227.0 | 1/3 | 3,012 | 139.1 | — |
| Qwen4 IQ3R | 256k / 1 | 214.2 | 250.8 | 192.0–229.3 | 0/3 | 3,169 | 154.5 | — |
| Glimmer Coder393 | 256k / 1 | 136.9 | 202.8 | 132.3–170.3 | 3/3 | 2,687 | 74.7 | — |
| Breadchonk v3 | 256k / 1 | 105.8 | 122.3 | 92.8–109.5 | 0/3 | 2,658 | 72.9 | — |
| Glimmer Coder393 · Wave 3 | 512k / 2 | 162.4 | 256.5 | 142.8–214.8 | 3/3 | 2,280 | 94.7 | 208.7 |
| Breadchonk v3 · Wave 3 | 512k / 1 | 111.0 | 116.9 | 97.1–113.4 | 0/3 | 1,735 | 72.1 | — |

## EXL3 · Desktop

| Model | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Glimmer 3.0 bpw | 128k / 2 | 95.2 | 112.4 | 89.8–136.4 | 3/3 | 1,311 | 60.6 | 150.5 |
| Glimmer 3.5 bpw | 64k / 2 | 101.0 | 127.4 | 86.6–106.7 | 3/3 | 1,318 | 59.3 | 130.3 |
| Qwen3.8 | 96k / 3 | 104.5 | 140.2 | 94.7–144.6 | 1/3 | 1,413 | 87.6 | 166.1 |
| Inkling 2 Mini | 128k / 1 | 126.6 | 161.5 | 116.4–145.6 | 2/3 | 3,338 | 76.1 | — |
| Qwen4 256k | 256k / 4 | 82.0 | 150.4 | 81.9–116.6 | 0/3 | 3,015 | 63.0 | 144.8 |
| NemoChonk 95B | 256k / 2 | 118.9 | 110.9 | 103.3–121.2 | 0/3 | 3,593 | 106.4 | 165.2 |

NemoChonk Desktop completed the baseline with 25.81 GiB available at launch and swap use increased.
Two subsequent warmups hit the engine’s 2 GiB reserve. The Direct run completed with 25.82 GiB
available at launch and two allocator settings in that test container only
(`MALLOC_ARENA_MAX=2`, `MALLOC_TRIM_THRESHOLD_=131072`). The reserve, split and context stayed
unchanged. The 27 GiB free RAM recommendation still applies. The two runs had different memory conditions.

## Standalone commands

| Model | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Inkling 2 Mini · DFlash2 | 64k / 1 | 179.5 | 211.0 | 170.6–198.5 | 2/3 | 3,308 | 101.8 | — |
| NemoChonk 95B | 256k / 2 | 123.5 | 123.4 | 104.0–133.9 | 0/3 | 4,161 | 111.0 | 162.7 |

The standalone Inkling command uses `MODEL=inkling CTX=64k BATCH=1` with DFlash2.
Library Desktop uses 128k with MTP. Standalone `MODEL=nemochonk` uses `SPLIT=380 CHUNK=12288`.
Library Full GPU uses `SPLIT=368 CHUNK=8192`.

## Direct answers

We kept the same user text, temperature and 512-token cap. These request settings apply only to the Direct column.

| Recipe | Controls |
|---|---|
| Qwen4, both backends | `reasoning_effort=none` |
| Qwen3.8 | `enable_thinking=false` |
| Inkling | `reasoning_budget_tokens=0`. Effort zero alone still generated reasoning. |
| Glimmer EXL3 | `reasoning_budget_tokens=0` |
| Glimmer and Breadchonk Radiance | `reasoning_effort=none` and `thinking_token_budget=0` |
| NemoChonk | `response_prefix="[THINK][/THINK]"` with tokens 34 and 9 suppressed. Its template maps `none` to low. We blocked the think and tool-call markers for these tool-free tasks. |

A zero budget can still allow a few reasoning tokens. The Radiance server counted nine per Glimmer response and two per Breadchonk response. EXL3 Glimmer and Inkling Desktop also streamed brief reasoning before the budget ended it. The rates include all generated tokens. Every Direct response produced visible text. The medians include short replies. We did not run or grade the generated code.

## Method

We used [the Linux 1.0.0 recipes](https://github.com/parth-thakre/rdna4-lab/tree/companion-v1.0.0)
with Podman, [the pinned EXL3 image](../container/image.sh), [stock Radiance 2.13.0](../container/radiance.sh)
and the [local Wave 3 build](../container/wave3/version.sh). We tested one preset at a time
with the card free, including for Desktop. This measures the settings, with no simulated display load.

Each fresh server processed an unscored archive and a short Python warmup. Requests used
temperature zero. The baseline requests used low reasoning effort. Each backend applies its own template,
tokenizer and reasoning policy. The three Python prompts each had a 512-token output cap. The essay cap was 384.
Parallel tests used a 64-token warmup and a 384-token cap per stream.

Decode uses the server's completion count including reasoning, minus one, divided by time
from first nonempty content or reasoning delta to stream completion. Streaming can group
tokens. Each prefill input uses 28,000 characters of source text from the release tag,
with distinct opening lines. All 42 prefill requests reported zero cached tokens. The same text
yielded 6,960–10,604 tokens across the two excerpts and different tokenizers.
Use the [matched 95B runs](measurements.md#matched-95b-prefill-2026-12-26) for 250k prefill.
