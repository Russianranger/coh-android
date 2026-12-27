#!/usr/bin/env bash
# Build the 64-bit PC client from this branch: upstream/ + armport/patches +
# steamos/patches + steamos/controller, with the llvm-mingw release the ARM64
# client uses. And, from the same source, the one server the released app does
# not have: the Mission Architect's, 32-bit like the others.
#
#   steamos/build_client.sh <work folder> [client.tar.xz [mission-server.tar.xz]]
#
# Needs Linux on x86-64 with git, python3, cmake, ninja, a C++ compiler, curl
# and xz. Everything it downloads comes from GitHub. Nothing under upstream/ or
# armport/ is changed, so the Thor's client stays what it is.
set -euo pipefail

LLVM_MINGW=20250910
LLVM_MINGW_SHA256=f83556c9ffa4d4291fadea1a0776c1383332dacdf4d7fbdf974c2928cb32c6f7

root=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
[ $# -ge 1 ] || { sed -n '2,15p' "${BASH_SOURCE[0]}"; exit 2; }
mkdir -p "$1"
work=$(cd "$1" && pwd)
output=${2:-$work/coh-client-x86_64.tar.xz}
output_server=${3:-$work/mission-server-i686.tar.xz}

if [ -z "${COH_LLVM_MINGW:-}" ]; then
    COH_LLVM_MINGW=$work/llvm-mingw
    if [ ! -x "$COH_LLVM_MINGW/bin/x86_64-w64-mingw32-clang" ]; then
        name=llvm-mingw-$LLVM_MINGW-ucrt-ubuntu-22.04-x86_64
        curl -fsSL --retry 5 -o "$work/llvm-mingw.tar.xz" \
            "https://github.com/mstorsjo/llvm-mingw/releases/download/$LLVM_MINGW/$name.tar.xz"
        echo "$LLVM_MINGW_SHA256  $work/llvm-mingw.tar.xz" | sha256sum -c -
        mkdir -p "$COH_LLVM_MINGW"
        tar -xJf "$work/llvm-mingw.tar.xz" --strip-components=1 -C "$COH_LLVM_MINGW"
    fi
fi
export COH_LLVM_MINGW
# With a shared cache the libraries' folders are named after this machine's
# paths, and those names end up in the line tables; without one they are
# build/_deps/<name>-src everywhere.
unset CPM_SOURCE_CACHE

python3 "$root/armport/scripts/prepare.py" --out "$work" --force | tail -1
while read -r patch; do
    case $patch in ''|'#'*) continue ;; esac
    (cd "$work/src" && git apply --whitespace=nowarn -p1 "$root/steamos/patches/$patch")
    echo "applied $patch"
done < "$root/steamos/patches/series"
mkdir -p "$work/src/Game/src/pad"
cp "$root"/steamos/controller/*.[ch] "$work/src/Game/src/pad/"

# The same options as the ARM64 client's job in armport-build.yml. The prefix
# maps keep this machine's folder names out of the program: the same sources
# give the same file wherever they are built.
map="-gline-tables-only -ffile-prefix-map=$work=. -ffile-prefix-map=$root=repo"
map="$map -ffile-prefix-map=$COH_LLVM_MINGW=llvm-mingw"
rm -rf "$work/build"
cmake -S "$work/src" -B "$work/build" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_C_FLAGS="$map" -DCMAKE_CXX_FLAGS="$map" \
    -DCMAKE_EXE_LINKER_FLAGS="-Wl,--no-insert-timestamp" \
    -DCMAKE_TOOLCHAIN_FILE="$root/steamos/cmake/x86_64-w64-mingw32.cmake" \
    -DCOX_BUILD_COMMON=ON -DCOX_BUILD_GAME=ON \
    -DCOX_ARMPORT_COMPILE_ONLY=ON \
    -DCOX_ARMPORT_DIR="$root/armport" > "$work/configure.log" 2>&1 || { tail -40 "$work/configure.log"; exit 1; }
cmake --build "$work/build" --target Game > "$work/build.log" 2>&1 || {
    grep -n "error:" "$work/build.log" | head -20; tail -5 "$work/build.log"; exit 1; }

rm -rf "$work/client" && mkdir -p "$work/client"
cp "$work/build/bin/CityOfHeroes.exe" \
   "$COH_LLVM_MINGW/x86_64-w64-mingw32/bin/libc++.dll" \
   "$COH_LLVM_MINGW/x86_64-w64-mingw32/bin/libunwind.dll" "$work/client/"
python3 "$root/steamos/check_client.py" "$work/client" "$work" "$root"
pack() { # folder output file ...
    local folder=$1 target=$2; shift 2
    tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner --mode=u=rw,go=r \
        -C "$folder" -cf - "$@" | xz -9e -T1 > "$target"
    (cd "$folder" && sha256sum "$@")
    sha256sum "$target"
}
pack "$work/client" "$output" CityOfHeroes.exe libc++.dll libunwind.dll

# The Architect's server. The same configuration the released servers have (OptDebug); without its symbols, which
# are five times its size. A build of the same source has them.
rm -rf "$work/build-server"
cmake -S "$work/src" -B "$work/build-server" -G Ninja \
    -DCMAKE_BUILD_TYPE=OptDebug \
    -DCMAKE_C_FLAGS="$map" -DCMAKE_CXX_FLAGS="$map" \
    -DCMAKE_EXE_LINKER_FLAGS="-Wl,--no-insert-timestamp" \
    -DCMAKE_TOOLCHAIN_FILE="$root/armport/cmake/i686-w64-mingw32.cmake" \
    -DCOX_BUILD_COMMON=ON -DCOX_BUILD_SERVERLIB=ON -DCOX_BUILD_MISSIONSERVER=ON \
    -DCOX_ARMPORT_COMPILE_ONLY=ON > "$work/configure-server.log" 2>&1 || {
    tail -40 "$work/configure-server.log"; exit 1; }
cmake --build "$work/build-server" --target MissionServer > "$work/build-server.log" 2>&1 || {
    grep -n "error:" "$work/build-server.log" | head -20; tail -5 "$work/build-server.log"; exit 1; }
rm -rf "$work/server" && mkdir -p "$work/server"
"$COH_LLVM_MINGW/bin/llvm-strip" -o "$work/server/MissionServer.exe" "$work/build-server/bin/MissionServer.exe"
python3 "$root/steamos/check_client.py" "$work/server" "$work" "$root"
pack "$work/server" "$output_server" MissionServer.exe
