# Zapret GUI для Linux — рабочее ядро и установщики

Дата: 2026-11-30. Статус: черновик на согласование.

## Зачем

Zapret GUI сейчас работает только в Windows (winws.exe + WinDivert, .bat-стратегии,
служба на C#). Нужна Linux-версия, которой можно пользоваться уже сейчас: включить
обход выбранной стратегией, управлять списками, Telegram-режим, трей — и
нормальные пакеты для популярных дистрибутивов. Остальные функции Windows-версии
добавляются позже поверх этого ядра.

## Цели

1. Отдельное Linux-приложение `zapret_gui_linux` в том же репозитории.
2. Запуск/остановка обхода выбранной стратегией из `resources/core/*.bat` через
   `nfqws` (bol-van/zapret) + nftables.
3. Редактирование пользовательских списков (`list-general-user.txt`,
   `list-exclude-user.txt`, `ipset-all-user.txt`, `ipset-exclude-user.txt`).
4. Game Filter (вкл/выкл), автозапуск обхода при загрузке системы.
5. Telegram-режим (существующий `TelegramProxyController`, без root).
6. Значок в трее, интерфейс на русском и английском.
7. Пакеты: `.rpm` (Fedora, openSUSE), `.deb` (Debian 12+, Ubuntu 24.04+, Mint 22+),
   Arch (`PKGBUILD`), AppImage. Архитектура x86_64.

## Не цели (на потом)

Режим «выбранные приложения», AI DNS, смена системного DNS, правка hosts,
адаптивный подбор стратегий, автообновление ядра/приложения/списков, режим
«только списки», iptables-бэкенд, aarch64.

## Анти-цели (провал, даже если «работает»)

- Любое изменение поведения или сборки Windows-версии. Код Windows-части не
  правится; общие модули только импортируются.
- GUI, запускаемый от root.
- Сеть, оставшаяся сломанной после остановки/падения/удаления: nft-таблица и
  процесс nfqws должны исчезать при остановке службы, падении nfqws и удалении
  пакета.
- Root-помощник, исполняющий произвольные аргументы или пути от пользователя.

## Подходы (рассмотрены)

- **A. Отдельное лёгкое Linux-приложение в том же репозитории — выбрано.**
  Windows-часть не трогается, ядро получается быстро, наращивается потом.
  Цена: своё упрощённое окно, два UI в сопровождении.
- B. Портировать текущее приложение через слой платформ — отклонено: модули
  склеиваются в общий namespace с глобальными ссылками (main_window.py ≈ 4800
  строк), правки массовые, высокий риск сломать Windows.
- C. Обёртка над `install_easy.sh` zapret — отклонено: не использует стратегии
  проекта, режимы и списки GUI плохо ложатся на чужой конфиг.

Пользователь выбрал A и попросил добавить AppImage.

## Архитектура

```
 пользователь                         root
┌────────────────────┐  pkexec   ┌──────────────────────────┐
│ zapret-gui (PyQt6) │──────────▶│ zapret-gui-helper        │
│  - окно, трей      │  JSON     │  - проверка запроса       │
│  - списки (~/.config)│ stdin   │  - копия списков в /var/lib│
│  - Telegram proxy  │           │  - systemctl start/stop   │
└────────────────────┘           └───────────┬──────────────┘
                                             ▼
                              zapret-gui.service (systemd)
                              ExecStart: zapret-gui-helper run
                                 ├─ строит аргументы nfqws из .bat
                                 ├─ nft -f (таблица inet zapretgui)
                                 └─ exec nfqws ...  (ExecStopPost: nft delete table)
```

### 1. Перевод стратегий (`strategy.py`)

- Источник — те же `.bat` из `resources/core`, установленные в
  `/usr/share/zapret-gui/core`. Парсер берёт строку `start ... winws.exe ...`
  с продолжениями `^`, подставляет `%BIN%`, `%LISTS%`, `%GameFilter%`,
  `%GameFilterTCP%`, `%GameFilterUDP%` (включён → `1024-65535`, выключен → `12`,
  как в `service.bat`), разбивает на сегменты по `--new`.
- `--wf-tcp` / `--wf-udp` не передаются в nfqws, а становятся наборами портов для
  nftables. Прочие Windows-only опции (`--wf-*`, `--ssid-filter`, `--nlm-filter`)
  отбрасываются.
- `%LISTS%` указывает на `/var/lib/zapret-gui/lists` (системные списки
  копируются туда при старте службы, пользовательские — из запроса GUI).
- Итоговые аргументы проверяются `nfqws --dry-run`. Стратегии, не прошедшие
  проверку, в списке GUI показываются недоступными с причиной.
- Добавляются `--qnum=200 --dpi-desync-fwmark=0x40000000`, `--user=nobody`
  (если поддерживается сборкой).
- Список стратегий = имена `.bat` без `service.bat`, `cloudflare_switch.bat`,
  `fast/*`.

### 2. nftables (`firewall.py`)

Таблица `inet zapretgui`, правила в духе официального zapret:

- postrouting (hook postrouting, priority mangle+1): `meta mark & 0x40000000 == 0`,
  `tcp dport {wf-tcp}` `ct original packets 1-6` → `queue num 200 bypass`;
  `udp dport {wf-udp}` `ct original packets 1-6` → `queue num 200 bypass`.
- prerouting для входящих SYN-ACK/первых пакетов ответа (нужно для autottl):
  `tcp sport {wf-tcp}` `ct reply packets 1-3` → `queue num 200 bypass`.
- Таблица целиком создаётся одним `nft -f` и удаляется `nft delete table`.
  Свой табличный namespace не конфликтует с firewalld/ufw.

### 3. Root-помощник (`helper.py`, `/usr/libexec/zapret-gui/zapret-gui-helper`)

Команды:

- `apply` (через pkexec, JSON со stdin): `{strategy, game_filter, autostart,
  user_lists: {name: content}}`. Проверяет: стратегия — имя из каталога,
  имена списков — из фиксированного набора, размер каждого ≤ 16 МБ, строки —
  домены/IP/CIDR. Пишет `/etc/zapret-gui/config.json` и списки в
  `/var/lib/zapret-gui/lists`, затем `systemctl restart zapret-gui.service`,
  `enable`/`disable` по `autostart`.
- `stop` (pkexec): `systemctl stop` (+ `disable`, если автозапуск выключен).
- `status` (без root): `systemctl is-active` + последние строки журнала.
- `run` (только из systemd): читает конфиг, собирает аргументы, ставит nft,
  `exec nfqws`.

Polkit-действие `org.zapretgui.helper`: `auth_admin_keep` для активной сессии
(пароль спрашивается не чаще раза в несколько минут).

systemd-юнит: `Type=simple`, `ExecStartPre=` очистка старой таблицы,
`ExecStopPost=` удаление таблицы, `Restart=on-failure`, `After=network-online.target`.

### 4. GUI (`zapret_gui_linux/`)

Одно окно: выбор стратегии, большая кнопка вкл/выкл со статусом, Game Filter,
автозапуск, кнопка «Списки» (диалог с вкладками на 4 пользовательских списка),
переключатель Telegram-режима со ссылкой `tg://proxy` и кнопкой копирования,
переключатель языка ru/en. Трей: значки `tray-on`/`tray-off`, меню
вкл/выкл/показать/выход; закрытие окна сворачивает в трей.
Настройки — `QSettings` (`~/.config/zapret-gui/`), пользовательские списки —
`~/.config/zapret-gui/lists/`. Статус службы опрашивается раз в 3 с.
Повторно используются без изменений: `zapret_gui.telegram_proxy`,
`tg_ws_proxy_vendor`, иконки из `resources/flags`.

### 5. nfqws

Собирается из исходников bol-van/zapret, версия и sha256 тарбола закреплены в
`packaging/linux/nfqws.version`. Скрипт `packaging/linux/build_nfqws.sh`
скачивает, проверяет хэш, собирает `nfq/` (зависимости: libnetfilter_queue,
libmnl, zlib, libcap). Ставится в `/usr/libexec/zapret-gui/nfqws`.

### 6. Раскладка установки

```
/usr/bin/zapret-gui                       запуск GUI
/usr/share/zapret-gui/                    python-код (zapret_gui_linux, используемые
                                          модули zapret_gui, tg_ws_proxy_vendor),
                                          core/ (bat, bin/*.bin, lists), flags/
/usr/libexec/zapret-gui/{zapret-gui-helper,nfqws}
/usr/lib/systemd/system/zapret-gui.service
/usr/share/polkit-1/actions/org.zapretgui.helper.policy
/usr/share/applications/zapret-gui.desktop
/usr/share/icons/hicolor/256x256/apps/zapret-gui.png
/etc/zapret-gui/, /var/lib/zapret-gui/    создаются помощником
```

Общий `packaging/linux/Makefile` с `make install DESTDIR=… PREFIX=/usr` —
все форматы пакетов используют его.

### 7. Пакеты

> Списки Python-зависимостей ниже заменены решением из «Уточнений»: из системы
> берутся только python3 и PyQt6, остальное — в `vendor/`.

- **RPM**: `packaging/linux/rpm/zapret-gui.spec`. Requires: python3-pyqt6,
  python3-requests, python3-httpx(+h2), python3-dnspython, python3-psutil,
  python3-cryptography, python3-websockets, nftables, polkit. Скриптлеты:
  `%systemd_post/preun/postun`; при удалении служба останавливается и таблица
  удаляется.
- **DEB**: `packaging/linux/deb/` (control, postinst, prerm, postrm), сборка
  `dpkg-deb --build` из staged-дерева. Depends: python3-pyqt6, python3-httpx,
  python3-h2, python3-dnspython, python3-psutil, python3-cryptography,
  python3-websockets, python3-requests, nftables, policykit-1 | polkitd,
  libnetfilter-queue1, libmnl0, zlib1g, libcap2.
- **Arch**: `packaging/linux/arch/PKGBUILD` + `.install`. Depends: python-pyqt6,
  python-httpx, python-h2, python-dnspython, python-psutil,
  python-cryptography, python-websockets, python-requests, nftables, polkit,
  libnetfilter_queue, libmnl, zlib, libcap.
- **AppImage**: `packaging/linux/appimage/build.sh` — AppDir со встроенным
  Python и PyQt6 (pip), GUI и nfqws. Системные части (помощник, nfqws, юнит,
  polkit) AppImage при первом включении предлагает установить в
  `/opt/zapret-gui/` + `/etc/systemd/system/` через pkexec; кнопка
  «Удалить системные компоненты» в настройках. Требования к хосту: nftables,
  polkit, systemd.
- Единая точка сборки: `tools/build_linux.py {rpm,deb,arch,appimage,all}`,
  результаты в `dist/linux/`. deb и Arch-пакеты собираются в контейнерах
  (podman) с соответствующими образами, rpm — нативно или в контейнере Fedora.

## Тесты

pytest, без root и без сети: парсер `.bat` на всех файлах из `resources/core`
(подстановка, сегменты, извлечение портов), генерация nft-скрипта (snapshot),
валидация запроса помощника (отказ на чужие имена, пути, размеры). Ручная
проверка на Fedora: включить стратегию → nft-таблица и nfqws есть, сайт из
list-general открывается; выключить → таблица и процесс исчезли.

## Оставлено на строителя

Внутреннее устройство модулей и классов, точный вид окна в рамках описанного,
формат журнала, конкретные образы контейнеров, имена тестовых файлов.

## Уточнения после проверки документа

- **Python-зависимости.** На Debian/Ubuntu системные websockets/cryptography/httpx
  старше минимумов `requirements.txt`. Решение: системным берётся только PyQt6;
  остальные зависимости (requests, httpx, h2, certifi, dnspython, psutil,
  cryptography, websockets) ставятся pip-ом в приватный каталог
  `/usr/share/zapret-gui/vendor/` при сборке пакета — во всех форматах
  одинаково, чтобы поведение не зависело от дистрибутива. Пакеты при этом
  становятся архитектурно-зависимыми (x86_64) — это уже так из-за nfqws.
  Минимальная версия PyQt6 для Linux-окна — 6.4 (Debian 12).
- **Game Filter** повторяет Windows-режимы: выкл / TCP+UDP / только TCP /
  только UDP; диапазоны по умолчанию 1024-65535, в конфиге хранятся отдельные
  `tcp_range`/`udp_range` (в UI пока не редактируются). Выкл → порт `12`.
- **AppImage рядом с пакетом.** Если установлен пакет (есть
  `/usr/libexec/zapret-gui/zapret-gui-helper`), AppImage пользуется его
  системными компонентами и ничего не ставит. Иначе ставит свои под другими
  именами: `/opt/zapret-gui-appimage/`, `zapret-gui-appimage.service`,
  polkit-действие `org.zapretgui.appimage.helper` — пересечений нет.
  Очистка — кнопкой «Удалить системные компоненты»; сеть не ломается и без
  неё, потому что nft-таблица живёт только пока работает служба.
- **Стратегии (решение пользователя):** показываются только файлы нового
  формата `general.bat` и `general (…).bat` (с `start … winws.exe`, Game
  Filter, пользовательскими списками). Старые `general_*.bat` (PATCHED_BY_GUI)
  не показываются и не парсятся.
- **Дистрибутивы для .deb (решение пользователя):** Debian 12+, Ubuntu 24.04+
  (и Mint 22+). Для Ubuntu 22.04 / Mint 21 — AppImage.
- **ipset-all.txt** поставляется как есть (заглушка `203.0.113.113/32`, как
  режим «none» по умолчанию в Windows); переключение режимов ipset — потом.

## Решения, принятые мной (можно поправить)

- Только nftables, только x86_64 и systemd-дистрибутивы.
- Пароль через polkit `auth_admin_keep`, без «запомнить навсегда».
- Пакеты используют системные Python и PyQt6, остальные зависимости — в приватном vendor/; AppImage — всё своё.
- `.bat` остаются единственным источником стратегий для обеих платформ.
