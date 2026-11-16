"""Application logging: rotating file log plus console output."""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler

from core.paths import log_dir

_FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    root = logging.getLogger()
    if getattr(root, "_cs2lab_configured", False):
        return root
    root.setLevel(level)
    fh = RotatingFileHandler(log_dir() / "cs2lab.log", maxBytes=5_000_000, backupCount=10, encoding="utf-8")
    fh.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(fh)
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(logging.Formatter(_FORMAT))
    root.addHandler(sh)
    root._cs2lab_configured = True  # type: ignore[attr-defined]

    def _excepthook(exc_type, exc, tb):
        logging.getLogger("cs2lab").critical("Unhandled exception", exc_info=(exc_type, exc, tb))
        sys.__excepthook__(exc_type, exc, tb)

    sys.excepthook = _excepthook
    return root
