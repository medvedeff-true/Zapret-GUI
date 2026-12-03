#!/bin/sh
# Usage (inside container): build.sh <tarball> <outdir> <version>
set -eu
tarball=$1 out=$2 version=$3
work=$(mktemp -d)
tar -xzf "$tarball" -C "$work"
src="$work/zapret-gui-$version"
stage="$work/stage"
"$src/packaging/linux/build_nfqws.sh" "$work/nfqws"
make -C "$src/packaging/linux" vendor VENDOR="$work/vendor"
make -C "$src/packaging/linux" install DESTDIR="$stage" PREFIX=/usr NFQWS="$work/nfqws/nfqws" VENDOR="$work/vendor"
install -d -m 0755 "$stage/DEBIAN"
size=$(du -sk "$stage" | cut -f1)
sed -e "s/@VERSION@/$version/" -e "s/@SIZE@/$size/" "$src/packaging/linux/deb/control.in" > "$stage/DEBIAN/control"
for script in postinst prerm postrm; do
    install -m 0755 "$src/packaging/linux/deb/$script" "$stage/DEBIAN/$script"
done
dpkg-deb --root-owner-group --build "$stage" "$out/zapret-gui_${version}-1_amd64.deb"
