# The Adreno 8xx Turnip package: the same pinned Bookworm image and tools as ../Dockerfile, which
# built the Adreno 740 package and is not changed. Two targets:
#   package  what goes into hardware-renderer-a8xx.zip (driver, probe, notices, receipt) in /out
#   shim     a second Turnip with Mesa's no-op DRM shim in /out-shim, for checks without a GPU
FROM debian@sha256:a1b86db52ce3daef089e45aabe36dfec4091f82464c25c1fdcf03de197cbe82a AS package
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates build-essential ninja-build pkg-config python3 python3-pip \
    python3-mako python3-yaml python3-packaging bison flex glslang-tools \
    libexpat1-dev zlib1g-dev libzstd-dev libx11-dev libx11-xcb-dev libxcb1-dev \
    libxcb-dri3-dev libxcb-present-dev libxcb-randr0-dev libxcb-shm0-dev \
    libxcb-sync-dev libxcb-xfixes0-dev libxshmfence-dev libvulkan-dev \
    && pip3 install --break-system-packages meson==1.7.0 cmake==3.31.6
COPY tools/android/gpu-runtime/build.py /src/base_build.py
COPY tools/android/gpu-runtime/a8xx/lock.json tools/android/gpu-runtime/a8xx/build.py \
     tools/android/gpu-runtime/a8xx/coh-vulkan-gpu-probe-v2.c /src/
RUN python3 /src/build.py --output /out

FROM package AS shim
RUN apt-get install -y --no-install-recommends libdrm-dev git
RUN python3 /src/build.py --shim --output /out-shim
