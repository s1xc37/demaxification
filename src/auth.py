from pymax import WebClient


def create_client() -> WebClient:
    client = WebClient(work_dir="cache", session_name="web.db")
    return client
