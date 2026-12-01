#!/usr/bin/env bash
# Generated from core/general_FAKE_TLS_AUTO_ALT.bat. Edit the BAT source and rerun the converter.
set -Eeuo pipefail

PROFILE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../common.sh
source "$PROFILE_DIR/../common.sh"

run_profile "general_FAKE_TLS_AUTO_ALT" \
  "80,443" \
  "443,50000-50100" \
  "--filter-udp=443" \
  "--hostlist=${LISTS_DIR}/list-general.txt" \
  "--dpi-desync=fake" \
  "--dpi-desync-repeats=6" \
  "--dpi-desync-fake-quic=${BIN_DIR}/quic_initial_www_google_com.bin" \
  "--new" \
  "--filter-udp=50000-50100" \
  "--filter-l7=discord,stun" \
  "--dpi-desync=fake" \
  "--dpi-desync-repeats=6" \
  "--new" \
  "--filter-tcp=80" \
  "--hostlist=${LISTS_DIR}/list-general.txt" \
  "--dpi-desync=fake,split2" \
  "--dpi-desync-autottl=2" \
  "--dpi-desync-fooling=md5sig" \
  "--new" \
  "--filter-tcp=443" \
  "--hostlist=${LISTS_DIR}/list-general.txt" \
  "--dpi-desync=fake,multidisorder" \
  "--dpi-desync-split-pos=midsld" \
  "--dpi-desync-repeats=8" \
  "--dpi-desync-fooling=md5sig,badseq" \
  "--new" \
  "--filter-udp=443" \
  "--ipset=${LISTS_DIR}/ipset-all.txt" \
  "--dpi-desync=fake" \
  "--dpi-desync-repeats=6" \
  "--dpi-desync-fake-quic=${BIN_DIR}/quic_initial_www_google_com.bin" \
  "--new" \
  "--filter-tcp=80" \
  "--ipset=${LISTS_DIR}/ipset-all.txt" \
  "--dpi-desync=fake,split2" \
  "--dpi-desync-autottl=2" \
  "--dpi-desync-fooling=md5sig" \
  "--new" \
  "--filter-tcp=443" \
  "--ipset=${LISTS_DIR}/ipset-all.txt" \
  "--dpi-desync=fake,multidisorder" \
  "--dpi-desync-split-pos=midsld" \
  "--dpi-desync-repeats=6" \
  "--dpi-desync-fooling=md5sig,badseq" \
  "--new" \
  "--filter-udp=50000-50100" \
  "--ipset=${LISTS_DIR}/ipset-all.txt" \
  "--dpi-desync=fake" \
  "--dpi-desync-autottl=2" \
  "--dpi-desync-repeats=10" \
  "--dpi-desync-any-protocol=1" \
  "--dpi-desync-fake-unknown-udp=${BIN_DIR}/quic_initial_www_google_com.bin" \
  "--dpi-desync-cutoff=n2"
