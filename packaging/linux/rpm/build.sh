#!/bin/sh
# Usage (inside container): build.sh <tarball> <outdir> <version> <dist>
set -eu
tarball=$1 out=$2 version=$3 dist=${4:-}
[ -n "$dist" ] || dist="%{nil}"
top=$(mktemp -d)
mkdir -p "$top/SOURCES" "$top/SPECS"
cp "$tarball" "$top/SOURCES/"
tar -xzf "$tarball" -O "zapret-gui-$version/packaging/linux/rpm/zapret-gui.spec" > "$top/SPECS/zapret-gui.spec"
rpmbuild -bb --define "_topdir $top" --define "version $version" --define "dist $dist" \
    --define "_libexecdir /usr/libexec" "$top/SPECS/zapret-gui.spec"
cp "$top"/RPMS/x86_64/*.rpm "$out/"
