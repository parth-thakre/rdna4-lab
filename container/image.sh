# The published image container/run.sh serves with, pinned by digest so that updating the recipe also updates the image.
# Sourced by container/run.sh and .github/workflows/checks.yml, which fails when IMAGE_COMMIT no longer matches the
# files the image is built from. To move it: container/README.md, "Publishing an image".
IMAGE_REPO=ghcr.io/parth-thakre/exl3-rdna4
IMAGE_DIGEST=sha256:948a6836f5eecf674ea2f5e0773f37c85cf29943933371e9dce8ba1f1827aa53
IMAGE_COMMIT=0cb086f38846e41434be62dd231e8bc82667b391   # the recipe commit it was built from
