#!/usr/bin/env bash

LINUX_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CORE_DIR="$(cd -- "$LINUX_DIR/.." && pwd)"
BIN_DIR="$CORE_DIR/bin"
LISTS_DIR="$CORE_DIR/lists"

QUEUE_NUM="${ZAPRET_QUEUE_NUM:-200}"
NFT_TABLE="${ZAPRET_NFT_TABLE:-zapret_gui}"
DESYNC_MARK="${ZAPRET_DESYNC_MARK:-0x40000000}"
TCP_PACKET_RANGE="${ZAPRET_TCP_PACKET_RANGE:-1-12}"
UDP_PACKET_RANGE="${ZAPRET_UDP_PACKET_RANGE:-1-12}"
REPLY_PACKET_RANGE="${ZAPRET_REPLY_PACKET_RANGE:-1-3}"
PID_FILE="${ZAPRET_PID_FILE:-/run/zapret-gui-nfqws.pid}"
NFQWS_UID="${ZAPRET_NFQWS_UID:-$(stat -c '%u:%g' "$CORE_DIR")}"

GAME_FILTER_TCP="${GAME_FILTER_TCP:-12}"
GAME_FILTER_UDP="${GAME_FILTER_UDP:-12}"
if [[ "$GAME_FILTER_TCP" == "12" && "$GAME_FILTER_UDP" == "12" ]]; then
  GAME_FILTER="12"
else
  GAME_FILTER="1024-65535"
fi

die() {
  printf 'Ошибка: %s\n' "$*" >&2
  exit 1
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || die "не найдена команда '$1'"
}

find_nfqws() {
  local candidate
  for candidate in \
    "${NFQWS_BIN:-}" \
    "$LINUX_DIR/nfqws" \
    "$LINUX_DIR/bin/nfqws" \
    "$CORE_DIR/bin/nfqws"; do
    if [[ -n "$candidate" && -x "$candidate" ]]; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  command -v nfqws 2>/dev/null || return 1
}

validate_settings() {
  [[ "$QUEUE_NUM" =~ ^[0-9]+$ ]] || die "ZAPRET_QUEUE_NUM должен быть числом"
  (( QUEUE_NUM >= 0 && QUEUE_NUM <= 65535 )) || die "номер очереди вне диапазона 0-65535"
  [[ "$NFT_TABLE" =~ ^[a-zA-Z0-9_]+$ ]] || die "некорректное имя nftables-таблицы"
  [[ "$DESYNC_MARK" =~ ^(0x[0-9a-fA-F]+|[0-9]+)$ ]] || die "некорректная метка ZAPRET_DESYNC_MARK"
  [[ "$NFQWS_UID" =~ ^[0-9]+:[0-9]+(,[0-9]+)*$ ]] || die "некорректное значение ZAPRET_NFQWS_UID"
}

detect_wan_interface() {
  if [[ -n "${ZAPRET_INTERFACE:-}" ]]; then
    printf '%s\n' "$ZAPRET_INTERFACE"
    return 0
  fi
  {
    ip -4 route show default 2>/dev/null
    ip -6 route show default 2>/dev/null
  } | awk '
    !found {
      for (field = 1; field < NF; field++) {
        if ($field == "dev") {
          print $(field + 1)
          found = 1
          break
        }
      }
    }
  '
}

cleanup_firewall() {
  nft delete table inet "$NFT_TABLE" >/dev/null 2>&1 || true
}

setup_firewall() {
  local interface="$1"
  local tcp_ports="$2"
  local udp_ports="$3"

  cleanup_firewall
  nft create table inet "$NFT_TABLE"
  nft add chain inet "$NFT_TABLE" post '{ type filter hook postrouting priority mangle; policy accept; }'
  nft add chain inet "$NFT_TABLE" pre '{ type filter hook prerouting priority filter; policy accept; }'

  if [[ -n "$tcp_ports" ]]; then
    nft add rule inet "$NFT_TABLE" post \
      oifname "$interface" meta mark and "$DESYNC_MARK" == 0 \
      tcp dport "{$tcp_ports}" ct original packets "$TCP_PACKET_RANGE" \
      queue num "$QUEUE_NUM" bypass
    nft add rule inet "$NFT_TABLE" pre \
      iifname "$interface" tcp sport "{$tcp_ports}" \
      ct reply packets "$REPLY_PACKET_RANGE" queue num "$QUEUE_NUM" bypass
  fi

  if [[ -n "$udp_ports" ]]; then
    nft add rule inet "$NFT_TABLE" post \
      oifname "$interface" meta mark and "$DESYNC_MARK" == 0 \
      udp dport "{$udp_ports}" ct original packets "$UDP_PACKET_RANGE" \
      queue num "$QUEUE_NUM" bypass
  fi
}

stop_previous_instance() {
  local pid
  [[ -r "$PID_FILE" ]] || return 0
  read -r pid _ < "$PID_FILE" || true
  if [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    for _ in {1..50}; do
      kill -0 "$pid" 2>/dev/null || break
      sleep 0.1
    done
  fi
  rm -f -- "$PID_FILE"
}

run_profile() {
  local profile_name="$1"
  local tcp_ports="$2"
  local udp_ports="$3"
  shift 3

  (( EUID == 0 )) || die "профиль нужно запускать от root (например, через sudo)"
  require_command nft
  require_command ip
  validate_settings

  local nfqws interface nfqws_pid exit_code
  nfqws="$(find_nfqws)" || die "nfqws не найден; задайте путь в NFQWS_BIN"
  interface="$(detect_wan_interface)"
  [[ -n "$interface" ]] || die "не удалось определить WAN-интерфейс; задайте ZAPRET_INTERFACE"

  tcp_ports="${tcp_ports//\$\{GAME_FILTER_TCP\}/$GAME_FILTER_TCP}"
  udp_ports="${udp_ports//\$\{GAME_FILTER_UDP\}/$GAME_FILTER_UDP}"

  stop_previous_instance
  setup_firewall "$interface" "$tcp_ports" "$udp_ports"

  cleanup() {
    trap - EXIT INT TERM HUP
    if [[ -n "${nfqws_pid:-}" ]] && kill -0 "$nfqws_pid" 2>/dev/null; then
      kill "$nfqws_pid" 2>/dev/null || true
      wait "$nfqws_pid" 2>/dev/null || true
    fi
    rm -f -- "$PID_FILE"
    cleanup_firewall
  }
  trap cleanup EXIT INT TERM HUP

  printf 'Запуск профиля: %s\n' "$profile_name"
  printf 'Интерфейс: %s; NFQUEUE: %s\n' "$interface" "$QUEUE_NUM"
  "$nfqws" \
    --qnum="$QUEUE_NUM" \
    --uid="$NFQWS_UID" \
    --dpi-desync-fwmark="$DESYNC_MARK" \
    --bind-fix4 \
    --bind-fix6 \
    "$@" &
  nfqws_pid=$!
  # The wrapper owns firewall cleanup, so stop.sh must terminate it rather than
  # only its nfqws child. The second field is useful for diagnostics.
  printf '%s %s\n' "$$" "$nfqws_pid" > "$PID_FILE"

  exit_code=0
  wait "$nfqws_pid" || exit_code=$?
  nfqws_pid=""
  return "$exit_code"
}
