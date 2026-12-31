#!/usr/bin/env bash
# Apply bernardolsp's patches (Waves 1 to 5) to the public Radiance 2.13.0 tag in an empty directory.
set -euo pipefail
source "$(dirname "$0")/version.sh"
base=fdf733d9307ee462d1ac270973b7b7c18fde8609
ref=6d0880f99a069c176cd03522fb6fced9c300dd45
url=https://raw.githubusercontent.com/bernardolsp/rx-9070-xt-local-ai/$ref/patches
git clone -q --depth=1 --branch v2.13.0 https://git.radiance.stilldeadco.de/radiance/radiance-ro.git src
[[ $(git -C src rev-parse HEAD) == "$base" ]] || { echo 'Unexpected Radiance tag' >&2; exit 1; }
# In the author's order. Each patch builds on the ones above it.
while read -r sha path; do
    curl -q -fsSL --proto '=https' --retry 3 "$url/$path" -o change.patch
    echo "$sha  change.patch" | sha256sum -c --quiet -
    git -C src apply --index ../change.patch
    echo "applied $path"
done <<'PATCHES'
6150604f3dd7891079809dfb2ba9b69eeb0f6f7529125268b6db155e2717dc0d radiance-2.13.0-glimmer-turbo.patch
1d5f53e005d5dcc0248e8ba3660b08cac0bfdfd0059e3119ee190ce13651b284 radiance-2.13.0-glimmer-rotkv.patch
a37d12610b80d0d85e5cd9937948eeac78ed2ca2b4ec42ac48b78f10b44cf63e radiance-wave3/00a-pr-1561-autochunk-checkpoint-inside.patch
a106ec1e0c6060b202f80e7c7d6b0d9c4c3ef79fbc0a4190c932e8fcff711b95 radiance-wave3/00b-pr-1685-dsa-score8-prefill.patch
bbc019508ff2b5df6b40067e96b6fcf20bee7879fb847236fc5522a32d195e67 radiance-wave3/radiance-2.13.0-wave3-full.patch
c74ed777abe4b03f53b6a0b52585a67f77a481abed458eca6a13bec99d23200c radiance-wave3/07-pr-1790-pixtral-resize.patch
f1382c61646f3b47e5b65584715a1eb15941d80df0b238eb0253dcf7ddccd9c0 radiance-wave4/radiance-2.13.0-wave4-delta.patch
c1efb27c6df25a91d1ed9603c257ae148e25dc1dd971f9b6201f0cc499ccf200 radiance-wave5/radiance-2.13.0-wave5-delta.patch
PATCHES
# PR 1866 reads weights ahead on a single card too, which changes the Qwen4 graph that arch_test compares with
# stored hashes. The patches leave the old hashes in place. Only Qwen4 on one card differs.
sed -i -e 's/0xcfe5f702e43d4da3ull/0x42035d6c4aca882bull/' \
    -e 's/0x1dc2617972b972feull, 0xc515480735e8a524ull/0xaf660ccf672f7b96ull, 0xfc2691e2e21bd98aull/' src/tests/arch_test.cpp
git -C src add tests/arch_test.cpp
[[ $(git -C src write-tree) == "$WAVE3_TREE" ]] || { echo 'Unexpected Radiance source tree' >&2; exit 1; }
