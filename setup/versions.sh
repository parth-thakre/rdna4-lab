# Upstream commits and patch files. This is the one place to bump them.
# Sourced by build_exllamav3.sh, install_tabby.sh and regen_patches.sh. Every value can be overridden from the
# environment, e.g. EXLLAMAV3_GIT_URL=/path/to/local/mirror setup/build_exllamav3.sh
# (TABBY_URL, without GIT, is the running server's address in the bench scripts; it isn't used here.)

# ExLlamaV3 dev at 4794e06d (2026-12-29, v1.7.6 + 50 commits). Includes top-16 rejection sampling,
# hybrid draft skip/resync, KV-sliced QSA staging, ROCm MQA DSA for MLA, and vision scratch reductions.
# Our patch is git diff 4794e06d 2f9037fb (46 commits on rdna4-4794e06d). See patches/README.md.
# Previous bases are still available:
#   EXLLAMAV3_COMMIT=2ebd5193b936b4bee1851efd77520883f60919c2 EXLLAMAV3_PATCH=patches/previous/exllamav3-rdna4-2ebd5193.patch
#   EXLLAMAV3_COMMIT=622581511f8c06dbf4392d07084910752101bb58 EXLLAMAV3_PATCH=patches/previous/exllamav3-rdna4-62258151.patch
#   EXLLAMAV3_COMMIT=603c31c4bc6c209b9893dbdfcbaebba8753c3807 EXLLAMAV3_PATCH=patches/previous/exllamav3-rdna4-603c31c4.patch
#   EXLLAMAV3_COMMIT=7c6c5b1f0abbce20ef7ef2c33148d8914f3fdbaa EXLLAMAV3_PATCH=patches/previous/exllamav3-rdna4-7c6c5b1f.patch
#   EXLLAMAV3_COMMIT=0662fac591992c6d5f11d041b1cf2136d62e536d EXLLAMAV3_PATCH=patches/previous/exllamav3-rdna4-0662fac.patch
EXLLAMAV3_GIT_URL=${EXLLAMAV3_GIT_URL:-https://github.com/turboderp-org/exllamav3}
EXLLAMAV3_COMMIT=${EXLLAMAV3_COMMIT:-4794e06df7038407df57cc15ba26d8bf3323097c}
EXLLAMAV3_PATCH=${EXLLAMAV3_PATCH:-patches/exllamav3-rdna4.patch}   # paths are relative to the repo root

# Optional: upstream PR #423 (DFlash2 rejection sampling, by @rafatxf), applied after the main patch. Off by default
# (patches/README.md). Only ported to the 0662fac base so far: WITH_PR423=1 needs the 0662fac settings above.
WITH_PR423=${WITH_PR423:-0}
PR423_PATCH=${PR423_PATCH:-patches/previous/pr423-dflash2-rejection-sampling-0662fac.patch}

# TabbyAPI, main branch at e0a192d8 (2026-12-23: tokenizers < 1, served_model_name, async encoding of long prompts, Seq
# logging removed; on top of d6c644d's exllamav3 >= 1.7.5, Muse Glimmer commentary recipient parser, dynamic_draft /
# draft_confidence / sparse_draft_head, sparse_kv_sysmem_layers, shared_chunk_size / prefill_cooldown, cache_salt). It
# accepts ROCm GPUs natively (since 2fd6cc7), so no patch. Set TABBY_PATCH to a file to apply one.
TABBY_GIT_URL=${TABBY_GIT_URL:-https://github.com/theroyallab/tabbyAPI}
TABBY_COMMIT=${TABBY_COMMIT:-e0a192d84d636be6ed29437994440dcd1c3649f1}
TABBY_PATCH=${TABBY_PATCH:-}

# PyTorch for ROCm. The wheels ship their own ROCm 7.2 libraries; the system ROCm (7.2 on Fedora 45) is only
# used to compile the exllamav3 extension.
TORCH_INDEX_URL=${TORCH_INDEX_URL:-https://download.pytorch.org/whl/rocm7.2}
