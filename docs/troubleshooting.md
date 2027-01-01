# Troubleshooting

[Host packages](#host-packages) · [Startup failures](#startup-failures) · [GPU hangs](#gpu-hangs-and-wrong-output) · [Report a problem](#report-a-problem)

In RDNA4 Lab, open **Health → Run triage**. This checks your setup and opens a local report with recent driver and server logs. Review it for private information, then select **Copy report**. Nothing is uploaded automatically.

From a source checkout, run this in the repository root.

```bash
./triage.sh --print
```

The command saves a local report and prints its path. It covers device permissions, GPU clocks, driver settings,
kernel messages and recent build and server logs. **Review it before sharing**, even though the script redacts keys
and tokens. Without `--print`, the script offers to open Claude Code, Codex or OpenCode. If you accept, the agent
sends the report to its model provider.

## Host packages

The [container](../container/README.md) bundles the runtime, so all it needs from the host's GPU stack is a working
`amdgpu` kernel driver. For a [host install](setup.md#host-install), use Python 3.12 and the ROCm 7.x HIP SDK
to build the extension. PyTorch 2.13 loads its own ROCm 7.2 libraries from the virtual environment.

### Fedora

```bash
sudo dnf install rocm-hip-devel rocm-runtime-devel hipcc rocm-clang-devel \
  rocm-llvm-devel rocm-comgr-devel rocm-libc++-devel rocblas-devel \
  hipblas-devel hipblas-common-devel rocminfo rocm-smi gcc gcc-c++ python3.12 git curl
```

`setup/fetch_deps.sh` unpacks remaining development headers into `deps/` without sudo.

### Ubuntu 24.04

Once you've added AMD's ROCm apt repository, install the SDK and build tools.

```bash
sudo apt install rocm-hip-sdk rocm-smi-lib gcc g++ python3.12-venv python3.12-dev git curl
```

### Arch

Run `setup/make_venv.sh` in this same shell so it picks up the Python interpreter selected by `uv`.

```bash
sudo pacman -S rocm-hip-sdk rocm-smi-lib hipblaslt hipsparselt gcc git curl uv
uv python install 3.12 && export PYTHON=$(uv python find 3.12)
```

### Windows

Use [WSL2](wsl2.md) (verified on Windows 11 with Qwen3.8-27B, Muse-Glimmer-1.5 `3.0 bpw`, and Inkling 2 Mini). We haven't tested native Windows, where ROCm still has open `gfx1201` issues.

## Startup failures

| Symptom | What to check |
|---|---|
| Can't open the GPU | Check read/write access to `/dev/kfd` and `/dev/dri/renderD*`. Most distributions use the `render` group. Log in again after group changes. |
| Unexpected ~16.3 GB download | The default is Muse-Glimmer 3.0 bpw with its drafter. Choose another model with `MODEL` in the container or pass its name to `setup/download_models.sh` on the host. |
| Qwen4 runs out of memory | Check available VRAM and [desktop settings](qwen4.md#sharing-the-gpu). Keep `NGRAM_RAM=0` on 32 GB and use a free card for 1M. |
| Missing Qwen4 effort template | Rerun `setup/install_tabby.sh` to copy the templates into TabbyAPI. |
| API rejects a request | Use the [host API key](setup.md#calling-the-api). Container auth is off by default on localhost. |
| Can't reach the host over Tailscale | Set `network.host` in the active host profile to the address from `tailscale ip -4`. Update the [Open WebUI base URL](../serve/open-webui.md) too. |

Try rerunning the failed setup script first. **`RESET=1` discards local changes** in the affected ExLlamaV3 or
TabbyAPI checkout. With `setup/install_tabby.sh`, it also deletes `tabbyAPI/config.yml` and `tabbyAPI/api_tokens.yml`,
so back up both files before resetting.

## GPU hangs and wrong output

Start with the GPU's voltage and clocks. In [issue #2](https://github.com/parth-thakre/rdna4-lab/issues/2),
a −60 mV undervolt that was stable in games failed during sustained prefill. We saw no hangs or incorrect output
on the test machine at stock settings.

Keep the model and prompt fixed, then repeat the request after each change.

1. **Restore stock clocks and voltage** in LACT or CoreCtrl. Check for startup profiles that reapply the undervolt.
   `ALLOW_NOT_STOCK=1` only skips the launch warning.
2. **Try turning off GPU optimizations.** In RDNA4 Lab, open **Health → EXL3 troubleshooting**, turn off
   **GPU optimizations for EXL3**, then stop and start the model. Resume keeps the paused settings.
   For a command-line launch, stop the server with `serve/stop_tabby.sh` or `container/run.sh stop`,
   then restart with `EXL3_TUNING=0` using the matching command below.
3. **Free the GPU** by moving the display to the iGPU or testing headless over SSH.

| Profile | Restart for troubleshooting |
|---|---|
| Qwen4 | `EXL3_TUNING=0 serve/run_tabby_qwen4.sh` |
| Qwen3.8 | `EXL3_TUNING=0 serve/run_tabby.sh` |
| Inkling | `EXL3_TUNING=0 serve/run_tabby_inkling.sh` |
| Container | `EXL3_TUNING=0 container/run.sh` with your usual `MODEL` and other settings |

On a host install, `EXL3_TUNING=0` turns off the WMMA and dense attention overrides and restores the original
row limits. The app and `container/run.sh` also disable optional GPU paths for fusion, sparse attention,
recurrent checkpoints and expert routing, caching and prefill. These settings override individual flags.
The GPU stays in use. The patched build keeps its correctness fixes, fixed-order routing and optimizations
with no runtime switch. Radiance is unaffected.

### Isolate a GPU page fault

Run **Health → Run triage** before changing anything. In **EXL3 troubleshooting**, change one setting at a time, choose **Restart model** and retry the same prompt. Run triage again. The EXL3 section distinguishes saved preferences from the running model, a paused session or the last successful launch. For a hang or crash during startup, it shows the requested context and launch mode if the container is still available. Check the boot and PCI address on each kernel message. A fault on a previous boot may be unrelated to the current request.

| Setting | What to try |
|---|---|
| GPU optimizations for EXL3 | Turn off the optional optimizations described above. |
| Speculative decoding | Turn off to run Glimmer, Qwen4 256k or NemoChonk without a drafter (`DRAFT=none`). |
| Limit context to 64k | Turn on to reduce the cache size (`CTX=64k`). Smaller presets and Qwen4 1M keep their context. |
| HIP memory caching | Turn off to test the PyTorch allocator (`PYTORCH_NO_HIP_MEMORY_CACHING=1`). This can slow replies considerably and bypasses the 2 GiB Desktop VRAM limit. Close other GPU apps first. |

Settings persist across launches. **Restore defaults** and restart after testing. Resume restores the paused settings. These switches do not affect Radiance.

![The four switches in Health and the running Glimmer settings after a restart.](images/exl3-troubleshooting.webp)

### Identify a hanging shader

If the hang persists, run the failing prompt once with kernel serialization enabled. The decimal mask below logs each
`ShaderName` just before it runs, so you can see where execution stopped. Serialization slows inference considerably.
Remove these settings before benchmarking.

```bash
AMD_SERIALIZE_KERNEL=3 AMD_LOG_LEVEL=3 AMD_LOG_MASK=2097152 serve/run_tabby_qwen4.sh
```

For a container, set the same variables on `container/run.sh` and read the output with `container/run.sh logs`.

## Report a problem

Include the model, exact launch command and what happened at stock clocks and with `EXL3_TUNING=0`.
Attach the report from **Run triage** or `./triage.sh --print` after reviewing it. If the GPU hung and you had to reboot,
include the driver messages from the previous boot as well.

```bash
sudo journalctl -k -b -1 | grep -iE 'amdgpu|kfd'
```
