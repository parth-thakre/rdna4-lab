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
# Our own change. Refuse an image when the host lacks the RAM to read the encoder, instead of running the PC out of
# memory, send the client a message that is not freed first, and use less RAM while loading.
git -C src apply --index - <<'FIX'
diff --git a/core/engine_load.cpp b/core/engine_load.cpp
index 4a648d3..0b0e0be 100644
--- a/core/engine_load.cpp
+++ b/core/engine_load.cpp
@@ -2141,7 +2141,8 @@ int Engine::load_weights() {
     const unsigned hw = std::thread::hardware_concurrency();
     /* Started even with nothing staged: the same workers fill host pool slots. */
     const int workers = (int)std::max(2u, std::min(16u, hw > 2 ? hw - 2 : 2u));
-    pool.start(workers, 4ll << 30);
+    /* RDNA4 Lab: 1 GiB of inputs in flight, not 4, on top of a host pool that nearly fills RAM. */
+    pool.start(workers, 1ll << 30);
     const auto rt0 = std::chrono::steady_clock::now();
     int sw_st = RAD_OK;
     load_progress_.phase = LoadProgress::kReading;
@@ -2454,6 +2455,13 @@ int Engine::load_towers(std::string* why) {
     }
     int64_t want = 0;
     for (const DiskTower& t : disk_towers_) want = std::max(want, t.offset + t.bytes);
+    /* RDNA4 Lab: check the room bring-up only warns about. Pinning past it runs the host out of
+     * memory, and the kernel then kills this server or other programs. */
+    std::string room;
+    if (!lockable_room(want, 0, std::min(host_margin_bytes(), (int64_t)1 << 30), false, &room)) {
+        if (why) *why = room;
+        return RAD_E_NOMEM;
+    }
     if (!tower_buf_.reserve(align_up(want, (int64_t)RAD_ALIGN_UNIT))) {
         if (why) *why = fmt("%s of pinned host memory could not be locked", humanb(want).c_str());
         return RAD_E_NOMEM;
diff --git a/core/engine_mm.cpp b/core/engine_mm.cpp
index 83e4952..c3a0473 100644
--- a/core/engine_mm.cpp
+++ b/core/engine_mm.cpp
@@ -269,8 +269,14 @@ int Engine::run_encodes() {
                 it.aux_embd.clear();
                 it.align.clear();
                 it.bound.clear();
+                /* RDNA4 Lab: the request's sink keeps this pointer (Sink::fail wants a literal), and
+                 * `msg` is gone before the reply is written. The log line above has the details. */
                 sched_.fail_media_item(&it, lrc == RAD_E_NOMEM ? RAD_E_NOMEM : RAD_E_INVAL,
-                                       msg.c_str());
+                                       lrc == RAD_E_NOMEM
+                                           ? "not enough free system RAM for this image; close "
+                                             "other programs and try again"
+                                           : "could not read the vision encoder from the model "
+                                             "file; check the server log for details");
             }
             return RAD_OK;
         }
FIX
[[ $(git -C src write-tree) == "$WAVE3_TREE" ]] || { echo 'Unexpected Radiance source tree' >&2; exit 1; }
