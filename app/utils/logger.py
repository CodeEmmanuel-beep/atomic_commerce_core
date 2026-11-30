import logging
from logging.handlers import RotatingFileHandler
import os


def get_logger(name: str):
    os.makedirs("logs", exist_ok=True)
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        logger.propagate = False
        formatter = logging.Formatter("%(asctime)s-%(levelname)s-%(message)s")
        handler = RotatingFileHandler(
            f"/logs/{name}.log", maxBytes=5 * 1024 * 1024, backupCount=3
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
        streams = logging.StreamHandler()
        streams.setFormatter(formatter)
        logger.addHandler(streams)
    return logger
