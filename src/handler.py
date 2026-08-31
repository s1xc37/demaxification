import tools

# имя функции в tools.py -> подпись в меню
available_tools = {
    'get_chats': 'List all chats (id + title)',
    'export_chat': 'Export chat history to file',
    'listen_chat': 'Listen to chat (live new messages)',
}


async def run_tool(tool: str, client):
    func = getattr(tools, tool, None)
    if func is None:
        print("Tool not found!")
        return None
    return await func(client)
