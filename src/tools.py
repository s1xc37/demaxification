from datetime import datetime
from pathlib import Path

from pymax import WebClient

from console import ask
from notifier import NotificationModel, send_notification

# сколько сообщений тянуть за один запрос истории
BATCH = 100

# чаты, за которыми прямо сейчас следит слушатель
_watched: set[int] = set()
# True = слушать вообще все чаты (headless-режим моста)
WATCH_ALL = False
# id() клиентов, на которые обработчик новых сообщений уже повешен
_listening: set[int] = set()
# кеш "id пользователя -> имя", чтобы не дёргать сервер на каждое сообщение
_names: dict[int, str] = {}


# ---------------------------------------------------------------- helpers

def _fmt_time(ms) -> str:
    """Unix time в миллисекундах -> читаемая дата."""
    if not ms:
        return "????-??-?? ??:??:??"
    return datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M:%S")


def _user_title(user) -> str:
    for name in user.names or []:
        title = name.name or " ".join(filter(None, (name.first_name, name.last_name)))
        if title:
            return title
    return f"id{user.id}"


async def _name_of(client: WebClient, user_id) -> str:
    """Имя пользователя по id, с кешем."""
    if user_id is None:
        return "system"
    if user_id not in _names:
        try:
            user = await client.get_user(user_id)
        except Exception:
            user = None
        _names[user_id] = _user_title(user) if user else f"id{user_id}"
    return _names[user_id]


async def _chat_title(client: WebClient, chat) -> str:
    if chat.title:
        return chat.title
    # у диалогов названия нет — показываем имя собеседника
    me = client.me.contact.id if client.me else None
    peers = [uid for uid in (chat.participants or {}) if uid != me]
    if peers:
        return await _name_of(client, peers[0])
    return "(no title)"


def _enum_value(value) -> str:
    return str(getattr(value, "value", value) or "?")


def _message_text(message) -> str:
    """Текст сообщения; для медиа подставляет пометку о вложениях."""
    text = message.text or ""
    if message.attaches:
        kinds = ", ".join(_enum_value(getattr(a, "type", None)) for a in message.attaches)
        text = f"{text} [attachments: {kinds}]".strip()
    return text or "[empty message]"


async def _ask_chat_id() -> int | None:
    raw = await ask("Chat id: ")
    if not raw.lstrip("-").isdigit():
        print("Chat id must be a number!")
        return None
    return int(raw)


def _free_path(name: str) -> Path:
    """messages_1_2026-08-31.txt -> ..._2.txt, если файл уже есть."""
    path = Path(name)
    counter = 2
    while path.exists():
        path = Path(f"{Path(name).stem}_{counter}{Path(name).suffix}")
        counter += 1
    return path


# ------------------------------------------------------------------ tools

async def get_chats(client: WebClient) -> None:
    """1. Показывает все доступные чаты: id и название."""
    found = {chat.id: chat for chat in (client.chats or [])}

    # login/sync отдаёт не всё — дочитываем постранично, маркер это время в мс
    marker = None
    while True:
        try:
            batch = await client.fetch_chats(marker=marker)
        except Exception as e:
            print(f"fetch_chats failed: {e}")
            break
        if not batch:
            break
        is_new = any(chat.id not in found for chat in batch)
        found.update({chat.id: chat for chat in batch})
        times = [chat.last_event_time for chat in batch if chat.last_event_time]
        if not is_new or not times:
            break
        marker = min(times)

    if not found:
        print("No chats found.")
        return

    chats = sorted(found.values(), key=lambda c: c.last_event_time or 0, reverse=True)
    print()
    print(f"{'ID':>20}  {'TYPE':<8}  TITLE")
    for chat in chats:
        print(f"{chat.id:>20}  {_enum_value(chat.type):<8}  {await _chat_title(client, chat)}")
    print(f"\nTotal: {len(chats)}\n")


async def export_chat(client: WebClient) -> None:
    """2. Выгружает всю историю выбранного чата в файл."""
    chat_id = await _ask_chat_id()
    if chat_id is None:
        return

    messages: dict[int, object] = {}
    from_time = None  # None = "от текущего момента"
    while True:
        try:
            batch = await client.fetch_history(
                chat_id=chat_id,
                backward=BATCH,
                from_time=from_time,
            )
        except Exception as e:
            print(f"fetch_history failed: {e}")
            return
        if not batch:
            break

        is_new = any(m.id not in messages for m in batch)
        messages.update({m.id: m for m in batch})
        print(f"  loaded {len(messages)}...")

        oldest = min(m.time for m in batch)
        # ничего нового или упёрлись в начало истории — выходим
        if not is_new or (from_time is not None and oldest >= from_time):
            break
        from_time = oldest

    if not messages:
        print("Chat is empty or not accessible.")
        return

    ordered = sorted(messages.values(), key=lambda m: m.time)
    lines = []
    for m in ordered:
        who = await _name_of(client, m.sender)
        lines.append(f"[{_fmt_time(m.time)}] {who} (id{m.sender}): {_message_text(m)}")

    path = _free_path(f"messages_{chat_id}_{datetime.now().strftime('%Y-%m-%d')}.txt")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved {len(ordered)} messages -> {path.resolve()}")


def watch(*chat_ids: int) -> None:
    """Добавляет чаты в список прослушиваемых."""
    _watched.update(chat_ids)


def watch_all() -> None:
    """Слушать все чаты подряд, без явного списка."""
    global WATCH_ALL
    WATCH_ALL = True


def install_listener(client: WebClient) -> None:
    """Вешает обработчик новых сообщений — ровно один раз на клиента."""
    if id(client) in _listening:
        return
    _listening.add(id(client))

    @client.on_message()
    async def _print_new_message(message, current_client):
        if not WATCH_ALL and message.chat_id not in _watched:
            return

        who = await _name_of(current_client, message.sender)
        text = _message_text(message)
        print(f"\n[{_fmt_time(message.time)}] {who}: {text}")

        await send_notification(
            NotificationModel(
                title=who,                     # кто написал
                message=text,                  # что написал
                tag=str(message.chat_id),      # из какого чата — по нему ТГ-часть роутит
            )
        )


async def listen_chat(client: WebClient) -> None:
    """3. Печатает новые сообщения чата по мере их прихода."""
    chat_id = await _ask_chat_id()
    if chat_id is None:
        return

    install_listener(client)
    _watched.add(chat_id)
    print(f"Listening chat {chat_id}. Press Enter to stop.")
    try:
        await ask()
    finally:
        _watched.discard(chat_id)
    print("Stopped listening.")
