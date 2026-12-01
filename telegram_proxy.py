"""Compatibility import for the Telegram controller in the src layout."""

from pathlib import Path
import sys

src = str(Path(__file__).resolve().parent / "src")
if src not in sys.path:
    sys.path.insert(0, src)

from zapret_gui import telegram_proxy as _controller

sys.modules[__name__] = _controller
