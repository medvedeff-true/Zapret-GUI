#!/bin/sh
# Build nfqws from the pinned bol-van/zapret release.
# Usage: build_nfqws.sh <outdir> [--bundle-libs]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
out=${1:?usage: build_nfqws.sh <outdir> [--bundle-libs]}
bundle=${2:-}
. "$here/nfqws.version"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL -o "$work/zapret.tar.gz" "https://github.com/bol-van/zapret/archive/refs/tags/${ZAPRET_TAG}.tar.gz"
echo "${ZAPRET_SHA256}  $work/zapret.tar.gz" | sha256sum -c -
tar -xzf "$work/zapret.tar.gz" -C "$work"
src=$(echo "$work"/zapret-*/nfq)

# Some distros (openSUSE) keep the headers in per-library subdirectories.
if command -v pkg-config >/dev/null 2>&1; then
    CFLAGS="${CFLAGS:-} $(pkg-config --cflags libnetfilter_queue libmnl)"
    export CFLAGS
fi

mkdir -p "$out"
if [ "$bundle" = "--bundle-libs" ]; then
    # Appended to the Makefile's LDFLAGS; \$$ survives make and the recipe shell.
    LDFLAGS='-Wl,-rpath,\$$ORIGIN/lib' make -C "$src"
    mkdir -p "$out/lib"
    for lib in libnetfilter_queue.so.1 libnfnetlink.so.0 libmnl.so.0; do
        path=$(ldd "$src/nfqws" | awk -v l="$lib" '$1 == l { print $3 }')
        [ -n "$path" ] || { echo "missing $lib" >&2; exit 1; }
        cp -L "$path" "$out/lib/$lib"
    done
else
    make -C "$src"
fi
install -m 0755 "$src/nfqws" "$out/nfqws"
echo "built $out/nfqws (${ZAPRET_TAG})"
