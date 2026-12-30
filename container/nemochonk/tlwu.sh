#!/bin/bash
# DRAFT=dflash2-tlwu for container/run.sh: tlwu's DFlash2 drafter with settings that fit 512k, or 256k on Desktop, in 32 GB of RAM.
# The published image doesn't know this drafter, so its settings go into a copy of the image's own NemoChonk config.
tlwu_name=NemoChonk-Nano-95B-A7B-DFlash2-tlwu-EXL3-4.0bpw
tlwu_pin=parth-thakre/NemoChonk-Nano-95B-A7B-DFlash2-tlwu-EXL3-4.0bpw@0eba4b8060d7861aa3da8996d17883bc0f42d80b

tlwu_ready() {
    [ -f "$MODELS/draft/$tlwu_name/config.json" ] && grep -Fxq "$tlwu_pin" "$MODELS/draft/$tlwu_name/.download-complete" 2>/dev/null
}

# experts.json counts how often each layer used each expert, so the busiest ones go on the GPU
mount_tlwu() {
    local tmp files
    tmp=$(mktemp -d) || die "can't create a temporary NemoChonk config"
    sed -e 's/^  draft_mode: .*/  draft_mode: model/' -e "s/^  draft_model_name: .*/  draft_model_name: $tlwu_name/" \
        -e 's/^  draft_num_tokens: .*/  draft_num_tokens: 15/' -e 's/^  draft_confidence: .*/  draft_confidence: 0.35/' \
        -e 's/^  sysmem_recurrent_cache: .*/  sysmem_recurrent_cache: 256/' \
        "$ROOT/container/config.nemochonk.yml" > "$tmp/config.nemochonk.yml" &&
        files=$(stage_runtime "$tmp/config.nemochonk.yml" "$ROOT/container/nemochonk/experts.json") ||
        { rm -rf -- "$tmp"; die "cannot stage the NemoChonk config"; }
    rm -rf -- "$tmp"
    model_args+=(-v "$files/config.nemochonk.yml:/opt/recipe/container/config.nemochonk.yml:ro"
        -v "$files/experts.json:/opt/nemochonk-experts.json:ro" -e EXL3_MOE_CPU_SPLIT_STATS=/opt/nemochonk-experts.json
        -e MALLOC_ARENA_MAX=2
        # DRAFT stays recorded on the container for the app. The image would refuse its value.
        --entrypoint env)
    server_cmd=(-u DRAFT /opt/recipe/container/entrypoint.sh)
}
