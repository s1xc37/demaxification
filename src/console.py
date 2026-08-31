import asyncio


async def ask(prompt: str = "") -> str:
    """Читает строку из консоли, не блокируя asyncio event loop.

    Обычный input() заморозил бы весь loop, и фоновые задачи клиента
    (чтение вебсокета, ping) встали бы на время ввода.
    """
    return (await asyncio.to_thread(input, prompt)).strip()
