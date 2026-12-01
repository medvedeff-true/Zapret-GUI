#!/usr/bin/env bash
set -Eeuo pipefail

LINUX_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "$LINUX_DIR/common.sh"

(( EUID == 0 )) || die "профиль нужно запускать от root"
require_command nft
require_command ip
require_command flock
tcp_ports=$1
udp_ports=$2
shift 2

exec 9>/run/zapret-gui-nfqws.lock
flock -n 9 || die "другая копия Zapret GUI уже запустила nfqws"
if [[ -r "$PID_FILE" ]]; then
  read -r previous_pid _ < "$PID_FILE" || true
  if [[ "$previous_pid" =~ ^[0-9]+$ ]] && kill -0 "$previous_pid" 2>/dev/null; then
    die "уже запущен профиль nfqws"
  fi
fi

interface="$(detect_wan_interface)"
[[ -n "$interface" ]] || die "не удалось определить WAN-интерфейс"
validate_settings

nfqws_pid=""
lease_pid=""
cleanup() {
  trap - EXIT INT TERM HUP
  if [[ -n "$lease_pid" ]]; then
    kill "$lease_pid" 2>/dev/null || true
    wait "$lease_pid" 2>/dev/null || true
  fi
  if [[ -n "$nfqws_pid" ]]; then
    kill "$nfqws_pid" 2>/dev/null || true
    wait "$nfqws_pid" 2>/dev/null || true
  fi
  rm -f -- "$PID_FILE"
  cleanup_firewall
}
trap cleanup EXIT
trap 'exit 0' INT TERM HUP

# A closed GUI pipe also tears down the firewall after a crash or logout.
exec 3<&0
wrapper_pid=$$
(
  read -r <&3 || true
  kill -TERM "$wrapper_pid" 2>/dev/null || true
) &
lease_pid=$!
exec 3<&-

setup_firewall "$interface" "$tcp_ports" "$udp_ports"
"$LINUX_DIR/nfqws" --qnum="$QUEUE_NUM" --uid="$NFQWS_UID" \
  --dpi-desync-fwmark="$DESYNC_MARK" --bind-fix4 --bind-fix6 "$@" >&2 &
nfqws_pid=$!
printf '%s %s\n' "$$" "$nfqws_pid" > "$PID_FILE"
sleep 0.3
kill -0 "$nfqws_pid" 2>/dev/null || die "nfqws завершился при запуске"
printf 'READY\n'
wait "$nfqws_pid"
