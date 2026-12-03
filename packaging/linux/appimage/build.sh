#!/bin/sh
# Usage (inside the Fedora container): build.sh <tarball> <outdir> <version>
set -eu
tarball=$1 out=$2 version=$3
PY_MINOR=3.12
work=$(mktemp -d)
tar -xzf "$tarball" -C "$work"
src="$work/zapret-gui-$version"
app="$work/AppDir"
mkdir -p "$app/usr"

# Relocatable CPython (python-build-standalone), verified against the release digest.
api=https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest
curl -fsSL "$api" > "$work/release.json"
python3 - "$work/release.json" "$PY_MINOR" > "$work/python.asset" <<'PY'
import json, re, sys
data = json.load(open(sys.argv[1]))
pat = re.compile(r"^cpython-" + re.escape(sys.argv[2]) + r"\.\d+\+\d+-x86_64-unknown-linux-gnu-install_only_stripped\.tar\.gz$")
asset = next(a for a in data["assets"] if pat.match(a["name"]))
print(asset["browser_download_url"], asset["digest"].split(":", 1)[1])
PY
read -r url expected < "$work/python.asset"
curl -fsSL -o "$work/python.tar.gz" "$url"
echo "$expected  $work/python.tar.gz" | sha256sum -c -
tar -xzf "$work/python.tar.gz" -C "$app/usr"
py="$app/usr/python/bin/python3"

# Python dependencies, including PyQt6.
"$py" -m pip install -q --no-compile --target "$app/usr/share/zapret-gui/vendor" --only-binary=:all: \
    PyQt6 -r "$src/packaging/linux/requirements-vendor.txt"

# Engine with its netfilter libraries next to it.
"$src/packaging/linux/build_nfqws.sh" "$work/nfqws" --bundle-libs
make -C "$src/packaging/linux" install DESTDIR="$app" PREFIX=/usr \
    NFQWS="$work/nfqws/nfqws" NFQWS_LIB="$work/nfqws/lib"
install -d "$app/usr/share/zapret-gui/templates"
install -m 0644 "$src"/packaging/linux/files/*.in "$app/usr/share/zapret-gui/templates/"

install -m 0755 "$src/packaging/linux/appimage/AppRun" "$app/AppRun"
install -m 0644 "$src/packaging/linux/files/zapret-gui.desktop" "$app/zapret-gui.desktop"
install -m 0644 "$src/packaging/linux/files/zapret-gui.png" "$app/zapret-gui.png"
ln -s zapret-gui.png "$app/.DirIcon"

curl -fsSL -o "$work/appimagetool" \
    https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage
chmod +x "$work/appimagetool"
ARCH=x86_64 "$work/appimagetool" --appimage-extract-and-run --no-appstream "$app" \
    "$out/ZapretGUI-$version-x86_64.AppImage"
