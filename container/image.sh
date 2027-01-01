# The published image container/run.sh serves with, pinned by digest so that updating the recipe also updates the image.
# Sourced by container/run.sh and .github/workflows/checks.yml, which fails when IMAGE_COMMIT no longer matches the
# files the image is built from. To move it: container/README.md, "Publishing an image".
IMAGE_REPO=ghcr.io/parth-thakre/exl3-rdna4
IMAGE_DIGEST=sha256:abb2ad36713680a2c06b413b773deff21a1782bd76133e72e6a37b8ae361e89d
IMAGE_COMMIT=294c1c9897953b784dc94b5def0d4f86cd03ff10   # the recipe commit it was built from
# The same recipe built for the RX 9060 XT 16 GB (gfx1200). run.sh picks it when that card is installed.
IMAGE_DIGEST_GFX1200=sha256:4a38968093771bce048a27e1d1277ab6554fdaac90e6b82be4951c4b6ec1e276
IMAGE_COMMIT_GFX1200=f0d2733142ffe481eb8fe6d39df49aa7812ef3c4
