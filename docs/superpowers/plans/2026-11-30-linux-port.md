# Zapret GUI для Linux — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Linux-версия Zapret GUI (рабочее ядро: стратегии через nfqws+nftables, списки, Game Filter, автозапуск, Telegram-режим, трей) и пакеты rpm/deb/Arch/AppImage.

**Architecture:** Новый пакет `src/zapret_gui_linux/`. Непривилегированный GUI (PyQt6) отправляет JSON-запрос root-помощнику через `pkexec`; помощник проверяет запрос, пишет конфиг и управляет systemd-службой, которая переводит `.bat`-стратегию в аргументы `nfqws` + таблицу nftables `inet zapretgui`. Windows-код только импортируется, не правится.

**Tech Stack:** Python ≥3.10, PyQt6 ≥6.4, unittest, nftables, systemd, polkit/pkexec, nfqws из bol-van/zapret, podman для сборки пакетов, appimagetool.

**Spec:** `docs/superpowers/specs/2026-11-30-linux-port-design.md` — читать вместе с планом (особенно разделы «Анти-цели» и «Уточнения после проверки документа»).

## Global Constraints

- Ни один файл вне `src/zapret_gui_linux/`, `packaging/linux/`, `tools/build_linux.py`, `tests/linux/`, `docs/` и раздела README не меняется. Windows-сборка (`tools/build_release.py`, `packaging/ZapretGUI.spec`) не трогается.
- GUI никогда не запускается от root; всё привилегированное — только в `helper.py`.
- Помощник не принимает от пользователя ни путей, ни аргументов nfqws: только имя стратегии из каталога, режим Game Filter, флаг автозапуска, содержимое 4 фиксированных списков.
- Стратегии: только `general.bat` и `general (….bat`; `general_*.bat`, `service.bat`, `cloudflare_switch.bat`, `fast/*` не показываются.
- Game Filter: режимы `off`, `all`, `tcp`, `udp`; диапазоны по умолчанию `1024-65535`; выключенная сторона → порт `12`.
- nfqws: `--qnum=200`, `--dpi-desync-fwmark=0x40000000`, `--user=nobody`. nft: таблица `inet zapretgui`.
- Пользовательские списки: `list-general-user.txt`, `list-exclude-user.txt`, `ipset-all-user.txt`, `ipset-exclude-user.txt`; каждый ≤ 16 МБ.
- Пакеты (системные пути): `/usr/share/zapret-gui/`, `/usr/libexec/zapret-gui/{zapret-gui-helper,nfqws}`, `/etc/zapret-gui/config.json`, `/var/lib/zapret-gui/lists/`, юнит `zapret-gui.service`, polkit `org.zapretgui.helper`.
- AppImage (собственная установка): `/opt/zapret-gui-appimage/`, юнит `zapret-gui-appimage.service`, polkit `org.zapretgui.appimage.helper`, конфиг/состояние в `/etc/zapret-gui-appimage/`, `/var/lib/zapret-gui-appimage/`.
- Из системы берутся только python3 и PyQt6; остальные зависимости — pip в `/usr/share/zapret-gui/vendor/` (или аналог в AppImage).
- Целевые дистрибутивы: Fedora 40+, openSUSE Tumbleweed, Debian 12+, Ubuntu 24.04+/Mint 22+, Arch; только x86_64, systemd, nftables.
- Интерфейс — русский и английский.
- Тесты: `unittest` в стиле существующих; запуск `PYTHONPATH=src python3 -m unittest discover -s tests/linux -v`. Тесты не требуют root, сети и PyQt6 (кроме явно помеченных `skipUnless`).

## Review Focus

1. **Пересекающиеся диапазоны портов** (`443` и `1024-65535`, `12` и `2053`, повторы) — nft отвергает конфликтующие интервалы в анонимном наборе; ожидание: порты нормализуются и сливаются, правило загружается. Тест: Task 3 `test_overlapping_ports_are_merged`.
2. **Падение nfqws / kill -9 / перезагрузка** — ожидание: таблица `zapretgui` удаляется (`ExecStopPost`), при старте старая таблица очищается заранее. Тест: Task 5 `test_run_deletes_stale_table_before_apply`; ручная проверка в Task 13.
3. **Пользователь отменил окно пароля pkexec** (код 126/127) — ожидание: GUI показывает «отменено», состояние кнопки не меняется, исключения нет. Тест: Task 7 `test_pkexec_cancel_is_reported_not_raised`.
4. **Мусор в пользовательских списках** (CRLF, BOM, комментарии `#`, пустые строки, `http://` префиксы, кириллические домены, IPv6/CIDR) — ожидание: валидные строки сохраняются (кириллица → punycode), невалидные отклоняются с номером строки, а не роняют помощник. Тест: Task 2 `test_user_list_normalization`.
5. **Стратегия, которую текущая сборка nfqws не понимает** — ожидание: она помечена недоступной с текстом ошибки `--dry-run`, остальные работают. Тест: Task 4 `test_dry_run_failure_marks_strategy_unavailable`.

---

## File Structure

```
src/zapret_gui_linux/
  __init__.py, __main__.py   точка входа GUI (python -m zapret_gui_linux)
  paths.py         InstallPaths: где лежат core, конфиг, состояние, имя юнита/действия
  strategy.py      каталог и парсер .bat → Strategy
  config.py        GameFilter, ApplyRequest, проверка запроса и списков
  firewall.py      генерация nft-скрипта
  engine.py        argv nfqws, dry-run
  helper.py        root-CLI: apply/stop/status/run/install-system/uninstall-system
  service_client.py  вызовы pkexec/systemctl из GUI
  i18n.py          строки ru/en
  ui/main_window.py, ui/lists_dialog.py, ui/tray.py, ui/telegram_panel.py
tests/linux/       test_strategy.py, test_config.py, test_firewall.py,
                   test_engine.py, test_helper.py, test_service_client.py
packaging/linux/
  Makefile, nfqws.version, build_nfqws.sh, requirements-vendor.txt
  files/zapret-gui (launcher), zapret-gui-helper, zapret-gui.service.in,
        org.zapretgui.helper.policy.in, zapret-gui.desktop
  rpm/zapret-gui.spec, deb/{control.in,postinst,prerm,postrm},
  arch/{PKGBUILD,zapret-gui.install}, appimage/{build.sh,AppRun}
  containers/{fedora,debian,arch}.Containerfile
tools/build_linux.py
```

---

### Task 1: Каталог и парсер стратегий

**Files:**
- Create: `src/zapret_gui_linux/__init__.py`, `src/zapret_gui_linux/strategy.py`
- Test: `tests/linux/__init__.py`, `tests/linux/test_strategy.py`

**Interfaces:**
- Produces:
  - `list_strategies(core_dir: Path) -> list[str]` — имена без `.bat`, отсортированы: `general` первым, затем по имени.
  - `@dataclass(frozen=True) Strategy(name: str, wf_tcp: str, wf_udp: str, segments: tuple[tuple[str, ...], ...])` — `segments` — аргументы nfqws без `--new`, уже с подставленными путями, без кавычек.
  - `parse_strategy(path: Path, *, bin_dir: Path, lists_dir: Path, game_tcp: str, game_udp: str) -> Strategy`
  - `class StrategyParseError(ValueError)`
  - `WINDOWS_ONLY_OPTIONS = ("--wf-", "--ssid-filter", "--nlm-filter")` — префиксы отбрасываемых опций (`--wf-tcp/--wf-udp` извлекаются в поля до отбрасывания).

- [ ] **Step 1: Написать тесты**

```python
CORE = Path(__file__).resolve().parents[2] / "resources" / "core"

def test_catalog_contains_only_new_format(self):
    names = list_strategies(CORE)
    self.assertEqual(names[0], "general")
    self.assertIn("general (ALT)", names)
    self.assertFalse(any(n.startswith("general_") for n in names))
    self.assertNotIn("service", names); self.assertNotIn("cloudflare_switch", names)
    self.assertEqual(len(names), 22)  # general + 21 "general (…)"

def test_general_is_parsed(self):
    s = parse_strategy(CORE / "general.bat", bin_dir=Path("/b"), lists_dir=Path("/l"),
                       game_tcp="12", game_udp="12")
    self.assertEqual(s.wf_tcp, "80,443,2053,2083,2087,2096,8443,12")
    self.assertEqual(s.wf_udp, "443,19294-19344,50000-50100,12")
    self.assertEqual(len(s.segments), 9)
    self.assertEqual(s.segments[0][:2], ("--filter-udp=443", "--hostlist=/l/list-general.txt"))
    self.assertIn("--dpi-desync-fake-quic=/b/quic_initial_www_google_com.bin", s.segments[0])
    self.assertEqual(s.segments[-1][0], "--filter-udp=12")

def test_every_catalog_strategy_parses_without_windows_tokens(self):
    for name in list_strategies(CORE):
        s = parse_strategy(CORE / f"{name}.bat", bin_dir=Path("/b"), lists_dir=Path("/l"),
                           game_tcp="1024-65535", game_udp="1024-65535")
        flat = " ".join(a for seg in s.segments for a in seg)
        for bad in ("%", "\\", "winws", "--wf-", '"', "^"):
            self.assertNotIn(bad, flat, name)
        self.assertTrue(s.wf_tcp and s.wf_udp, name)

def test_file_without_winws_line_raises(self):  # tmp файл "@echo off\n"
    with self.assertRaises(StrategyParseError): parse_strategy(tmp, ...)
```

- [ ] **Step 2: Запустить — падают** `PYTHONPATH=src python3 -m unittest tests.linux.test_strategy -v` → ImportError.
- [ ] **Step 3: Реализовать `strategy.py`.** Читать файл как UTF-8 (с `errors="replace"`), склеить строки с продолжением `^`, найти строку с `winws.exe`, взять всё после `winws.exe"`, подставить `%BIN%`→`bin_dir/`, `%LISTS%`→`lists_dir/`, `%GameFilter%`/`%GameFilterTCP%`→`game_tcp`, `%GameFilterUDP%`→`game_udp`; токенизировать `shlex.split(posix=True)` после замены `\` на `/`; разбить по `--new`; убрать `WINDOWS_ONLY_OPTIONS`. Список стратегий — `general.bat` + glob `general (*).bat`.
- [ ] **Step 4: Тесты проходят.**
- [ ] **Step 5: Commit** `git add src/zapret_gui_linux tests/linux && git commit -m "linux: strategy catalog and .bat parser"`

### Task 2: Пути, Game Filter, проверка запроса

**Files:**
- Create: `src/zapret_gui_linux/paths.py`, `src/zapret_gui_linux/config.py`
- Test: `tests/linux/test_config.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) InstallPaths(share_dir, libexec_dir, etc_dir, state_dir: Path, unit: str, polkit_action: str)` с property `core_dir = share_dir/"core"`, `nfqws = libexec_dir/"nfqws"`, `helper = libexec_dir/"zapret-gui-helper"`, `config_file = etc_dir/"config.json"`, `lists_dir = state_dir/"lists"`, `bin_dir = core_dir/"bin"`; конструкторы `InstallPaths.system()` и `InstallPaths.appimage()` со значениями из Global Constraints (AppImage: `share_dir=/opt/zapret-gui-appimage/share`, `libexec_dir=/opt/zapret-gui-appimage/libexec`); `InstallPaths.for_helper(helper_file: Path)` выбирает по тому, лежит ли помощник под `/opt/zapret-gui-appimage`.
  - `@dataclass(frozen=True) GameFilter(mode: str = "off", tcp_range: str = "1024-65535", udp_range: str = "1024-65535")` с `tcp_ports() -> str`, `udp_ports() -> str` (выключенная сторона → `"12"`).
  - `USER_LISTS = ("list-general-user.txt", "list-exclude-user.txt", "ipset-all-user.txt", "ipset-exclude-user.txt")`, `MAX_LIST_BYTES = 16 * 1024 * 1024`
  - `@dataclass(frozen=True) ApplyRequest(strategy: str, game_filter: GameFilter, autostart: bool, user_lists: dict[str, str])`
  - `parse_request(raw: bytes, *, strategies: list[str]) -> ApplyRequest`; `class RequestError(ValueError)`.
  - `normalize_list(name: str, text: str) -> str` — для `list-*` домены, для `ipset-*` IP/CIDR (v4/v6); RequestError с номером строки.
  - `request_to_json(req) -> bytes`, `save_config(req, path)`, `load_config(path) -> ApplyRequest` (config.json без `user_lists`).

- [ ] **Step 1: Тесты**

```python
def test_game_filter_modes(self):
    self.assertEqual((GameFilter("off").tcp_ports(), GameFilter("off").udp_ports()), ("12", "12"))
    self.assertEqual((GameFilter("tcp").tcp_ports(), GameFilter("tcp").udp_ports()), ("1024-65535", "12"))
    self.assertEqual(GameFilter("all").udp_ports(), "1024-65535")
    with self.assertRaises(RequestError): GameFilter("bogus")

def test_rejects_unknown_strategy_and_list_name(self):
    ok = {"strategy": "general", "game_filter": {"mode": "off"}, "autostart": False, "user_lists": {}}
    self.assertEqual(parse_request(json.dumps(ok).encode(), strategies=["general"]).strategy, "general")
    for bad in ({**ok, "strategy": "../../etc/passwd"},
                {**ok, "user_lists": {"/etc/shadow": "x"}},
                {**ok, "extra": 1},
                {**ok, "game_filter": {"mode": "all", "tcp_range": "1-2;rm"}}):
        with self.assertRaises(RequestError): parse_request(json.dumps(bad).encode(), strategies=["general"])

def test_oversized_list_rejected(self):  # "a.com\n" * (MAX_LIST_BYTES // 6 + 1) → RequestError

def test_user_list_normalization(self):
    text = "﻿# c\r\nhttp://Example.COM/path\r\n\r\nпример.рф\n"
    self.assertEqual(normalize_list("list-general-user.txt", text), "example.com\nxn--e1afmkfd.xn--p1ai\n")
    self.assertEqual(normalize_list("ipset-all-user.txt", "1.2.3.0/24\n2001:db8::/32\n"), "1.2.3.0/24\n2001:db8::/32\n")
    with self.assertRaisesRegex(RequestError, "line 2"): normalize_list("ipset-all-user.txt", "1.1.1.1\nnot-ip\n")
    with self.assertRaisesRegex(RequestError, "line 1"): normalize_list("list-general-user.txt", "bad domain!\n")

def test_paths_for_appimage_helper(self):
    p = InstallPaths.for_helper(Path("/opt/zapret-gui-appimage/libexec/zapret-gui-helper"))
    self.assertEqual(p.unit, "zapret-gui-appimage.service")
    self.assertEqual(InstallPaths.for_helper(Path("/usr/libexec/zapret-gui/zapret-gui-helper")).unit, "zapret-gui.service")
```

- [ ] **Step 2: Падают.**
- [ ] **Step 3: Реализовать.** Диапазон — `^\d{1,5}(-\d{1,5})?$`, 1–65535, начало ≤ конец. Запрос — JSON-объект строго с ключами `strategy, game_filter, autostart, user_lists`; общий размер raw ≤ 4×MAX_LIST_BYTES+64 КБ. Домен: обрезать схему/путь/порт, `lower()`, IDNA через `encodings.idna`, проверка меток `[a-z0-9-]{1,63}`. Пустой результат списка допустим.
- [ ] **Step 4: Проходят.**
- [ ] **Step 5: Commit** `linux: install paths, game filter and request validation`

### Task 3: nftables

**Files:**
- Create: `src/zapret_gui_linux/firewall.py`
- Test: `tests/linux/test_firewall.py`

**Interfaces:**
- Produces: `TABLE = "zapretgui"`, `parse_ports(spec: str) -> list[tuple[int, int]]` (слитые, отсортированные), `build_ruleset(wf_tcp: str, wf_udp: str, *, qnum: int = 200, fwmark: int = 0x40000000) -> str`, `delete_command() -> list[str]` (= `["nft", "delete", "table", "inet", "zapretgui"]`).

- [ ] **Step 1: Тесты**

```python
def test_overlapping_ports_are_merged(self):
    self.assertEqual(parse_ports("443,80,1024-65535,8443,12,443"), [(12, 12), (80, 80), (443, 443), (1024, 65535)])
    self.assertEqual(parse_ports("10-20,21,15-30"), [(10, 30)])

def test_ruleset_snapshot(self):
    self.assertEqual(build_ruleset("80,443", "443,50000-50100"), EXPECTED)
```

`EXPECTED` (точный текст; пустая сторона → правила для неё не генерируются):

```
table inet zapretgui {
	chain post {
		type filter hook postrouting priority mangle + 1; policy accept;
		meta mark & 0x40000000 == 0x40000000 return
		oifname "lo" return
		tcp dport { 80, 443 } ct original packets 1-6 queue num 200 bypass
		udp dport { 443, 50000-50100 } ct original packets 1-6 queue num 200 bypass
	}
	chain pre {
		type filter hook prerouting priority filter; policy accept;
		iifname "lo" return
		tcp sport { 80, 443 } ct reply packets 1-3 queue num 200 bypass
	}
}
```

- [ ] **Step 2: Падают.** - [ ] **Step 3: Реализовать.** - [ ] **Step 4: Проходят.**
- [ ] **Step 5: Commit** `linux: nftables ruleset generator`

### Task 4: argv nfqws и dry-run

**Files:**
- Create: `src/zapret_gui_linux/engine.py`
- Test: `tests/linux/test_engine.py`

**Interfaces:**
- Consumes: `Strategy` (Task 1).
- Produces: `build_argv(nfqws: Path, strategy: Strategy, *, qnum=200, fwmark=0x40000000, user="nobody") -> list[str]` — `[nfqws, "--qnum=200", "--dpi-desync-fwmark=0x40000000", "--user=nobody", *seg0, "--new", *seg1, ...]`; `dry_run(argv: list[str], *, runner=subprocess.run) -> tuple[bool, str]` — добавляет `--dry-run`, таймаут 10 с, возвращает (код==0, последние 20 строк stderr+stdout).

- [ ] **Step 1: Тесты:** `test_argv_layout` (порядок выше, `--new` только между сегментами); `test_dry_run_failure_marks_strategy_unavailable` (фейковый runner с returncode=1, stderr `"unrecognized option '--ip-id=zero'"` → `(False, …"--ip-id"…)`; `TimeoutExpired` → `(False, "timeout")`); `test_real_nfqws_accepts_all_strategies` — `skipUnless(os.environ.get("NFQWS"))`, для каждой стратегии каталога dry-run с `NFQWS` и временными пустыми файлами списков/payload-копиями в `bin_dir`/`lists_dir` → все `True`.
- [ ] **Step 2–4:** падают → реализовать → проходят.
- [ ] **Step 5: Commit** `linux: nfqws argv builder and dry-run`

### Task 5: Root-помощник

**Files:**
- Create: `src/zapret_gui_linux/helper.py`
- Test: `tests/linux/test_helper.py`

**Interfaces:**
- Consumes: Tasks 1–4.
- Produces: `main(argv: list[str], *, paths: InstallPaths | None = None, stdin=sys.stdin.buffer, run=subprocess.run, execv=os.execv) -> int`. Подкоманды и коды:
  - `apply` — читает stdin, `parse_request` (стратегии = `list_strategies(paths.core_dir)`), `normalize_list` каждого списка, пишет списки атомарно (tmp+rename, 0644) в `paths.lists_dir`, `save_config` в `paths.config_file` (0644, каталог 0755), затем `systemctl restart <unit>` и `systemctl enable|disable <unit>`. Выход 0 / 2 (RequestError, текст в stderr) / 3 (systemctl упал, его stderr).
  - `stop` — `systemctl stop <unit>`; если в конфиге `autostart=false` — ещё `disable`.
  - `status` — печатает JSON `{"active": bool, "strategy": str|null, "log": [последние 15 строк journalctl -u unit -o cat]}`.
  - `run` — только при `os.environ.get("INVOCATION_ID")` (systemd), иначе 2. Копирует системные списки `core/lists/*.txt` (кроме `*-user.txt`) в `lists_dir`, если отсутствует `*-user.txt` — создаёт пустой; `run(delete_command())` (ошибку игнорировать); `parse_strategy` с `GameFilter` из конфига; `nft -f -` с `build_ruleset`; `execv(argv[0], build_argv(...))`.
  - `cleanup` — `nft delete table inet zapretgui`, всегда 0 (для `ExecStopPost`).
  - `install-system <appdir>` / `uninstall-system` — только для AppImage-путей (Task 12).
  - При запуске через pkexec (`PKEXEC_UID` задан) разрешены только `apply`, `stop`, `install-system`, `uninstall-system`.
- `paths` по умолчанию — `InstallPaths.for_helper(Path(__file__-лаунчера))`; лаунчер передаёт свой путь через `sys.argv[0]`.

- [ ] **Step 1: Тесты** (временный `InstallPaths` в tmp с копией `resources/core`, фейковые `run`/`execv`, запись вызовов):

```python
def test_apply_writes_lists_config_and_restarts(self):
    code = main(["apply"], paths=p, stdin=io.BytesIO(REQ), run=fake_run)
    self.assertEqual(code, 0)
    self.assertEqual((p.lists_dir / "list-general-user.txt").read_text(), "example.com\n")
    self.assertEqual(json.loads(p.config_file.read_text())["strategy"], "general")
    self.assertIn(["systemctl", "restart", p.unit], fake_run.calls)
    self.assertIn(["systemctl", "enable", p.unit], fake_run.calls)

def test_apply_rejects_bad_request_without_side_effects(self):  # code 2, config_file не создан, systemctl не вызывался

def test_run_deletes_stale_table_before_apply(self):
    main(["run"], paths=p, run=fake_run, execv=fake_execv)  # INVOCATION_ID в env через patch.dict
    names = [c[:2] for c in fake_run.calls]
    self.assertLess(names.index(["nft", "delete"]), names.index(["nft", "-f"]))
    self.assertEqual(fake_execv.argv[0], str(p.nfqws))
    self.assertIn("--filter-udp=12", fake_execv.argv)  # game filter off

def test_run_refuses_outside_systemd(self): ...
def test_pkexec_cannot_call_run(self):  # PKEXEC_UID=1000 → main(["run"]) == 2
```

- [ ] **Step 2–4:** падают → реализовать → проходят.
- [ ] **Step 5: Commit** `linux: privileged helper`

### Task 6: Сборка nfqws

**Files:**
- Create: `packaging/linux/nfqws.version`, `packaging/linux/build_nfqws.sh`, `packaging/linux/containers/fedora.Containerfile`

- [ ] **Step 1:** Узнать последний релиз: `curl -s https://api.github.com/repos/bol-van/zapret/releases/latest | python3 -c 'import json,sys;print(json.load(sys.stdin)["tag_name"])'`; скачать `https://github.com/bol-van/zapret/archive/refs/tags/<tag>.tar.gz`, посчитать `sha256sum`. Записать в `nfqws.version` две строки `ZAPRET_TAG=<tag>` и `ZAPRET_SHA256=<hash>`.
- [ ] **Step 2:** `build_nfqws.sh <outdir> [--bundle-libs]`: `set -euo pipefail`, источник `nfqws.version`, скачать в `mktemp -d`, `sha256sum -c`, `make -C zapret-*/nfq` , скопировать `nfqws` в `<outdir>/nfqws`; с `--bundle-libs` — собрать с `LDFLAGS="-Wl,-rpath,\$ORIGIN/lib"` и скопировать `libnetfilter_queue.so.1`, `libnfnetlink.so.0`, `libmnl.so.0` (по `ldd`) в `<outdir>/lib/`.
- [ ] **Step 3:** `fedora.Containerfile`: `FROM registry.fedoraproject.org/fedora:latest`, dnf: `gcc make libnetfilter_queue-devel libmnl-devel zlib-devel libcap-devel curl rpm-build python3-pip`.
- [ ] **Step 4: Проверка:** `podman build -t zapret-gui-fedora -f packaging/linux/containers/fedora.Containerfile . && podman run --rm -v "$PWD":/src:Z -w /src zapret-gui-fedora packaging/linux/build_nfqws.sh build/linux/nfqws` → файл `build/linux/nfqws/nfqws`; `build/linux/nfqws/nfqws --version` печатает версию. Затем `NFQWS=build/linux/nfqws/nfqws PYTHONPATH=src python3 -m unittest tests.linux.test_engine -v` — `test_real_nfqws_accepts_all_strategies` PASS. Если какая-то стратегия не проходит — записать в README Linux (Task 13) как известное ограничение, не править `.bat`.
- [ ] **Step 5: Commit** `linux: pinned nfqws build`

### Task 7: Клиент службы, настройки, i18n

**Files:**
- Create: `src/zapret_gui_linux/service_client.py`, `src/zapret_gui_linux/i18n.py`
- Test: `tests/linux/test_service_client.py`

**Interfaces:**
- Consumes: `ApplyRequest`, `request_to_json`, `InstallPaths`.
- Produces:
  - `class ServiceClient(paths: InstallPaths, *, run=subprocess.run)` с методами `apply(req: ApplyRequest) -> Result`, `stop() -> Result`, `is_active() -> bool` (`systemctl is-active --quiet <unit>`, без root), `status() -> dict` (helper `status` без pkexec), `helper_installed() -> bool`.
  - `@dataclass Result(ok: bool, cancelled: bool, message: str)`; pkexec код 126/127 → `cancelled=True`.
  - `apply` вызывает `["pkexec", str(paths.helper), "apply"]` с `input=request_to_json(req)`, таймаут 60 с.
  - `i18n.tr(key: str) -> str`, `i18n.set_language("ru"|"en")`; язык по умолчанию — из `locale` (`ru*` → ru, иначе en). Все строки UI из Tasks 8–9 — ключи в этом модуле.
  - `user_lists_dir() -> Path` = `$XDG_CONFIG_HOME/zapret-gui/lists` (по умолчанию `~/.config/...`), `read_user_lists() -> dict[str, str]`, `write_user_list(name, text)`.

- [ ] **Step 1: Тесты:** `test_pkexec_cancel_is_reported_not_raised` (runner → returncode 126 → `Result(ok=False, cancelled=True, …)`); `test_apply_sends_json_on_stdin` (проверить argv и `input`); `test_helper_error_message_is_surfaced` (код 2, stderr "line 3: …" → `message` содержит "line 3"); `test_every_ru_key_has_en` (множества ключей равны).
- [ ] **Step 2–4:** падают → реализовать → проходят.
- [ ] **Step 5: Commit** `linux: service client and translations`

### Task 8: Главное окно, трей, списки

**Files:**
- Create: `src/zapret_gui_linux/__main__.py`, `src/zapret_gui_linux/ui/__init__.py`, `ui/main_window.py`, `ui/lists_dialog.py`, `ui/tray.py`

**Interfaces:**
- Consumes: `list_strategies`, `GameFilter`, `ApplyRequest`, `ServiceClient`, `i18n`, `InstallPaths`.
- Produces: `zapret_gui_linux.__main__.main() -> int`; `MainWindow(client: ServiceClient, paths: InstallPaths)`.

Окно (≈420×520, фиксированное): заголовок с `z-green.png`/`z-red.png` по статусу; `QComboBox` стратегий; большая кнопка «Включить/Выключить»; `QComboBox` Game Filter (Выкл / TCP+UDP / Только TCP / Только UDP); `QCheckBox` «Автозапуск при загрузке»; кнопка «Списки…»; блок Telegram (Task 9 вставит виджет); переключатель RU/EN с `ru.png`/`en.png`; строка статуса/ошибки. Настройки — `QSettings("zapret-gui", "zapret-gui")`: `strategy`, `game_filter`, `autostart`, `language`.

- Включение: собрать `ApplyRequest` из виджетов + `read_user_lists()`, выполнить `client.apply` в `QThread` (кнопка заблокирована), показать результат. Смена стратегии/Game Filter/автозапуска при активной службе — повторный `apply`.
- Таймер 3 с: `client.is_active()` → текст кнопки, иконка окна и трея.
- `ListsDialog`: `QTabWidget` с 4 `QPlainTextEdit` (подписи: «Домены — добавить», «Домены — исключить», «IP — добавить», «IP — исключить»); «Сохранить» прогоняет `normalize_list` локально, ошибку показывает с номером строки, сохраняет через `write_user_list`; если служба активна — повторный `apply`.
- Трей: `tray-on.ico`/`tray-off.ico`, меню Вкл/Выкл, Показать, Выход; закрытие окна → скрыть в трей (если `QSystemTrayIcon.isSystemTrayAvailable()`, иначе — выход). Выход не останавливает службу.
- Если `not client.helper_installed()` и запущено не из AppImage — сообщение «Системные компоненты не установлены» и выход 1.
- Ресурсы ищутся в `paths.share_dir/"flags"`; при запуске из репозитория (`ZAPRET_GUI_DEV=1`) — `resources/flags`.

- [ ] **Step 1:** Реализовать.
- [ ] **Step 2: Проверка (smoke без root):** в venv с PyQt6 `ZAPRET_GUI_DEV=1 QT_QPA_PLATFORM=offscreen PYTHONPATH=src timeout 5 python3 -m zapret_gui_linux; echo $?` → `124` (жил до таймаута, без трассировки). Ручной запуск с дисплеем — окно и трей видны, переключение языка меняет все подписи.
- [ ] **Step 3: Commit** `linux: main window, tray and list editor`

### Task 9: Telegram-режим

**Files:**
- Create: `src/zapret_gui_linux/ui/telegram_panel.py`
- Modify: `src/zapret_gui_linux/ui/main_window.py` (вставить панель)

**Interfaces:**
- Consumes: `zapret_gui.telegram_proxy.TelegramProxyController`, `TelegramProxyOptions` (без изменений этого модуля).
- Produces: `TelegramPanel(QWidget)` — переключатель, поле порта (по умолчанию 1443), ссылка `options.link()`, кнопка «Копировать», «Открыть в Telegram» (`QDesktopServices.openUrl`). Секрет: если в QSettings `telegram/secret` пуст — `secrets.token_hex(16)` и сохранить. Лог — `~/.local/state/zapret-gui/telegram.log`. Старт/стоп в `QThread`; `TelegramProxyError` → текст под переключателем. Включённый режим запоминается и поднимается при старте GUI; при выходе из приложения — `stop()`.

- [ ] **Step 1:** Реализовать.
- [ ] **Step 2: Проверка:** включить в GUI → `ss -ltnp | grep 1443` показывает слушающий python; ссылка открывает Telegram, тот подключается; выключить → порт свободен.
- [ ] **Step 3: Commit** `linux: telegram proxy panel`

### Task 10: Системные файлы и `make install`

**Files:**
- Create: `packaging/linux/Makefile`, `packaging/linux/requirements-vendor.txt`, `packaging/linux/files/{zapret-gui,zapret-gui-helper,zapret-gui.service.in,org.zapretgui.helper.policy.in,zapret-gui.desktop}`

**Interfaces:**
- Produces: `make -C packaging/linux install DESTDIR=… PREFIX=/usr NFQWS=<path> VENDOR=<dir>` — раскладка из спеки §6. Переменные шаблонов `.in`: `@HELPER@`, `@UNIT_DESC@`, `@ACTION_ID@`.

- `requirements-vendor.txt`: `requests>=2.31`, `httpx[http2]>=0.27,<1`, `certifi`, `dnspython>=2.6,<3`, `psutil>=5.9`, `cryptography>=42`, `websockets>=12` (без PyQt6). Цель `vendor`: `python3 -m pip install --target $(VENDOR) --only-binary=:all: -r requirements-vendor.txt`.
- `zapret-gui` (лаунчер, sh): `exec /usr/bin/python3 -I -c 'import sys; sys.path[:0]=["/usr/share/zapret-gui/vendor","/usr/share/zapret-gui"]; from zapret_gui_linux.__main__ import main; sys.exit(main())' "$@"`.
- `zapret-gui-helper`: `#!/usr/bin/python3 -I`, тот же sys.path (абсолютные root-владельческие пути), `sys.exit(helper.main(sys.argv[1:]))`.
- В `/usr/share/zapret-gui/` ставятся: `zapret_gui_linux/`, `zapret_gui/__init__.py`, `zapret_gui/telegram_proxy.py`, `tg_ws_proxy_vendor/`, `core/{general.bat,general (*).bat,bin/*.bin,lists/*.txt}` (без `*.exe`, `*.dll`, `*.sys`, `*.backup`), `flags/*.png`, `flags/*.ico`. Права: файлы 0644, каталоги и исполняемые 0755.
- Юнит: `Description=Zapret GUI bypass`, `After=network-online.target`, `Wants=network-online.target`, `Type=simple`, `ExecStart=@HELPER@ run`, `ExecStopPost=@HELPER@ cleanup`, `Restart=on-failure`, `RestartSec=3`, `[Install] WantedBy=multi-user.target`.
- Polkit: действие `@ACTION_ID@`, `allow_any=auth_admin`, `allow_inactive=auth_admin`, `allow_active=auth_admin_keep`, `org.freedesktop.policykit.exec.path=@HELPER@`.
- Иконка: `zapret-gui.png` 256×256 — сконвертировать `resources/flags/Z.ico` (Pillow на машине разработчика), положить в `packaging/linux/files/` и закоммитить.

- [ ] **Step 1:** Реализовать файлы.
- [ ] **Step 2: Проверка:** `make -C packaging/linux install DESTDIR=$PWD/build/linux/stage PREFIX=/usr NFQWS=build/linux/nfqws/nfqws VENDOR=build/linux/vendor` → `find build/linux/stage | sort` содержит все пути спеки §6, нет `.exe/.dll/.sys`; `desktop-file-validate` и `xmllint --noout` на policy — без ошибок.
- [ ] **Step 3: Commit** `linux: system integration files and install target`

### Task 11: RPM, DEB, Arch + `tools/build_linux.py`

**Files:**
- Create: `packaging/linux/rpm/zapret-gui.spec`, `packaging/linux/deb/{control.in,postinst,prerm,postrm}`, `packaging/linux/arch/{PKGBUILD,zapret-gui.install}`, `packaging/linux/containers/{opensuse,debian,arch}.Containerfile`, `tools/build_linux.py`

**Interfaces:**
- Produces: `python3 tools/build_linux.py {rpm,deb,arch,appimage,all}` → `dist/linux/zapret-gui-<ver>-1.x86_64.rpm`, `zapret-gui_<ver>-1_amd64.deb`, `zapret-gui-<ver>-1-x86_64.pkg.tar.zst`, `ZapretGUI-<ver>-x86_64.AppImage`. Версия — из `pyproject.toml`. Каждый формат собирается в podman-контейнере своего дистрибутива (fedora:latest, opensuse/tumbleweed, debian:12, archlinux:latest); для openSUSE — отдельный rpm `zapret-gui-<ver>-1.suse.x86_64.rpm`, исходники монтируются read-only, результат — в `dist/linux`.

- RPM: `Requires: python3 python3-pyqt6 nftables polkit systemd libnetfilter_queue libmnl zlib libcap`; `%build` — `build_nfqws.sh` + `make vendor`; `%install` — `make install`; `%post %systemd_post zapret-gui.service`, `%preun %systemd_preun zapret-gui.service`, `%postun %systemd_postun_with_restart zapret-gui.service` + при полном удалении `rm -rf /etc/zapret-gui /var/lib/zapret-gui`. `AutoReqProv: no` для vendor/.
- В spec — блок `%if 0%{?suse_version}` с именами openSUSE: `python3-PyQt6`, `libnetfilter_queue1`, `libmnl0`, `libz1`, `libcap2`, `polkit`; `BuildRequires` аналогично (`libnetfilter_queue-devel`, `libmnl-devel`, `zlib-devel`, `libcap-devel`). Containerfile `opensuse.Containerfile`.
- DEB: `Depends: python3 (>= 3.11), python3-pyqt6, nftables, polkitd | policykit-1, systemd, libnetfilter-queue1, libmnl0, zlib1g, libcap2`; `postinst` — `systemctl daemon-reload`; `prerm` — `systemctl disable --now zapret-gui.service || true`; `postrm purge` — удалить `/etc/zapret-gui /var/lib/zapret-gui`. Сборка: stage + `DEBIAN/` → `dpkg-deb --root-owner-group --build`.
- Arch: `depends=(python python-pyqt6 nftables polkit systemd libnetfilter_queue libmnl zlib libcap)`, `makedepends=(gcc make python-pip curl)`, `source` — локальный tarball из `git archive` (build_linux.py создаёт), `.install` — `pre_remove`: `systemctl disable --now zapret-gui.service`.

- [ ] **Step 1:** Реализовать.
- [ ] **Step 2: Проверка:** `python3 tools/build_linux.py rpm deb arch` → четыре файла (rpm Fedora, rpm openSUSE, deb, Arch) в `dist/linux/`. `rpm -qlp …rpm`, `dpkg-deb -c …deb`, `tar -tf …pkg.tar.zst` — содержат `usr/libexec/zapret-gui/nfqws` и юнит. Установка в чистые контейнеры: `podman run --rm -v dist/linux:/d:Z fedora:latest dnf install -y /d/zapret-gui-*-1.x86_64.rpm` (Fedora-rpm), `opensuse/tumbleweed zypper --non-interactive install --allow-unsigned-rpm /d/*.suse.x86_64.rpm`, `debian:12 apt-get install -y /d/*.deb`, `ubuntu:24.04 …`, `archlinux pacman -U --noconfirm /d/*.zst` — все без ошибок зависимостей; в каждом `python3 -I /usr/libexec/zapret-gui/zapret-gui-helper status` возвращает JSON (active=false) и `/usr/share/zapret-gui/vendor` импортирует `httpx, websockets`.
- [ ] **Step 3: Commit** `linux: rpm, deb and arch packaging`

### Task 12: AppImage

**Files:**
- Create: `packaging/linux/appimage/build.sh`, `packaging/linux/appimage/AppRun`
- Modify: `src/zapret_gui_linux/helper.py` (подкоманды `install-system`/`uninstall-system`), `src/zapret_gui_linux/ui/main_window.py` (первый запуск / кнопка удаления), `src/zapret_gui_linux/service_client.py`, `tools/build_linux.py` (`appimage`)
- Test: `tests/linux/test_helper.py` (новые тесты)

**Interfaces:**
- Consumes: `InstallPaths.appimage()`, `InstallPaths.system()`.
- Produces: `ServiceClient.for_runtime() -> ServiceClient` — если существует `InstallPaths.system().helper` → системный клиент; иначе AppImage-клиент. `ServiceClient.install_system(appdir: Path) -> Result` (`pkexec <appdir>/usr/libexec/zapret-gui-helper install-system <appdir>`), `uninstall_system() -> Result`.

- `build.sh`: внутри контейнера `fedora:latest`: python-build-standalone (CPython 3.12, install_only) в `AppDir/usr/python`; `pip install --target AppDir/usr/share/zapret-gui/vendor PyQt6 -r requirements-vendor.txt`; `make install DESTDIR=AppDir PREFIX=/usr` (с `build_nfqws.sh --bundle-libs`); `.desktop` и иконка в корень AppDir; `appimagetool` (скачать continuous-релиз в контейнере) → `dist/linux/ZapretGUI-<ver>-x86_64.AppImage`.
- `AppRun`: экспортирует `ZAPRET_GUI_APPDIR=$APPDIR`, запускает встроенный python с vendor в пути.
- `install-system <appdir>` (только из pkexec, только для AppImage-путей): копирует из `<appdir>` в `/opt/zapret-gui-appimage/` share-каталог, встроенный python, nfqws+lib, помощник (shebang переписывается на `/opt/zapret-gui-appimage/python/bin/python3 -I`); пишет юнит `/etc/systemd/system/zapret-gui-appimage.service` и `/usr/share/polkit-1/actions/org.zapretgui.appimage.helper.policy` из тех же шаблонов; `daemon-reload`. Отказ (код 2), если существует системный помощник пакета. Источник `<appdir>` должен быть каталогом монтирования AppImage (`/tmp/.mount_*`) — иначе 2.
- `uninstall-system`: `systemctl disable --now`, удалить юнит, policy, `/opt/zapret-gui-appimage`, `/etc/zapret-gui-appimage`, `/var/lib/zapret-gui-appimage`, `nft delete table` (игнор ошибок), `daemon-reload`.
- GUI в AppImage без установленных компонентов: при нажатии «Включить» — диалог «Для работы нужно установить системные компоненты (~60 МБ в /opt). Установить?» → `install_system`. В меню трея и окне — «Удалить системные компоненты» (только для AppImage-установки).

- [ ] **Step 1: Тесты:** `test_install_system_refused_when_package_present`, `test_install_system_rejects_non_mount_source`, `test_uninstall_removes_unit_policy_and_dirs` (на tmp-корне через параметр `root: Path` в функциях установки).
- [ ] **Step 2–4:** падают → реализовать → проходят.
- [ ] **Step 5: Проверка:** `python3 tools/build_linux.py appimage` → файл в `dist/linux/`; на хосте Fedora (без rpm-пакета) запустить, установить компоненты, включить `general`, затем «Удалить системные компоненты» → `systemctl status zapret-gui-appimage` = not found, `nft list tables` без `zapretgui`, `/opt/zapret-gui-appimage` нет.
- [ ] **Step 6: Commit** `linux: AppImage with on-demand system components`

### Task 13: Документация и ручная проверка

**Files:**
- Modify: `README.md` (новый раздел «Linux» в ru и en частях, после блока установки Windows)

- [ ] **Step 1:** Раздел README: какие пакеты для каких дистрибутивов, команды установки (`sudo dnf install ./…rpm`, `sudo apt install ./…deb`, `sudo pacman -U …`, `chmod +x …AppImage`), что доступно в Linux-версии и что пока нет (список из «Не цели» спеки), сборка: `python3 tools/build_linux.py all` (нужен podman), известные ограничения из Task 6.
- [ ] **Step 2: Ручная проверка на Fedora (rpm):** установить rpm; запустить GUI от пользователя; включить `general` (пароль спрашивается) → `sudo nft list table inet zapretgui` показывает правила, `pgrep -a nfqws` — процесс от `nobody`; сайт из `list-general.txt` открывается; добавить домен в «Домены — добавить», сохранить → служба перезапущена, домен есть в `/var/lib/zapret-gui/lists/list-general-user.txt`; `sudo kill -9 $(pgrep nfqws)` → через ~3 с служба поднялась снова, таблица одна; Выключить → таблицы и процесса нет; автозапуск + перезагрузка → служба активна; `sudo dnf remove zapret-gui` → нет таблицы, юнита, `/etc/zapret-gui`.
- [ ] **Step 3: Полный прогон тестов:** `PYTHONPATH=src python3 -m unittest discover -s tests/linux -v` — всё PASS; существующие Windows-тесты не затронуты (`git diff --stat main -- src/zapret_gui src/adaptive_strategy src/bypass_service.py tools/build_release.py` пуст).
- [ ] **Step 4: Commit** `docs: Linux installation and build`
