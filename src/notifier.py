import os

import aiohttp
from pydantic import BaseModel

# Адрес сервиса, который принимает уведомления (ТГ-часть).
# Меняется без правки кода:  BRIDGE_URL=http://1.2.3.4:8080 python main.py
# Пустое значение полностью выключает отправку — удобно, пока сервиса нет.
BASE_URL = os.getenv("BRIDGE_URL", "http://localhost:8000")
SEND_MESSAGE_PATH = "/send-message"
TIMEOUT = 5


class NotificationModel(BaseModel):
    """Ровно та модель, которую ждёт принимающая сторона."""

    title: str
    message: str
    tag: str | None = None


# одна сессия на весь процесс: TCP-соединение переиспользуется,
# а не поднимается заново на каждое сообщение
_session: aiohttp.ClientSession | None = None


async def _get_session() -> aiohttp.ClientSession:
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT))
    return _session


async def send_notification(notification: NotificationModel) -> bool:
    """Шлёт POST на {BASE_URL}/send-message. Никогда не бросает исключений."""
    if not BASE_URL:
        return False

    url = BASE_URL.rstrip("/") + SEND_MESSAGE_PATH
    try:
        session = await _get_session()
        async with session.post(url, json=notification.model_dump()) as response:
            if response.status >= 400:
                body = (await response.text())[:200]
                print(f"  [notify] {response.status} from {url}: {body}")
                return False
            return True
    except Exception as e:
        # слушатель не должен падать из-за того, что принимающий сервис лежит
        print(f"  [notify] failed: {type(e).__name__}: {e}")
        return False


async def close() -> None:
    """Закрывает HTTP-сессию при выходе из программы."""
    global _session
    if _session is not None and not _session.closed:
        await _session.close()
    _session = None
