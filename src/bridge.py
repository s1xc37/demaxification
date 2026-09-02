"""Headless-точка входа для контейнера: ни меню, ни input().

Логинится сохранённой сессией, вешает слушатель на заданные чаты и висит
вечно, переподключаясь после обрывов связи. Управление — через переменные
окружения, весь вывод — в stdout, то есть в `docker logs`.

    WATCH_CHATS=-78335043280278,389879533 BRIDGE_URL=http://tg:8000 python bridge.py
"""

import asyncio
import os
import signal
import sys

from pymax import ExtraConfig

import notifier
import tools
from auth import create_client, session_path

# Пауза перед переподключением. Единица по умолчанию у PyMax слишком
# агрессивна: если сервер оборвал за частые запросы, долбиться раз в секунду
# только усугубит.
RECONNECT_DELAY = float(os.getenv("RECONNECT_DELAY", "5"))

# Список чатов через запятую, либо "all" — слушать вообще всё.
WATCH_CHATS = os.getenv("WATCH_CHATS", "").strip()


class NoQrHere:
    """QR-провайдер, который громко отказывается вместо тихого зависания.

    В detached-контейнере показывать QR-код некому. Без этого клиент встал бы
    навсегда в ожидании скана и при этом выглядел бы совершенно живым.
    """

    async def show_qr(self, qr_url: str) -> None:
        raise RuntimeError(
            "MAX asks for QR authentication, but there is no terminal here. "
            "Log in on a machine with a terminal (python main.py -> 1), then "
            f"mount the session directory into the container ({session_path()})."
        )


def log(message: str) -> None:
    print(message, flush=True)


def parse_watch_chats() -> list[int] | None:
    """Разбирает WATCH_CHATS. None означает «слушать все чаты»."""
    if WATCH_CHATS.lower() in {"all", "*"}:
        return None

    ids = []
    for part in WATCH_CHATS.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.lstrip("-").isdigit():
            log(f"ERROR: WATCH_CHATS contains '{part}', which is not a chat id")
            sys.exit(2)
        ids.append(int(part))
    return ids


async def run() -> None:
    # Без сохранённой сессии в контейнере делать нечего: падаем сразу и с
    # понятным текстом, а не висим вечно, ожидая несуществующий терминал.
    if not session_path().exists():
        log(f"ERROR: no saved session at {session_path().resolve()}")
        log("Log in first where there is a terminal (python main.py -> 1),")
        log("then mount that directory into the container.")
        sys.exit(1)

    chats = parse_watch_chats()
    if chats is not None and not chats:
        log("ERROR: WATCH_CHATS is empty. Set chat ids separated by commas, or 'all'.")
        sys.exit(2)

    client = create_client(
        extra_config=ExtraConfig(reconnect=True, reconnect_delay=RECONNECT_DELAY),
        qr_provider=NoQrHere(),
    )

    tools.install_listener(client)
    if chats is None:
        tools.watch_all()
        log("watching: all chats")
    else:
        tools.watch(*chats)
        log(f"watching chats: {', '.join(str(c) for c in chats)}")

    target = f"{notifier.BASE_URL}{notifier.SEND_MESSAGE_PATH}" if notifier.BASE_URL else "(disabled)"
    log(f"forwarding to: {target}")
    log(f"session: {session_path().resolve()}")
    log(f"reconnect delay: {RECONNECT_DELAY}s")

    # start(), а не connect(): только он переподключается после обрыва сети.
    # На сервере обрыв заметить некому, и молча умерший мост — худший исход.
    task = asyncio.create_task(client.start())

    # docker stop шлёт SIGTERM и ждёт 10 секунд, потом убивает. Закрываемся сами.
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, task.cancel)

    log("bridge is up")
    try:
        await task
    except asyncio.CancelledError:
        log("shutting down")
    finally:
        await notifier.close()
        await client.close()


def main() -> None:
    # Без TTY поток вывода блочно буферизуется, и docker logs молчит до тех
    # пор, пока не наберётся 8 килобайт. Переводим в построчный режим.
    sys.stdout.reconfigure(line_buffering=True)
    try:
        asyncio.run(run())
    except Exception as e:
        log(f"FATAL: {type(e).__name__}: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
