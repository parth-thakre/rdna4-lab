# The published image and its library sources, pinned by digest, and the recipe commit CI built them from.
WAVE3_REPO=ghcr.io/parth-thakre/radiance-wave3
WAVE3_DIGEST=sha256:7df9906a15bfd42df490ea316e66545b71aaa6cc5d27f0f49fd507ea96810a1a
WAVE3_SOURCES=sha256:8c2072cfa49e9c7626be5ae789bd215e77740ab0b99edf40926c4520feadb9c3
WAVE3_COMMIT=dc0b17a63f8d90d1e9035be98a06f18942d4493a
# The local build (build.sh) and the patched source tree both images must come from.
WAVE3_IMAGE=localhost/radiance-wave3:2.13.0-gfx1201
WAVE3_TREE=6079d3f0bf92f6de104b2d4e20ee44edcc9ae18a
# The same source tree built for the RX 9060 XT 16 GB (gfx1200)
WAVE3_DIGEST_GFX1200=
WAVE3_SOURCES_GFX1200=
WAVE3_COMMIT_GFX1200=
