# Sourced by run.sh. Each recipe mounts one verified file and one matching configuration.
IMAGE=docker.io/stilldeadcode/radiance@sha256:0e00ca2f8243da7e35f79df0eb0a57f76e0d1370034456f96bfada9d5ca0c328  # 2.13.0
# Stock and Wave 3 use the same weight files, download markers and advisory locks.
rad_weights=${MODEL%-wave3}
case $rad_weights in
    radiance-iq4r | radiance-iq3r)
        # The December 15 refresh changed the drafter without changing the file sizes.
        rad_config=radiance.yaml
        rad_mount=qwen4.rad
        rad_id=qwen4-35b-a3b
        repo=StillDeadcode/qwen4-35b-a3b-iqr-v4
        revision=55a158458c48806f745b01dc5112ec418991bf88
        filename=qwen4-35b-a3b-${MODEL#radiance-}-v4-df2-1215.rad
        if [ "$MODEL" = radiance-iq4r ]; then
            bytes=43512446976
            sha=42c97ce4664d49c44579f32807631cf003ee82dc49c9c21de20c72ced1739f3d
        else
            bytes=40746958848
            sha=0be3650d8392a75be74faf43388d913a2fe76331567e2d2672c9436bfacfd852
        fi ;;
    radiance-glimmer)
        rad_config=radiance-glimmer.yaml
        rad_mount=glimmer.rad
        rad_id=glimmer-coder393
        repo=eumesmobernas/Muse-Glimmer-1.5-30B-Coder393-IQ4R-S-V4-Calib-Radiance
        revision=cf557def29e34584588b7f8bc63a89f94fce95ff
        filename=glimmer-1.5-coder393-iq4r-s-v4-calib-i8head.rad
        bytes=17901998080
        sha=6410bd2238a98ac9048fddacb45bfb21db43f359c26ced9034054fefee52bc9f ;;
    radiance-breadchonk)
        rad_config=radiance-breadchonk.yaml
        rad_mount=breadchonk.rad
        rad_id=breadchonk-95b
        repo=eumesmobernas/Breadchonk-Nano-95B-v3-DownBoost-37G-Radiance
        revision=9b50c0644c131f8facebbd89418bc2ca5d4e618d
        filename=breadchonk-v3-37g-downboost-mtp.rad
        bytes=39866306560
        sha=74ab25f8cf3e5be2a891ecd06b6872d04ef5f1801ca0bc47d282f3f52164d91c ;;
    *) bad "unknown Radiance recipe: $MODEL" ;;
esac
if [[ $MODEL == *-wave3 ]]; then
    source "$ROOT/container/wave3/version.sh"
    if [ "$GFX" = gfx1200 ]; then
        WAVE3_IMAGE=${WAVE3_IMAGE%gfx1201}gfx1200
        WAVE3_DIGEST=$WAVE3_DIGEST_GFX1200
    fi
    wave3_tree() { "$CT" image inspect --format '{{index .Config.Labels "radiance.wave3.tree"}}' "$1" 2>/dev/null || true; }
    # A local build of this source tree takes precedence. Otherwise use the published image.
    if [[ $(wave3_tree "$WAVE3_IMAGE") == "$WAVE3_TREE" ]]; then
        IMAGE=$WAVE3_IMAGE
    else
        [ -n "$WAVE3_DIGEST" ] || bad "there is no published $GFX Wave 3 image yet"
        IMAGE=$WAVE3_REPO@$WAVE3_DIGEST
    fi
    rad_config=wave3/${rad_weights#radiance-}.yaml
    rad_id=$rad_id-wave3
fi
rad_dir=$MODELS/$rad_weights
rad_file=$rad_dir/$filename

# A resident model can still have a shorter usable window than /v1/models advertises.
check_radiance_cache() {
    local capacity limit
    limit=$(awk '$1=="max-model-len:" {print $2}' "$rad_staged_config")
    capacity=$(curl -sf -m 5 "http://127.0.0.1:$PORT/metrics" |
        awk -v model="$rad_id" '/^radiance:kv_cache_max_tokens[{]/ && index($1, "model_name=\"" model "\"") {print $2}') || capacity=
    if [[ $capacity =~ ^[0-9]+$ && $limit =~ ^[0-9]+$ ]] && (( capacity >= limit )); then
        return
    fi
    # Only remove the instance returned by our launch, even if another launch raced us.
    [[ $server_id =~ ^[0-9a-f]{64}$ ]] && "$CT" rm -f "$server_id" >/dev/null
    [[ $capacity =~ ^[0-9]+$ && $limit =~ ^[0-9]+$ ]] || die "missing Radiance cache size for $rad_id"
    die "Radiance allocated $capacity of $limit tokens. Free GPU memory and retry."
}

# OpenUncensored's Glimmer edit, the file EXL3 uses, as a rank-1 LoRA (7.8 MB, Apache-2.0). Prints its folder.
radiance_adapter() (
    dir=$MODELS/ablation/glimmer-1.5-30b-lora-4479d318
    url=https://huggingface.co/grumd0/Muse-Glimmer-1.5-30B-NVFP4-OpenUncensored-LoRA/resolve/4479d318f7950b5dd4d5233c4840a7b7fd1aef34
    mkdir -p "$dir" || exit 1
    while read -r sha file; do
        if [[ ! -e $dir/$file && ! -L $dir/$file ]]; then
            tmp=$(mktemp "$dir/.$file.XXXXXXXX") || exit 1
            trap 'rm -f "$tmp"' EXIT
            curl -q -fsSL --proto '=https' --retry 2 --max-time 120 "$url/$file" -o "$tmp" || exit 1
            [ "$(sha256sum < "$tmp")" = "$sha  -" ] || { echo "Glimmer adapter checksum mismatch: $file" >&2; exit 1; }
            chmod 644 "$tmp" && mv -T "$tmp" "$dir/$file" || exit 1
        fi
        [[ -f $dir/$file && ! -L $dir/$file && $(sha256sum < "$dir/$file") == "$sha  -" ]] ||
            { echo "Invalid Glimmer adapter at $dir/$file. Move it aside before retrying." >&2; exit 1; }
    done <<'FILES'
b701d9abf7bcd54c2a83c849f9ea89bed21428196bb89f62c9ef4e902bbb63eb adapter_config.json
2d2f3761dd0d28c0532ddc925390cab998a985851fbc390d1baa0e038818c1e0 adapter_model.safetensors
FILES
    realpath "$dir"
)

# Lock just this quant. The companion cancels curl with the launcher process group.
radiance_weights() {
    local marker=$rad_dir/.download-complete stamp="$repo@$revision $sha" part=$rad_file.part candidate=$rad_file path
    local progress=--progress-bar
    [ -z "${COMPANION_JOB:-}" ] || progress=-sS  # the companion measures bytes on disk
    flock -n 9 || die "another download of $MODEL is running"
    for path in "$rad_file" "$part" "$marker"; do
        [[ ! -L $path && ( ! -e $path || -f $path ) ]] || die "expected a regular file: $path"
    done
    if [ "$rad_weights" = radiance-breadchonk ]; then
        local notice=$ROOT/serve/templates/LICENSE.nemochonk-mistral5
        local copy=$rad_dir/LICENSE.nemochonk-mistral5
        if [[ ! -e $copy && ! -L $copy ]]; then
            (set -C; cat "$notice" > "$copy") || die "couldn't save the Breadchonk license"
        fi
        [[ -f $copy && ! -L $copy ]] && cmp -s "$notice" "$copy" || die "check the Breadchonk license at $copy"
    fi
    if [[ -f $rad_file && -f $marker && $(<"$marker") == "$stamp" && $(stat -c %s "$rad_file") == "$bytes" ]]; then
        return
    fi

    if [ ! -f "$rad_file" ]; then
        candidate=$part
        # A cancelled hash check leaves a complete .part. Don't request an empty range.
        if [ ! -f "$part" ] || [ "$(stat -c %s "$part")" -lt "$bytes" ]; then
            echo "downloading $MODEL into $rad_dir ($bytes bytes)"
            curl -q -fL --proto '=https' --retry 4 --connect-timeout 30 "$progress" -C - -o "$part" \
                "https://huggingface.co/$repo/resolve/$revision/$filename" || die "model download failed (rerun to resume)"
        fi
    fi
    echo "verifying SHA-256 of $filename"
    if [[ $(stat -c %s "$candidate") != "$bytes" || $(sha256sum < "$candidate") != "$sha  -" ]]; then
        die "size or SHA-256 mismatch for $candidate. Move it aside before retrying."
    fi
    [ "$candidate" = "$rad_file" ] || mv -- "$candidate" "$rad_file"
    printf '%s\n' "$stamp" > "$marker"
}

prepare_radiance() {
    local tool
    for tool in curl sha256sum flock; do
        command -v "$tool" >/dev/null || die "Radiance downloads need $tool"
    done
    # The upstream image defaults to uid 65532. Map to the caller for private model files
    # and render-node access, as with the EXL3 container.
    if [ "$CT" = podman ] || [[ ${sec:-} == *rootless* ]]; then
        user_args+=(--user 0:0)
    fi
    local config=$ROOT/container/$rad_config vector=$MODELS/ablation/qwen4-35b-a3b
    # Always recorded, so the app can tell which mode a running server uses
    model_args=(--cap-drop=all --security-opt=no-new-privileges -e RADIANCE_DESKTOP="${RADIANCE_DESKTOP:-0}")
    if [[ ${RADIANCE_DESKTOP:-0} == 1 || ${RADIANCE_CONTROL_VECTOR:-0} == 1 || ${RADIANCE_ABLATION:-0} == 1 ]]; then
        config_dir=$(mktemp -d) || die "Can't create a temporary Radiance config"
        trap 'rm -rf -- "$config_dir"' EXIT
    fi
    if [[ ${RADIANCE_DESKTOP:-0} == 1 ]]; then
        local desktop_ctx=262144
        rad_margin=384
        case $MODEL in
            radiance-glimmer) desktop_ctx=98304; rad_margin=96 ;;
            radiance-glimmer-wave3) desktop_ctx=131072; rad_margin=64 ;;
            radiance-breadchonk) desktop_ctx=131072 ;;
        esac
        local edits=(-e "s/^    max-model-len: .*/    max-model-len: $desktop_ctx/")
        if [[ $rad_weights == radiance-glimmer ]]; then
            edits+=(-e 's/^    max-num-batched-tokens: .*/    max-num-batched-tokens: 256/')
        elif [[ $MODEL == radiance-breadchonk-wave3 ]]; then
            # An image needs its 3.11 GiB encoder plus this much free RAM, or Radiance refuses it.
            edits+=(-e 's/^  host-headroom-mib: .*/  host-headroom-mib: 640/'
                    -e 's/^    host-pool-mib: .*/    host-pool-mib: 21504/'
                    -e 's/^    max-num-batched-tokens: .*/    max-num-batched-tokens: 2048/'
                    -e 's/^    placement: expert_tiered$/&\n    copyless-residents: true\n    heat-decay: 0.90/')
        fi
        sed "${edits[@]}" "$config" > "$config_dir/desktop.yaml" || die "Cannot prepare the desktop config"
        config=$config_dir/desktop.yaml
    fi
    if [[ ${RADIANCE_CONTROL_VECTOR:-0} == 1 ]]; then
        [[ -s $vector.gguf && -f $vector.gguf && ! -L $vector.gguf ]] ||
            die "Expected a Qwen4 control vector at $vector.gguf"
        model_args+=(-v "$vector.gguf:/models/profile.gguf:ro" -e RADIANCE_CONTROL_VECTOR=1)
        if [[ -e $vector.json || -L $vector.json ]]; then
            [[ -f $vector.json && ! -L $vector.json ]] || die "Invalid vector sidecar at $vector.json"
            model_args+=(-v "$vector.json:/models/profile.json:ro")
        fi
        # The engine takes one YAML file. Keep the base name stock and expose
        # a second model name for clients that cannot send control_vector.
        vector_config=$config_dir/radiance.yaml
        sed '/^    preload: true$/a\
    control-vector: "off"\
    control-vector-file: /models/profile.gguf\
    control-vector-variant: edited' "$config" > "$vector_config" || die "Cannot prepare the vector config"
        grep -q 'control-vector-variant: edited' "$vector_config" || die "Missing vector settings"
        config=$vector_config
    fi
    if [[ ${RADIANCE_ABLATION:-0} == 1 ]]; then
        local adapter
        adapter=$(radiance_adapter) || die "couldn't prepare the Glimmer edit"
        model_args+=(-v "$adapter:/models/edited:ro" -e RADIANCE_ABLATION=1)
        # With an adapter loaded, Radiance refuses a model's aliases. It still resolves a virtual id that routes to it.
        { sed -e '/^    aliases: /d' -e '/^    preload: true$/a\
    max-lora-rank: 1\
    lora: ["edited=/models/edited"]' "$config" &&
          printf '  exl3-local:\n    aliases: [x]\n    pool: [%s]\n' "$rad_id"
        } > "$config_dir/edited.yaml" || die "Cannot prepare the edited config"
        config=$config_dir/edited.yaml
    fi
    local staged
    staged=$(stage_runtime "$config") || die "cannot stage the Radiance configuration"
    rad_staged_config=$staged/${config##*/}
    if [ "$rad_weights" = radiance-breadchonk ]; then
        model_args+=(-e RADIANCE_CPU_TAIL=0)
    fi
    if [[ $MODEL == *-wave3 ]]; then
        model_args+=(--pull=never)
        if [ "$rad_weights" = radiance-glimmer ]; then
            model_args+=(-e RADIANCE_GLIMMER_SELECTOR_GTT=1 -e GLIMMER_RAD_TREE=1 -e GLIMMER_RAD_CHAIN=1
                         -e RADIANCE_GLIMMER_FUSE_GHQ=1 -e RADIANCE_I4R_PREFILL_FP8=1
                         -e RADIANCE_IQR_PREFILL_MALL=1 -e RADIANCE_GLIMMER_QUEST_TOPK=0)
        else
            # Release the 3.11 GiB Pixtral encoder after encoding instead of holding it for 30 s.
            model_args+=(-e RADIANCE_TOWER_DISK_HOLD_MS=0)
        fi
    fi
    server_cmd=(--config /radiance.yaml)
    "$CT" run --rm --network=none --label io.exl3.companion=1 \
        ${COMPANION_JOB:+--label "io.exl3.companion.job=$COMPANION_JOB"} "${user_args[@]}" "${model_args[@]}" \
        -v "$rad_staged_config:/radiance.yaml:ro" "$IMAGE" "${server_cmd[@]}" --check || die "Radiance configuration check failed"
    mkdir -p "$rad_dir" || die "can't create $rad_dir"
    radiance_weights 9<"$rad_dir"
    model_args+=(-v "$rad_file:/models/$rad_mount:ro")
}

# Measure after replacing the previous server. Radiance already deducts occupied
# VRAM, so reserve only the unused part of the desktop budget, plus its margin.
mount_radiance_config() {
    if [[ ${RADIANCE_DESKTOP:-0} == 1 ]]; then
        local used headroom staged
        used=$(held_vram_mib)
        headroom=$((rad_margin + (used < 2048 ? 2048 - used : 0)))
        sed "s/^  gpu-headroom-mib: .*/  gpu-headroom-mib: $headroom/" "$rad_staged_config" > "$config_dir/launch.yaml" ||
            die "Cannot set the desktop VRAM budget"
        staged=$(stage_runtime "$config_dir/launch.yaml") || die "cannot stage the desktop configuration"
        rad_staged_config=$staged/launch.yaml
    fi
    model_args+=(-v "$rad_staged_config:/radiance.yaml:ro")
}
