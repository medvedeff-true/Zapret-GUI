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

mkdir -p "$out"
if [ "$bundle" = "--bundle-libs" ]; then
    make -C "$src" LDFLAGS='-Wl,-rpath,$$ORIGIN/lib'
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
