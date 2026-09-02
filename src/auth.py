import os
from pathlib import Path

from pymax import WebClient

# Где лежит файл сессии. В контейнере этот каталог обязан быть на volume:
# без него любой перезапуск стирает сессию и требует заново сканировать QR.
WORK_DIR = os.getenv("MAX_WORK_DIR", "cache")
SESSION_NAME = os.getenv("MAX_SESSION", "web.db")


def session_path() -> Path:
    return Path(WORK_DIR) / SESSION_NAME


def create_client(extra_config=None, qr_provider=None) -> WebClient:
    return WebClient(
        work_dir=WORK_DIR,
        session_name=SESSION_NAME,
        extra_config=extra_config,
        qr_provider=qr_provider,
    )
