#!/bin/sh
# Usage (inside container, as root): build.sh <tarball> <outdir> <version>
set -eu
tarball=$1 out=$2 version=$3
work=$(mktemp -d)
tar -xzf "$tarball" -O "zapret-gui-$version/packaging/linux/arch/PKGBUILD" > "$work/PKGBUILD"
tar -xzf "$tarball" -O "zapret-gui-$version/packaging/linux/arch/zapret-gui.install" > "$work/zapret-gui.install"
cp "$tarball" "$work/"
chown -R builder "$work"
su builder -c "cd '$work' && ZAPRET_GUI_VERSION='$version' PKGDEST='$work' makepkg --nodeps --noconfirm"
cp "$work"/zapret-gui-*.pkg.tar.zst "$out/"
