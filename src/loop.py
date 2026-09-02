import asyncio

from auth import create_client
from handler import available_tools, run_tool
import notifier

TOOL_NAMES = list(available_tools)
MENU = "1 - Auth via Web\n2 - Exit\n" + "".join(
    f"{i + 3} - {title}\n" for i, title in enumerate(available_tools.values())
)


async def ask(prompt: str) -> str:
    # input() блокирует поток целиком, поэтому читаем в отдельном треде:
    # иначе фоновые задачи клиента (ws-reader, ping) замирают на время ввода
    return (await asyncio.to_thread(input, prompt)).strip()


async def start_loop():
    client = None
    try:
        while True:
            raw = await ask(MENU)
            if not raw.isdigit():
                print("Enter a number from the menu!")
                continue
            action = int(raw)

            if action == 2:
                break

            if action == 1:
                if client is not None and client.is_connected:
                    print("Already connected!")
                    continue
                client = create_client()
                try:
                    # connect() логинится и возвращает управление, держа соединение открытым.
                    # start() слушает события до закрытия соединения и никогда не вернётся в меню
                    await client.connect()
                except Exception as e:
                    print(f"Auth failed: {e}")
                    client = None
                    continue
                print("Connected!")
                continue

            index = action - 3
            if not 0 <= index < len(available_tools):
                print("Unknown action!")
                continue
            if client is None or not client.is_connected:
                print("Auth first (1)!")
                continue

            print(await run_tool(TOOL_NAMES[index], client))
    finally:
        await notifier.close()
        if client is not None:
            await client.close()
    print("Bye!")
