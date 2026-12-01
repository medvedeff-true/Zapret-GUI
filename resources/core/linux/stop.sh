#!/usr/bin/env bash
set -Eeuo pipefail

LINUX_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=common.sh
source "$LINUX_DIR/common.sh"

(( EUID == 0 )) || die "остановку нужно выполнять от root (например, через sudo)"
require_command nft
validate_settings
stop_previous_instance
cleanup_firewall
printf 'nfqws остановлен, таблица inet %s удалена.\n' "$NFT_TABLE"
