<div align="center">

# RDNA4 Lab

**Run language models locally with ExLlamaV3 or Radiance on a 16 GB AMD Radeon RX 9070 XT.**

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset=".github/social-preview.png">
  <img src="docs/images/night-shift.gif" width="100%" alt="Nemo the cat sits on a monitor showing how Desktop headroom and Full GPU divide 16 GB of video memory.">
</picture>

**[Linux releases](https://github.com/parth-thakre/rdna4-lab/releases)** · [Install guide](docs/companion.md) · [Run from source](docs/companion.md#run-from-source) · [Try the demo](docs/companion.md#explore-without-downloading-weights)

AppImage · Fedora RPM · Debian and Ubuntu DEB<br>
x86-64 Linux with Docker or Podman

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/models-desktop-dark.png">
  <img src="docs/images/models-desktop-light.png" width="100%" alt="Qwen3.8 27B running with 96k context in Desktop headroom mode. The GPU panel shows speed, free VRAM, and temperature.">
</picture>

<a href="docs/images/models-first-launch.png"><img src="docs/images/models-first-launch.png" width="32%" alt="First launch with a hardware check and a model recommendation"></a>
<a href="docs/images/models-full-gpu-dark.png"><img src="docs/images/models-full-gpu-dark.png" width="32%" alt="NemoChonk 95B running in Full GPU mode"></a>
<a href="docs/images/companion-apps.png"><img src="docs/images/companion-apps.png" width="32%" alt="Apps with Open WebUI and coding tool connections"></a>

[First launch](docs/images/models-first-launch.png) · [Full GPU](docs/images/models-full-gpu-dark.png) · [Activity](docs/images/companion-activity.png) · [Benchmarks](docs/images/companion-benchmarks.png) · [Apps](docs/images/companion-apps.png) · [Health](docs/images/companion-health.png)<br>
<sub>Screenshots use simulated hardware and activity from the demo.</sub>

[Linux container](container/README.md#run) · [Windows 11 with WSL2](docs/wsl2.md) · [Host build](docs/setup.md#host-install) · [Coding agent setup](docs/setup.md#or-let-your-coding-agent-set-it-up)

## Models

Open **Models → Leaderboard** to compare overall scores and speeds across quants.<br>
In the [Desktop and Full GPU](docs/companion.md#compare-models) columns, **256k / 4** means four slots share a 256k context window.

[Speed tests on 27 December 2026](notes/quick-speed.md) used Full GPU on Linux. All rates are in **tokens per second**.<br>
**Low** and **Direct** show median decode speed for three coding prompts. Low includes reasoning tokens, even when no answer appeared. [Direct minimizes reasoning](notes/quick-speed.md#direct-answers).<br>
**Prefill** uses fresh code and documentation excerpts of 6,960–10,604 tokens. Speed varies with prompt length and content.<br>
Compare [KLD](docs/companion.md#benchmark-notes) only within the same model and test. Lower values indicate predictions closer to the original model’s.

| Model | Provider | KLD ↓ | Low | Direct | Prefill | System RAM | Desktop | Full GPU |
|:---:|:---:|:---:|---:|---:|---:|:---:|:---:|:---:|
| [Muse-Glimmer 1.5 30B · 3.0 bpw](docs/glimmer.md) | ExLlamaV3 | 0.0331 | 95.6 | 112.5 | 1,321 | 16 GB | 128k / 2 | 256k / 2 |
| [Muse-Glimmer 1.5 30B · 3.5 bpw](docs/glimmer.md#30-vs-35-bpw) | ExLlamaV3 | 0.0187 | 101.0 | 128.0 | 1,314 | 16 GB | 64k / 2 | 128k / 2 |
| [Muse-Glimmer 1.5 30B · Coder393](docs/radiance.md) | Radiance | — | 136.9 | 202.8 | 2,687 | 32 GB + SSD | — | 256k / 1 |
| [Muse-Glimmer 1.5 30B · Coder393](docs/radiance.md#wave-3-local-build) | Radiance Wave 3 | — | 162.4 | 256.5 | 2,280 | 32 GB + SSD | — | 512k / 2 |
| [Qwen3.8 27B](docs/models.md#qwen38-27b) | ExLlamaV3 | 0.026 | 117.2 | 140.1 | 1,413 | 16 GB | 96k / 3 | 128k / 3 |
| [Inkling 2 Mini](docs/models.md#inkling-2-mini) | ExLlamaV3 | 0.0085 | 170.8 | 214.2 | 3,313 | 16 GB | 128k / 1 | 128k / 3 |
| [Qwen4 35B-A3B](docs/qwen4.md) | ExLlamaV3 | 0.0630 | 115.2 | 160.5 | 3,198 | 32 GB + SSD | 256k / 4 | 256k / 4 |
| [Qwen4 35B-A3B · 1M](docs/qwen4.md#native-1m-scaling) | ExLlamaV3 | 0.0630 | 67.6 | 97.6 | 2,318 | 32 GB + SSD | — | 1M / 1 |
| [Qwen4 35B-A3B · IQ4R](docs/radiance.md) | Radiance | 0.02164 | 200.4 | 224.6 | 3,012 | 32 GB + SSD | — | 256k / 1 |
| [Qwen4 35B-A3B · IQ3R](docs/radiance.md) | Radiance | 0.03417 | 214.2 | 250.8 | 3,169 | 32 GB + SSD | — | 256k / 1 |
| [NemoChonk Nano 95B-A7B](docs/nemochonk.md) | ExLlamaV3 | 0.0376 | 120.6 | 126.4 | 2,955 | 32 GB | 256k / 2 | 256k / 2 |
| [Breadchonk Nano 95B · v3 DownBoost](docs/radiance.md) | Radiance | — | 105.8 | 122.3 | 2,658 | 32 GB + SSD | — | 256k / 1 |
| [Breadchonk Nano 95B · v3 DownBoost](docs/radiance.md#wave-3-local-build) | Radiance Wave 3 | — | 111.0 | 116.9 | 1,735 | 32 GB + SSD | — | 512k / 1 |

In the separate [250k code and documentation tests on 26 December](notes/measurements.md#matched-95b-prefill-2026-12-26),
EXL3 NemoChonk averaged 4,084 tok/s, stock Breadchonk 2,717 and Wave 3 Breadchonk 1,725.

Tuned for [both Intel and AMD CPUs](notes/measurements.md#avx2--avx-vnni-cpu-moe-optimizations-2026-12-28)
when running the larger models that share work with your CPU.

[Troubleshooting](docs/troubleshooting.md) · [Open WebUI](serve/open-webui.md) · [Standalone tools](dashboard/README.md) · [Run benchmarks](bench/README.md) · [Measurements](notes/measurements.md) · [Patches](patches/README.md) · [Kernels](kernels/README.md)

</div>

<details><summary>Credits and licences</summary>

Independent project, not affiliated with ExLlamaV3, TabbyAPI, DFlash2, Mistral AI, Qwen, Thinking Machines, Meta, ProCreations, RadixArk, Honkware, TensorFold, or aktor-lab.

- [ExLlamaV3](https://github.com/turboderp-org/exllamav3) & patches (MIT), [TabbyAPI](https://github.com/theroyallab/tabbyAPI) (AGPL-3.0), recipes ([LICENSE](LICENSE), MIT), [Qwen effort template](serve/templates/qwen4-effort-aliases.jinja) ([Apache-2.0](serve/templates/LICENSE.qwen4-apache2)), [NemoChonk effort template](serve/templates/nemochonk-low-default.jinja) ([Mistral 5 License](serve/templates/LICENSE.nemochonk-mistral5)).
- The model list uses icons from [Meta](https://www.meta.com/brand/resources/meta/company-brand/), [Mistral AI](https://mistral.ai/brand/), [Qwen](https://github.com/QwenLM/Qwen-MM-Plugins/blob/main/src/capabilities/video-edit/skill/assets/images/qwen-icon.svg) ([Apache-2.0](serve/templates/LICENSE.qwen4-apache2)) and [Thinking Machines](https://thinkingmachines.ai/images/apple-touch-icon.png). Trademarks belong to their respective owners.
- Weights keep their own licences: Mistral AI ([NemoChonk-Nano-95B-A7B-Preview](https://huggingface.co/mistralai/NemoChonk-Nano-95B-A7B-Preview)), Qwen, Thinking Machines, turboderp, [ProCreations](https://huggingface.co/ProCreations/Qwen4-35B-A3B-EXL3-3.05bpw), [z-lab](https://github.com/z-lab/dflash)/[inco.ai](https://inco.ai/blog/dflash2/), [RadixArk](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2), [TensorFold](https://huggingface.co/TensorFold/NemoChonk-Nano-95B-A7B-DFlash2), Meta Superintelligence Labs ([Muse-Glimmer-1.5](https://huggingface.co/meta-models/Muse-Glimmer-1.5-30B), Apache-2.0), [Honkware](https://huggingface.co/Honkware/Muse-Glimmer-1.5-30B-exl3-3.0bpw), and [aktor-lab](https://huggingface.co/aktor-lab/Muse-Glimmer-1.5-30B-assistant-EXL3-4.0bpw-mixed).
- Thanks to [Mia's AI Lab](https://github.com/MiaAI-Lab), [Rafa](https://github.com/rafatxf), [Jesse O'Brien](https://github.com/jesseobrien), Theo (for the anti-overthink idea), TensorFold, and HermiG.

</details>
