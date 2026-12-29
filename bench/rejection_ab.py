"""Compare greedy decoding, sampled exact matches and sampled rejection on one loaded model."""
import argparse
import json
import os
from pathlib import Path
import random

PROFILES = {
    "qwen4": ("Qwen4-35B-A3B-EXL3-3.65bpw", "Qwen4-35B-A3B-DFlash2-bf16", 7, 128),
    "qwen4-mtp": ("Qwen4-35B-A3B-EXL3-3.65bpw", None, 2, 128),
    "nemochonk": ("NemoChonk-Nano-95B-A7B-EXL3-SC2.60bpw", None, 3, 352),
    "glimmer": ("Muse-Glimmer-1.5-30B-EXL3-3.0bpw", "Muse-Glimmer-1.5-30B-assistant-EXL3-4.0bpw-mixed", 15, 0),
}
PROMPTS = {
    "code": "Write a Python LRU cache class using a doubly linked list and a dictionary. Include unit tests.",
    "prose": "Explain how a B-tree splits nodes. Walk through a detailed example of insertion with diagrams.",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=PROFILES)
    parser.add_argument("--models", type=Path, default=Path("models"))
    parser.add_argument("--tokens", type=int, default=256)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    target, draft, width, split = PROFILES[args.profile]
    # The optional tree walk samples visited rows directly and bypasses linear rejection.
    os.environ["EXL3_DFLASH2_TREE"] = "0"
    if split:
        os.environ.update(EXL3_DEC_Q4W="0", EXL3_MOE_CPU_SWAP="0", EXL3_MOE_SPLIT_BALANCE="1",
                          EXL3_MOE_EXPERT_CACHE="1" if args.profile == "nemochonk" else "0")
        os.environ.setdefault("EXL3_MOE_CPU_THREADS", "7")
    if args.profile == "nemochonk":
        os.environ.update(EXL3_ROCM_GDN_PREFILL="0", EXL3_EMBED_STREAM="1")

    import torch
    from exllamav3 import ArgmaxSampler, Generator, Job, model_init
    from exllamav3.generator.sampler import ComboSampler

    opts = argparse.ArgumentParser()
    model_init.add_args(opts, cache=True, add_draft_model_args=True)
    argv = ["-m", str(args.models / target), "-cs", "16384", "-cq", "4", "-ambs", "1",
            "-ndt", str(width), "-mcs", str(split), "-nw"]
    argv += ["-dm", str(args.models / draft)] if draft else ["-mtp"]
    loaded = model_init.init(opts.parse_args(argv), device=torch.device("cuda:0"), quiet=True, progress=False)
    model, _, cache, tok, draft_model, _, draft_cache = loaded
    nemo = args.profile == "nemochonk"
    gen = Generator(model=model, cache=cache, tokenizer=tok, draft_model=draft_model, draft_cache=draft_cache,
                    max_batch_size=1, num_draft_tokens=width, draft_max_rows=16, recurrent_cache_size=512 << 20,
                    dynamic_draft_tokens=nemo, draft_confidence=0.55 if nemo else None,
                    sparse_draft_head=65536 if nemo else 0)

    def run(mode, prompt, seed, length):
        random.seed(seed)
        torch.manual_seed(seed)
        sampler = ArgmaxSampler() if mode == "greedy" else ComboSampler(temperature=0.8, top_p=0.95, top_k=20)
        calls = 0
        if mode == "match":
            # Disable only the drafter's stochastic proposal. Keep the same target sampler.
            sampler.draft_sample_spec = lambda: None
        if mode == "reject":
            assert sampler.fused_only and sampler.draft_sample_spec() is not None
            verify = sampler.verify_rejection

            def counted(logits, draft_ids, candidates, probs, *rest):
                nonlocal calls
                assert candidates.shape[-1] == probs.shape[-1] == 16
                calls += 1
                return verify(logits, draft_ids, candidates, probs, *rest)

            sampler.verify_rejection = counted
        ids = tok.encode(model.default_chat_prompt(prompt), encode_special_tokens=True)
        job = Job(input_ids=ids, max_new_tokens=length, sampler=sampler, seed=seed, stop_conditions=[])
        gen.enqueue(job)
        end = None
        while gen.num_remaining_jobs():
            for event in gen.iterate():
                if event.get("stage") == "error":
                    raise RuntimeError(event.get("error"))
                if event.get("eos"):
                    end = event
        assert end and end["new_tokens"] == length and end["time_generate"] > 0
        assert mode != "reject" or calls > 0, "no fused verification observed"
        return dict(profile=args.profile, mode=mode, seed=seed, tokens=length, seconds=end["time_generate"],
                    tps=length / end["time_generate"], accepted=job.accepted_draft_tokens,
                    rejected=job.rejected_draft_tokens, fused_calls=calls)

    with torch.inference_mode():
        modes = ["greedy", "match", "reject"]
        for mode in modes:
            run(mode, "Describe merge sort in detail.", 77, 64)
        for i in range(args.repeats):
            for name, prompt in PROMPTS.items():
                for mode in modes[i % 3:] + modes[:i % 3]:
                    row = run(mode, prompt, 1000 + i, args.tokens)
                    print(json.dumps(dict(row, prompt=name)), flush=True)
    gen.close()


if __name__ == "__main__":
    main()
