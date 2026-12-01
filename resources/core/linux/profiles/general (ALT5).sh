#!/usr/bin/env bash
# Generated from core/general (ALT5).bat. Edit the BAT source and rerun the converter.
set -Eeuo pipefail

PROFILE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../common.sh
source "$PROFILE_DIR/../common.sh"

run_profile "general (ALT5)" \
  "80,443,2053,2083,2087,2096,8443,${GAME_FILTER_TCP}" \
  "443,19294-19344,50000-50100,${GAME_FILTER_UDP}" \
  "--filter-udp=443" \
  "--hostlist=${LISTS_DIR}/list-general.txt" \
  "--hostlist=${LISTS_DIR}/list-general-user.txt" \
  "--hostlist-exclude=${LISTS_DIR}/list-exclude.txt" \
  "--hostlist-exclude=${LISTS_DIR}/list-exclude-user.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude-user.txt" \
  "--dpi-desync=fake" \
  "--dpi-desync-repeats=6" \
  "--dpi-desync-fake-quic=${BIN_DIR}/quic_initial_www_google_com.bin" \
  "--new" \
  "--filter-udp=19294-19344,50000-50100" \
  "--filter-l7=discord,stun" \
  "--dpi-desync=fake" \
  "--dpi-desync-fake-discord=${BIN_DIR}/quic_initial_dbankcloud_ru.bin" \
  "--dpi-desync-fake-stun=${BIN_DIR}/quic_initial_dbankcloud_ru.bin" \
  "--dpi-desync-repeats=6" \
  "--new" \
  "--filter-l3=ipv4" \
  "--filter-tcp=80,443,2053,2083,2087,2096,8443" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude-user.txt" \
  "--dpi-desync=syndata,multidisorder" \
  "--new" \
  "--filter-tcp=${GAME_FILTER_TCP}" \
  "--ipset=${LISTS_DIR}/ipset-all.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude-user.txt" \
  "--dpi-desync=syndata,multidisorder" \
  "--dpi-desync-any-protocol=1" \
  "--dpi-desync-cutoff=n4" \
  "--new" \
  "--filter-udp=443" \
  "--ipset=${LISTS_DIR}/ipset-all.txt" \
  "--hostlist-exclude=${LISTS_DIR}/list-exclude.txt" \
  "--hostlist-exclude=${LISTS_DIR}/list-exclude-user.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude-user.txt" \
  "--dpi-desync=fake" \
  "--dpi-desync-repeats=6" \
  "--dpi-desync-fake-quic=${BIN_DIR}/quic_initial_www_google_com.bin" \
  "--new" \
  "--filter-udp=${GAME_FILTER_UDP}" \
  "--ipset=${LISTS_DIR}/ipset-all.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude.txt" \
  "--ipset-exclude=${LISTS_DIR}/ipset-exclude-user.txt" \
  "--dpi-desync=fake" \
  "--dpi-desync-repeats=14" \
  "--dpi-desync-any-protocol=1" \
  "--dpi-desync-fake-unknown-udp=${BIN_DIR}/quic_initial_dbankcloud_ru.bin" \
  "--dpi-desync-cutoff=n3"
