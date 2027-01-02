# Run your first model with RDNA4 Lab

You'll need x86-64 Linux, Docker or Podman, and a working AMD GPU driver. We tested the RX 9070 XT. The RX 9070 shares its architecture. The **16 GB RX 9060 XT** is experimental on Linux. The app selects its images automatically. The 8 GB version has too little video memory. All published speeds come from the RX 9070 XT. Check the [hardware requirements](../container/README.md#host-requirements) for driver support and system memory.

## Install the app

Choose one package from the [RX 9060 XT preview](https://github.com/parth-thakre/rdna4-lab/releases/tag/companion-v1.2.0-9060xt.3) or the [stable release for RX 9070 and 9070 XT](https://github.com/parth-thakre/rdna4-lab/releases/latest). You can also [run from source](#run-from-source).

- **AppImage** works across distributions and includes Python. Save it somewhere permanent, allow execution in the file's properties, then double-click it.
- **Fedora** users can open the RPM in Software. On **Debian 12+ or Ubuntu 24.04+**, open the DEB in the package installer. Install it, then choose **RDNA4 Lab** from the app menu.

The app opens a local page in your browser. If you see **Read only**, reopen the app for a fresh link. See [installation help](../packaging/README.md) for checksums, terminal commands, and the AppImage fallback if FUSE is unavailable.

If setup fails, open **Health → Run triage**. It works before you download a model. Review the report for private details before selecting **Copy report**. [Troubleshooting](troubleshooting.md) covers startup errors and GPU hangs.

![The Run triage button at the top of Health with a simulated RX 9060 XT.](images/health-triage.webp)

## Pick your first model

RDNA4 Lab checks your GPU, system memory, disk space, and container engine. It recommends **Muse-Glimmer 1.5 30B (3.0 bpw)** with **Desktop headroom** first. If it won’t fit, the app looks for another compatible model. Select **Change folder** to store the weights elsewhere, or **Browse all models** to compare options.

![The first launch screen shows Muse-Glimmer 1.5 with 128k context and a 16.3 GB download.](images/models-first-launch.png)

The default shares 128k of context between two slots and leaves 2 GiB of VRAM for your desktop and other apps. With a dedicated GPU, choose **Full GPU** to raise Glimmer’s context to 256k.

Choose **Download & Start** and confirm the download. Once the model is running, select **Open Chat** on its row and type a message. Press Enter to send or Shift + Enter for a new line. Select the square to stop the reply and leave the model running.

Select the paperclip to attach one file under 20 MB per message. Chat accepts UTF-8 text and code, PDFs with selectable text, and PNG, JPEG, GIF or WebP images on models with Vision. Large documents still need to fit the model’s context. To avoid slowing down other chats, the app skips token counting and asks for a shorter file if the conversation exceeds 16 characters per token of context.

PDF text extraction runs on your PC using `pdftotext` from `poppler-utils` and `prlimit` from `util-linux`. The RPM and DEB include these dependencies. For scanned pages, attach an image instead.

You can return to **Chat** from the sidebar. Reloading the tab or selecting **New chat** clears the conversation. If you switch models, start a new chat or switch back to continue. [Open WebUI](../serve/open-webui.md) is optional and available in **Apps**.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/models-full-gpu-dark.png">
  <img src="images/models-full-gpu-light.png" alt="The Models screen with a running model, the GPU mode selector, and the Open Chat button.">
</picture>

[Expand a model row](images/models-presets.png) to compare presets. Use the **Switch** button on a running model to apply a different preset.

Selecting the other mode previews its settings. The running row keeps showing the current context and slots until you confirm a switch. The table compares both presets, including the free system RAM needed at launch and how much VRAM other apps can use. “Unmeasured” means there’s no decode benchmark for that preset.

The **GPU and activity** panel shows free VRAM, temperature, generation speed, and the last hour of requests. Use the panel button at the top right to show or hide it. Select the graph to open **Activity**. Filter by model, client, status or run, then select a timestamp for cache usage, first-token latency and draft acceptance. The same filters apply to **Charts** and **Models and clients**. Requests sent directly to TabbyAPI on port 8096 bypass this history.

![Activity showing simulated requests from OpenCode, T3 Code and Open WebUI.](images/companion-activity.png)

Open **Apps → Client setup** for configuration files that follow the running model. **Health** has hardware checks, model storage, logs and searchable troubleshooting steps.

<details>
<summary>View the Health screen</summary>

![The Health screen shows storage, loop protection limits, and hardware checks in the demo. The side panel has a Stop button next to the running request.](images/companion-health.png)

</details>

## Open the dashboard on your phone

1. Sign in to [Tailscale](https://tailscale.com/download) with the same personal account on your Linux PC and phone. Leave RDNA4 Lab running on the PC.
2. On the PC, open **Health → Phone access → Turn on with Tailscale**. If prompted, enable HTTPS and Serve for your tailnet.
3. Copy the private link and open it in your phone’s browser with Tailscale connected. Use **Models** to start, switch, pause, resume or stop a model. Tap the top-right panel for GPU readings or open **Activity** from the menu for request history.

Phone access is off by default. Any device signed in to that Tailscale account can use the link. The PC still runs the models. App setup, diagnostics and the inference API stay local. Select **Turn off** on the PC or quit RDNA4 Lab to disconnect phones. This leaves the model and other Tailscale shares running.

## Desktop settings

Under **Health → Storage**, **Change** selects a folder without moving files. **Move downloads** copies completed downloads to an empty folder, checks the copies and switches folders before removing the originals. Stop the model first. Leave room for the full copy, even on the same drive. Personal files, local edits such as control vectors and unfinished downloads stay behind.

**Delete** asks first and shows the estimated space freed. Presets that use the same weights appear together. A shared drafter stays until the last model that uses it is removed. RDNA4 Lab checks the recipe marker and file hashes. Keep downloads without their original Hugging Face metadata in place or manage them manually.

The options under **Desktop** are off by default.

- **Free memory after 15 minutes of inactivity** unloads a model started here. The next request through port 8097 waits for it to reload. A client with a short timeout may need to retry. Port 8096 goes directly to the model and cannot wake it.
- **Start at login** runs the launcher in the background. Turn on **Restore the last model at login** to load a model you left running. Stop and Pause for gaming prevent both automatic starts. For a machine where nobody logs in, use [start at boot](../packaging/README.md#start-at-boot).

Linux packages check GitHub for stable releases at startup and daily. **Update** opens the matching official download. Install it yourself and reopen RDNA4 Lab. For an AppImage, keep the same path for login startup. The app uses `notify-send` for updates, completed downloads, ready models and failed starts.

## Compare models

Open **Models → Leaderboard** to compare overall scores out of 10, low-effort and direct-answer decode speeds, and prefill. The score comes from one private evaluation at low effort per quant. Speeds come from separate Full GPU tests on the RX 9070 XT. Select a model to see its presets and the speeds for each mode.

The [model table](../README.md#models) shows the shared context and number of concurrent slots in each mode. Both backends support Desktop headroom and Full GPU. [Radiance](radiance.md) needs 32 GB of system RAM and a local SSD in either mode. Desktop presets on both backends budget 2 GiB of VRAM for other apps, including what they already use. Glimmer 3.5 bpw is the exception: it suits a light desktop using up to 950 MB.

- **[Muse-Glimmer EXL3](glimmer.md) and [Qwen3.8](models.md#qwen38-27b)** reduce the KV cache in Desktop headroom. Both keep DFlash2 and the same number of slots.
- **[Inkling 2 Mini](models.md#inkling-2-mini)** has 32k in Desktop headroom and 128k in Full GPU. Desktop uses the built-in MTP head with one slot. Full GPU uses DFlash2 with three slots.
- **[Qwen4 35B-A3B EXL3](qwen4.md#sharing-the-gpu)** offloads 160 of 256 experts per layer to the CPU in Desktop headroom and 128 in Full GPU. The separate [1M preset](qwen4.md#native-1m-scaling) is available only in Full GPU. It offloads 240 experts per layer and uses one slot with vision off.
- **[NemoChonk Nano 95B-A7B](nemochonk.md)** uses tlwu’s DFlash2 drafter in both modes. Desktop headroom shares 256k and offloads 400 of 512 experts per layer. Full GPU shares 512k and offloads 400. For the earlier MTP setups, run `MODEL=nemochonk SPLIT=368 CHUNK=8192 container/run.sh` for 256k, or the [192k Desktop command](../container/README.md). Check [available RAM](../container/README.md#host-requirements) on 32 GB machines before loading it.
- **[Radiance 2.13.0](radiance.md#start-a-stock-recipe)** gives Qwen4 IQ4R and IQ3R, Glimmer Coder393 and Breadchonk v3 one 256k text slot each in Full GPU. Desktop keeps Qwen4 at 256k and uses 96k for Glimmer and 128k for Breadchonk. Qwen4 and Glimmer use DFlash2. Breadchonk uses coupled MTP.
- **[Radiance Wave 3](radiance.md#wave-3)** adds vision and 512k in Full GPU. On Desktop, Glimmer shares 128k across two slots and Breadchonk has one 256k slot.

In **Benchmarks**, sort the measured results by low-effort decode, direct-answer decode, prefill or KLD. Select a model name to inspect its Library presets. The view menu includes the Radiance comparison, context scaling, and the cost of leaving VRAM for your desktop.

![Model comparison on the RX 9070 XT with decode and prefill in tokens per second.](images/companion-benchmarks.png)

## Benchmark notes

The [README](../README.md#models) and Model comparison show Full GPU speeds on native Linux from 27 December 2026, or 30 December for NemoChonk. The Library shows each mode’s coding medians at low effort and with reasoning minimized. [All presets and timings](../notes/quick-speed.md) include the separate command-line defaults for NemoChonk and Inkling 64k. For graded multi-turn coding, tool, vision, and prose results across all 13 app profiles plus comparison builds, see the [29 December OpenCode real-work evaluation](../notes/opencode-eval.md) (those OpenCode `/10` grades use a different agent harness than the earlier `/10` scores in the app Leaderboard and model guides, so the two `/10` scales are not directly interchangeable).

We sent the same three Python tasks to each warmed server, one at a time, with a 512-token output cap. Low counts all generated tokens at low reasoning effort. Direct uses the [controls each backend supports](../notes/quick-speed.md#direct-answers). A visible response can be partial. Prefill is total input tokens divided by combined time to first streamed text across two fresh code and documentation excerpts. The context column gives capacity. Use the earlier long prompts below to judge performance near that limit.

KLD comes from the weight publisher’s evaluation against the original weights. Honkware used WikiText-2 for both EXL3 Glimmer builds. The 256k and 1M EXL3 Qwen4 presets share weights. [StillDeadcode](https://huggingface.co/StillDeadcode/qwen4-35b-a3b-iqr-v4/blob/55a158458c48806f745b01dc5112ec418991bf88/README.md) measured mean KL against BF16 for IQ4R and IQ3R on a different dataset. Compare those two scores only with each other.

[Bernardo’s weight-only tests](https://github.com/bernardolsp/rx-9070-xt-local-ai/blob/d2e239bf1c43a452d4dbf49e9874d1ea2b8e3aeb/KLD-AND-KV-ANALYSIS.md#true-teacher-kld-against-untouched-bf16-and-native-mxfp4-weights) used BF16 KV across seven domains. Radiance Glimmer Coder393 scored **0.03832** mean KL against Coder393 BF16 over 27,422 positions. Breadchonk v3 DownBoost scored **0.04428** against native Breadchonk v3 over 27,775 positions. Both the stock and Wave 3 presets load the same file for each model, so each pair shares one weight score. These figures exclude the effect of the serving preset’s KV quantization.

### Earlier measurements

These runs used different engine builds, prompts and sampling settings. The screenshot above also predates the refresh.

| Model and KLD source | Decode measurement | Prefill measurement |
|:---|:---|:---|
| [Muse-Glimmer 3.0 bpw](glimmer.md#30-vs-35-bpw) | [153.9 at both 192k and 320k capacity](glimmer.md#december-24-weights-on-the-rx-9070-xt) | [1,157 at 240k](../notes/measurements.md#muse-glimmer-15-30b-2026-12-24) with the 256k preset |
| [Muse-Glimmer 3.5 bpw](glimmer.md#30-vs-35-bpw) | [151.7 at 128k capacity](glimmer.md#december-24-weights-on-the-rx-9070-xt) | 1,514 at 120k in the same run |
| [Qwen3.8 SC 3.0 bpw H4](../notes/measurements.md#self-calibrated-30-bpw-the-default-since-2026-10-09) | [155.0 median](../notes/measurements.md#9cc3bd1-2026-10-12) | 903 at 127.8k in the same comparison |
| [Inkling 2 Mini 3.6 bpw](../notes/measurements.md#inkling-2-mini-2026-12-03) | [152.5 with DFlash2](models.md#memory-and-performance) | 2,230 at 124k with 2,048-token chunks |
| [Qwen4 3.65 bpw](qwen4.md#switching-quants) | [158.0 at 256k capacity](../notes/measurements.md#e900f844-2026-12-08-to-2026-12-09) | [2,644 at 252k](qwen4.md#fresh-prefill-by-chunk-size) |
| [Qwen4 3.65 bpw · 1M](qwen4.md#switching-quants) | [98.2 at 1M](qwen4.md#decode-and-cache-reuse) with 1,024-token chunks | [1,880 at 1,032k](qwen4.md#fresh-prefill-by-chunk-size) with 2,048-token chunks |
| [NemoChonk SC 2.60 bpw](nemochonk.md) | [115.1 solo coding on `2ebd5193`](nemochonk.md#benchmarks) (host `SPLIT=380`, `CHUNK=12288`; `120.1` median on `v1.7.5`) | [4,182 at 250k on `2ebd5193`](nemochonk.md#benchmarks) (host `SPLIT=380`, `CHUNK=12288`; `1,937` at 240k in the `v1.7.5` [container test](../container/README.md#tested-configurations)) |

For [Qwen4 IQ4R and IQ3R](../notes/measurements.md#radiance-2130-on-qwen4-2026-12-26), [Glimmer and Breadchonk](../notes/measurements.md#radiance-2130-on-glimmer-and-breadchonk-2026-12-26) and their [Wave 3 builds](../notes/measurements.md#radiance-wave-3-2026-12-26), Radiance decode is the median of three short Python prompts. Each prefill figure comes from one uncached retrieval request. The dashboard excludes these runs from prefill rankings. The [matched 95B tests](../notes/measurements.md#matched-95b-prefill-2026-12-26) use the same code and documentation prompts for NemoChonk and Breadchonk.

## Connect your apps

In **Apps**, you can connect an existing Open WebUI instance, add SearXNG for search or Executor.sh for tools, and configure Hermes or OpenClaw. Review changes before applying them.

![The Apps screen with Open WebUI running and an existing Executor.sh installation.](images/companion-apps.png)

Use **Local API** in the sidebar to copy the connection details. For OpenAI-compatible clients, set the base URL to `http://127.0.0.1:8097/v1` and the model to `exl3-local`. RDNA4 Lab routes requests to the active model. The [standalone server](setup.md#calling-the-api) on port 8096 uses each model's own ID.

### Codex and Claude Code

Start a model with tools enabled. In **Apps → Client setup**, select **RDNA4 Lab**, choose **Codex CLI** or **Claude Code** and copy the profile or command. **Check server** tests the selected route. Both use the built-in proxy on port 8097. No LiteLLM process or cloud API key is needed.

For the default 128k Desktop preset, save this as `~/.codex/rdna4.config.toml` and run `codex -p rdna4`.

```toml
model_provider = "rdna4"
model = "exl3-local"
model_context_window = 130816
web_search = "disabled"

[model_providers.rdna4]
name = "RDNA4 Lab"
base_url = "http://127.0.0.1:8097/v1"
wire_api = "responses"
```

Claude Code appends `/v1/messages` itself. Run this in a shell to keep the settings local to that session.

```bash
env -u ANTHROPIC_API_KEY \
  ANTHROPIC_BASE_URL=http://127.0.0.1:8097 \
  ANTHROPIC_AUTH_TOKEN=local \
  ANTHROPIC_MODEL=exl3-local \
  ANTHROPIC_DEFAULT_HAIKU_MODEL=exl3-local \
  CLAUDE_CODE_MAX_CONTEXT_TOKENS=130816 \
  CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
  ENABLE_TOOL_SEARCH=false \
  claude
```

Both clients can warn about the unfamiliar model name. Copy the settings again after changing context size. If your server requires a key, select **Required** in Client setup. Use the model server’s API key in `TABBY_API_KEY`, never the Lab control token. The proxy passes caller credentials through. Client tools, including web tools, still run under the client’s permissions and may use the network.

Both routes accept JSON or streaming SSE, report usage and translate client tools and their results to Chat Completions. A client function runs under that client’s permissions. A function named `web_search` is still a client function. Only the separately declared server tool below can ask Lab to search.

- **Screenshots** work on a loaded vision profile. Try `codex exec -p rdna4 -i screenshot.png -- "Describe this screenshot"` or ask Claude Code to read a local PNG. The proxy accepts inline base64 PNG, JPEG, GIF and WebP in user messages and tool results. It rejects remote URLs and file IDs. The encoded limit is 28 MB per image and 64 MiB for the whole request.
- **Structured replies** use `text.format` in Responses or `output_config.format` in Messages. Codex also accepts `codex exec -p rdna4 --output-schema schema.json "Return the result"`. See [local SDK examples](#local-sdk-examples).
- **Thinking** uses the local model’s reasoning channel. Responses maps `reasoning.effort` to the template and emits `reasoning_text` in a reasoning item. Messages accepts `thinking.type` set to `adaptive`, `enabled` with a token budget, or `disabled`, and `output_config.effort`. Claude Code can request `display: "omitted"`. Without a request for visible reasoning, the proxy keeps it out of the reply. Effort names, budget enforcement and the ability to disable thinking depend on the backend and model. Local reasoning is plain text. There is no separate generated summary, provider encryption or signature. The required Messages signature field is empty.
- **History** stays with the client by default. Replay Responses output items or Messages content blocks, including reasoning and tool results. For Responses, explicitly use `store=True` to keep a turn in proxy memory and pass its ID as `previous_response_id` on the next call. Repeat `store=True` on each turn you want to continue. Resend top-level instructions and tools. History expires after ten minutes or on restart, with earlier eviction above 128 entries or 32 MiB total and an 8 MiB limit per transcript. It is scoped to the requested model name and caller credentials. Clients without keys share one scope, so keep response IDs private. There is no persistent conversation or background job service.
- **Counts and caching** use the local tokenizer via `POST /v1/responses/input_tokens` and `POST /v1/messages/count_tokens`. Template and generation markers can make counts differ from final usage. TabbyAPI receives a caller-scoped digest of `prompt_cache_key` as its cache salt. The backend manages prefix reuse. Messages accepts ephemeral cache hints without reserving breakpoints or guaranteeing a TTL. Usage reports cache reads when available. A zero in Responses reasoning or cache-write counts can mean the server omitted that detail.

### Local SDK examples

Use `openai` or `anthropic` with the companion. Replace `local` with the model server key if required. Neither SDK needs a cloud account.

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8097/v1", api_key="local")
schema = {
    "type": "object", "properties": {"answer": {"type": "integer"}},
    "required": ["answer"], "additionalProperties": False,
}
reply = client.responses.create(
    model="exl3-local", input="Return 42 under the key answer.",
    reasoning={"effort": "low"}, max_output_tokens=1024,
    text={"format": {"type": "json_schema", "name": "result", "schema": schema, "strict": True}},
)
print(reply.output_text)
```

```python
import base64
from pathlib import Path
from anthropic import Anthropic

client = Anthropic(base_url="http://127.0.0.1:8097", api_key="local")
image = base64.b64encode(Path("screenshot.png").read_bytes()).decode()
with client.messages.stream(
    model="exl3-local", max_tokens=2048, thinking={"type": "enabled", "budget_tokens": 1024},
    messages=[{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": image}},
        {"type": "text", "text": "What is on the screen?"},
    ]}],
) as stream:
    for text in stream.text_stream:
        print(text, end="")
```

For structured Messages output use `output_config={"format": {"type": "json_schema", "schema": schema}}`. The proxy requests grammar decoding and buffers structured text until the final validation. A mismatched answer fails with HTTP 502 or a stream error. Check the finish status before parsing a token-limited answer. The proxy buffers tool arguments until the call completes, validates strict schemas and discards partial calls on a token limit. Messages reports a matched stop sequence only when the server identifies it. Otherwise a normal stop appears as `end_turn`.

The local schema subset supports JSON types, objects (`properties`, `required`, `additionalProperties`), arrays (`items` and size limits), string lengths, numeric bounds, `enum`, `const`, `anyOf`, `oneOf`, `allOf` and nonrecursive local `$defs` references. Unsupported constraints such as `pattern`, `format` and external references fail before inference. The model server may have narrower grammar support.

### Optional server web search

1. In **Apps → SearXNG**, start the managed instance or connect one you trust with its JSON API enabled.
2. Select **Enable agent search** and review the address. This lets local API clients send model-generated queries to that instance and its search engines until you disable it or quit Lab. Queries can contain sensitive context. Leave this off for private work.
3. In the Codex profile change `web_search` to `"live"`, or pass `tools=[{"type": "web_search"}]` to Responses. For Messages pass `tools=[{"type": "web_search_20250305", "name": "web_search", "max_uses": 1}]`.

The proxy sends only the query and JSON format to SearXNG. It never forwards inference credentials, follows redirects or fetches result pages. It gives the model up to five titles, snippets and URLs per call, with a maximum of four sequential searches per request. Responses returns `web_search_call` items with sources. Messages returns `server_tool_use` and `web_search_tool_result` blocks with clear snippets and empty `encrypted_content`. Replay does not repeat the search. Cached-only search, domain and location filters, hosted code execution, file stores and other cloud tools are unavailable. The standalone collector has no search permission.

Inspect `/api/status` for `agent_routes` and `agent_capabilities`. Activity records request metadata by default. Only the standalone collector’s explicit text logging option saves prompt and answer previews.

## Stop a looping agent

RDNA4 Lab watches Chat Completions, Responses and Messages on port 8097 for three kinds of loop. The same limits apply to Codex and Claude Code. Token counts are exempt. It ends only the stuck request. The model stays loaded and other requests carry on.

| Limit | Default | What it catches |
|:---|---:|:---|
| **Repeated output** | 7 | A streamed reply that ends in the same block of text 7 times in a row. Blocks under 120 characters need 12 repeats, and those from 4,097 to 32,768 characters need 4. These change in proportion to the limit. The repetition must also be at least 1,600 characters long. |
| **Identical tool calls** | 6 | The same tool call with the same result 6 times in a row, with no user message in between. Memory addresses and durations in the results are ignored. |
| **Empty replies** | 4 | 4 replies in a row with no text and no tool call. Replies cut off by a `max_tokens` below 1,024 don’t count. |

Change the limits under **Health → Loop protection**. They apply to the next request, with no restart, and 0 turns a check off. To stop a request yourself, use **Stop** next to it in the **GPU and activity** panel. This works while it's still reading the prompt, too.

The agent gets an error that says why it was stopped. In OpenCode 2.6.7 that ends the turn without a retry. Send a new message to carry on. Stopped requests show the reason in **Activity**.

The defaults come from the [OpenCode evaluation](../notes/opencode-eval.md#method). Some limits to know about:

- An agent that polls with the same command and keeps getting the same answer looks like a loop. Raise **Identical tool calls** if yours does that.
- Output that really does repeat, such as a long table of zeros, can be cut off. Raise **Repeated output** or turn it off for that work.
- Repetition inside a tool call's arguments isn't checked, and neither is a reply that isn't streamed. You can still stop both by hand.
- Requests sent straight to port 8096 aren't covered.
- Clients leave empty replies out of the history they send. RDNA4 Lab remembers a salted hash of those conversations in memory for a minute, and never their text. It tells sessions apart by API key, client, run ID, session headers and the `user` field. If a client sends neither of the last two, separate runs of an identical prompt within that minute can count together. Give each its own [run ID](../dashboard/README.md#measuring-agents-and-evals) to avoid that.

## Pause for gaming

**Pause for gaming** frees the VRAM and RAM for a game, a render or anything else that needs the card. RDNA4 Lab and its API address stay up. Find it in the **GPU and activity** panel and the tray menu. If the panel is closed, it's on the running model's row.

If requests are running, choose **Finish current requests** or **Pause now**, or cancel. While it waits you can still pause now or keep the model running.

**Resume** starts the same model again with its mode, context, slots and changed settings, also after a restart of the app or the computer. It works for models started with `container/run.sh` too. A Desktop start saved before the 2 GiB limit gets that limit, with its context and offload adjusted to fit. If something changed in the meantime, such as another app holding the VRAM, it asks before loading. Nothing resumes by itself.

![A paused model with its settings and the Resume button, in the demo.](images/companion-paused.png)

While a model is paused, requests to port 8097 get HTTP 503 with the code `model_paused` and a message that says so. `/v1/models` keeps listing `exl3-local`, so apps don't drop it. An answer that **Pause now** cuts off ends with the same error.

### Pause when a Steam game starts

This is off until you set it up. Run the [launcher](../packaging/README.md#commands) once:

```bash
exl3-companion game-hook
```

It makes a small script and prints the line for a game's **Properties → General → Launch options**, such as:

```text
/home/you/.local/share/exl3-rdna4/pause-for-game %command%
```

For each game with that line:

1. Before it starts, the model finishes its requests and pauses. A notification offers **Pause now** and **Keep running** while the game waits.
2. When the game closes, a notification shows the model and its settings with **Resume** and **Dismiss**.

The game always starts, even if RDNA4 Lab is closed or can't pause. For the Flatpak version of Steam, the command makes a second script inside Steam's own folder. It needs no extra permissions. The script's token can only pause for a game and offer to resume, and nothing watches your processes.

The same script works for other programs:

```bash
~/.local/share/exl3-rdna4/pause-for-game blender scene.blend
```

To undo it, clear the launch options, then run `exl3-companion game-hook --remove`.

### Limits

- RDNA4 Lab only pauses servers in its own container. It never stops a host install.
- Requests sent straight to port 8096 are waited for, but new ones can't be refused, so they can prolong the wait. **Pause now** ends it. If the model server stops answering, the pause gives up and the model keeps running.
- Pausing isn't possible while a model is loading. Cancel the start instead.
- The buttons need `notify-send` 0.8 or newer and a desktop that shows notification actions. Without them, use the tray or the page.
- A launcher that exits before its game does triggers the Resume offer early. Choose **Dismiss** and resume later.

## Stop the server

Closing the tab leaves the model running. Use **Stop** to free up the GPU. Use **Quit** in the tray to stop the app, the model, and managed chat together. On desktops without a tray, use the [launcher](../packaging/README.md#commands) with `stop --all`.

## Run from source

With Git and Python 3.11 or newer installed, run the following commands. If you have a checkout, run just the last line from its root.

```bash
git clone https://github.com/parth-thakre/rdna4-lab
cd rdna4-lab
packaging/exl3-companion open
```

If you're moving from a checkout to a package with the same version, run `packaging/exl3-companion stop` before launching the installed app. This leaves your model running.

## Explore without downloading weights

The screenshots above use simulated hardware and activity. To try the same demo on any computer with Python 3, run this from the repository root.

```bash
python3 -m http.server 8088 --bind 127.0.0.1 --directory dashboard
```

Open [the demo](http://127.0.0.1:8088/?demo=1). Downloads and model changes are simulated. Reload to reset the demo, or press Ctrl+C in the terminal to stop it.
