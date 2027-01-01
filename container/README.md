# Container

The [pinned image](image.sh) serves EXL3 profiles with RDNA4-patched ExLlamaV3 (`43705b78`, `v1.7.6` + 56 commits) and TabbyAPI (`e0a192d8`). It includes upstream’s exact top-16 rejection sampler. See [sampled and greedy measurements](../notes/measurements.md#sampled-decode-on-43705b78).
[Radiance 2.13.0](../docs/radiance.md) uses its own pinned image through the same launcher.
Weights download once to the host and mount read-only. [Jump to launch commands](#run).

| Profile | Selection | Shared context | Drafting |
|---|---|---|---|
| [Qwen4-35B-A3B](../docs/qwen4.md) | `MODEL=qwen4` | 256k or native 1M | RadixArk DFlash2 |
| [Qwen4 on Radiance](../docs/radiance.md) | `MODEL=radiance-iq4r` or `MODEL=radiance-iq3r` | 256k, 1 text slot | Bundled incoai DFlash2 |
| [Glimmer Coder393 on Radiance](../docs/radiance.md) | `MODEL=radiance-glimmer` | 256k, 1 text slot | Bundled DFlash2 |
| [Breadchonk v3 on Radiance](../docs/radiance.md) | `MODEL=radiance-breadchonk` | 256k, 1 text slot | Coupled MTP |
| [Glimmer Wave 3](../docs/radiance.md#wave-3) | `MODEL=radiance-glimmer-wave3` | 512k shared, 2 slots, vision | Bundled DFlash2 |
| [Breadchonk Wave 3](../docs/radiance.md#wave-3) | `MODEL=radiance-breadchonk-wave3` | 512k, 1 slot, vision | Adaptive MTP |
| [NemoChonk-Nano-95B-A7B](../docs/nemochonk.md) | `MODEL=nemochonk` | 256k (or `CTX=128k SPLIT=352 CHUNK=8192`) | Built-in MTP (`dyn3 c=0.55`), tlwu DFlash2 (256k or 512k) or TensorFold DFlash2 |
| [Qwen3.8-27B](../docs/models.md#qwen38-27b) | `MODEL=qwen38` or `MODEL=qwen` | 96k or 128k | inco.ai DFlash2 |
| [Inkling 2 Mini](../docs/models.md#inkling-2-mini) | `MODEL=inkling` | 128k | inco.ai DFlash2 |
| [Muse-Glimmer-1.5-30B](../docs/glimmer.md) | `MODEL=glimmer` (3.0 bpw) or `MODEL=glimmer35` (3.5 bpw) | 256k or 128k | Meta DFlash2 (aktor-lab EXL3) |

To leave 2 GiB of VRAM for other apps on ExLlamaV3, add `EXL3_DESKTOP=1`. The budget includes VRAM they already use, and the engine’s memory pool stays limited after loading. Use the settings we tested. All of them keep their drafter:

| Model | Command | Slots |
|---|---|---:|
| Muse-Glimmer 3.0 bpw | `container/run.sh` | 2 |
| Qwen4 | `MODEL=qwen4 SPLIT=160 EXL3_DESKTOP=1 container/run.sh` | 4 |
| NemoChonk | `MODEL=nemochonk CTX=256k SPLIT=400 CHUNK=4096 DRAFT=dflash2-tlwu EXL3_DESKTOP=1 container/run.sh` | 2 |
| NemoChonk with MTP | `MODEL=nemochonk CTX=192k SPLIT=400 CHUNK=4096 EXL3_DESKTOP=1 container/run.sh` | 2 |
| Qwen3.8 | `MODEL=qwen38 CTX=56k EXL3_DESKTOP=1 container/run.sh` | 3 |
| Inkling 2 Mini | `MODEL=inkling CTX=32k BATCH=1 DRAFT=mtp EXL3_DESKTOP=1 container/run.sh` | 1 |

Larger settings can run out of memory on long prompts. Muse-Glimmer 3.5 bpw doesn’t fit with its drafter. See the [measurements](../notes/quick-speed.md#exl3-with-2-gib-for-the-desktop).

For [Radiance Desktop headroom](../docs/radiance.md), add `RADIANCE_DESKTOP=1` to a Radiance command. The 2 GiB desktop budget includes VRAM already used by other apps. Qwen4 keeps 256k. Glimmer uses 96k on stock and 128k on Wave 3. Breadchonk uses 128k on stock and 256k on Wave 3. Slot counts stay the same.

## Host requirements

- An RX 9070 or RX 9070 XT (`gfx1201`; only the **9070 XT** has been tested), or a **16 GB** RX 9060 XT (`gfx1200`).
  - **RX 9060 XT:** experimental. `run.sh` picks images built for this chip. Nobody has run them on a real 9060 XT yet, and every speed in these docs is from a 9070 XT, which has twice the compute units and memory bandwidth. The 8 GB version is too small. With two RDNA4 cards, `run.sh` uses the one with more VRAM; to choose between a 9070 and a 9060 XT, set `RDNA4_GFX=gfx1201` or `gfx1200`.
  - **Radiance** needs a free card (or `RADIANCE_DESKTOP=1`), 32 GB RAM, a local SSD, curl, flock and sha256sum. See the [Qwen4 verification results](../notes/measurements.md#radiance-2130-on-qwen4-2026-12-26).
  - **Qwen4-35B-A3B (`MODEL=qwen4`):** at `SPLIT=128` (256k shared, 4 slots), it fits a free card or a light desktop (~1 GB): the server holds 13,738 MiB and the card peaked at 14,790 of 16,304 MiB over a 261k-token sweep, and with 1,000 MiB held it passed a 33k-token needle (`PINNED=1`, card peak 15,968 MiB; `PINNED=0` holds about the same, 13,738 vs 13,750 MiB). Next to a desktop using up to 2 GiB, use `SPLIT=160 EXL3_DESKTOP=1`; `SPLIT=128` doesn't load there. `CTX=1m` (native 1M, `SPLIT=240`, `BATCH=1`, `VISION=0`) peaked at 14,988 MiB (1.28 GiB free) and needs a free card.
  - **Qwen4 host RAM & SSD:** requires **32 GB of system RAM** and models on an **SSD / NVMe**, since the 20.8 GB 8-bit n-gram table streams from disk. On the 32 GB test machine `MemAvailable` fell 11.0–13.1 GB in `PINNED=0` API runs and 13.26 GB (12.35 GiB) over the 261k sweep (0 swap growth); the 1M climb left 6.01 GiB RAM free. `NGRAM_RAM=1` didn't load on 32 GB (48–64 GB estimated, untested).
  - **NemoChonk-Nano-95B-A7B (`MODEL=nemochonk`):** requires **32 GB of system RAM minimum** (close memory-heavy apps; `380/512` CPU experts, `CHUNK=12288`, `EXL3_VISION_STREAM=auto` keeping Pixtral vision at 0 MiB idle RAM/VRAM, and `EXL3_EMBED_STREAM=1` — 64 GB RAM gives generous headroom) and a dedicated 16 GB GPU (`16,214 MiB` 50 ms single-stream peak / `16,237 MiB` 2-slot peak on `2ebd5193` at `SPLIT=380 CHUNK=12288 256k`, with 0 single-stream retries and 1 recovered retry during 2-slot `20k+30k`; `16,248 MiB` max post-request / 0 retries at `CTX=128k SPLIT=352 CHUNK=8192` up to 64k on `a7c9ade2`; raise `SPLIT` to `384–400` with `CHUNK=8192` or lower `CTX` if sharing with a desktop). Inside containers, host `systemd-run` swap locking (`NOSWAP`) is skipped automatically, and `EXL3_MOE_EXPERT_CACHE=1` falls back safely to loaded placement if container `memlock` is restricted (pass `--ulimit memlock=-1` when running Docker/Podman directly to enable moving experts, or `-e EXL3_MOE_EXPERT_CACHE=0` to disable explicitly).
  - **Qwen3.8-27B (`MODEL=qwen38`):** 16 GB RAM; 56k fits next to 2 GiB of other apps with `EXL3_DESKTOP=1`, 128k needs a free card or light desktop (~1 GB).
  - **Inkling 2 Mini (`MODEL=inkling`):** 16 GB RAM; needs a free card at default (128k, 3 slots); next to a light desktop (~1 GB), use `BATCH=1 CTX=64k` or `DRAFT=mtp BATCH=1` (keeps 128k), or 32k with `EXL3_DESKTOP=1` for 2 GiB of other apps.
  - **Muse-Glimmer-1.5 (`MODEL=glimmer` / `MODEL=glimmer35`):** 16 GB RAM. [Choose `CTX=full` or `CTX=headroom`](../docs/glimmer.md#full-gpu-or-headroom) for a dedicated card or extra free VRAM. Both keep DFlash2, vision and two slots.
- Docker or Podman.
- The `amdgpu` kernel driver, included in current distro kernels (check that `/dev/kfd` exists).

Prebuilt images need no host ROCm, compiler or Python. That includes [Wave 3](../docs/radiance.md#wave-3), which you can also [build yourself](../docs/radiance.md#wave-3-local-build) with the host ROCm toolchain.

### Tested configurations

Rootless Podman on Fedora 44 and 45 used the RX 9070 XT. Every profile below passed end-to-end verification at its full defaults on the `v1.7.5` image `sha256:48c0a9a4...` (built from `b057b79`) — including coding, full-slot concurrency, tool calling, vision, and near-full-context verbatim needle recall. These runs predate the [December 24 Muse-Glimmer weights](../docs/glimmer.md#quick-start).

| Profile | Defaults verified | Coding | Full-slot concurrent | Vision / Tools | Near-full-context needle | Peak VRAM |
|---|---|---|---|---|---|---|
| **`MODEL=nemochonk`** | `256k`, `BATCH=2`, `SPLIT=368`, MTP `dyn3` | pass | pass (2 slots, `99.8 tok/s` agg) | pass / pass | pass (`240.0k` tok, `1,937 tok/s` prefill) | `16,136 MiB` (`0` retries) |
| **`MODEL=qwen4`** | `256k`, `BATCH=4`, `SPLIT=128`, DFlash2 | pass (`102.6 tok/s`) | pass (4 slots, `160.5 tok/s` agg) | pass / pass | pass (`240.0k` tok, `2,884 tok/s` prefill) | `15,175 MiB` (`0` retries) |
| **`MODEL=glimmer`** | `256k`, `BATCH=2`, `3.0 bpw`, DFlash2 | pass (`105.3 tok/s`) | pass (2 slots, `183.8 tok/s` agg) | pass / pass | pass (`240.1k` tok, `1,246 tok/s` prefill, `68.3` dec) | `16,242 MiB` |
| **`MODEL=glimmer35`** | `128k`, `BATCH=2`, `3.5 bpw`, DFlash2 | pass (`104.8 tok/s`) | pass (2 slots, `172.3 tok/s` agg) | pass / pass | pass (`120.1k` tok, `1,455 tok/s` prefill, `78.5` dec) | `15,905 MiB` |
| **`MODEL=qwen38`** | `96k`, `BATCH=3`, DFlash2 | pass (`76.6 tok/s`) | pass (3 slots, `57.1 tok/s` agg) | — / pass | pass (`89.9k` tok, `1,079 tok/s` prefill, `50.7` dec) | `14,769 MiB` |
| **`MODEL=inkling`** | `128k`, `BATCH=3`, DFlash2 | pass (`146.0 tok/s`) | pass (3 slots, `217.0 tok/s` agg) | — / — | pass (`120.0k` tok, `2,041 tok/s` prefill, `85.8` dec) | `15,966 MiB` |

- **Qwen4 at native 1M** also passed a [Podman smoke test](../notes/measurements.md#qwen4-35b-a3b-2026-12-04) on an earlier build; full host benchmark sweeps and quality evaluations are in [`notes/measurements.md`](../notes/measurements.md).
- **Docker**, the Omarchy default, supports rootful and rootless use (Podman was used for the runs above).

## Run

With no settings, `install.sh` and `container/run.sh` start **Muse-Glimmer 1.5 30B with Desktop headroom** (3.0 bpw, 128k shared context, two slots, ~16.3 GB download). This matches the app’s Desktop preset and leaves 2 GiB of VRAM for the desktop. Set `MODEL=glimmer` for the 256k profile or `MODEL=nemochonk` for NemoChonk.

```bash
# Muse-Glimmer Desktop headroom (128k)
curl -fsSL https://raw.githubusercontent.com/parth-thakre/rdna4-lab/main/install.sh | bash

# Qwen4-35B-A3B native 1M context preset (1024k Q4 KV, 1 slot, SPLIT=240, VISION=0)
curl -fsSL https://raw.githubusercontent.com/parth-thakre/rdna4-lab/main/install.sh | MODEL=qwen4 CTX=1m bash
```

Or clone first and run the launcher directly:

```bash
git clone https://github.com/parth-thakre/rdna4-lab && cd rdna4-lab

container/run.sh                       # Muse-Glimmer Desktop headroom (128k), http://127.0.0.1:8096/v1

# Qwen4-35B-A3B (32 GB RAM and SSD)
MODEL=qwen4 container/run.sh                       # 256k shared, 4 slots, SPLIT=128 (~39.6 GB on first run) -> http://127.0.0.1:8096/v1
MODEL=qwen4 CTX=1m container/run.sh                # native 1M context preset (1024k, BATCH=1, SPLIT=240, VISION=0; needs a free card)
MODEL=qwen4 SPLIT=160 EXL3_DESKTOP=1 container/run.sh  # leaves 2 GiB of VRAM for other apps
MODEL=qwen4 VISION=0 container/run.sh              # disable vision tower (saves host RAM)
MODEL=qwen4 DRAFT=mtp container/run.sh             # built-in 3-bit MTP head (no drafter download, slower than DFlash2)
MODEL=qwen4 PINNED=1 container/run.sh              # pinned expert arena (faster prefill, slower code decode; bare-metal hosts)

# Flagship quality (32 GB RAM)
MODEL=nemochonk container/run.sh       # NemoChonk-Nano-95B-A7B EXL3 2.60 bpw (~34.1 GB, 256k, 2 slots, SPLIT=380, CHUNK=12288, MTP dyn3)
MODEL=nemochonk CTX=128k SPLIT=352 CHUNK=8192 container/run.sh  # 128k profile with 28 more GPU experts/layer (pair CHUNK=8192 with SPLIT=352)
MODEL=nemochonk CTX=512k SPLIT=400 CHUNK=8192 DRAFT=dflash2-tlwu container/run.sh  # 512k shared by 2 slots with tlwu's DFlash2 drafter (+0.5 GB); close other apps first

# Other profiles (16 GB RAM)
MODEL=qwen38 container/run.sh          # Qwen3.8-27B (~14.3 GB, 96k; CTX=128k for 128k; alias: MODEL=qwen)
MODEL=inkling container/run.sh         # Inkling 2 Mini (~13.3 GB, 128k; light desktop: BATCH=1 CTX=64k or DRAFT=mtp BATCH=1)
MODEL=glimmer container/run.sh         # Muse-Glimmer-1.5-30B 3.0 bpw (~16.3 GB, 256k, 2 slots; alias: MODEL=glimmer30)
MODEL=glimmer35 container/run.sh       # Muse-Glimmer-1.5-30B 3.5 bpw (~18.2 GB, 128k, 2 slots, higher precision)
MODEL=glimmer EXL3_LIVE_ABLATION=1 container/run.sh  # Start stock with the shared edit ready
container/run.sh ablation on                         # Switch an idle, prepared EXL3 server (also off, status)
MODEL=glimmer EXL3_ABLATION=1 container/run.sh  # Optional 7 MB runtime edit shared with glimmer35
MODEL=glimmer35 CTX=full container/run.sh      # 256k on a dedicated GPU (320k for MODEL=glimmer)
MODEL=glimmer35 CTX=headroom container/run.sh  # 96k to leave VRAM free (192k for MODEL=glimmer)

container/run.sh logs
container/run.sh stop
```

The one-liner takes the same settings, e.g. `curl -fsSL .../install.sh | MODEL=qwen38 bash` or `| MODEL=qwen4 SPLIT=160 EXL3_DESKTOP=1 bash`. One model runs at a time; starting another replaces the running container.

## Launcher settings

For Radiance, use a [Radiance selector](../docs/radiance.md). The common `MODELS`, `CT`, `PORT`, `download`, `logs` and `stop` controls work with either backend. The image override, model tuning variables and direct image commands below apply to EXL3.

`container/run.sh` picks Docker if it works for your user, otherwise Podman (set `CT=docker` or `CT=podman` to force one). The one-line installer places the recipe in `~/.local/share/exl3-rdna4-recipe` by default.
Models download into `~/.cache/exl3-rdna4/models` (`MODELS` changes the path), and interrupted downloads resume on the next run.

| Variable | Purpose |
|---|---|
| `MODEL` | Omit for Muse-Glimmer Desktop headroom (128k), or choose a profile from the table above. |
| `CTX` | Set `<n>k`, use `1m` for Qwen4, or choose [`full` or `headroom`](../docs/glimmer.md#full-gpu-or-headroom) for Muse-Glimmer. |
| `EXL3_DESKTOP` | Set `1` to leave 2 GiB of VRAM for other apps, including current use. On by default only when both `MODEL` and `CTX` are unset. |
| `BATCH` | Decode requests together. Defaults to 4 for Qwen4, 2 for Muse-Glimmer and NemoChonk, and 3 for the other models, or 1 at native 1M. |
| `VISION` | Qwen4, Muse-Glimmer and NemoChonk vision tower, on (`1`) by default and off (`0`) at native 1M. |
| `DRAFT` | `mtp` / `none` on Qwen4, `mtp` on Inkling, `none` on Muse-Glimmer, or `mtp` (default) / `mtp-d2` / `mtp-d1` / `dflash2-tlwu` / `dflash2` / `dflash2-bf16` / `none` on NemoChonk. `dflash2-tlwu` needs `container/run.sh`. |
| `SPLIT` | CPU experts per layer: 0–255 for Qwen4 (default 128 at 256k, 240 at 1M) or 0–511 for NemoChonk (default 380 at 256k with `CHUNK=12288`; pair `SPLIT=368 CHUNK=8192`, or `CTX=128k SPLIT=352 CHUNK=8192` for 128k; use `SPLIT=400 CHUNK=8192` at 512k with `DRAFT=dflash2-tlwu`). |
| `CHUNK` / `BALANCE` | NemoChonk prefill chunk size (`256`–`16384`, default `12288`) and heterogeneous split balancing (`0` or `1`, default `1`). |
| `NOSWAP` | NemoChonk host swap lock (`0` or `1`, default `1` on Linux hosts with user systemd; skipped automatically inside containers). |
| `PINNED` | Set `1` for a pinned Qwen4 or NemoChonk expert arena. Default `0`. |
| `NGRAM_RAM` | Set `1` to load the Qwen4 n-gram table into RAM. Failed on 32 GB, estimated 48–64 GB untested. |
| `EXL3_MOE_CPU_THREADS` | Qwen4 and NemoChonk CPU threads. Defaults to all physical cores except one. |
| `PORT` / `IMAGE` | Override port `8096` or the container image. |
| `ALLOW_NOT_STOCK=1` / `NO_TRIAGE=1` | Skip the overdrive warning or automatic triage offer. |

The TabbyAPI container is OpenAI-compatible with no key. It binds to `127.0.0.1` only, blocks cross-origin browser requests (`allowed_origins: []`), and disables remote image URL fetching (`disable_fetch_requests: true`). Put an authenticating reverse proxy in front before exposing it beyond localhost. TabbyAPI's built-in chat page is at `http://127.0.0.1:8096/ui/`.

If startup fails, `run.sh` offers to launch `./triage.sh` with Claude Code, Codex, or OpenCode. For GPU hangs or garbled output, follow the [troubleshooting guide](../docs/troubleshooting.md#gpu-hangs-and-wrong-output).

For an EXL3 allocator test, `PYTORCH_NO_HIP_MEMORY_CACHING=1` disables HIP memory caching. This bypasses the Desktop VRAM limit and can slow generation. [Troubleshooting](../docs/troubleshooting.md#isolate-a-gpu-page-fault) covers the other controls.

`run.sh` forwards `EXL3_*` variables (`EXL3_TUNING=0`, `EXL3_QC_STAGING=0`, and the rest from `setup/env.sh`, excluding `EXL3_MODELS` and `EXL3_TREE`) and ROCm debug variables (`AMD_LOG_LEVEL`, `AMD_LOG_MASK`, `AMD_SERIALIZE_KERNEL`, `AMD_SERIALIZE_COPY`, `HIP_LAUNCH_BLOCKING`) into the container.

**Omarchy.** Docker is preinstalled, so `container/run.sh` is enough. If Docker reports permission denied, add your user to the `docker` group (`sudo usermod -aG docker $USER`) and log back in.

**Podman.** Rootless Podman passes your host groups through `crun`, so your user needs read/write access to `/dev/kfd` and `/dev/dri/renderD*` (usually the `render` group). `run.sh` prints the exact `usermod` command if access is missing.

## Running Docker or Podman directly

`latest` is for the RX 9070 and 9070 XT. On an RX 9060 XT, use `container/run.sh`, or the image pinned by `IMAGE_DIGEST_GFX1200` in [`image.sh`](image.sh).

```bash
docker pull ghcr.io/parth-thakre/exl3-rdna4:latest
docker run -d --name exl3-rdna4 -e MODEL=glimmer -e CTX=128k -e EXL3_INT8_SLICE_N=2048 --device /dev/kfd --device /dev/dri \
    --group-add "$(stat -c %g /dev/kfd)" --group-add "$(stat -c %g /dev/dri/renderD128)" --shm-size 8g \
    -p 127.0.0.1:8096:8096 -v ~/.cache/exl3-rdna4/models:/models:ro ghcr.io/parth-thakre/exl3-rdna4:latest
```

With Podman, replace the two `--group-add` flags with `--group-add keep-groups --security-opt label=disable`.

The example uses the Desktop preset’s model, context and smaller reconstruction slices. For the 2 GiB desktop memory budget, use `container/run.sh`. It measures current GPU memory use and sets the memory limit before starting the container.

To fetch the weights separately, use `container/run.sh download` or pass a model name to the image, for example `download nemochonk` or `download glimmer`, with a writable mount at `/models`. When running the image directly, use numeric `-e CTX=320k` or `-e CTX=192k` for Glimmer 3.0 bpw and `-e CTX=256k` or `-e CTX=96k` for 3.5 bpw. Only `container/run.sh` translates `full` and `headroom`. With `-e MODEL=glimmer35`, also pass `-e EXL3_INT8_SLICE_N=2048`.

| Directory under `/models` | Source |
|---|---|
| `Qwen4-35B-A3B-EXL3-3.65bpw` | [turboderp/Qwen4-35B-A3B-exl3](https://huggingface.co/turboderp/Qwen4-35B-A3B-exl3), revision `4e07bf6` (branch `3.65bpw_h5_ng8`; Apache-2.0, ships `chat_template.jinja` and `LICENSE`) |
| `draft/Qwen4-35B-A3B-DFlash2-bf16` | [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2), revision `cb9d9b21` (BF16 as published: no license on repo, so no redistributed EXL3 copy; not needed with `-e DRAFT=mtp` or `-e DRAFT=none`) |
| `NemoChonk-Nano-95B-A7B-EXL3-SC2.60bpw` | [turboderp/NemoChonk-Nano-95B-A7B-Preview-exl3](https://huggingface.co/turboderp/NemoChonk-Nano-95B-A7B-Preview-exl3), revision `e92fe3db` (Mistral 5 Ecosystem Open-Weight License; `MODEL=nemochonk`, uses built-in MTP head by default) |
| `draft/NemoChonk-Nano-95B-A7B-DFlash2-tlwu-EXL3-4.0bpw` | [parth-thakre/NemoChonk-Nano-95B-A7B-DFlash2-tlwu-EXL3-4.0bpw](https://huggingface.co/parth-thakre/NemoChonk-Nano-95B-A7B-DFlash2-tlwu-EXL3-4.0bpw), revision `0eba4b80`, converted from [tlwu’s drafter](https://huggingface.co/tlwu/NemoChonk-Nano-95B-A7B-DFlash2) (optional; only for `DRAFT=dflash2-tlwu` through `container/run.sh`) |
| `draft/NemoChonk-Nano-95B-A7B-DFlash2-bf16` | [TensorFold/NemoChonk-Nano-95B-A7B-DFlash2](https://huggingface.co/TensorFold/NemoChonk-Nano-95B-A7B-DFlash2), revision `58774b4a` (optional; only for `-e DRAFT=dflash2-bf16`, or requant to 4.0 bpw EXL3 for `-e DRAFT=dflash2`) |
| `Qwen3.8-27B-EXL3-SC3.0bpw-H4` | [turboderp/Qwen3.8-27B-exl3](https://huggingface.co/turboderp/Qwen3.8-27B-exl3), revision `86b9553` (branch `SC_3.00bpw_H4`) |
| `draft/Qwen3.8-27B-DFlash2-EXL3-3.0bpw` | [parth-thakre/Qwen3.8-27B-DFlash2-EXL3-3.0bpw](https://huggingface.co/parth-thakre/Qwen3.8-27B-DFlash2-EXL3-3.0bpw), revision `3d915b1` (our 3.0 bpw quant of inco.ai's draft) |
| `Inkling-2-Mini-EXL3-3.6bpw` | [turboderp/Inkling-2-Mini-exl3](https://huggingface.co/turboderp/Inkling-2-Mini-exl3), revision `91947fc` (branch `sc_3.60bpw`) |
| `draft/Inkling-2-Mini-DFlash2-EXL3-8.0bpw` | [parth-thakre/Inkling-2-Mini-DFlash2-EXL3-8.0bpw](https://huggingface.co/parth-thakre/Inkling-2-Mini-DFlash2-EXL3-8.0bpw), revision `b98b081` (our 8.0 bpw quant of inco.ai's Inkling drafter; not needed with `-e DRAFT=mtp`) |
| `Muse-Glimmer-1.5-30B-EXL3-3.0bpw` | [Honkware/Muse-Glimmer-1.5-30B-exl3-3.0bpw](https://huggingface.co/Honkware/Muse-Glimmer-1.5-30B-exl3-3.0bpw), revision `2600ac8` (Apache-2.0; `MODEL=glimmer`) |
| `Muse-Glimmer-1.5-30B-EXL3-3.5bpw` | [Honkware/Muse-Glimmer-1.5-30B-exl3-3.5bpw](https://huggingface.co/Honkware/Muse-Glimmer-1.5-30B-exl3-3.5bpw), revision `c8628e4` (Apache-2.0; `MODEL=glimmer35`) |
| `draft/Muse-Glimmer-1.5-30B-assistant-EXL3-4.0bpw-mixed` | [aktor-lab/Muse-Glimmer-1.5-30B-assistant-EXL3-4.0bpw-mixed](https://huggingface.co/aktor-lab/Muse-Glimmer-1.5-30B-assistant-EXL3-4.0bpw-mixed), revision `8412b27` (aktor-lab's quant of Meta's DFlash2 drafter, Apache-2.0; not needed with `-e DRAFT=none`) |

Pass `-e CTX=1m` for Qwen4's native 1M preset (`1024k`, `BATCH=1`, `SPLIT=240`, `VISION=0`), `-e CTX=128k` for another size, `-e BATCH=1` for one request at a time, `-e DRAFT=mtp` for Qwen4's or Inkling's built-in MTP head (or `mtp`/`mtp-d2`/`mtp-d1`/`dflash2`/`dflash2-bf16`/`none` for NemoChonk), `-e SPLIT=<n>` or `-e PINNED=1` for Qwen4 or NemoChonk, `-e NGRAM_RAM=1` for Qwen4, `-e CHUNK=<n>` or `-e BALANCE=0` for NemoChonk, `-e VISION=0` or `-e DRAFT=none` for Qwen4, Muse-Glimmer or NemoChonk, or `-e EXL3_TUNING=0` to run our patch's kernels at upstream defaults. With `MODEL=qwen38` (`qwen`), extra arguments after the image name go to TabbyAPI (`--max-batch-size 2`, `--config /path/in/container.yml`, etc.); with Qwen4, NemoChonk, Inkling and Muse-Glimmer they're refused because TabbyAPI ignores them next to `--config`. The baked-in configs are [`config.yml`](config.yml), [`config.qwen4.yml`](config.qwen4.yml), [`config.nemochonk.yml`](config.nemochonk.yml), [`config.inkling.yml`](config.inkling.yml), and [`config.glimmer.yml`](config.glimmer.yml) (the latter four merged over `config.yml`; `MODEL=glimmer35` applies `QUANT=3.5` to the last), matching the host install except for `/models` paths, `0.0.0.0` binding inside the container, and auth off. The image also carries Qwen4's `qwen4-effort-aliases` and NemoChonk's `nemochonk-low-default` chat templates in `tabbyAPI/templates/`. To keep ExLlamaV3's `token_stats` (for `sparse_draft_head`), `autotune`, and `expert_stats` caches across container recreates on NemoChonk, mount a persistent host cache directory at `/tmp/.cache/exllamav3`.

## Build

Choose the default branch or a commit that is already available on GitHub.

```bash
podman build -f container/Dockerfile -t exl3-rdna4 container                    # from GitHub (main)
podman build -f container/Dockerfile --build-arg RECIPE_COMMIT="$(git rev-parse HEAD)" -t exl3-rdna4 container
```

For an RX 9060 XT, add `--build-arg GFX=gfx1200`.

The build stage runs this repo's `setup/` scripts on AMD's ROCm 7.2.4 Ubuntu 24.04 image, so it compiles the extension the same way a host install does. The runtime stage is plain Ubuntu 24.04 with Python 3.12, `gcc`, and `python3.12-dev` (needed by Triton at runtime); the extension's ROCm shared libraries come from the PyTorch ROCm wheel. The finished image is about 17 GB, mostly from that wheel. A build takes 30 to 60 minutes and needs no GPU.

### Publishing an image

`run.sh` serves the build pinned by digest in [`image.sh`](image.sh), so updating the recipe also updates the image. CI fails when the pinned image was built from different code than the branch has. To move the pin:

1. Push the change and run `gh workflow run container.yml --ref <branch>`. It publishes the image under the commit's hash as its tag, with a GitHub build attestation.
2. Smoke-test it on a GPU: `IMAGE=ghcr.io/parth-thakre/exl3-rdna4@sha256:<digest> container/run.sh`.
3. Put the digest and the commit it was built from in `image.sh`. Keep that commit reachable (its PR is enough), since CI compares against it. After the merge, CI points `latest` at that digest.

For the RX 9060 XT images, add `-f gfx=gfx1200` to the same commands and use the pins that end in `_GFX1200`.

The [Wave 3 image](../docs/radiance.md#wave-3) has its own pin in [`wave3/version.sh`](wave3/version.sh):

1. Push the change and run `gh workflow run container.yml --ref <branch> -f image=radiance-wave3`. It publishes the library sources first, then the image.
2. Put both digests from the run's summary and the commit in `WAVE3_DIGEST`, `WAVE3_SOURCES` and `WAVE3_COMMIT`, then launch both Wave 3 recipes on a GPU. Remove any local build first, since it takes precedence.
