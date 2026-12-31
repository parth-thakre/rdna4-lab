# The published image and its library sources, pinned by digest, and the recipe commit CI built them from.
WAVE3_REPO=ghcr.io/parth-thakre/radiance-wave3
WAVE3_DIGEST=sha256:9995078d8f55012e945beeb171763a18e5e52d37e8334c40a586782a096b8038
WAVE3_SOURCES=sha256:c9d201f0129167cb89df00ea972fffe2f4f1a877fce009b574bae265451d7f08
WAVE3_COMMIT=92dfcd139104310b25ee9611201768fec38840b2
# The local build (build.sh) and the patched source tree both images must come from.
WAVE3_IMAGE=localhost/radiance-wave3:2.13.0-gfx1201
WAVE3_TREE=dd8d93ea234a357b3674e3d25369190420ce91b8
