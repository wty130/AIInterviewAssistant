import logging

from app.core.config import settings

LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"


def configure_logging() -> None:
    """Send application logs (logger names under "app.") to stderr next to uvicorn's own output."""
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    app_logger = logging.getLogger("app")
    app_logger.setLevel(settings.log_level.upper())
    if not app_logger.handlers:
        app_logger.addHandler(handler)
    # uvicorn configures its own loggers; keep application records from being printed twice.
    app_logger.propagate = False
