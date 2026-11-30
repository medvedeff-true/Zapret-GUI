"""Russian/English UI strings."""
from __future__ import annotations

import locale
import os

STRINGS: dict[str, dict[str, str]] = {
    "ru": {
        "app_title": "Zapret GUI",
        "strategy": "Стратегия",
        "enable": "Включить",
        "disable": "Выключить",
        "status_on": "Обход включён",
        "status_off": "Обход выключен",
        "status_busy": "Подождите…",
        "cancelled": "Отменено",
        "error": "Ошибка",
        "game_filter": "Game Filter",
        "gf_off": "Выкл",
        "gf_all": "TCP+UDP",
        "gf_tcp": "Только TCP",
        "gf_udp": "Только UDP",
        "autostart": "Автозапуск при загрузке системы",
        "lists": "Списки…",
        "lists_title": "Пользовательские списки",
        "list-general-user.txt": "Домены — добавить",
        "list-exclude-user.txt": "Домены — исключить",
        "ipset-all-user.txt": "IP — добавить",
        "ipset-exclude-user.txt": "IP — исключить",
        "save": "Сохранить",
        "close": "Закрыть",
        "show": "Показать",
        "quit": "Выход",
        "language": "Язык",
        "no_components": "Системные компоненты Zapret GUI не установлены. Переустановите пакет.",
        "telegram": "Telegram-режим",
        "telegram_port": "Порт",
        "telegram_copy": "Копировать ссылку",
        "telegram_open": "Открыть в Telegram",
        "telegram_copied": "Ссылка скопирована",
        "install_components_q": "Для работы нужно установить системные компоненты (~150 МБ в /opt). Установить?",
        "uninstall_components": "Удалить системные компоненты",
        "uninstall_components_q": "Удалить системные компоненты Zapret GUI и остановить обход?",
        "done": "Готово",
        "ai_dns": "AI DNS (ChatGPT, Gemini, Claude…)",
        "ai_dns_refresh": "Обновить",
        "ai_dns_searching": "Подбираю рабочие серверы…",
        "ai_dns_none": "Не нашлось ни одного рабочего сервера",
        "ai_dns_summary": "Работает: {ok} из {total}",
        "ai_dns_off": "Выключено",
        "test_strategies": "Подобрать стратегию…",
        "test_title": "Проверка стратегий",
        "col_strategy": "Стратегия",
        "col_result": "Успешно",
        "col_latency": "Задержка",
        "col_note": "Примечание",
        "apply_best": "Применить лучшую",
        "cancel": "Отмена",
        "testing": "Проверяю {i} из {n}: {name}",
        "best_is": "Лучшая: {name}",
        "no_best": "Ни одна стратегия не прошла проверку",
        "test_hint": "Обход будет временно выключен на время проверки.",
        "test_dpi": "Проверка DPI 16–20 КБ (заморозка соединений к зарубежным хостингам) — дольше, ~5 мин",
        "test_start": "Начать",
        "col_dpi": "DPI 16–20 КБ",
    },
    "en": {
        "app_title": "Zapret GUI",
        "strategy": "Strategy",
        "enable": "Enable",
        "disable": "Disable",
        "status_on": "Bypass is on",
        "status_off": "Bypass is off",
        "status_busy": "Please wait…",
        "cancelled": "Cancelled",
        "error": "Error",
        "game_filter": "Game Filter",
        "gf_off": "Off",
        "gf_all": "TCP+UDP",
        "gf_tcp": "TCP only",
        "gf_udp": "UDP only",
        "autostart": "Start on system boot",
        "lists": "Lists…",
        "lists_title": "User lists",
        "list-general-user.txt": "Domains — include",
        "list-exclude-user.txt": "Domains — exclude",
        "ipset-all-user.txt": "IP — include",
        "ipset-exclude-user.txt": "IP — exclude",
        "save": "Save",
        "close": "Close",
        "show": "Show",
        "quit": "Quit",
        "language": "Language",
        "no_components": "Zapret GUI system components are not installed. Reinstall the package.",
        "telegram": "Telegram mode",
        "telegram_port": "Port",
        "telegram_copy": "Copy link",
        "telegram_open": "Open in Telegram",
        "telegram_copied": "Link copied",
        "install_components_q": "System components are required (~150 MB in /opt). Install them?",
        "uninstall_components": "Remove system components",
        "uninstall_components_q": "Remove Zapret GUI system components and stop the bypass?",
        "done": "Done",
        "ai_dns": "AI DNS (ChatGPT, Gemini, Claude…)",
        "ai_dns_refresh": "Refresh",
        "ai_dns_searching": "Looking for working relays…",
        "ai_dns_none": "No working relay found",
        "ai_dns_summary": "Working: {ok} of {total}",
        "ai_dns_off": "Off",
        "test_strategies": "Find best strategy…",
        "test_title": "Strategy test",
        "col_strategy": "Strategy",
        "col_result": "Passed",
        "col_latency": "Latency",
        "col_note": "Note",
        "apply_best": "Apply best",
        "cancel": "Cancel",
        "testing": "Testing {i} of {n}: {name}",
        "best_is": "Best: {name}",
        "no_best": "No strategy passed the checks",
        "test_hint": "The bypass is paused while testing.",
        "test_dpi": "DPI 16–20 KB check (frozen connections to foreign hosting) — slower, ~5 min",
        "test_start": "Start",
        "col_dpi": "DPI 16–20 KB",
    },
}


def _default_language() -> str:
    lang = os.environ.get("LANG") or (locale.getlocale()[0] or "")
    return "ru" if lang.lower().startswith("ru") else "en"


_language = _default_language()


def set_language(lang: str) -> None:
    global _language
    _language = lang if lang in STRINGS else "en"


def language() -> str:
    return _language


def tr(key: str) -> str:
    return STRINGS[_language].get(key, key)
