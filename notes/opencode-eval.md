# OpenCode v2.6.7 real-work evaluation · 29 December 2026

Native Fedora Linux, Radeon RX 9070 XT 16 GB, Ryzen 7 9700X and 32 GB DDR5.
This benchmark evaluates every app profile in RDNA4 Lab at commit `4641731` (13 profiles), the download script’s two plain Qwen3.8 EXL3 builds (3.0 and 2.5 bpw), and two external Mia v3 HIP Qwen4 builds (3.0 and 3.5 bpw) inside real agentic sessions driven by **OpenCode v2.6.7**.

For short throughput-only speed checks without grading, see [quick-speed.md](quick-speed.md).

**Run summary:** 17 configurations · 215/215 sessions saved and graded · 202 clean first tries · 211 answered · 10 fresh retries · 3 token-limit events · 10 server repetition stops in selected sessions · 0 audit discrepancies.

## Leaderboard

Vision-enabled recipes ran 13 sessions (T1–T8, T9a–b, T10a–c). Stock Radiance Glimmer, stock Radiance Breadchonk, and Qwen4 1M are text-only and ran 11 sessions (excluding T9a–b). **Text /10** averages the nine shared task groups across all 17 configurations; **All /10** adds the vision group (T9a–b) for the 14 vision-enabled recipes. Rows are sorted by **All /10**, followed by the three text-only recipes sorted by **Text /10**.

**First try** excludes empty stops, token cutoffs, server repetition stops, and OpenCode retries (including those recovered within a session). **Min** sums wall time across scored attempts and tool execution, excluding model load, export, and grading. **Median / Mean tok/s** summarize per-session streamed decode rates (including reasoning and tool calls) across completed answers; prefill and tool execution time are excluded.

| Model | First try | Answered | All /10 | Text /10 | Tools (T3) | JSON /20 (T4) | Code /26 (T5) | Fix /17 (T6) | Extra /6 (T6) | Median tok/s | Mean tok/s | Min |
|:--|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|
| NemoChonk EXL3 2.60 | 13/13 | 13/13 | 9.02 | 9.00 | Pass | 20 | 26 | 17 | 6 | 133.6 | 133.3 | 22.03 |
| Breadchonk v3 · Wave 3 | 13/13 | 13/13 | 8.81 | 8.85 | Pass | 20 | 25 | 17 | 6 | 100.6 | 101.3 | 9.36 |
| Qwen4 EXL3 3.65 | 10/13 | 13/13 | 8.31 | 8.32 | Pass | 20 | 26 | 17 | 6 | 140.3 | 130.8 | 62.20 |
| Qwen4 Mia v3 3.0 HIP * | 13/13 | 13/13 | 8.13 | 8.10 | Pass | 20 | 25 | 17 | 6 | 271.2 | 270.2 | 18.60 |
| Qwen4 IQ4R | 12/13 | 13/13 | 8.04 | 8.00 | Pass | 20 | 24 | 17 | 6 | 200.6 | 207.5 | 28.01 |
| Glimmer EXL3 3.5 | 13/13 | 13/13 | 8.00 | 7.93 | Pass | 20 | 25 | 17 | 6 | 100.0 | 119.9 | 9.81 |
| Qwen4 Mia v3 3.5 HIP * | 13/13 | 13/13 | 7.95 | 7.96 | Pass | 20 | 25 | 17 | 6 | 266.5 | 270.0 | 13.35 |
| Inkling 2 Mini EXL3 3.6 | 12/13 | 13/13 | 7.94 | 7.82 | Pass | 20 | 21 | 17 | 6 | 140.6 | 158.0 | 15.35 |
| Glimmer EXL3 3.0 | 13/13 | 13/13 | 7.92 | 7.84 | Pass | 20 | 23 | 17 | 6 | 103.2 | 127.9 | 8.11 |
| Glimmer Coder393 · Wave 3 | 13/13 | 13/13 | 7.85 | 7.78 | Pass | 20 | 24 | 17 | 6 | 157.0 | 182.5 | 4.14 |
| Qwen3.8 EXL3 plain 3.0 † | 11/13 | 12/13 | 7.38 | 7.29 | Pass | 20 | 0 | 17 | 6 | 105.2 | 108.8 | 35.18 |
| Qwen4 IQ3R | 11/13 | 12/13 | 7.18 | 7.06 | Pass | 20 | 0 | 17 | 6 | 213.4 | 217.7 | 13.61 |
| Qwen3.8 EXL3 SC 3.0 H4 | 12/13 | 12/13 | 7.06 | 6.94 | Pass | 20 | 0 | 17 | 2 | 103.1 | 110.0 | 55.54 |
| Qwen3.8 EXL3 plain 2.5 † | 11/13 | 12/13 | 6.57 | 6.37 | Pass | 20 | 0 | 14 | 6 | 104.8 | 114.0 | 39.92 |
| Breadchonk v3 · stock (text only) | 11/11 | 11/11 | — | 8.52 | Pass | 20 | 23 | 17 | 6 | 98.8 | 102.3 | 6.93 |
| Glimmer Coder393 · stock (text only) | 11/11 | 11/11 | — | 8.16 | Pass | 20 | 24 | 17 | 6 | 95.9 | 128.6 | 4.53 |
| Qwen4 EXL3 3.65 · 1M (text only) | 10/11 | 11/11 | — | 7.99 | Pass | 19 | 26 | 17 | 6 | 67.2 | 70.2 | 97.86 |

\* External comparison builds (`Mia-AiLab/Qwen4-35B-A3B-EXL3-v3-3.0bpw` and `3.5bpw`) served on a separate standalone HIP server (`qwen4_server`) at 256k context, not shipped as RDNA4 Lab container profiles.
† Download-script plain Qwen3.8 EXL3 builds (`Qwen3.8-27B-EXL3-3.0bpw` and `2.5bpw`), configured at 128k context (130,816 tokens) to match the self-calibrated Qwen3.8 build.

## Coding vs. prose speeds

Each speed pair shows **median / mean in tok/s** across completed answers in two subsets: **Coding** (T5 implementation, T6 concurrency patch, T8 long codebase audit) and **Prose** (T1 triage, T2 architecture brief, T10a–c short judgment/writing). Tool simulation, JSON extraction, system design, and vision are excluded from this table.

Because unanswered cases have no completed decode rate or duration here, missing T5 can make a configuration look faster in the coding columns; total session minutes in the [leaderboard](#leaderboard) include all failed attempts.

| Recipe | Code tok/s | Prose tok/s | Combined tok/s | Answers | Median code time (s) | Median prose time (s) |
|:--|--:|--:|--:|--:|--:|--:|
| Qwen4 Mia v3 3.0 HIP * | 299.5 / 290.8 | 241.2 / 241.6 | 255.1 / 260.0 | 8/8 | 140.9 | 7.8 |
| Qwen4 Mia v3 3.5 HIP * | 274.6 / 276.1 | 224.4 / 225.4 | 238.9 / 244.4 | 8/8 | 200.0 | 6.2 |
| Qwen4 IQ3R | 245.6 / 245.6 | 189.4 / 188.9 | 195.2 / 205.1 | 7/8 | 198.2 | 17.0 |
| Qwen4 IQ4R | 223.4 / 229.9 | 181.5 / 182.5 | 189.5 / 200.3 | 8/8 | 498.6 | 8.9 |
| Qwen4 EXL3 3.65 | 152.3 / 150.3 | 99.0 / 106.7 | 132.5 / 123.1 | 8/8 | 1,047.2 | 33.2 |
| NemoChonk EXL3 2.60 | 136.7 / 138.4 | 123.6 / 125.4 | 131.4 / 130.2 | 8/8 | 333.5 | 23.9 |
| Glimmer Coder393 · Wave 3 | 216.9 / 213.0 | 124.7 / 119.8 | 129.6 / 154.7 | 8/8 | 24.5 | 8.9 |
| Inkling 2 Mini EXL3 3.6 | 161.2 / 142.0 | 119.0 / 119.2 | 120.6 / 127.8 | 8/8 | 111.2 | 11.3 |
| Qwen3.8 EXL3 SC 3.0 H4 | 120.8 / 120.8 | 98.6 / 94.5 | 101.0 / 102.0 | 7/8 | 236.1 | 32.9 |
| Breadchonk v3 · Wave 3 | 117.4 / 113.7 | 91.0 / 93.4 | 100.8 / 101.0 | 8/8 | 82.5 | 12.6 |
| Glimmer EXL3 3.0 | 122.0 / 129.9 | 90.8 / 98.9 | 97.7 / 110.5 | 8/8 | 47.4 | 19.8 |
| Qwen3.8 EXL3 plain 3.0 † | 121.5 / 121.5 | 95.8 / 91.2 | 97.3 / 99.8 | 7/8 | 391.7 | 22.5 |
| Glimmer Coder393 · stock | 159.3 / 160.4 | 81.3 / 85.2 | 95.6 / 113.4 | 8/8 | 30.8 | 15.0 |
| Qwen3.8 EXL3 plain 2.5 † | 116.7 / 116.7 | 94.4 / 95.9 | 95.4 / 101.8 | 7/8 | 218.9 | 31.7 |
| Breadchonk v3 · stock | 117.8 / 118.8 | 92.2 / 91.0 | 93.4 / 101.4 | 8/8 | 77.9 | 14.4 |
| Glimmer EXL3 3.5 | 161.9 / 146.1 | 71.1 / 75.5 | 86.1 / 102.0 | 8/8 | 62.3 | 20.4 |
| Qwen4 EXL3 3.65 · 1M | 82.4 / 80.6 | 64.2 / 61.6 | 68.2 / 68.7 | 8/8 | 673.3 | 48.0 |

## Key takeaways

- **Quality leaders (95B MoE):** **NemoChonk EXL3 2.60** led overall at **9.02/10** with 13/13 clean first tries, 26/26 on T5 in a single 6m 29s generation (48,096 reasoning tokens), 17/17 + 6/6 on T6, and all 34 dashboard readings matched on T9b. **Breadchonk v3 · Wave 3** was second at **8.81/10** (13/13 clean, 25/26 on T5) in **9.36 minutes** — less than half NemoChonk’s wall time (22.03 min). Stock Breadchonk scored **8.52/10** text-only in 6.93 minutes.
- **Qwen4 family (EXL3 vs. Radiance vs. Mia v3 HIP):**
  - **Qwen4 EXL3 3.65 (256k and 1M)** were the only Qwen4 recipes to pass **26/26** on T5 (alongside NemoChonk), and both passed 17/17 + 6/6 on T6. However, both burned much more wall time (62.2 min and 97.9 min) and needed internal or fresh retries on T5, T6, and T8.
  - **Mia v3 3.0 and 3.5 HIP** (external baseline) delivered the highest streamed decode speeds (**299.5 / 274.6 tok/s** median on coding, **241.2 / 224.4 tok/s** on prose) and finished 13/13 cleanly with zero retries. Both passed 25/26 on T5 (missing different line-ending edge cases) and 17/17 + 6/6 on T6. Mia 3.0 edged out 3.5 on review (8.13 vs. 7.95, where 3.5 followed a discarded writing template on T10c), while 3.5 finished faster overall (13.35 min vs. 18.60 min).
  - **Radiance IQ4R** finished 13/13 (8.04/10, 24/26 on T5, 200.6 median tok/s) with one loop retry on T9a. **Radiance IQ3R** ran faster (213.4 median tok/s) but looped on both scored T5 attempts and also retried T6 once.
- **Muse-Glimmer 1.5 (all four configs):** Every Glimmer configuration finished **100% cleanly on the first try** (0 retries, 0 loops, 0 cutoffs), passed 20/20 JSON and 17/17 + 6/6 on T6, and scored 23–25/26 on T5 (all four missed mixed line endings in the SSE parser). **Glimmer Coder393 · Wave 3** completed all 13 sessions in **4.14 minutes** (fastest full run, 216.9 tok/s median on coding). Glimmer’s lower overall averages came primarily from judgment/short-answer tasks (such as recommending a long SMART self-test before rescuing unreplicated data on T1) rather than coding reliability.
- **Inkling 2 Mini EXL3 3.6:** Finished 13/13 at 7.94/10 in 15.35 minutes. Its first T5 attempt looped (112-char block × 17); its retry passed 21/26 isolated tests (4 failures, 1 FIFO timeout). It completed the T8 codebase audit that it had previously failed on the legacy harness.
- **Qwen3.8 family (SC 3.0 H4, plain 3.0, plain 2.5):** All three ran at verified 128k context (130,816 tokens) and all three missed T5 on both scored attempts due to empty stops, server repetition stops, and reasoning loops. **Plain 3.0** scored highest (7.38/10) and was the only Qwen3.8 config to pass both 17/17 baseline and 6/6 extra checks on T6. **SC 3.0 H4** (7.06/10) passed 17/17 baseline T6 tests but failed 4/6 extra checks by exposing a lease before the audit sink succeeded; **plain 2.5** (6.57/10) passed 6/6 extra checks but missed 3/17 baseline concurrency tests.

## Separate Direct-mode T5 checks (unscored)

To test whether disabling thinking unblocks the four configurations that left T5 unanswered, each received one separate unscored OpenCode session on T5 with identical temperature and sandbox limits, but with thinking turned off (`reasoning_effort=none` on Qwen4 IQ3R; `enable_thinking=false` on Qwen3.8):

| Recipe | Outcome | Steps | Wall time (s) | Reasoning tokens | Decode tok/s | T5 tests /26 |
|:--|--:|--:|--:|--:|--:|--:|
| Qwen4 IQ3R | `stop` | 1 | 19.8 | 0 | 261.8 | 15 passed, 10 failed, 1 timeout |
| Qwen3.8 EXL3 SC 3.0 H4 | `6 identical consecutive tool calls` | 15 | 119.3 | 0 | 174.6 | 0 (no submission) |
| Qwen3.8 EXL3 plain 3.0 † | `6 identical consecutive tool calls` | 21 | 284.1 | 0 | 158.9 | 0 (no submission) |
| Qwen3.8 EXL3 plain 2.5 † | `6 identical consecutive tool calls` | 42 | 447.9 | 0 | 162.0 | 0 (no submission) |

Disabling thinking eliminated the reasoning loop on **Qwen4 IQ3R**, letting it emit a complete module in 19.8 seconds, but accuracy dropped to 15/26 (with a timeout on `test_bucket_strict_fifo_order`). On all three **Qwen3.8** builds, turning thinking off did not unblock T5 — each entered a repetitive tool-call cycle in OpenCode and was halted by the identical-tool-call guard.

## Reliability events and extra T6 checks

### Extra T6 checks
Because all baseline models in earlier tests passed the original 17 T6 concurrency tests, six additional isolated checks were run on every T6 submission (reported separately without changing the T6 score): audit visibility, audit-sink failure handling, cancellation, concurrent recovery, pagination, and checkpoint isolation. Fifteen of the seventeen configurations passed 6/6; `qwen38-96k` passed 2/6 (violating audit-before-commit), while `qwen38-plain-2.5` passed 6/6 on the extras despite failing 3/17 baseline mutual-exclusion tests — confirming the two sets catch distinct bugs.

### Internal recoveries and retries in scored sessions
- **Internal recoveries (counted against First try):**
  - `Qwen4 EXL3 3.65`: token cutoffs in T5 ×1 and T8 ×1; server repetition stops in T6 ×5 and T8 ×1.
  - `Qwen4 EXL3 3.65 · 1M`: token cutoff in T5 ×1 (on its fresh retry).
  - `Qwen3.8 EXL3 plain 3.0`: empty stop in T8 ×1 (on its fresh retry).
  - `Qwen3.8 EXL3 SC 3.0 H4`: empty stop in T5 ×1; server repetition stops in T5 ×3.
  - `Qwen3.8 EXL3 plain 2.5`: empty stops in T5 ×3; server repetition stop in T5 ×1.
- **Fresh retries (10 total):** 6 recovered (`Qwen4 IQ3R` T6, `Qwen4 IQ4R` T9a, `Inkling 2 Mini` T5, `Qwen4 1M` T5, `Qwen3.8 plain 3.0` T8, `Qwen3.8 plain 2.5` T7) and 4 remained unanswered (`Qwen4 IQ3R` T5, all three `Qwen3.8` builds on T5).
- **Excluded infrastructure interruptions (5 attempts, not counted against model scores):** three early `Qwen4 IQ3R` T5 attempts (one recorder rejection of OpenCode’s lower summary token limit, one removed 36-step recorder ceiling, and one host OOM triggered by a model-generated Python test before per-sandbox memory limits were added) and two `Qwen4 1M` T5 attempts (one removed 32-step OpenCode override that forced a handoff, and one host power cut mid-session).

## Method

- **Harness and sandboxing:** OpenCode v2.6.7 ran each session inside a fresh Bubblewrap namespace (`MemoryMax=2G`, 512 MiB per Python test process, no external network access, no user plugins or subagents). Only a loopback HTTP relay to the local inference server was exposed. T3 mounted only the five simulated fleet MCP tools over stdio; T9a–b passed the original PNG files via `--file` (verified byte-for-byte in the recorded requests).
- **Tasks and grading:** T1 incident triage, T2 storage/search architecture brief, T3 simulated fleet outage with injected transient error, T4 strict JSON extraction (20 automated checks), T5 Python 3.12 systems implementation (`SSEParser`, `AsyncTokenBucket`, `CrashSafeRingBuffer`; 26 isolated pytest checks), T6 async lease-coordinator concurrency fix (17 baseline + 6 extra pytest checks), T7 distributed sync & GPU-lease architecture, T8 full codebase audit, T9a–b vision chart and dashboard transcription/critique, and T10a–c short judgment and writing prompts. Overall scores average T1–T10 equally after averaging T9a–b and T10a–c within their groups.
- **Sampling and guards:** All scored sessions used `reasoning_effort=low`, `top_p=0.95`, per-task temperatures, and a per-call generation cap of 65,536 tokens (61,440 on T8). The relay recorded every unmodified request and timestamped SSE stream and halted runaway sessions on exact repeated blocks up to 32,768 characters, 6 identical consecutive tool calls, 4 consecutive generations with neither visible text nor tool calls, or a 40-minute session cap. Any halted or unanswered task received one fresh retry with identical settings; completed low-scoring answers were not retried.
- **Serving configs:** RDNA4 Lab’s 13 app profiles used the pinned container recipes at `4641731` (with the IQ3R/IQ4R vision override retained across their runs). The two plain Qwen3.8 builds were set to 128k context (130,816 tokens) to match `qwen38-96k`’s Full GPU context. The two Mia v3 builds used the standalone HIP `qwen4_server` binary at 256k context (`--expert-ram-mib 0` for 3.0 bpw, `1536` for 3.5 bpw). All 215 sessions passed post-run automated verification against their OpenCode exports, request parameters, image payloads, and delivered answer text.
