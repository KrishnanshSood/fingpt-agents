import logging

LOGGER_NAME = "fingpt_agents"


class ColorFormatter(logging.Formatter):
    COLORS = {
        "DEBUG": "\033[94m",
        "INFO": "\033[92m",
        "WARNING": "\033[93m",
        "ERROR": "\033[91m",
        "CRITICAL": "\033[95m",
    }
    RESET = "\033[0m"

    def format(self, record):
        color = self.COLORS.get(record.levelname, self.RESET)
        return f"{color}{super().format(record)}{self.RESET}"


# Package logger. Importing this module never touches the root logger;
# entrypoints call setup_logging() to attach a console handler.
logger = logging.getLogger(LOGGER_NAME)
logger.addHandler(logging.NullHandler())


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """Attach a colored console handler to the package logger (idempotent)."""
    if not any(getattr(h, "_fingpt", False) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(ColorFormatter("[%(levelname)s] %(message)s"))
        handler._fingpt = True
        logger.addHandler(handler)
    logger.setLevel(level)
    return logger
