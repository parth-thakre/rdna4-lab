# The published Wave 3 image: the same checked source tree as build.sh, compiled on AMD's ROCm 7.2.4 image.
# It carries the runtime for the two Wave 3 recipes and the license of every file in it. No models or vectors.
# .github/workflows/container.yml publishes it, with the library sources beside it.
#
#   source container/wave3/version.sh
#   podman build -f container/wave3/release.Containerfile --build-arg TREE="$WAVE3_TREE" --target runtime \
#       -t radiance-wave3-release container/wave3
#
# Adapted from Radiance's own Dockerfile (Apache-2.0). That one uses ROCm 10.1, whose LLVM 24 miscompiles two
# Wave 3 kernels (github.com/bernardolsp/rx-9070-xt-local-ai/issues/1). ROCm 7.2 has the LLVM 22 we test with.
# The base image is pinned by digest: rocm/dev-ubuntu-24.04:7.2.4.
ARG ROCM_IMAGE=docker.io/rocm/dev-ubuntu-24.04@sha256:bdc8e61026cbb844ede93d44d2c50055f51ebb2041906b60182bf3bee3139054

# FFmpeg without GPL or nonfree parts, network access, encoders or muxers. Only what vision input decodes.
FROM ${ROCM_IMAGE} AS ffmpeg
ARG FFMPEG_VERSION=8.1.3
ARG FFMPEG_SHA256=7138d28c96d9d3e3af4ee3d8cad72741f8ffb40da90c1112235dea3ecd3178a3
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential nasm pkg-config ca-certificates curl xz-utils \
      zlib1g-dev libdav1d-dev \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /tmp
RUN curl -fsSL --retry 3 "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz" -o ffmpeg.tar.xz \
 && echo "$FFMPEG_SHA256  ffmpeg.tar.xz" | sha256sum -c - \
 && tar -xJf ffmpeg.tar.xz && cd "ffmpeg-$FFMPEG_VERSION" \
 && ./configure --prefix=/opt/ffmpeg --enable-shared --disable-static --disable-debug \
      --disable-programs --disable-doc --disable-network --disable-autodetect --disable-everything \
      --disable-avdevice --disable-avfilter --enable-swresample --enable-zlib --enable-libdav1d \
      --enable-demuxer=mov,matroska,avi,mpegts,flv,ogg,gif,apng,image2pipe,image_png_pipe,image_jpeg_pipe,image_jpegls_pipe,image_jpegxl_pipe,image_webp_pipe,image_bmp_pipe,image_tiff_pipe,image_qoi_pipe,image_pgm_pipe,image_ppm_pipe,image_pbm_pipe,image_pam_pipe,image_gif_pipe,wav,w64,mp3,flac,aac,aiff \
      --enable-decoder=h264,hevc,vp8,vp9,libdav1d,mpeg4,mpeg1video,mpeg2video,mjpeg,jpegls,png,apng,gif,webp,bmp,tiff,qoi,pgm,ppm,pbm,pam,pgmyuv,theora,vp3,flv,h263,pcm_u8,pcm_s16le,pcm_s16be,pcm_s24le,pcm_s24be,pcm_s32le,pcm_s32be,pcm_f32le,pcm_f32be,pcm_f64le,pcm_alaw,pcm_mulaw,mp3float,mp2float,flac,vorbis,opus,aac \
      --enable-parser=h264,hevc,vp8,vp9,av1,mpeg4video,mpegvideo,mjpeg,png,gif,bmp,webp,vp3,qoi,pnm,h263,jpegxl,mpegaudio,flac,aac,vorbis,opus \
 && grep -q '^#define FFMPEG_LICENSE "LGPL version 2.1 or later"$' config.h \
 && make -j"$(nproc)" && make install \
 && mkdir -p /opt/ffmpeg/share/doc/ffmpeg /sources \
 && cp LICENSE.md COPYING.LGPLv2.1 /opt/ffmpeg/share/doc/ffmpeg/ \
 && sed -n 's/^#define FFMPEG_CONFIGURATION "\(.*\)"$/\1/p' config.h > /opt/ffmpeg/share/doc/ffmpeg/CONFIGURATION \
 && echo "https://ffmpeg.org/releases/ffmpeg-$FFMPEG_VERSION.tar.xz, sha256 $FFMPEG_SHA256" \
      > /opt/ffmpeg/share/doc/ffmpeg/SOURCE \
 && mv ../ffmpeg.tar.xz "/sources/ffmpeg-$FFMPEG_VERSION.tar.xz"

FROM ${ROCM_IMAGE} AS build
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
 && apt-get install -y --no-install-recommends cmake ninja-build pkg-config g++-14 gawk git curl ca-certificates \
      libdav1d7 \
 && rm -rf /var/lib/apt/lists/*
COPY --from=ffmpeg /opt/ffmpeg /opt/ffmpeg
RUN printf '%s\n' /opt/ffmpeg/lib /opt/rocm/lib > /etc/ld.so.conf.d/wave3.conf && ldconfig
WORKDIR /work
COPY source.sh version.sh /recipe/
RUN /recipe/source.sh
# Parallel compile jobs. One kernel file can take 2 to 3 GB of RAM.
ARG JOBS=4
# gfx1201 is the RX 9070 / 9070 XT, gfx1200 the RX 9060 XT
ARG GFX=gfx1201
# Wave 3 allows Glimmer's drafter codebooks in system RAM on gfx1201 only. Without that, 128k doesn't fit on an RX 9060 XT.
RUN sed -i "s/strcmp(card.arch, \"gfx1201\")/strcmp(card.arch, \"$GFX\")/" src/core/place/glimmer_selector.h && grep -q "strcmp(card.arch, \"$GFX\")" src/core/place/glimmer_selector.h
# No build paths in the binaries (CMAKE_SKIP_RPATH). The loader finds the libraries in its default directory.
RUN cmake -S src -B build -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/opt/radiance \
      -DCMAKE_C_COMPILER=gcc-14 -DCMAKE_CXX_COMPILER=g++-14 -DCMAKE_SKIP_RPATH=ON -DRAD_HIP_RPATH=OFF \
      -DCMAKE_HIP_COMPILER=/opt/rocm/llvm/bin/clang++ -DCMAKE_HIP_COMPILER_ROCM_ROOT=/opt/rocm \
      -DCMAKE_HIP_ARCHITECTURES=$GFX -DRAD_WITH_HIP=ON -DRAD_GPU_TARGETS=$GFX \
      -DRAD_WITH_FFMPEG=ON -DRAD_BUILD_TESTS=ON \
      -DCMAKE_PREFIX_PATH=/opt/ffmpeg \
 && cmake --build build -j "$JOBS"
RUN ctest --test-dir build --output-on-failure \
      -R '^(mem|museglimmer|mistrallarge5(_moe|_sdsa|_vision)?|arch|config|sched|lora|chat|chatparse)_test$'

# The engine, its kernel libraries and the two architectures the recipes load, with everything they link to.
FROM build AS rootfs
COPY NOTICE /recipe/
ARG GFX=gfx1201
RUN [ "$GFX" = gfx1201 ] || printf '\n%s\n' "This $GFX build has one more change, made in container/wave3/release.Containerfile: src/core/place/glimmer_selector.h checks for $GFX instead of gfx1201." >> /recipe/NOTICE
ARG REPOSITORY=ghcr.io/parth-thakre/radiance-wave3
ARG TAG=local
ARG TREE
RUN set -eu; . /recipe/version.sh; [ "${TREE:-}" = "$WAVE3_TREE" ] || { echo 'Pass --build-arg TREE=$WAVE3_TREE' >&2; exit 1; }; \
    R=/rootfs; A=$R/opt/radiance; H=$A/share/radiance; L=$R/usr/lib/x86_64-linux-gnu; D=$A/share/doc/radiance; \
    DESTDIR=/stage cmake --install build --strip > /dev/null; S=/stage/opt/radiance; \
    mkdir -p "$A/bin" "$H/architectures" "$A/share/doc" "$L" "$R/lib64" "$R/usr/share/libdrm" "$R/data" "$R/tmp"; \
    chmod 1777 "$R/tmp"; \
    cp "$S/bin/radiance" "$S/bin/r4d_selftest" "$A/bin/"; \
    cp "$S"/share/radiance/architectures/museglimmer.so "$S"/share/radiance/architectures/mistrallarge5.so "$H/architectures/"; \
    cp -r "$S/share/radiance/kernels" "$H/"; \
    cp -r "$S/share/doc/radiance" "$A/share/doc/"; \
    cp src/vendor/rapidyaml/LICENSE.txt "$D/third_party/rapidyaml.LICENSE"; \
    mkdir "$D/wave3"; cp /recipe/NOTICE "$D/wave3/"; \
    git -C src diff --cached --name-status > "$D/wave3/CHANGED-FILES"; \
    comgr=/opt/rocm/lib/libamd_comgr.so.3; ids=/usr/share/libdrm/amdgpu.ids; \
    { ldd "$comgr"; find "$A" -type f \( -name '*.so' -o -path '*/bin/*' \) -exec ldd {} \;; } > /tmp/libs; \
    if grep 'not found' /tmp/libs; then exit 1; fi; \
    libs=$(awk '/=> \// {print $3}' /tmp/libs | sort -u); \
    cp -L $libs "$comgr" "$L/"; \
    cp -L /lib64/ld-linux-x86-64.so.2 "$R/lib64/"; \
    cp -L "$ids" "$R/usr/share/libdrm/"; \
    sh src/docker/licenses.sh "$R" $libs "$comgr" /lib64/ld-linux-x86-64.so.2 "$ids"; \
    printf '%s\n' '' 'Library sources' '---------------' \
        'The FFmpeg tarball and the source packages of every Ubuntu library above are in the same registry:' \
        "$REPOSITORY:$TAG-sources" >> "$R/usr/share/doc/THIRD-PARTY"; \
    cat /recipe/NOTICE >> "$R/usr/share/doc/THIRD-PARTY"; \
    for f in $(cd "$R" && find opt/radiance usr/lib -type f \( -name '*.so*' -o -path '*/bin/*' \)); do \
        chroot "$R" /lib64/ld-linux-x86-64.so.2 --list "/$f" > /tmp/libs || { echo "$f doesn't load" >&2; exit 1; }; \
        if grep 'not found' /tmp/libs; then echo "$f lacks a library" >&2; exit 1; fi; \
    done; \
    chroot "$R" /opt/radiance/bin/radiance --help > /dev/null

# Source packages at the exact versions the image holds, for the LGPL and GPL libraries among them.
FROM ${ROCM_IMAGE} AS fetch-sources
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      ubuntu-dev-tools ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=rootfs /rootfs/usr/share/doc/THIRD-PARTY /
COPY --from=ffmpeg /sources /sources
WORKDIR /sources
RUN set -eu; sed -n 's/^  source:  \([^ ]*\) \([^ ]*\) (Ubuntu),.*/\1 \2/p' /THIRD-PARTY | sort -u > /packages; \
    [ -s /packages ]; \
    while read -r name version; do pull-lp-source -d "$name" "$version"; done < /packages; \
    while read -r name version; do ls "${name}_${version#*:}.dsc" > /dev/null; done < /packages; \
    cp /THIRD-PARTY . && sha256sum -- * > /SHA256SUMS && mv /SHA256SUMS .

FROM scratch AS sources
ARG GFX=gfx1201
LABEL org.opencontainers.image.title="Library sources for Radiance Wave 3 ($GFX)" \
      org.opencontainers.image.source="https://github.com/parth-thakre/rdna4-lab"
COPY --from=fetch-sources /sources /

FROM scratch AS runtime
ARG GFX=gfx1201
ARG TREE
ARG RECIPE_COMMIT=unknown
LABEL org.opencontainers.image.title="Radiance 2.13.0 Wave 3 for RDNA4 Lab ($GFX)" \
      org.opencontainers.image.source="https://github.com/parth-thakre/rdna4-lab" \
      org.opencontainers.image.revision="$RECIPE_COMMIT" \
      org.opencontainers.image.licenses="Apache-2.0 AND LicenseRef-THIRD-PARTY" \
      radiance.revision="fdf733d9307ee462d1ac270973b7b7c18fde8609" \
      radiance.wave3.tree="$TREE" \
      radiance.gpu-targets="$GFX"
COPY --from=rootfs /rootfs/ /
ENV PATH=/opt/radiance/bin XDG_CACHE_HOME=/tmp/.cache GPU_MAX_ALLOC_PERCENT=100 GPU_MAX_HEAP_SIZE=100
WORKDIR /data
USER 65532:65532
ENTRYPOINT ["/opt/radiance/bin/radiance"]
