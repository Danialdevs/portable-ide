import base64
import io
import json
import ssl
import subprocess
import sys
import threading
import urllib.request
from typing import Callable


def take_screenshot_to_bytes() -> bytes | None:
    """Cross-platform screenshot to PNG bytes."""
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except ImportError:
        pass

    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            import struct

            user32 = ctypes.windll.user32
            gdi32 = ctypes.windll.gdi32

            w = user32.GetSystemMetrics(0)
            h = user32.GetSystemMetrics(1)
            hdc_screen = user32.GetDC(0)
            hdc_mem = gdi32.CreateCompatibleDC(hdc_screen)
            hbmp = gdi32.CreateCompatibleBitmap(hdc_screen, w, h)
            gdi32.SelectObject(hdc_mem, hbmp)
            gdi32.BitBlt(hdc_mem, 0, 0, w, h, hdc_screen, 0, 0, 0x00CC0020)

            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [
                    ("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32),
                    ("biHeight", ctypes.c_int32), ("biPlanes", ctypes.c_uint16),
                    ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32),
                ]

            bi = BITMAPINFOHEADER()
            bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bi.biWidth = w
            bi.biHeight = -h
            bi.biPlanes = 1
            bi.biBitCount = 24
            bi.biCompression = 0
            bi.biSizeImage = w * h * 3

            pixels = ctypes.create_string_buffer(bi.biSizeImage)
            gdi32.GetDIBits(hdc_mem, hbmp, 0, h, pixels, ctypes.byref(bi), 0)

            gdi32.DeleteObject(hbmp)
            gdi32.DeleteDC(hdc_mem)
            user32.ReleaseDC(0, hdc_screen)

            row_size = (w * 3 + 3) & ~3
            import zlib

            def make_png(width, height, bgr_data, row_bytes):
                def chunk(ctype, data):
                    c = ctype + data
                    return len(data).to_bytes(4, "big") + c + zlib.crc32(c).to_bytes(4, "big")

                sig = b"\x89PNG\r\n\x1a\n"
                ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
                raw = bytearray()
                for y in range(height):
                    raw.append(0)
                    off = y * row_bytes
                    for x in range(width):
                        px = off + x * 3
                        raw.extend([bgr_data[px + 2], bgr_data[px + 1], bgr_data[px]])
                    pass
                compressed = zlib.compress(bytes(raw), 6)
                return sig + chunk(b"IHDR", ihdr) + chunk(b"IDAT", compressed) + chunk(b"IEND", b"")

            return make_png(w, h, pixels.raw, row_size)
        except Exception:
            return None

    if sys.platform == "darwin":
        try:
            import tempfile, os
            tmp = tempfile.mktemp(suffix=".png")
            subprocess.run(["screencapture", "-x", tmp], check=True, timeout=10)
            with open(tmp, "rb") as f:
                data = f.read()
            os.unlink(tmp)
            return data
        except Exception:
            return None

    return None


def screenshot_to_base64() -> str | None:
    data = take_screenshot_to_bytes()
    if data:
        return base64.b64encode(data).decode("ascii")
    return None


def ask_vision(
    base_url: str,
    api_key: str,
    model: str,
    image_b64: str,
    prompt: str,
    on_token: Callable[[str], None],
    on_done: Callable[[], None],
    on_error: Callable[[str], None],
) -> threading.Thread:
    def _run():
        url = base_url.rstrip("/") + "/chat/completions"
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{image_b64}",
                            "detail": "high",
                        },
                    },
                ],
            }
        ]
        body = json.dumps({
            "model": model,
            "messages": messages,
            "stream": True,
            "max_tokens": 4096,
        }).encode("utf-8")

        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        }, method="POST")

        ctx = ssl.create_default_context()
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=120) as resp:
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
