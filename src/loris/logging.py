"""
`logging` -- Configure the loris logger
=======================================
"""

from __future__ import annotations

import sys
from logging import INFO, WARNING, Filter, LogRecord, Logger, getLogger
from logging.config import dictConfig
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from loris.config import LoggingSettings

log = getLogger("loris")


class StdErrFilter(Filter):
    """Logging filter for stderr"""

    def filter(self, record: LogRecord) -> bool:
        return record.levelno >= WARNING


class StdOutFilter(Filter):
    """Logging filter for stdout"""

    def filter(self, record: LogRecord) -> bool:
        return record.levelno <= INFO


def _console_handlers() -> dict[str, Any]:
    return {
        "stdout": {
            "class": "logging.StreamHandler",
            "formatter": "default",
            "filters": ["stdout"],
            "stream": sys.__stdout__,
        },
        "stderr": {
            "class": "logging.StreamHandler",
            "formatter": "default",
            "filters": ["stderr"],
            "stream": sys.__stderr__,
        },
    }


def _file_handlers(config: LoggingSettings) -> dict[str, Any]:
    return {
        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "formatter": "default",
            "filename": str(Path(config.log_dir) / "loris.log"),
            "maxBytes": config.max_size,
            "backupCount": config.max_backups,
            "delay": True,
        },
    }


def setup_logging(config: LoggingSettings) -> Logger:
    handlers = _file_handlers(config) if config.log_to == "file" else _console_handlers()
    dictConfig(
        {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "default": {"format": config.format},
            },
            "filters": {
                "stdout": {"()": StdOutFilter},
                "stderr": {"()": StdErrFilter},
            },
            "handlers": handlers,
            "loggers": {
                "loris": {
                    "handlers": list(handlers),
                    "level": config.log_level,
                    "propagate": False,
                },
            },
        }
    )
    return log
