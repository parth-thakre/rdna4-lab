# Radiance on the RX 9070 XT

In Full GPU mode the stock Radiance 2.13.0 image serves one text slot with 262,144 tokens on Linux.
[Wave 3](#wave-3) adds 512k and on-demand vision for Glimmer and Breadchonk.
Each file contains its own drafter. Both modes use the same download.

Choose **Desktop headroom** in RDNA4 Lab or add `RADIANCE_DESKTOP=1` to any of the six launcher commands.
For example, `MODEL=radiance-glimmer RADIANCE_DESKTOP=1 container/run.sh` starts one 96k text slot.

Desktop budgets **2 GiB of VRAM in total** for other apps. If they already use 1 GiB, the launcher reserves the remaining 1 GiB plus a small engine margin. It measures usage after stopping the previous server and checks the actual cache before reporting ready. The app allows up to 2,048 MiB in use at launch.

| Desktop recipe | Shared context | Slots |
|---|---:|---:|
| Qwen4 IQ4R or IQ3R | 256k | 1 |
| Glimmer Coder393 | 96k | 1 |
| Glimmer Coder393 Wave 3 | 128k | 2 |
| Breadchonk v3 | 128k | 1 |
| Breadchonk v3 Wave 3 | 256k | 1 |

The [Desktop tests](../notes/quick-speed.md#desktop-additions) used text. Vision can require extra memory. On a 32 GB system, close memory-heavy apps before starting Breadchonk.

| Recipe | Download | Model and trade-off |
|---|---:|---|
| `radiance-glimmer` | 17.9 GB | [Muse-Glimmer 1.5 30B Coder393 Calib](https://huggingface.co/eumesmobernas/Muse-Glimmer-1.5-30B-Coder393-IQ4R-S-V4-Calib-Radiance/tree/cf557def29e34584588b7f8bc63a89f94fce95ff). Smallest download, INT8 KV and DFlash2. |
| `radiance-breadchonk` | 39.9 GB | [Breadchonk Nano 95B v3 DownBoost](https://huggingface.co/eumesmobernas/Breadchonk-Nano-95B-v3-DownBoost-37G-Radiance/tree/9b50c0644c131f8facebbd89418bc2ca5d4e618d). A NemoChonk derivative with mixed-precision experts, FP8 KV and coupled MTP. |
| `radiance-iq4r` | 43.5 GB | Qwen4 35B, higher precision. The [publisher](https://huggingface.co/StillDeadcode/qwen4-35b-a3b-iqr-v4/blob/55a158458c48806f745b01dc5112ec418991bf88/README.md) reports lower mean KL against BF16. |
| `radiance-iq3r` | 40.7 GB | Smaller Qwen4 download and faster prefill in our [256k retrieval check](../notes/measurements.md#radiance-2130-on-qwen4-2026-12-26). |

See [short coding and prefill tests for all six recipes](../notes/quick-speed.md) and the [matched 95B long-prompt results](../notes/measurements.md#matched-95b-prefill-2026-12-26).
They use the same six code and documentation prompts across EXL3 and Radiance.
The longer archive-reference runs below use different input and timing.

See the [stock tests](../notes/measurements.md#radiance-2130-on-glimmer-and-breadchonk-2026-12-26),
[Wave 3 tests](../notes/measurements.md#radiance-wave-3-2026-12-26) and
[source comparison](../notes/radiance/README.md) for differences in the setups.

## Start a stock recipe

Use Linux with Docker or Podman, a compatible amdgpu driver, **32 GB system RAM** and a local
SSD, preferably NVMe. We tested the launcher with rootless Podman. Rootful Docker remains unverified. For Full GPU, close other GPU applications first. The launcher needs Bash, curl, flock
and sha256sum. Breadchonk also uses cmp to check the included license. It pulls the [Radiance 2.13.0 image](https://hub.docker.com/r/stilldeadcode/radiance/tags)
(about 523 MB compressed) and the selected file. No host ROCm install is needed.

From the repository root, run one of these commands.

```bash
MODEL=radiance-glimmer container/run.sh
MODEL=radiance-breadchonk container/run.sh
MODEL=radiance-iq4r container/run.sh
MODEL=radiance-iq3r container/run.sh
```

The default stays on EXL3. Both backends share a single managed server. To prepare a switch while
the current model keeps answering, append `download`. Starting another recipe replaces the running
container after preparation. Finish active requests first.

```bash
MODEL=radiance-iq3r container/run.sh download
MODEL=radiance-iq3r container/run.sh
container/run.sh logs
container/run.sh stop
MODEL=qwen4 container/run.sh                 # back to EXL3
```

## Qwen4 control vectors

Both IQ4R and IQ3R can load a local Qwen4 control vector. Put a compatible `controlvector` GGUF at `ablation/qwen4-35b-a3b.gguf` under the models directory. An optional matching `qwen4-35b-a3b.json` specifies the mode, scale and layer range. The engine requires a direction for **every** layer in the selected range. For example, a file with directions 23–29 and 35–39 can use `{"mode":"project","layer_range":[23,29]}` to apply only the first group. This changes which layers participate.

```bash
MODEL=radiance-iq4r RADIANCE_CONTROL_VECTOR=1 container/run.sh
```

In RDNA4 Lab, choose **Start with vector**. Connected clients can select `exl3-local` for stock or `qwen4-35b-a3b:edited` for projection. Choose **Restart without vector** to unload the profile. Keep using `qwen4-35b-a3b` for stock requests. Select `qwen4-35b-a3b:edited` or send `"control_vector": true` on an individual chat request to project the residuals. No reload is needed between requests. Omit the launch flag to start without loading a vector. Only these two Radiance recipes expose the option.

## Glimmer ablation

```bash
MODEL=radiance-glimmer RADIANCE_ABLATION=1 container/run.sh
```

This works for both Radiance Glimmer recipes. The first launch downloads a [7.8 MB LoRA](https://huggingface.co/grumd0/Muse-Glimmer-1.5-30B-NVFP4-OpenUncensored-LoRA/tree/4479d318f7950b5dd4d5233c4840a7b7fd1aef34) by grumd0 and checks its SHA-256. It applies the same [OpenUncensored edit](glimmer.md#runtime-ablation) as EXL3. Select the model name ending in `:edited` for the edit, or the usual name for stock. Switching needs no reload. On Glimmer Wave 3 Desktop, stock requests ran as fast as without it. The LoRA was made from Meta's NVFP4 weights and these recipes use the Coder393 fine-tune, so results can differ slightly. The app has no button for it yet.

## Wave 3

Wave 3 is Radiance 2.13.0 with [bernardolsp's RX 9070 XT patches](https://github.com/bernardolsp/rx-9070-xt-local-ai).
It needs the same system as the stock recipes. No compiler or host ROCm is needed. The first
launch downloads our prebuilt image for your card (about 180 MB) and reuses the matching stock weights.

```bash
MODEL=radiance-glimmer-wave3 container/run.sh
MODEL=radiance-breadchonk-wave3 container/run.sh
```

The launcher pins the image by digest and checks its source tree before replacing a server.
Both recipes use rotated i6r KV, a 524,288-token limit in Full GPU and a vision encoder loaded from disk
on demand. The launcher checks actual cache capacity at startup. Free the GPU if it falls short.
To switch back, drop `-wave3` from the selector. The original image remains available.

- [Glimmer](../container/wave3/glimmer.yaml) has two slots sharing one cache. Use one request
  for the full context. Full GPU uses 512-token batches. Desktop uses 256 for both Glimmer recipes.
- [Breadchonk](../container/wave3/breadchonk.yaml) has one slot, adaptive MTP and an expert
  pool of 19.5 GiB in system RAM (21 GiB on Desktop). Close memory-heavy apps (and pause the KDE file indexer) before launching on 32 GB RAM; a 256k Desktop start is safest with about 26.5 GB of available RAM. Each image reads the 3.11 GiB vision encoder into RAM, so Desktop needs about 3.75 GiB free after loading to accept an image and cannot guarantee images on 32 GB. If RAM is short, Radiance refuses that image request with an error instead of exhausting system memory while text chat keeps working; close other programs and try again.

### What the image includes

GitHub Actions builds the image from [`release.Containerfile`](../container/wave3/release.Containerfile)
and signs it. To check where the pinned image came from, run

```bash
source container/wave3/version.sh
gh attestation verify "oci://$WAVE3_REPO@$WAVE3_DIGEST" --repo parth-thakre/rdna4-lab \
    --signer-workflow parth-thakre/rdna4-lab/.github/workflows/container.yml --source-digest "$WAVE3_COMMIT"
```

For the RX 9060 XT image, use `WAVE3_DIGEST_GFX1200`, `WAVE3_COMMIT_GFX1200` and `WAVE3_SOURCES_GFX1200` instead.

It holds the engine, the two model architectures these recipes use, and their runtime libraries.
Model files and vectors stay separate. The [source script](../container/wave3/source.sh) starts from the
public Radiance v2.13.0 commit and applies bernardolsp's
[patches through Wave 5](https://github.com/bernardolsp/rx-9070-xt-local-ai/tree/6d0880f99a069c176cd03522fb6fced9c300dd45/patches)
in the author's order. It checks each file's SHA-256 and the final Git tree. The recipes keep their Wave 3
names. The script also updates the stored Qwen4 graph hashes in one test, which Radiance PR #1866 changes on
a single card. Breadchonk runs with `RADIANCE_CPU_TAIL=0`.
See [what the newer patches changed](../notes/measurements.md#radiance-patches-through-wave-5-2026-12-31).

**Licenses.** Radiance and the bundled pull requests are Apache-2.0. bernardolsp
[licensed the patches](https://github.com/bernardolsp/rx-9070-xt-local-ai/issues/3#issuecomment-8190886917)
under MIT-0 or Apache-2.0 and agreed to prebuilt binaries. The [file list](https://github.com/bernardolsp/rx-9070-xt-local-ai/blob/6d0880f99a069c176cd03522fb6fced9c300dd45/patches/README.md#3-license-and-provenance) gives the origin of each patch. FFmpeg is
built without its GPL parts, under LGPL 2.1 or later. `/usr/share/doc/THIRD-PARTY` in the image lists
every component with its license and credits. The FFmpeg and Ubuntu library sources are published beside
the image, at the digest `WAVE3_SOURCES` in [`version.sh`](../container/wave3/version.sh). Radiance's server also contains prompt text from
Liquid AI's d1. Its [license](https://git.radiance.stilldeadco.de/radiance/radiance-ro/src/tag/v2.13.0/core/server/adapters/LICENSE.lfm)
does not cover commercial use by legal entities with USD 10 million or more in annual revenue. These recipes don't use that text.

### Wave 3 local build

Building it yourself is optional. A local build of the expected source takes precedence over the
published image. Remove it with `podman rmi localhost/radiance-wave3:2.13.0-gfx1201` (or `docker rmi`)
to go back.

Build from a checkout with a free card. Use the same container engine and user for
the build and launch. On this Fedora 45 machine the build uses the system ROCm 7.2.2
development tools, Clang, GCC, CMake, Ninja, Git, curl, pkg-config and FFmpeg development
files. If only RPM Fusion's `ffmpeg-libs` is installed, the script downloads the matching
`ffmpeg-devel` RPM with DNF and extracts it with rpm2cpio and cpio into a temporary directory.
It installs no packages. Set `JOBS` to change the default eight build jobs. The build runs
twelve host test suites. Set `GPU_TEST=1` to also run four kernel checks with a free RX 9070 XT
selected via `HIP_VISIBLE_DEVICES`.

```bash
CT=podman container/wave3/build.sh
```

The [image builder](../container/wave3/image.sh) copies runtime libraries from your system, which can
include a GPL FFmpeg build. Keep that image for your own machines. Share the published one instead.

### Move the image offline

One Linux x86-64 gfx1201 image serves both Wave 3 recipes. With Skopeo and Python 3 installed,
export it on a connected host and transfer the archive. `save` uses your local build if there is
one, otherwise the published image. Send the printed checksum over a trusted channel.

```bash
container/wave3/archive.sh save wave3.oci.tar
# On the destination, use the full SHA-256 printed above.
container/wave3/archive.sh load wave3.oci.tar "$SHA256"
```

The script selects a usable Docker daemon first, then Podman. Set `CT=podman` or `CT=docker` to choose explicitly. The importer checks the archive digest, platform, GPU target and patched source tree, and refuses to replace an existing image tag. The launcher then treats the imported image like a local build. The archive contains the runtime only. Model files and vectors stay separate.

We tested export and import with Podman in a separate empty local store on the RX 9070 XT. Both Wave 3 recipes passed the startup cache check and answered a short GPU request with the imported image. The Docker transfer path has not been tested.

## Use the API

The direct endpoint is `http://127.0.0.1:8096/v1`. Clients using the companion can keep
`http://127.0.0.1:8097/v1` and model `exl3-local` across switches. Both endpoints are local.
The container has no API key and disables cross-origin browser access. Keep the published port
on loopback. For browser monitoring, use **Activity** in RDNA4 Lab or the
[collector](../dashboard/README.md#use-a-separate-server).

```bash
curl -fsS http://127.0.0.1:8096/health
curl -fsS http://127.0.0.1:8096/v1/models
curl -fsS http://127.0.0.1:8096/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"exl3-local","messages":[{"role":"user","content":"What is 357 + 126?"}],"max_tokens":512}'
```

The stock IDs are `glimmer-coder393`, `breadchonk-95b` and `qwen4-35b-a3b`. Wave 3 adds
`glimmer-coder393-wave3` and `breadchonk-95b-wave3`. All accept `exl3-local` and `x`
(the benchmark scripts use `x`). The companion reads Radiance's health, model list and Prometheus
counters. TabbyAPI's `/ui/`, host scripts and WSL2 installer are specific to EXL3.

## Storage and troubleshooting

- `MODELS` defaults to `~/.cache/exl3-rdna4/models` or the corresponding XDG cache directory.
  Each quant has its own folder named after the stock selector. Keep it on local storage because
  Qwen4 streams the 19.07 GiB n-gram table from the file. The recipe mounts that file read-only.
- A cancelled download resumes from `.part`. The [launcher](../container/radiance.sh) pins the
  image digest, model revisions (including [Qwen4](https://huggingface.co/StillDeadcode/qwen4-35b-a3b-iqr-v4/tree/55a158458c48806f745b01dc5112ec418991bf88)),
  byte counts and SHA-256 hashes. It verifies files before recording completion. If a hash fails,
  move the reported file aside and retry. Earlier quants had the same sizes and different drafters.
- `CT=podman` or `CT=docker` selects the runtime. `PORT` changes the direct port.
  Full GPU settings are in [Qwen4](../container/radiance.yaml), [Glimmer](../container/radiance-glimmer.yaml) and [Breadchonk](../container/radiance-breadchonk.yaml). Unset EXL3 overrides
  such as `IMAGE`, `SPLIT`, `CTX`, `VISION` and `BATCH` before switching.
- Glimmer places embeddings in RAM. Stock Breadchonk uses a 20.5 GiB expert pool and limits thinking to 6,144 tokens. Close memory-heavy apps before loading it. Allow at least 24 GiB available RAM. Our 32 GB system used more swap during startup.
- The Qwen4 expert pool uses 16 GiB of system RAM plus embeddings, cache and workspaces. Aim for about
  24 GiB available before starting. With a small memlock limit the pool may swap. Close other
  memory-heavy apps if prompt processing stalls. The tested default Podman policy fell back to
  synchronous reads. Neither elevated privileges nor disabling seccomp was needed.
- If the server exits, check `container/run.sh logs` and [device access](../container/README.md#launcher-settings).
  The engine and container dependencies have [separate notices](https://git.radiance.stilldeadco.de/radiance/radiance-ro/src/tag/v2.13.0/docs/DOCKER.md).
  The publishers list Qwen4 and Glimmer under Apache 2.0. Breadchonk uses the
  [Mistral 5 Ecosystem Open-Weight License](../serve/templates/LICENSE.nemochonk-mistral5),
  included with the cached file. Review its commercial licensing conditions for model-as-a-service
  providers and organizations with more than USD 1 billion in aggregate revenue.
