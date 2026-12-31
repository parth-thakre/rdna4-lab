# RX 9070 XT speed checks · 27–30 December 2026

Native Fedora Linux, Radeon RX 9070 XT 16 GB, Ryzen 7 9700X and 32 GB DDR5.
See the 30 December Desktop results for [Radiance](#desktop-additions) and [EXL3](#exl3-with-2-gib-for-the-desktop). Qwen4 EXL3 at 1M is Full GPU only.
All rates are tokens per second. Context is configured capacity. The short prompts
do not measure speed at the end of the window. For graded multi-turn agentic results
and coding/prose speeds across all profiles, see [opencode-eval.md](opencode-eval.md).

- **Low** and **Direct** are medians for the same three Python prompts. Low includes reasoning. Direct minimizes it using the [settings below](#direct-answers). **Visible** counts low-effort replies that reached answer text within 512 tokens. We measured throughput without grading the answers.
- **Prefill** is the total prompt tokens divided by combined time to first streamed text for one code and one documentation input. This includes local API overhead.
- **Prose** uses one greedy essay prompt. **Parallel** divides total generated tokens by wall time for one simultaneous request per slot, including first-token latency. A dash means the preset has one slot.

## EXL3 · Full GPU

Measured on 27 December 2026, except NemoChonk, which ran on 30 December with [tlwu’s DFlash2 drafter](#library-presets-with-tlwu-dflash2).

| Model | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Glimmer 3.0 bpw | 256k / 2 | 95.6 | 112.5 | 90.5–137.3 | 3/3 | 1,321 | 60.9 | 151.0 |
| Glimmer 3.5 bpw | 128k / 2 | 101.0 | 128.0 | 86.7–106.8 | 3/3 | 1,314 | 59.3 | 130.1 |
| Qwen3.8 | 128k / 3 | 117.2 | 140.1 | 105.3–146.1 | 2/3 | 1,413 | 79.9 | 174.9 |
| Inkling 2 Mini | 128k / 3 | 170.8 | 214.2 | 159.1–199.1 | 2/3 | 3,313 | 101.8 | 199.0 |
| Qwen4 256k | 256k / 4 | 115.2 | 160.5 | 101.4–130.8 | 1/3 | 3,198 | 56.8 | 173.6 |
| Qwen4 1M | 1M / 1 | 67.6 | 97.6 | 59.4–88.4 | 0/3 | 2,318 | 46.0 | — |
| NemoChonk 95B | 512k / 2 | 101.0 | 143.7 | 78.1–107.9 | 0/3 | 3,088 | 92.8 | 119.3 |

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

Measured on 30 December 2026 with 2,050 MiB of VRAM already in use, except Glimmer 3.5 bpw, which ran on 27 December with the card free. The NemoChonk row is the median of three runs, and its range covers all three. See [how the 2 GiB budget works](#exl3-with-2-gib-for-the-desktop).

| Model | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Glimmer 3.0 bpw | 128k / 2 | 91.5 | 118.5 | 87.1–152.7 | 3/3 | 1,317 | 54.5 | 141.3 |
| Glimmer 3.5 bpw | 64k / 2 | 101.0 | 127.4 | 86.6–106.7 | 3/3 | 1,318 | 59.3 | 130.3 |
| Qwen3.8 | 56k / 3 | 104.5 | 139.1 | 94.6–144.8 | 1/3 | 1,413 | 87.6 | 166.2 |
| Inkling 2 Mini | 32k / 1 | 124.7 | 154.0 | 104.7–146.6 | 2/3 | 3,323 | 73.5 | — |
| Qwen4 256k | 256k / 4 | 78.4 | 134.5 | 78.2–101.6 | 1/3 | 2,880 | 52.5 | 145.0 |
| NemoChonk 95B | 256k / 2 | 106.3 | 126.4 | 65.5–113.5 | 0/3 | 2,635 | 94.4 | 167.0 |

<details><summary>Earlier Desktop presets on a free card, 27 December 2026</summary>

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

</details>

## NemoChonk with tlwu DFlash2 · 30 December 2026

These runs use the [tlwu drafter](https://huggingface.co/tlwu/NemoChonk-Nano-95B-A7B-DFlash2/tree/9ab9d4aa5aa89e631f4f2e8b640e96e03943abd6) converted to EXL3 4.0 bpw. These first two experiments came before the [Library presets](#library-presets-with-tlwu-dflash2). Both used a shared Q4 cache, two slots, `SPLIT=400`, two spare expert slots, a saved placement profile, a 256 MiB host recurrent cache and a 1,024 MiB host memory reserve. The conversion maps tlwu’s normalized mixer inputs to ExLlama block readouts 2, 11, 21, 31 and 39.

| Mode · chunk | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Full GPU · 16,384 | 512k / 2 | 118.6 | 137.4 | 115.2–121.1 | 0/3 | 4,225 | 95.2 | 163.3 |
| Desktop · 8,192 | 256k / 2 | 118.1 | 128.7 | 116.2–121.9 | 0/3 | 3,801 | 97.7 | 162.7 |

We verified the prompt hashes against the 27 December tests and ran the short tests with the GPU free. The code and documentation excerpts had zero cached tokens. All six Low coding responses hit the 512-token limit before producing visible answer text. Both Direct medians include a 34-token response to the async queue prompt that ended after a plan and contained no implementation. The first Full GPU Direct run stopped at that response because the harness expected a Python function. We repeated the full three-prompt set and retained the short answer in the median.

In separate capacity tests, Full GPU handled **522,554** uncached tokens at **4,022 tok/s**. Desktop handled **260,376** at **4,031 tok/s** with 1,102 MiB of VRAM already occupied. Two simultaneous prompts totaling 519,129 and 257,030 tokens respectively returned all six codes per pair. Both streams generated together for over ten seconds in each test.

### Library presets with tlwu DFlash2

Full GPU shares 512k with `SPLIT=400 CHUNK=8192`. Desktop shares 256k with `SPLIT=400 CHUNK=4096`. The launcher downloads [our EXL3 4.0 bpw conversion](https://huggingface.co/parth-thakre/NemoChonk-Nano-95B-A7B-DFlash2-tlwu-EXL3-4.0bpw) and adds the saved placement profile, a 256 MiB host recurrent cache, two spare expert slots and a 1,024 MiB host memory reserve. We ran these through that launcher. Desktop ran with 2,050 MiB held by another process.

| Preset | Context | Spare VRAM (MiB) | Long input tokens | Long prefill (tok/s) | Two prompts, total tokens | Generating together (s) | Lowest RAM (GiB) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Full GPU | 512k | 1,083 | 497,028 | 3,507 | 484,505 | 3.2 | 2.1 |
| Desktop, run 1 | 256k | 568 | 250,907 | 3,157 | 232,756 | 3.5 | 1.9 |
| Desktop, run 2 | 256k | 549 | 250,907 | 3,152 | 232,756 | 3.8 | 1.9 |
| Desktop, run 3 | 256k | 567 | 250,907 | 3,156 | 232,756 | 3.7 | 1.9 |

Every long prompt returned its three codes, and so did both prompts in each pair. Desktop with `SPLIT=400 CHUNK=8192` passed twice, then ran out of VRAM on the long prompt in a third run, so the preset uses smaller chunks. `SPLIT=408 CHUNK=8192` also passed three times, but low-effort coding fell to 79–84 tok/s and 1.4 GiB of RAM was left.

The MTP presets these replace scored:

| Preset | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Full GPU, `SPLIT=368 CHUNK=8192`, 27 December | 256k / 2 | 120.6 | 126.4 | 115.4–123.3 | 0/3 | 2,955 | 106.9 | 172.7 |
| Desktop, `CTX=192k SPLIT=400 CHUNK=4096` | 192k / 2 | 114.1 | 136.2 | 105.7–118.8 | 0/3 | 2,781 | 101.2 | 156.1 |

The new presets hold more context. Full GPU is slower at low-effort coding and with two requests at once, and Desktop is slower at low-effort coding. To go back, start `container/run.sh` with `MODEL=nemochonk DRAFT=mtp` and those values, plus `EXL3_DESKTOP=1` for Desktop.

### How we got to 512k

All of these runs read the same 522,554-token code and documentation archive with nothing cached. Each returned its three codes, placed at 5%, 50% and 95%. **Coding** is a 1,024-token follow-up that reused the cached prompt. **RAM left** is the lowest available system RAM on the 32 GB host.

| Drafter | Chunk | Experts per layer in RAM | Prefill (tok/s) | Coding (tok/s) | Peak VRAM (MiB) | RAM left (MiB) |
|---|---:|---:|---:|---:|---:|---:|
| None, two runs | 16,384 | 384 | 3,995 and 4,046 | 70.4 | — | — |
| MTP | 8,192 | 388 | 3,629 | 108.8 | — | — |
| MTP, skipping its last prefill step | 4,096 | 388 | 3,169 | 132.7 | 16,160 | 1,272 |
| MTP, skipping its last prefill step | 8,192 | 388 | 3,636 | 137.2 | 16,118 | 966 |
| TensorFold DFlash2 | 4,096 | 388 | 3,201 | 49.6 | 16,158 | 661 |
| TensorFold DFlash2 | 8,192 | 393 | 3,722 | 98.6 | 16,174 | 372 |
| sh0wie DFlash2 | 8,192 | 393 | 3,703 | 96.7 | 16,189 | 322 |
| tlwu DFlash2 | 8,192 | 393 | 3,667 | 107.0 | 15,974 | 710 |
| tlwu DFlash2 | 16,384 | 393 | 3,990 | 86.9 | 16,061 | 453 |
| **tlwu DFlash2, two runs** | 16,384 | 391 | **4,012 and 3,957** | **135.6 and 135.6** | 16,190 | 351 |

1. **Larger chunks gave most of the speed.** Going from 5,120 to 16,384 tokens per chunk, with drafting off and a saved expert placement, cut GPU time per token from 316 to 255 microseconds. Expert processing accounted for 83% of that, because each transfer from system RAM is spread over more tokens.
2. **Drafting makes 512k tight.** Doubling the Q4 cache from 256k adds 1,224 MiB, including one MTP layer. Without a drafter, 16,384-token chunks fit but coding ran at half the speed.
3. **tlwu’s drafter left the most room.** At 8,192 with matching settings it peaked about 200 MiB below TensorFold and sh0wie, so 16,384-token chunks fit with drafting on. It reads each layer through a 2,048-token window, so its own cache stays small at any context.
4. **Two slots needed more experts in RAM.** `SPLIT=391` ran out of VRAM on two long prompts at once. `SPLIT=400` passed.

Coding speed varied a lot between splits (86.9 and 135.6 tok/s at 16,384), and we didn’t isolate why. The code itself wasn’t graded. These runs used one slot, two spare expert slots and a saved expert placement profile. The DFlash2 runs also used a 256 MiB host recurrent cache and a 1,024 MiB host memory reserve.

## Radiance Qwen4 memory · 30 December 2026

We repeated the short prompts on the pinned Radiance 2.13.0 image with the [single-slot configuration](../container/radiance.yaml) and the same 1215 weights. The card started at 57 MiB in use. We read device-wide VRAM when the model was resident and sampled every 50 ms from startup through the Direct prompts. Free VRAM uses the card’s 16,304 MiB capacity. The speed rows above retain their 27 December results.

| Quant | After load (MiB) | Peak (MiB) | Free at peak (MiB) |
|---|---:|---:|---:|
| Qwen4 IQ4R | 15,904 | 16,063 | 241 |
| Qwen4 IQ3R | 15,899 | 16,069 | 235 |

## Standalone commands

| Model | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Inkling 2 Mini · DFlash2 | 64k / 1 | 179.5 | 211.0 | 170.6–198.5 | 2/3 | 3,308 | 101.8 | — |
| NemoChonk 95B | 256k / 2 | 123.5 | 123.4 | 104.0–133.9 | 0/3 | 4,161 | 111.0 | 162.7 |

The standalone Inkling command uses `MODEL=inkling CTX=64k BATCH=1` with DFlash2.
Library Desktop uses 32k with MTP. Standalone `MODEL=nemochonk` uses `SPLIT=380 CHUNK=12288`.
Library Full GPU uses `CTX=512k SPLIT=400 CHUNK=8192 DRAFT=dflash2-tlwu`.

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

## Desktop additions

Radiance Desktop reserves a total of **2 GiB for the desktop**, including apps already open. The 30 December 2026 tests below used a HIP allocation bringing initial card usage to 2,050 MiB. The app rounds the tested limit down to 2,048 MiB. We used the container launcher directly and checked the allocated cache. Low, Direct and short prefill here are the Library’s Desktop rates.

| Radiance recipe | Context / slots | Low | Direct | Low range | Visible | Prefill | Prose | Parallel |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen4 IQ4R | 256k / 1 | 191.4 | 192.9 | 182.0–209.5 | 1/3 | 2,655 | 128.8 | — |
| Qwen4 IQ3R | 256k / 1 | 208.9 | 250.5 | 186.4–220.6 | 0/3 | 3,073 | 144.0 | — |
| Glimmer Coder393 | 96k / 1 | 110.2 | 198.1 | 110.0–170.4 | 3/3 | 1,796 | 73.5 | — |
| Breadchonk v3 | 128k / 1 | 95.5 | 95.9 | 80.6–95.5 | 0/3 | 2,473 | 63.5 | — |
| Glimmer Coder393 · Wave 3 | 128k / 2 | 148.2 | 252.2 | 140.3–192.6 | 3/3 | 1,680 | 98.7 | 201.6 |
| Breadchonk v3 · Wave 3 | 256k / 1 | 92.4 | 95.1 | 82.3–96.7 | 0/3 | 1,573 | 63.8 | — |

The launcher measures VRAM before starting Radiance. It reserves the unused part of the desktop budget plus a margin of 96 MiB for stock Glimmer, 80 MiB for Glimmer Wave 3 (64 MiB with the [Wave 5 patches](measurements.md#radiance-patches-through-wave-5-2026-12-31)) and 384 MiB for Qwen4 and Breadchonk. Both Glimmer recipes use 256-token prefill batches. Breadchonk Wave 3 uses a 21 GiB expert pool in system RAM to keep 256k available.

We sampled card usage every 50 ms. **Free at peak** uses the short workload starting from 57 MiB on an otherwise idle card. **Spare at peak** uses the highest sampled usage across short and long tests with 2,050 MiB occupied before launch. Both values subtract total usage from 16,304 MiB. The long prompts were uncached, with verification codes at 10%, 50% and 90% of the text.

| Radiance recipe | Free at peak (MiB) | Spare at peak (MiB) | Long input tokens | Long prefill (tok/s) | In-order recall |
|---|---:|---:|---:|---:|---:|
| Qwen4 IQ4R | 2,490 | 453 | 254,027 | 4,792.2 | 3/3 |
| Qwen4 IQ3R | 2,483 | 448 | 254,027 | 5,621.0 | 3/3 |
| Glimmer | 2,197 | 204 | 95,863 | 1,446.1 | 3/3 |
| Breadchonk | 2,490 | 494 | 125,753 | 2,597.9 | 3/3 |
| Glimmer Wave 3 | 2,158 | 167 | 125,435 | 1,371.9 | 3/3 |
| Breadchonk Wave 3 | 2,471 | 476 | 251,090 | 1,608.0 | 3/3 |

We reused the 2,050 MiB runs below for Qwen4, stock Breadchonk and the larger Breadchonk Wave 3 host pool. They use the same settings at that load. Both Glimmer runs used the smaller Desktop windows above. The two Wave 3 Glimmer slots share the window. We tested concurrent short requests and a single long request separately. The fixed VRAM allocation simulates memory use. A live desktop can also consume system RAM and GPU compute. These checks cover text only.

<details><summary>Earlier trials with a lighter desktop and the original context sizes</summary>

On 30 December 2026 we reran the short workload above with VRAM occupied before launch. **Held** is total card usage after a separate HIP allocation simulated an idle desktop. **Peak** includes that allocation and the server, sampled every 50 ms. Both columns use MiB. These trials predate the 2 GiB presets. A live desktop can grow during a request.

| Model | Context / slots | Low | Direct | Prefill | Low range | Visible | Prose | Parallel | Held | Peak |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Qwen4 EXL3 | 1M / 1 | 74.2 | 80.2 | 2,246 | 59.1–89.2 | 1/3 | 49.2 | — | 1,102 | 15,986 |
| Qwen4 IQ4R | 256k / 1 | 194.4 | 188.4 | 2,794 | 184.9–216.4 | 1/3 | 133.9 | — | 1,102 | 15,808 |
| Qwen4 IQ3R | 256k / 1 | 213.7 | 255.0 | 3,083 | 190.0–226.2 | 0/3 | 149.2 | — | 1,102 | 15,813 |
| Glimmer Coder393 | 128k / 1 | 110.6 | 198.5 | 2,695 | 110.4–171.2 | 3/3 | 73.7 | — | 1,102 | 15,582 |
| Breadchonk v3 | 128k / 1 | 101.4 | 102.2 | 2,507 | 81.3–103.5 | 0/3 | 68.0 | — | 1,002 | 15,807 |
| Glimmer Coder393 · Wave 3 | 256k / 2 | 147.6 | 251.9 | 2,281 | 139.6–191.7 | 3/3 | 98.3 | 204.0 | 1,002 | 15,837 |
| Breadchonk v3 · Wave 3 | 256k / 1 | 101.2 | 106.4 | 1,659 | 91.2–107.0 | 0/3 | 68.7 | — | 1,002 | 15,826 |

- **Qwen4 EXL3** used `MODEL=qwen4 CTX=1m SPLIT=252 container/run.sh`. TabbyAPI reported one slot and 1,048,320 usable tokens.
- **Radiance** used the [same model selectors](../docs/radiance.md) with `RADIANCE_DESKTOP=1`. Each server allocated at least the listed context according to its KV cache metrics. The two Glimmer Wave 3 slots share one 256k pool.
- These are text tests. We checked capacity at launch, then ran the short prompts. The [long-prompt runs](#long-prompt-recall) used separate presets. All 21 Direct answers produced visible text.

### Desktop with 2 GiB occupied

On 30 December 2026, three of the seven presets above passed unchanged with 2,050 MiB of VRAM already in use, including the HIP allocation. We launched each through the container script to test beyond the app’s Desktop limits. The reservation held steady throughout. The earlier Desktop timings used roughly 1 GiB of occupied VRAM.

Each successful configuration retrieved all three codes in order from an uncached prompt with markers at 10%, 50% and 90%. Peak covers both the short workload and the long-prompt test and includes the reservation. Spare is the difference from 16,304 MiB.

| Radiance preset | Low | Direct | Short prefill | Long input tokens | Long prefill | Peak MiB | Spare MiB |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen4 IQ4R | 191.4 | 192.9 | 2,655 | 254,027 | 4,792.2 | 15,851 | 453 |
| Qwen4 IQ3R | 208.9 | 250.5 | 3,073 | 254,027 | 5,621.0 | 15,856 | 448 |
| Breadchonk v3 | 95.5 | 95.9 | 2,473 | 125,753 | 2,597.9 | 15,810 | 494 |
| Breadchonk v3 Wave 3, larger host pool | 92.4 | 95.1 | 1,573 | 251,090 | 1,608.0 | 15,828 | 476 |

The last row tested the larger host pool now used by Desktop. The original **Breadchonk Wave 3** preset ran out of memory at 256k. Its expert pool in system RAM was full, leaving about 1.05 GiB of weights without a placement. Changing only `host-pool-mib` from `19968` to `21504` allowed the 256k text window to fit. Vision and live desktop applications can add further memory pressure.

System RAM was tight on the 32 GB host. Available RAM briefly dropped to 0.73 GiB during stock Breadchonk startup and 0.95 GiB with the larger Wave 3 pool. The two Qwen4 Radiance runs kept at least 7.2 GiB available.

The following settings failed before the speed tests. The current Glimmer presets use smaller windows, and Qwen4 EXL3 at 1M is Full GPU only.

- **Glimmer Coder393** allocated 22,816 of 131,072 requested cache tokens.
- **Glimmer Wave 3** allocated 63,632 of 262,144 requested cache tokens across two slots.
- **Qwen4 EXL3 1M** ran out of VRAM loading the model and cache at `SPLIT=252`.

</details>

## EXL3 with 2 GiB for the desktop

ExLlamaV3 limits its VRAM only while it loads. Afterwards its memory pool grows until the card is full, whatever the expert split: at 256k, Qwen4 peaked at 16,169, 16,221 and 16,200 MiB with 160, 176 and 184 experts per layer in RAM. `EXL3_DESKTOP=1` keeps a limit on that pool. The launcher subtracts the larger of 2 GiB and current VRAM use, plus a margin for GPU memory outside the pool: 900 MiB for Glimmer 3.0 bpw, 1,000 for Qwen3.8, 1,100 for Inkling and Qwen4 and 1,300 for NemoChonk.

Every preset kept its drafter. **Spare at peak** is the lowest free VRAM during the short and long tests with 2,050 MiB held by a separate HIP allocation before launch. The allocation kept all its VRAM and the engine reported no allocation retries. **Free at peak** repeats the long test from an idle card at 57 MiB. We sampled every 50 ms. The long prompts were uncached with codes at 10%, 50% and 90%. **Lowest RAM** is the minimum available system RAM across both runs on the 32 GB host. NemoChonk with DFlash2 ran three times with the allocation held, and its row gives the lowest spare VRAM and RAM and the median prefill.

| Preset | Context / slots | Drafter | Free at peak (MiB) | Spare at peak (MiB) | Long input tokens | Long prefill (tok/s) | In-order recall | Lowest RAM (GiB) |
|---|---:|---|---:|---:|---:|---:|---:|---:|
| Glimmer 3.0 bpw | 128k / 2 | DFlash2 | 2,252 | 224 | 125,181 | 1,509.2 | 3/3 | 19.5 |
| Qwen3.8 | 56k / 3 | DFlash2 | 2,261 | 225 | 56,102 | 1,716.8 | 3/3 | 20.0 |
| Inkling 2 Mini | 32k / 1 | MTP | 2,370 | 251 | 28,977 | 2,002.4 | 3/3 | 21.8 |
| Qwen4 | 256k / 4 | DFlash2 | 2,265 | 248 | 253,872 | 3,423.4 | 3/3 | 13.7 |
| NemoChonk 95B | 256k / 2 | DFlash2 | 2,564 | 549 | 250,907 | 3,156.1 | 3/3 | 1.9 |
| NemoChonk 95B, `DRAFT=mtp` | 192k / 2 | MTP | 2,550 | 455 | 189,766 | 3,088.6 | 3/3 | 2.5 |

These larger settings didn’t pass with 2,050 MiB in use:

- **Qwen3.8:** 96k and 80k didn’t load. 64k ran out of memory on long prompts, also with `EXL3_QC_STAGING=0`, or took 29 MiB from the other allocation with a smaller margin.
- **Inkling:** 128k didn’t load. 64k and 48k ran out of memory with the final margin, also with `EXL3_QC_STAGING=0`. 40k did too, and took 29 MiB from the other allocation with a smaller margin.
- **NemoChonk with MTP:** 256k ran out of memory with 8,192- and 4,096-token chunks, and so did 192k with 8,192.
- **NemoChonk with DFlash2:** 256k with `SPLIT=400 CHUNK=8192` passed two of three runs, then ran out of memory.
- **Glimmer 3.5 bpw:** 64k, 32k and 16k didn’t load with DFlash2. Its Desktop preset stays at 64k for up to 950 MiB of other apps and has no fixed limit.

The held allocation simulates other apps. We tested text only, and a live desktop can use more than 2 GiB.

## Long prompt recall

These 27 December 2026 results cover the seven standalone profiles that previously lacked a long-prompt row. Each fresh code and documentation archive contained three codes at 10%, 50% and 90%. The server reported zero cached tokens. Throughput divides the actual input count by client time to the first streamed text or reasoning. The context in the profile name is capacity.

| Standalone profile | Input tokens | Prefill (tok/s) | In-order recall |
|---|---:|---:|---:|
| Qwen4-35B-A3B · 256k Desktop Coexistence | 253,872 | 3,443.2 | 3/3 |
| NemoChonk-Nano-95B-A7B · 256k | 250,907 | 4,084.8 | 3/3 |
| Muse-Glimmer-1.5-30B · 128k (3.5 bpw) | 125,181 | 1,528.8 | 3/3 |
| Qwen3.8-27B · 96k (16 GB RAM) | 96,808 | 1,189.1 | 3/3 |
| Qwen3.8-27B · 128k (16 GB RAM) | 127,509 | 999.5 | 3/3 |
| Inkling 2 Mini · 128k (16 GB RAM) | 118,209 | 2,125.4 | 3/3 |
| Inkling 2 Mini · 64k Light Desktop | 58,218 | 3,065.0 | 3/3 |

## GPQA Diamond timing

The two Qwen3.8 SC H4 container runs at 128k used medium effort with a 30,000-token cap. Each log contained 198 distinct question IDs. Median elapsed time per request was 32.45 seconds for Q4 KV (160 correct, four length stops) and 37.6 seconds for Q3 KV (154 correct, three length stops). The published BF16 reference supplies no corresponding local timings. See [accuracy results](measurements.md#accuracy-gpqa-diamond).
