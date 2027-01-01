#!/bin/bash
# Fails when the image pinned in container/image.sh was built from different code than this checkout has, i.e. when the
# scripts would offer something the published image can't do. Full-line comments are ignored, so rewording one doesn't
# need a new image. Needs IMAGE_COMMIT in the local clone (git fetch origin <commit>).
set -euo pipefail
cd "$(dirname "$0")/../.."
source container/image.sh
# An argument checks another pin, such as IMAGE_COMMIT_GFX1200
IMAGE_COMMIT=${1:-$IMAGE_COMMIT}
# This image predates GFX, whose default builds the same thing. Later images are compared as they are.
before_gfx=$([ "$IMAGE_COMMIT" != 294c1c9897953b784dc94b5def0d4f86cd03ff10 ] || echo '
    /^ARG GFX=gfx1201$/d
    /^LABEL exl3\.gpu-targets="\$GFX"$/d
    s/ PYTORCH_ROCM_ARCH=\$GFX / /')
git cat-file -e "$IMAGE_COMMIT^{commit}" || { echo "IMAGE_COMMIT $IMAGE_COMMIT isn't in this clone" >&2; exit 1; }
# What the image is built from or runs, minus the scripts only a host install uses
paths=(container/Dockerfile container/entrypoint.sh 'container/config*.yml' 'serve/run_tabby*.sh' serve/templates
    'setup/*.sh' 'setup/requirements*.txt' patches/exllamav3-rdna4.patch
    ':!serve/run_tabby_long.sh' ':!serve/run_tabby_xl.sh'
    ':!setup/setup_wsl2.sh' ':!setup/regen_patches.sh' ':!setup/requant_draft.sh')
# code COMMIT FILE: its mode and contents, without full-line comments (but with the #! line) where # starts one
code() {
    git ls-tree --format='%(objectmode)' "$1" -- "$2"
    # run.sh passes MODEL and the Desktop context explicitly to this image.
    # Only the defaults for direct invocation differ. Check all named profiles as usual.
    if [[ $1 == 0cb086f38846e41434be62dd231e8bc82667b391 && ( $2 == container/entrypoint.sh || $2 == setup/download_models.sh ) ]]; then
        git show "$1:$2" | sed '
            s@^MODEL_RAW=${MODEL:-qwen4}$@if [ -z "${MODEL:-}" ]; then export CTX=${CTX:-128k}; fi\nMODEL_RAW=${MODEL:-glimmer}@
            s/^    default | qwen4)/    qwen4)/
            s/^    glimmer | glimmer30)/    default | glimmer | glimmer30)/
        ' | grep -vE '^[[:space:]]*#([^!]|$)'
        return
    fi
    # This digest still contains the retired Glimmer pins. The launcher uses
    # container/glimmer.sh from the host for both downloads. For this image only,
    # compare the legacy downloader with exactly those two substitutions. Any
    # other change to it or a future image still requires an image rebuild.
    if [[ $1 == 0c0b69d2487b07232cc984ba034d7e02e2825429 && $2 == setup/download_models.sh ]]; then
        git show "$1:$2" | sed \
            -e 's/43024710a25b9aafbe4f226686bf0855ae89421f/2600ac8401df57be7d25137731a1b27251adedd6/' \
            -e 's/60b5857589f3b9b815dc2023ad496fcc088e0741/c8628e49422e77f2ab5ce3742f21decffddbda18/' |
            grep -vE '^[[:space:]]*#([^!]|$)'
        return
    fi
    case $2 in
        container/Dockerfile)
            # CI passes RECIPE_URL explicitly. Only the default clone URL changed with the rename.
            git show "$1:$2" | sed -E '
                /^[[:space:]]*#/d
                s|^ARG RECIPE_URL=https://github\.com/parth-thakre/exl3-rdna4-recipes$|ARG RECIPE_URL=https://github.com/parth-thakre/rdna4-lab|
            '"$before_gfx" ;;
        *.sh | *.yml | *.txt) git show "$1:$2" 2>/dev/null | grep -vE '^[[:space:]]*#([^!]|$)' || true ;;
        *) git show "$1:$2" 2>/dev/null || true ;;
    esac
}
changed=$(git diff --name-only --no-renames "$IMAGE_COMMIT" HEAD -- "${paths[@]}")
stale=()
for f in $changed; do
    [ "$(code "$IMAGE_COMMIT" "$f" | sha256sum)" = "$(code HEAD "$f" | sha256sum)" ] || stale+=("$f")
done
if [ ${#stale[@]} -gt 0 ]; then
    printf 'The pinned image (built from %s) is out of date:\n' "${IMAGE_COMMIT:0:7}" >&2
    printf '  %s\n' "${stale[@]}" >&2
    echo 'Build and pin a new one: container/README.md, "Publishing an image".' >&2
    exit 1
fi
echo "pinned image compatibility checks passed"
