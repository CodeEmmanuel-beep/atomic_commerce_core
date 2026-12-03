import logging
from logging.handlers import RotatingFileHandler
import os
import sys
from datetime import datetime, timezone
import orjson


class JSONFormatter(logging.Formatter):
    _reserved = {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
    }

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key not in self._reserved and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return orjson.dumps(payload, default=str).decode("utf-8")


def _build_logger(
    name: str,
    formatter: logging.Formatter,
    log_dir: str = "logs",
) -> logging.Logger:
    os.makedirs(log_dir, exist_ok=True)
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        logger.propagate = False

        file_handler = RotatingFileHandler(
            f"{log_dir}/{name}.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)

        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(formatter)
        logger.addHandler(stream_handler)

    return logger


def structured_logger(name: str, log_dir: str = "logs") -> logging.Logger:
    return _build_logger(name, JSONFormatter(), log_dir=log_dir)


def get_logger(name: str, log_dir: str = "logs") -> logging.Logger:
    formatter = logging.Formatter("%(asctime)s-%(levelname)s-%(message)s")
    return _build_logger(name, formatter, log_dir=log_dir)
