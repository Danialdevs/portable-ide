import json
import urllib.request
import urllib.error
import ssl
import threading
from typing import Callable


def stream_chat(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
    on_token: Callable[[str], None],
    on_done: Callable[[], None],
    on_error: Callable[[str], None],
) -> threading.Thread:
    def _run():
        url = base_url.rstrip("/") + "/chat/completions"
        body = json.dumps({
            "model": model,
            "messages": messages,
            "stream": True,
        }).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )

        ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=60) as resp:
                buf = b""
                while True:
                    chunk = resp.read(1)
                    if not chunk:
                        break
                    buf += chunk
                    if chunk == b"\n":
                        line = buf.decode("utf-8", errors="replace").strip()
                        buf = b""
                        if not line or not line.startswith("data:"):
                            continue
                        payload = line[5:].strip()
                        if payload == "[DONE]":
                            break
                        try:
                            obj = json.loads(payload)
                            delta = obj["choices"][0].get("delta", {})
                            content = delta.get("content", "")
                            if content:
                                on_token(content)
                        except (json.JSONDecodeError, KeyError, IndexError):
                            pass
            on_done()
        except Exception as e:
            on_error(str(e))

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return t


def chat_sync(
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict],
) -> str:
    url = base_url.rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": model,
        "messages": messages,
        "stream": False,
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )

    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, context=ctx, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        return data["choices"][0]["message"]["content"]
