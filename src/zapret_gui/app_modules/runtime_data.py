# --- Runtime files, user lists, and mode settings ---------------------------

def _save_autotest_result(best: str | None, good: list[str], bad: list[str]) -> None:
    try:
        data = {
            "best": best or "",
            "good": list(good or []),
            "bad": list(bad or []),
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        with open(AUTORESULT_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _load_autotest_result() -> dict:
    try:
        with open(AUTORESULT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return {}
        return data
    except Exception:
        return {}


def _save_adaptive_strategy_info(path: str, methods: list[str]) -> None:
    try:
        data = {
            "path": str(path or ""),
            "name": os.path.splitext(os.path.basename(str(path or "")))[0],
            "methods": list(dict.fromkeys(str(item) for item in methods if item)),
            "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        with open(os.path.join(USER_DIR, "adaptive-strategy-last.json"), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _load_adaptive_strategy_info() -> dict:
    try:
        with open(os.path.join(USER_DIR, "adaptive-strategy-last.json"), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def _sha256_bytes(data: bytes) -> str:
    try:
        return hashlib.sha256(data).hexdigest()
    except Exception:
        return ""


def _read_file_bytes(path: str) -> bytes:
    try:
        with open(path, "rb") as f:
            return f.read()
    except Exception:
        return b""


def _atomic_write_bytes(path: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".tmp"
    try:
        with open(tmp_path, "wb") as f:
            f.write(data)
        os.replace(tmp_path, path)
        return
    except Exception:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass

    with open(path, "wb") as f:
        f.write(data)

def _read_lines_utf8(path: str) -> list[str]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return [ln.strip() for ln in f.read().splitlines()]
    except Exception:
        return []


def _write_lines_utf8(path: str, lines: list[str]) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    uniq = []
    seen = set()
    for x in lines:
        s = (x or "").strip()
        if not s or s.startswith("#"):
            continue
        k = s.casefold()
        if k in seen:
            continue
        seen.add(k)
        uniq.append(s)

    content = "\n".join(uniq) + ("\n" if uniq else "")
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(content)
        os.replace(tmp, path)
        return
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass

    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)


def _bundled_root_dir() -> str:
    """Return the read-only bundled resource root in dev and frozen builds."""
    if hasattr(sys, "_MEIPASS"):
        return sys._MEIPASS
    # Source files live below ``src/zapret_gui`` while bundled resources are
    # kept in the repository's ``resources`` directory.
    source_root = Path(__file__).resolve().parents[2]
    resources_root = source_root / "resources"
    if resources_root.is_dir():
        return str(resources_root)
    return os.path.dirname(__file__)


def _bundled_path(*parts: str) -> str:
    return os.path.join(_bundled_root_dir(), *parts)


def _flowseal_source_path(filename: str) -> str:
    return os.path.join(USER_DIR, f"{FLOWSEAL_SOURCE_PREFIX}{filename}")


def _flowseal_base_paths(filename: str) -> tuple[str, ...]:
    return (
        _flowseal_source_path(filename),
        _bundled_path("core", "lists", filename),
        os.path.join(APP_DIR, "core", "lists", filename),
    )


def _load_icon_preserving_modes(path: str, fallback: QIcon | None = None) -> QIcon:
    pixmap = QPixmap(path) if os.path.exists(path) else QPixmap()
    if pixmap.isNull():
        return fallback if fallback is not None else QIcon()

    icon = QIcon()
    for mode in (
        QIcon.Mode.Normal,
        QIcon.Mode.Disabled,
        QIcon.Mode.Active,
        QIcon.Mode.Selected,
    ):
        for state in (QIcon.State.Off, QIcon.State.On):
            icon.addPixmap(pixmap, mode, state)
    return icon


def _runtime_user_list_paths() -> tuple[str, ...]:
    return (
        RUNTIME_GENERAL_USER_FILE,
        RUNTIME_EXCLUDE_USER_FILE,
        RUNTIME_IP_ALL_USER_FILE,
        RUNTIME_IP_EXCLUDE_USER_FILE,
    )


def _managed_list_has_data(data: bytes) -> bool:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError:
        return False
    if "\x00" in text or text.lstrip().startswith(("<", "{", "[")):
        return False
    return any(line and not line.startswith(("#", ";"))
               for line in map(str.strip, text.splitlines()))


def _ensure_flowseal_source_lists() -> None:
    runtime_lists_dir = os.path.join(APP_DIR, "core", "lists")

    for filename in FLOWSEAL_LIST_FILES:
        dst = _flowseal_source_path(filename)
        cached = _read_file_bytes(dst)
        # Replace known 1.10.2 seeds, not a user's newer downloaded cache.
        old_seeds = {
            "list-exclude.txt": "140adb9205bcc4477ed1dc3b8ef82ddc3ed05985126a606ff2b2c2d2b98694fd",
            "list-google.txt": "1e59f9d487f7bce12091c838151713d0c3aae20afefebb38206f2cd8232",
        }
        if _managed_list_has_data(cached) and _sha256_bytes(cached) != old_seeds.get(filename):
            continue

        for src in (
            _bundled_path("core", "lists", filename),
            os.path.join(runtime_lists_dir, filename),
        ):
            data = _read_file_bytes(src)
            if _managed_list_has_data(data):
                _atomic_hosts_write(dst, data)
                break


def _flowseal_source_lists_are_ready() -> bool:
    try:
        for filename in FLOWSEAL_LIST_FILES:
            path = _flowseal_source_path(filename)
            if not _managed_list_has_data(_read_file_bytes(path)):
                return False
        return True
    except Exception:
        return False


def _ensure_user_directory() -> None:
    user = Path(USER_DIR)
    if user.is_file() and not user.is_symlink():
        # Preserve an unexpected legacy file that occupies the directory name.
        backup = Path(tempfile.mkdtemp(prefix="user-backup-", dir=user.parent))
        user.rename(backup / user.name)
    user.mkdir(parents=True, exist_ok=True)


def _migrate_legacy_user_files() -> None:
    """Recover lists from older layouts before replacing the installed core."""
    _ensure_user_directory()
    legacy_files = (
        ("list-general-user.txt", USER_GENERAL_FILE),
        ("list-exclude-user.txt", USER_EXCLUDE_FILE),
        ("ipset-all-user.txt", USER_IP_ALL_FILE),
        ("ipset-exclude-user.txt", USER_IP_EXCLUDE_FILE),
        ("medvedeff-game-list-all.txt", USER_GAME_DOMAIN_FILE),
        ("medvedeff-game-ipset.txt", USER_GAME_IP_FILE),
    )
    for name, destination in legacy_files:
        if os.path.lexists(destination):
            continue
        for source in (
            os.path.join(APP_DIR, "core", "user", name),
            os.path.join(APP_DIR, "core", "lists", name),
        ):
            if os.path.isfile(source) and not os.path.islink(source):
                with open(source, "rb") as stream:
                    if not any(line.strip() for line in stream):
                        continue
                    stream.seek(0)
                    target = Path(destination)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as pending:
                        temporary = Path(pending.name)
                        try:
                            shutil.copyfileobj(stream, pending)
                            pending.close()
                            # Publish only if a canonical list was not created
                            # by another worker while copying the old layout.
                            if IS_LINUX:
                                os.link(temporary, target)
                            else:
                                temporary.rename(target)
                        except FileExistsError:
                            pass
                        finally:
                            temporary.unlink(missing_ok=True)
                    break


def _ensure_user_lists_initialized() -> None:
    _migrate_legacy_user_files()
    _ensure_flowseal_source_lists()
    for path in (USER_GAME_DOMAIN_FILE, USER_GAME_IP_FILE):
        if not _managed_list_has_data(_read_file_bytes(path)):
            data = _read_file_bytes(_bundled_path("core", "user", os.path.basename(path)))
            if _managed_list_has_data(data):
                _atomic_hosts_write(path, data)

    # Runtime merging handles duplicates without editing user-owned lists.
    for path in (USER_GENERAL_FILE, USER_EXCLUDE_FILE, USER_IP_ALL_FILE, USER_IP_EXCLUDE_FILE):
        if not os.path.lexists(path):
            _atomic_hosts_write(path, b"")


def _load_settings_if_needed(settings: QSettings | None = None) -> QSettings:
    return settings if settings is not None else QSettings(SETTINGS_FILE, QSettings.Format.IniFormat)


def _safe_int_setting(qs: QSettings, key: str, default: int = 0) -> int:
    try:
        return int(qs.value(key, default) or default)
    except Exception:
        return default


def _is_telegram_mode_enabled(settings: QSettings | None = None) -> bool:
    try:
        qs = _load_settings_if_needed(settings)
        return bool(qs.value(TELEGRAM_MODE_ENABLED_KEY, False, type=bool))
    except Exception:
        return False


def _set_telegram_mode_enabled(enabled: bool, settings: QSettings | None = None) -> None:
    qs = _load_settings_if_needed(settings)
    qs.setValue(TELEGRAM_MODE_ENABLED_KEY, bool(enabled))
    qs.setValue(TELEGRAM_MODE_PROXY_ENABLED_KEY, bool(enabled))
    port = _safe_int_setting(qs, TELEGRAM_MODE_PROXY_PORT_KEY, 1443)
    if port <= 0 or port > 65535 or port == 1080:
        qs.setValue(TELEGRAM_MODE_PROXY_PORT_KEY, 1443)
    qs.sync()


def _get_telegram_proxy_options(settings: QSettings | None = None) -> TelegramProxyOptions:
    qs = _load_settings_if_needed(settings)
    saved = qs.value(TELEGRAM_MODE_PROXY_OPTIONS_KEY, "")
    if saved:
        try:
            return TelegramProxyOptions(**json.loads(saved))
        except (ValueError, TypeError, AttributeError, TelegramProxyError):
            _startup_log.warning("Invalid saved Telegram proxy settings; using defaults")

    # Preserve the connection information used by installations with no
    # settings dialog, so Telegram Desktop need not be configured again.
    port = _safe_int_setting(qs, TELEGRAM_MODE_PROXY_PORT_KEY, 1443)
    if not 1 <= port <= 65535 or port == 1080:
        port = 1443
    secret = str(qs.value(TELEGRAM_MODE_PROXY_SECRET_KEY, "") or "").strip().lower()
    if secret.startswith("dd") and len(secret) == 34:
        secret = secret[2:]
    if not re.fullmatch(r"[0-9a-f]{32}", secret):
        secret = os.urandom(16).hex()
        qs.setValue(TELEGRAM_MODE_PROXY_SECRET_KEY, secret)
        qs.sync()
    return TelegramProxyOptions(port=port, secret=secret)


def _save_telegram_proxy_options(settings: QSettings, options: TelegramProxyOptions) -> None:
    settings.setValue(TELEGRAM_MODE_PROXY_OPTIONS_KEY, json.dumps(asdict(options)))
    settings.sync()


def _get_telegram_proxy_link(settings: QSettings | None = None) -> str:
    return _get_telegram_proxy_options(settings).link()


def _set_telegram_last_error(error: str, settings: QSettings | None = None) -> None:
    try:
        qs = _load_settings_if_needed(settings)
        qs.setValue(TELEGRAM_MODE_LAST_ERROR_KEY, str(error or "").strip())
        qs.sync()
    except Exception:
        pass


def _hosts_contains_flowseal_telegram_block(text: str) -> bool:
    hay = (text or "").casefold()
    return (
        (
            FLOWSEAL_TELEGRAM_HOSTS_BEGIN.casefold() in hay
            and FLOWSEAL_TELEGRAM_HOSTS_END.casefold() in hay
        )
        or (
            "# ZapretGUI Telegram Web hosts begin".casefold() in hay
            and "# ZapretGUI Telegram Web hosts end".casefold() in hay
        )
    )


def _is_telegram_hosts_enabled_by_app(settings: QSettings | None = None) -> bool:
    try:
        return _hosts_contains_flowseal_telegram_block(_read_hosts_file_strict(DNS_MALW_HOSTS_PATH))
    except FileNotFoundError:
        return False
    except OSError:
        pass
    try:
        qs = _load_settings_if_needed(settings)
        return bool(qs.value(TELEGRAM_MODE_HOSTS_ENABLED_KEY, False, type=bool))
    except Exception:
        return False


def _set_telegram_hosts_enabled_by_app(enabled: bool, settings: QSettings | None = None) -> None:
    try:
        qs = _load_settings_if_needed(settings)
        qs.setValue(TELEGRAM_MODE_HOSTS_ENABLED_KEY, bool(enabled))
        qs.sync()
    except Exception:
        pass


def _set_telegram_hosts_action_status(ok: bool, error: str = "", settings: QSettings | None = None) -> None:
    try:
        qs = _load_settings_if_needed(settings)
        # The elevated helper can finish in the same second as the first
        # attempt; the GUI must still recognize it as a new result.
        previous = _safe_int_setting(qs, TELEGRAM_MODE_HOSTS_LAST_ATTEMPT_KEY, 0)
        qs.setValue(TELEGRAM_MODE_HOSTS_LAST_ATTEMPT_KEY, max(time.time_ns() // 1_000_000, previous + 1))
        qs.setValue(TELEGRAM_MODE_HOSTS_LAST_STATUS_KEY, "ok" if ok else "error")
        qs.setValue(TELEGRAM_MODE_HOSTS_LAST_ERROR_KEY, str(error or "").strip())
        qs.sync()
    except Exception:
        pass


def _strip_flowseal_telegram_hosts_block(text: str) -> str:
    normalized = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    patterns = (
        re.compile(
            rf"(?ms)^{re.escape(FLOWSEAL_TELEGRAM_HOSTS_BEGIN)}\n.*?"
            rf"^{re.escape(FLOWSEAL_TELEGRAM_HOSTS_END)}(?:\n|$)"
        ),
        re.compile(
            r"(?ms)^# ZapretGUI Telegram Web hosts begin\n.*?"
            r"^# ZapretGUI Telegram Web hosts end(?:\n|$)"
        ),
    )
    cleaned = normalized
    for pattern in patterns:
        cleaned = pattern.sub("", cleaned)
    cleaned = cleaned.rstrip()
    return cleaned + ("\n" if cleaned else "")


def _flowseal_telegram_hosts_block() -> str:
    lines = [
        FLOWSEAL_TELEGRAM_HOSTS_BEGIN,
        "# Telegram Web hosts from Flowseal/zapret-discord-youtube .service/hosts",
    ]
    lines.extend(f"{ip} {host}" for ip, host in FLOWSEAL_TELEGRAM_WEB_HOSTS)
    lines.append(FLOWSEAL_TELEGRAM_HOSTS_END)
    return "\n".join(lines).rstrip() + "\n"


def _apply_flowseal_telegram_hosts(
    enabled: bool, settings: QSettings | None = None, *, interactive: bool = False, cancelled=None,
) -> bool:
    try:
        try:
            if IS_LINUX:
                original = Path(DNS_MALW_HOSTS_PATH).read_bytes()
                current_hosts = _decode_hosts_bytes(original)
            else:
                current_hosts = _read_hosts_file_strict(DNS_MALW_HOSTS_PATH)
        except FileNotFoundError:
            original = b""
            current_hosts = ""

        current_hosts = current_hosts.replace("\r\n", "\n").replace("\r", "\n")
        updated = _strip_flowseal_telegram_hosts_block(current_hosts)
        if enabled:
            if updated and not updated.endswith("\n"):
                updated += "\n"
            updated += _flowseal_telegram_hosts_block()

        needs_write = (updated != current_hosts if enabled
                       else _hosts_contains_flowseal_telegram_block(current_hosts))
        if cancelled is not None and cancelled():
            return False
        if needs_write:
            if IS_LINUX:
                _linux.publish_hosts(updated, hashlib.sha256(original).hexdigest())
            elif _bypass_service.pipe is not None:
                _bypass_service.telegram_hosts(bool(enabled), cancelled=cancelled)
            elif interactive:
                # Fail fast as a standard user and let the existing UAC
                # helper handle elevation, without an extra PowerShell retry.
                _write_hosts_file(updated, DNS_MALW_HOSTS_PATH, allow_powershell=False)
            else:
                _write_hosts_file(updated, DNS_MALW_HOSTS_PATH)
            if not IS_LINUX:
                _run_hidden(["ipconfig", "/flushdns"], timeout=3)
        _set_telegram_hosts_enabled_by_app(bool(enabled), settings)
        _set_telegram_hosts_action_status(True, "", settings)
        return True
    except Exception as e:
        error = str(e)
        _set_telegram_hosts_action_status(False, error, settings)
        print("Flowseal Telegram hosts error:", e)
        return False


def _write_telegram_managed_lists() -> None:
    _write_lines_utf8(USER_TELEGRAM_DOMAIN_FILE, list(TELEGRAM_WEB_DOMAINS))
    _write_lines_utf8(USER_TELEGRAM_IP_FILE, list(TELEGRAM_IP_RANGES))


def _apply_telegram_hosts_helper(action: str, request_id: str, settings: QSettings) -> None:
    """An old UAC prompt must not apply a superseded mode change."""
    import psutil

    def current() -> bool:
        settings.sync()
        if not request_id or settings.value(TELEGRAM_MODE_REQUEST_KEY, "") != request_id:
            return False
        try:
            pid, started_at, _nonce = request_id.split(":", 2)
            return psutil.Process(int(pid)).create_time() == float(started_at)
        except (ValueError, psutil.Error):
            return False

    if not current():
        return
    error = ""
    try:
        with _ai_hosts_lock():
            if not current():
                return
            ok = _apply_flowseal_telegram_hosts(
                action == "enable", settings, interactive=True, cancelled=lambda: not current(),
            )
            if not ok:
                error = str(settings.value(TELEGRAM_MODE_HOSTS_LAST_ERROR_KEY, "") or "hosts update failed")
    except Exception as exc:
        ok = False
        error = str(exc) or type(exc).__name__
    if current():
        settings.setValue(TELEGRAM_MODE_HELPER_RESULT_KEY, json.dumps([request_id, ok, error]))
        settings.sync()


def _clear_telegram_managed_lists() -> None:
    _write_lines_utf8(USER_TELEGRAM_DOMAIN_FILE, [])
    _write_lines_utf8(USER_TELEGRAM_IP_FILE, [])
    _write_lines_utf8(RUNTIME_TELEGRAM_DOMAIN_FILE, [])
    _write_lines_utf8(RUNTIME_TELEGRAM_IP_FILE, [])


def _sync_telegram_runtime_lists(settings: QSettings | None = None) -> None:
    try:
        if _is_telegram_mode_enabled(settings):
            if not os.path.exists(USER_TELEGRAM_DOMAIN_FILE) or not os.path.exists(USER_TELEGRAM_IP_FILE):
                _write_telegram_managed_lists()
            domains = _read_lines_utf8(USER_TELEGRAM_DOMAIN_FILE)
            ip_ranges = _read_lines_utf8(USER_TELEGRAM_IP_FILE)
        else:
            domains = []
            ip_ranges = []

        _write_lines_utf8(RUNTIME_TELEGRAM_DOMAIN_FILE, domains)
        _write_lines_utf8(RUNTIME_TELEGRAM_IP_FILE, ip_ranges)
    except Exception as e:
        _set_telegram_last_error(str(e), settings)


def _apply_telegram_runtime_files(enabled: bool, settings: QSettings | None = None) -> None:
    if enabled:
        _write_telegram_managed_lists()
    else:
        _clear_telegram_managed_lists()
    _sync_telegram_runtime_lists(settings)


def _apply_telegram_mode_files(enabled: bool, settings: QSettings | None = None) -> bool:
    _apply_telegram_runtime_files(enabled, settings)
    return _apply_flowseal_telegram_hosts(enabled, settings)

