# Models for 16 GB of system RAM

If your desktop shares the GPU, start with [Muse-Glimmer 3.0 bpw at 128k](glimmer.md), or Qwen3.8 at 56k from this page. Both models here run the language model on the 16 GB GPU, keep the vision tower in system RAM and support tool calls.

| Profile | Disk | Shared cache | Low (tok/s) | Direct (tok/s) | Three slots (tok/s) | Short prefill (tok/s) |
|---|---:|---:|---:|---:|---:|---:|
| Qwen3.8-27B · Desktop | 14.3 GB | 56k | 104.5 | 139.1 | 166.2 | 1,413 |
| Qwen3.8-27B · Full GPU | 14.3 GB | 128k | 117.2 | 140.1 | 174.9 | 1,413 |
| Inkling 2 Mini · Desktop | 13.3 GB | 32k | 124.7 | 154.0 | — | 3,323 |
| Inkling 2 Mini · Full GPU | 13.3 GB | 128k | 170.8 | 214.2 | 199.0 | 3,313 |

The [December tests](../notes/quick-speed.md) count generated tokens including reasoning. Low and Direct show medians for three coding requests at low effort and with reasoning minimized. Three slots shows combined throughput with all three requests running together. Inkling Desktop has one slot. The 16 GB figure is the minimum RAM requirement. The test PC had 32 GB.

**Muse-Glimmer-1.5-30B** also fits in 16 GB of system RAM (all weights + Q4 KV sit in VRAM, with only the vision encoder in host RAM) and gives you a dense 30B coding/vision model with 256k context at 3.0 bpw or 128k at 3.5 bpw on a dedicated GPU — see [docs/glimmer.md](glimmer.md). On 32 GB+ RAM Linux machines, see [docs/qwen4.md](qwen4.md) (daily speed / native 1M) and [docs/nemochonk.md](nemochonk.md) (flagship 95B quality).

## Set up once

**Docker or Podman.** Replace `| bash` in the [installer command](setup.md#container) with `| MODEL=qwen38 bash`
or `| MODEL=inkling bash`. If you already have a clone, use [`container/run.sh`](../container/README.md#run) instead.
The launcher downloads the selected weights and replaces the running container.

**Host install.** Install [ROCm and Python](troubleshooting.md#host-packages) and allow about 15 GB for the virtual
environment in addition to the weights. The two profiles share the same build. On Windows 11, both Qwen3.8 and Inkling
(plus Muse-Glimmer `3.0 bpw`) run via [WSL2](wsl2.md).

```bash
git clone https://github.com/parth-thakre/rdna4-lab && cd rdna4-lab
setup/fetch_deps.sh && setup/make_venv.sh
setup/build_exllamav3.sh && setup/install_tabby.sh
```

Now run the download and launch commands for your model below. Without a model name, `setup/download_models.sh`
fetches Muse-Glimmer 3.0 bpw and its DFlash2 drafter. When testing the [API](setup.md#calling-the-api), use the `model_name` from your profile.
Stop the host server with `serve/stop_tabby.sh` before switching models.

## Qwen3.8-27B

To leave 2 GiB of VRAM for other apps, use the app’s Desktop preset or run `MODEL=qwen38 CTX=56k EXL3_DESKTOP=1 container/run.sh`.
The default 96k profile loaded with 1.9 GB in use but not with 2 GiB.
For 128k, keep desktop usage near 1 GB or dedicate the card to inference.

```bash
setup/download_models.sh qwen38
serve/run_tabby.sh
```

| Shared cache, three slots | Host | Container |
|---|---|---|
| 96k | `serve/run_tabby.sh` | `MODEL=qwen38 container/run.sh` |
| 128k | `CTX=128k serve/run_tabby.sh` | `MODEL=qwen38 CTX=128k container/run.sh` |

The container also accepts `MODEL=qwen` as an alias for `MODEL=qwen38`. On the host, `CTX=<n>k`, `BATCH=<n>`
and extra CLI flags override `tabbyAPI/config.yml`, which starts as a copy of [the example config](../serve/config.example.yml).

### Draft and longer contexts

The 14.3 GB download pairs a 13.4 GB self-calibrated 3.0 bpw H4 model with a 0.9 GB
[3.0 bpw EXL3 draft](https://huggingface.co/parth-thakre/Qwen3.8-27B-DFlash2-EXL3-3.0bpw).
To rebuild the draft from [inco.ai's BF16 original](https://huggingface.co/incoai/Qwen3.8-27B-DFlash2) (Apache-2.0),
stop the server and run `setup/download_models.sh draft-bf16` followed by `setup/requant_draft.sh`.

For a single long request, you can save the drafter's VRAM by using the slower built-in MTP head.
Download the main model alone with `setup/download_models.sh main`, then run `serve/run_tabby_long.sh` for 128k
or `serve/run_tabby_xl.sh` for 160k.

### Reasoning and GPQA Diamond

For everyday use, try `medium` with the [anti-spiral prompt](../notes/measurements.md#recommended-request-settings).
The median GPQA question took 36 seconds at `medium` and 105 seconds at `xhigh`.

With a 60k token cap, `xhigh` scored **88.4% (175/198)** on a full run. The published BF16 score of 89.9% used
different settings. The [accuracy log](../notes/measurements.md#accuracy-gpqa-diamond) separates full runs from
a shorter experiment that retried only missed questions. See the [dataset instructions](../bench/README.md#gpqa-dataset)
to reproduce the test.

## Inkling 2 Mini

By default, Inkling shares a 128k Q4 cache across three requests and needs the GPU to itself. The download includes
the 12.7 GB self-calibrated 3.6 bpw model and a 0.6 GB [8.0 bpw EXL3 draft](https://huggingface.co/parth-thakre/Inkling-2-Mini-DFlash2-EXL3-8.0bpw).

```bash
setup/download_models.sh inkling
serve/run_tabby_inkling.sh
```

To leave 2 GiB of VRAM for other apps, use the app’s Desktop preset or run `MODEL=inkling CTX=32k BATCH=1 DRAFT=mtp EXL3_DESKTOP=1 container/run.sh`.

If the desktop uses about 1 GB, drop to one slot and choose between DFlash2 and the full 128k cache.

| Goal | Host command |
|---|---|
| Keep DFlash2 at 64k | `BATCH=1 CTX=64k serve/run_tabby_inkling.sh` |
| Keep 128k with the built-in head | `DRAFT=mtp BATCH=1 serve/run_tabby_inkling.sh` |

The same settings work with `MODEL=inkling container/run.sh`. On the host, set `CTX`, `BATCH` and `DRAFT`
in the environment to override [the Inkling config](../serve/config.inkling.yml). This launcher rejects extra CLI flags.

### Memory and performance

Increasing `chunk_size` from 1024 to 2048 raised VRAM use after load from about 15,150 to 15,500 MiB.
With a 124k prompt, usage peaked at **16,276 MiB** and the allocator recovered after two retries.

| TabbyAPI on `e900f844` | Throughput |
|---|---:|
| Greedy code, solo | 152.5 tok/s (128.5–187.9) |
| Greedy code, three combined | 217.1 tok/s |
| Sampled prose at 0.7 / 0.8 | 81.6 / 86.6 tok/s |
| Fresh prefill at 64k / 124k | 2,499 / 2,230 tok/s |

For comparison, sampled prose reached 86.1–95.3 tok/s with 1,024-token chunks. On the older `ba40190` and
`b053208` builds, code ran at 77–83 tok/s solo and 158–166 tok/s across three requests.

Upstream ExLlamaV3 ([PR #713](https://github.com/turboderp-org/exllamav3/pull/713), included in `7c6c5b1f`) supports DFlash2 on Inkling's looped layers.
To convert [inco.ai's original draft](https://huggingface.co/incoai/Inkling-2-Mini-DFlash2) (Apache-2.0) locally, stop the server and run
`setup/download_models.sh inkling-draft-bf16` followed by `setup/requant_draft.sh inkling`.

See the [original Inkling tests](../notes/measurements.md#inkling-2-mini-2026-12-03) and
[chunk-size comparison](../notes/measurements.md#e900f844-2026-12-08-to-2026-12-09).
