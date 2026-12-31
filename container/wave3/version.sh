# The published image and its library sources, pinned by digest, and the recipe commit CI built them from.
WAVE3_REPO=ghcr.io/parth-thakre/radiance-wave3
WAVE3_DIGEST=sha256:d2bf1732b592dd2f6b951e5e4c2e04a72b949b5ed0b546b33e2644f29ae0d957
WAVE3_SOURCES=sha256:166dece0bc79e0f7e056a8877db364600b3651b3499ace05f7e4fce982406ddb
WAVE3_COMMIT=5431f2fbcf45c5e0654cf21091a411571836e944
# The local build (build.sh) and the patched source tree both images must come from.
WAVE3_IMAGE=localhost/radiance-wave3:2.13.0-gfx1201
WAVE3_TREE=fe596f95f06df2371d4912663fece97269fea786
