# The published image and its library sources, pinned by digest, and the recipe commit CI built them from.
WAVE3_REPO=ghcr.io/parth-thakre/radiance-wave3
WAVE3_DIGEST=sha256:63ffef542780eb127a7f2b7840ed1dc21e6e37622180fa5a90af8e4951f1883d
WAVE3_SOURCES=sha256:ffc78b0b17e34448e09cb7d9431e2d8de41d7eaf6dc2e8ae63c8c0219139a4dc
WAVE3_COMMIT=56f611691d1f1ddba4dc9dcb64ad00fe93a75e30
# The local build (build.sh) and the patched source tree both images must come from.
WAVE3_IMAGE=localhost/radiance-wave3:2.13.0-gfx1201
WAVE3_TREE=fe596f95f06df2371d4912663fece97269fea786
# The same source tree built for the RX 9060 XT 16 GB (gfx1200)
WAVE3_DIGEST_GFX1200=sha256:e016528c3b475d7b689fb0a6050fa1c9ad29774a1061db04a67e042e5146da03
WAVE3_SOURCES_GFX1200=sha256:e8e785c5eb07c9501fe8152da018b3e8c3b5519f8fb23f11cb0b126d55192a7d
WAVE3_COMMIT_GFX1200=91ea593f316c0f3060fb090e4d10c3b8be557013
