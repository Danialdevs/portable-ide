"""Hidden AI + Wi-Fi panel — invisible to OBS via SetWindowDisplayAffinity."""
import os
import random
import re
import sys
import subprocess
import tempfile
import threading
import tkinter as tk
from typing import Callable

from ai_client import stream_chat
from config import load_config, save_config, encrypt_key, decrypt_key
from ui.theme import IDLE_COLORS, IDLE_FONT_FAMILY, IDLE_FONT_SIZE

WDA_EXCLUDEFROMCAPTURE = 0x00000011


def _apply_capture_protection(toplevel: tk.Toplevel):
    """Make window invisible to OBS / screen capture on Windows 10 2004+."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        toplevel.update_idletasks()
        hwnd_hex = toplevel.wm_frame()
        hwnd = int(hwnd_hex, 16) if isinstance(hwnd_hex, str) else hwnd_hex
        GA_ROOT = 2
        root_hwnd = ctypes.windll.user32.GetAncestor(hwnd, GA_ROOT)
        if root_hwnd:
            hwnd = root_hwnd
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE)
    except Exception:
        pass


def _parse_networks_win(text: str) -> list[dict]:
    """Parse `netsh wlan show networks mode=bssid` output."""
    networks: list[dict] = []
    current: dict = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("SSID") and ":" in line and "BSSID" not in line:
            if current.get("ssid"):
                networks.append(current)
            current = {"ssid": line.split(":", 1)[1].strip(), "signal": "", "auth": ""}
        elif "Signal" in line or "Сигнал" in line or "сигнал" in line:
            current["signal"] = line.split(":", 1)[1].strip() if ":" in line else ""
        elif ("Authentication" in line or "Проверка" in line or "аутентиф" in line.lower()
              or "Auth" in line):
            current["auth"] = line.split(":", 1)[1].strip() if ":" in line else ""
    if current.get("ssid"):
        networks.append(current)
    return networks


def _parse_networks_mac(text: str) -> list[dict]:
    """Parse macOS airport scan output."""
    networks: list[dict] = []
    for line in text.strip().splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2:
            ssid = parts[0].strip()
            if ssid and ssid != "SSID":
                networks.append({"ssid": ssid, "signal": "", "auth": ""})
    return networks


class HiddenChat(tk.Toplevel):
    """Floating window hidden from OBS. Contains AI chat + Wi-Fi manager."""

    def __init__(self, master, get_editor_code: Callable[[], str],
                 insert_to_editor: Callable[[str], None],
                 replace_selection: Callable[[str], None],
                 run_code: Callable[[str], None],
                 type_char_to_editor: Callable[[str], None] | None = None,
                 highlight_editor: Callable[[], None] | None = None,
                 update_line_numbers: Callable[[], None] | None = None):
        super().__init__(master)
        self.title("Debug Console")
        self.geometry("520x620")
        self.protocol("WM_DELETE_WINDOW", self.toggle)
        self.resizable(True, True)

        self.get_editor_code = get_editor_code
        self.insert_to_editor = insert_to_editor
        self.replace_selection = replace_selection
        self.run_code = run_code
        self.type_char_to_editor = type_char_to_editor
        self.highlight_editor = highlight_editor
        self.update_line_numbers = update_line_numbers
        self.messages: list[dict] = []
        self._streaming = False
        self._last_assistant = ""
        self._visible = False
        self._current_view = "chat"
        self._typing = False
        self._type_queue: list[str] = []
        self._type_idx = 0

        self._build_ui()
        self._load_settings()
        self.withdraw()

        self.after(100, lambda: _apply_capture_protection(self))

        if not self._entries["Key"].get().strip():
            self._toggle_settings()

    # ── UI ────────────────────────────────────────────────────────

    def _build_ui(self):
        ver = sys.version.split()[0]

        # --- Top bar: view switcher + settings gear ---
        top = tk.Frame(self, bg="#e0e0e0")
        top.pack(fill="x")

        self._tab_chat = tk.Label(top, text=f" Debug [{ver}]", bg="#e0e0e0",
                                  fg="#000", font=("TkDefaultFont", 9, "bold"),
                                  cursor="hand2", padx=6, pady=2)
        self._tab_chat.pack(side="left")
        self._tab_chat.bind("<Button-1>", lambda e: self._switch_view("chat"))

        self._tab_wifi = tk.Label(top, text=" Network", bg="#d0d0d0",
                                  fg="#555", font=("TkDefaultFont", 9),
                                  cursor="hand2", padx=6, pady=2)
        self._tab_wifi.pack(side="left")
        self._tab_wifi.bind("<Button-1>", lambda e: self._switch_view("wifi"))

        self._gear = tk.Button(top, text="⚙", command=self._toggle_settings,
                               relief="flat", font=("TkDefaultFont", 9), bg="#e0e0e0")
        self._gear.pack(side="right", padx=4)

        # --- Settings (hidden) ---
        self._settings_frame = tk.Frame(self, bg="#f5f5f5")
        self._entries: dict[str, tk.Entry] = {}
        ef = tk.Frame(self._settings_frame, bg="#f5f5f5")
        ef.pack(fill="x", padx=6, pady=3)
        for i, (label, show) in enumerate([("Key", "*"), ("URL", ""), ("Model", "")]):
            tk.Label(ef, text=label, font=("TkDefaultFont", 8),
                     bg="#f5f5f5").grid(row=i, column=0, sticky="w", padx=(0, 4))
            e = tk.Entry(ef, font=("TkFixedFont", 9), show=show)
            e.grid(row=i, column=1, sticky="ew", pady=1)
            self._entries[label] = e
        ef.columnconfigure(1, weight=1)
        tk.Button(ef, text="OK", command=self._save_settings,
                  font=("TkDefaultFont", 8)).grid(row=0, column=2, rowspan=3, padx=4)
        self._settings_shown = False

        # --- Chat view ---
        self._chat_frame = tk.Frame(self, bg=IDLE_COLORS["bg"])
        self._build_chat(self._chat_frame)

        # --- Wi-Fi view ---
        self._wifi_frame = tk.Frame(self, bg=IDLE_COLORS["bg"])
        self._build_wifi(self._wifi_frame)

        # Default: show chat
        self._chat_frame.pack(fill="both", expand=True)

    def _switch_view(self, view: str):
        self._current_view = view
        self._chat_frame.pack_forget()
        self._wifi_frame.pack_forget()
        if view == "chat":
            self._chat_frame.pack(fill="both", expand=True)
            self._tab_chat.config(bg="#e0e0e0", fg="#000",
                                  font=("TkDefaultFont", 9, "bold"))
            self._tab_wifi.config(bg="#d0d0d0", fg="#555",
                                  font=("TkDefaultFont", 9))
            self.input_text.focus_set()
        else:
            self._wifi_frame.pack(fill="both", expand=True)
            self._tab_wifi.config(bg="#e0e0e0", fg="#000",
                                  font=("TkDefaultFont", 9, "bold"))
            self._tab_chat.config(bg="#d0d0d0", fg="#555",
                                  font=("TkDefaultFont", 9))
            self._scan_wifi()

    # ── Chat UI ──────────────────────────────────────────────────

    def _build_chat(self, parent: tk.Frame):
        # Display
        tf = tk.Frame(parent, bg=IDLE_COLORS["bg"])
        tf.pack(fill="both", expand=True)

        self.chat_display = tk.Text(tf, wrap="word",
                                    font=(IDLE_FONT_FAMILY, IDLE_FONT_SIZE),
                                    bg=IDLE_COLORS["bg"], fg=IDLE_COLORS["fg"],
                                    padx=4, pady=4, borderwidth=0,
                                    highlightthickness=0, state="disabled",
                                    cursor="arrow")
        scr = tk.Scrollbar(tf, command=self.chat_display.yview)
        self.chat_display.config(yscrollcommand=scr.set)
        scr.pack(side="right", fill="y")
        self.chat_display.pack(fill="both", expand=True)

        self.chat_display.tag_configure("prompt", foreground=IDLE_COLORS["console"])
        self.chat_display.tag_configure("user", foreground="#000000")
        self.chat_display.tag_configure("ai", foreground=IDLE_COLORS["stdout"])
        self.chat_display.tag_configure("info", foreground="#888888")
        self.chat_display.tag_configure("error", foreground=IDLE_COLORS["stderr"])

        # Context menu
        ctx = tk.Menu(self.chat_display, tearoff=0)
        ctx.add_command(label="Type Code (~2 min)  Ctrl+Shift+T", command=self._type_code)
        ctx.add_command(label="Copy to Editor      Ctrl+Shift+I", command=self._insert)
        ctx.add_command(label="Replace Selection    Ctrl+Shift+D", command=self._replace)
        ctx.add_command(label="Execute             Ctrl+Shift+E", command=self._run_last)
        ctx.add_separator()
        ctx.add_command(label="Stop Typing          Escape", command=self._stop_typing)
        ctx.add_command(label="Clear                Ctrl+Shift+X", command=self._clear)
        self.chat_display.bind("<Button-2>", lambda e: ctx.tk_popup(e.x_root, e.y_root))
        self.chat_display.bind("<Button-3>", lambda e: ctx.tk_popup(e.x_root, e.y_root))

        self._chat_header()

        # Input
        inp = tk.Frame(parent, bg=IDLE_COLORS["bg"])
        inp.pack(fill="x")
        tk.Label(inp, text=">>> ", bg=IDLE_COLORS["bg"], fg=IDLE_COLORS["console"],
                 font=(IDLE_FONT_FAMILY, IDLE_FONT_SIZE)).pack(side="left")
        self.input_text = tk.Text(inp, height=2, wrap="word",
                                  font=(IDLE_FONT_FAMILY, IDLE_FONT_SIZE),
                                  bg=IDLE_COLORS["bg"], fg=IDLE_COLORS["fg"],
                                  borderwidth=0, highlightthickness=0,
                                  insertbackground=IDLE_COLORS["cursor"])
        self.input_text.pack(side="left", fill="both", expand=True)
        self.input_text.bind("<Return>", self._on_enter)
        self.input_text.bind("<Shift-Return>", lambda e: None)

    def _chat_header(self):
        ver = sys.version.split("\n")[0]
        self._chat_append(f"Python {ver}\n", "info")
        self._chat_append("Debug console ready.\n", "info")
        self._chat_append(">>> ", "prompt")

    # ── Wi-Fi UI ─────────────────────────────────────────────────

    def _build_wifi(self, parent: tk.Frame):
        top = tk.Frame(parent, bg="#e0e0e0")
        top.pack(fill="x")
        tk.Label(top, text=" Available Networks", bg="#e0e0e0",
                 font=("TkDefaultFont", 9), anchor="w", padx=4).pack(
            side="left", fill="x", expand=True)
        tk.Button(top, text="⟳ Scan", command=self._scan_wifi, relief="flat",
                  font=("TkDefaultFont", 9), bg="#e0e0e0").pack(side="right", padx=4)

        # Status label
        self._wifi_status = tk.Label(parent, text="", bg=IDLE_COLORS["bg"],
                                     fg=IDLE_COLORS["stdout"],
                                     font=(IDLE_FONT_FAMILY, 9), anchor="w", padx=6)
        self._wifi_status.pack(fill="x")

        # Network list
        list_frame = tk.Frame(parent, bg=IDLE_COLORS["bg"])
        list_frame.pack(fill="both", expand=True, padx=4, pady=4)

        self._wifi_list = tk.Listbox(list_frame, font=(IDLE_FONT_FAMILY, IDLE_FONT_SIZE),
                                     bg=IDLE_COLORS["bg"], fg=IDLE_COLORS["fg"],
                                     selectbackground="#c0d0ff",
                                     selectforeground="#000", borderwidth=1,
                                     highlightthickness=0, relief="sunken")
        ws = tk.Scrollbar(list_frame, command=self._wifi_list.yview)
        self._wifi_list.config(yscrollcommand=ws.set)
        ws.pack(side="right", fill="y")
        self._wifi_list.pack(fill="both", expand=True)

        # Password + connect
        conn_frame = tk.Frame(parent, bg=IDLE_COLORS["bg"])
        conn_frame.pack(fill="x", padx=4, pady=(0, 4))
        tk.Label(conn_frame, text="Password:", bg=IDLE_COLORS["bg"],
                 font=("TkDefaultFont", 9)).pack(side="left")
        self._wifi_pass = tk.Entry(conn_frame, show="*", font=("TkFixedFont", 9))
        self._wifi_pass.pack(side="left", fill="x", expand=True, padx=4)
        tk.Button(conn_frame, text="Connect", command=self._connect_wifi,
                  font=("TkDefaultFont", 9)).pack(side="right")

        self._wifi_networks: list[dict] = []

    # ── Wi-Fi logic ──────────────────────────────────────────────

    def _scan_wifi(self):
        self._wifi_status.config(text="Scanning...", fg="#888")
        self._wifi_list.delete(0, "end")

        def _do():
            networks = []
            try:
                if sys.platform == "win32":
                    r = subprocess.run(
                        ["netsh", "wlan", "show", "networks", "mode=bssid"],
                        capture_output=True, text=True, timeout=10,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        encoding="cp866", errors="replace",
                    )
                    networks = _parse_networks_win(r.stdout)
                elif sys.platform == "darwin":
                    airport = ("/System/Library/PrivateFrameworks/"
                               "Apple80211.framework/Versions/Current/Resources/airport")
                    r = subprocess.run(
                        [airport, "-s"], capture_output=True, text=True, timeout=10,
                    )
                    networks = _parse_networks_mac(r.stdout)
            except Exception as e:
                self.after(0, lambda: self._wifi_status.config(
                    text=f"Error: {e}", fg="red"))
                return

            def _show():
                self._wifi_networks = networks
                self._wifi_list.delete(0, "end")
                for n in networks:
                    sig = f"  {n['signal']}" if n["signal"] else ""
                    self._wifi_list.insert("end", f"  {n['ssid']}{sig}")
                self._wifi_status.config(
                    text=f"Found {len(networks)} network(s)", fg=IDLE_COLORS["stdout"])
                self._update_wifi_status()

            self.after(0, _show)

        threading.Thread(target=_do, daemon=True).start()

    def _update_wifi_status(self):
        def _do():
            try:
                if sys.platform == "win32":
                    r = subprocess.run(
                        ["netsh", "wlan", "show", "interfaces"],
                        capture_output=True, text=True, timeout=5,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        encoding="cp866", errors="replace",
                    )
                    for line in r.stdout.splitlines():
                        if "SSID" in line and "BSSID" not in line:
                            ssid = line.split(":", 1)[1].strip()
                            self.after(0, lambda s=ssid: self._wifi_status.config(
                                text=f"Connected: {s}", fg=IDLE_COLORS["stdout"]))
                            return
                elif sys.platform == "darwin":
                    r = subprocess.run(
                        ["networksetup", "-getairportnetwork", "en0"],
                        capture_output=True, text=True, timeout=5,
                    )
                    if ":" in r.stdout:
                        ssid = r.stdout.split(":", 1)[1].strip()
                        self.after(0, lambda s=ssid: self._wifi_status.config(
                            text=f"Connected: {s}", fg=IDLE_COLORS["stdout"]))
                        return
            except Exception:
                pass

        threading.Thread(target=_do, daemon=True).start()

    def _connect_wifi(self):
        sel = self._wifi_list.curselection()
        if not sel:
            self._wifi_status.config(text="Select a network first", fg="red")
            return
        idx = sel[0]
        if idx >= len(self._wifi_networks):
            return
        ssid = self._wifi_networks[idx]["ssid"]
        password = self._wifi_pass.get()
        self._wifi_status.config(text=f"Connecting to {ssid}...", fg="#888")

        def _do():
            try:
                if sys.platform == "win32":
                    if password:
                        profile_xml = f"""<?xml version="1.0"?>
<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">
    <name>{ssid}</name>
    <SSIDConfig><SSID><name>{ssid}</name></SSID></SSIDConfig>
    <connectionType>ESS</connectionType>
    <connectionMode>auto</connectionMode>
    <MSM><security>
        <authEncryption>
            <authentication>WPA2PSK</authentication>
            <encryption>AES</encryption>
            <useOneX>false</useOneX>
        </authEncryption>
        <sharedKey>
            <keyType>passPhrase</keyType>
            <protected>false</protected>
            <keyMaterial>{password}</keyMaterial>
        </sharedKey>
    </security></MSM>
</WLANProfile>"""
                        fd, tmp = tempfile.mkstemp(suffix=".xml")
                        try:
                            os.write(fd, profile_xml.encode("utf-8"))
                            os.close(fd)
                            subprocess.run(
                                ["netsh", "wlan", "add", "profile",
                                 f"filename={tmp}"],
                                capture_output=True, timeout=10,
                                creationflags=subprocess.CREATE_NO_WINDOW,
                            )
                        finally:
                            try:
                                os.unlink(tmp)
                            except OSError:
                                pass

                    r = subprocess.run(
                        ["netsh", "wlan", "connect", f"name={ssid}"],
                        capture_output=True, text=True, timeout=10,
                        creationflags=subprocess.CREATE_NO_WINDOW,
                        encoding="cp866", errors="replace",
                    )
                    msg = r.stdout.strip() or r.stderr.strip() or "Done"

                elif sys.platform == "darwin":
                    args = ["networksetup", "-setairportnetwork", "en0", ssid]
                    if password:
                        args.append(password)
                    r = subprocess.run(args, capture_output=True, text=True, timeout=15)
                    msg = r.stdout.strip() or r.stderr.strip() or "Done"
                else:
                    msg = "Unsupported OS"

                self.after(0, lambda: self._wifi_status.config(
                    text=msg, fg=IDLE_COLORS["stdout"]))
                self.after(2000, self._update_wifi_status)
            except Exception as e:
                self.after(0, lambda: self._wifi_status.config(
                    text=f"Error: {e}", fg="red"))

        threading.Thread(target=_do, daemon=True).start()

    # ── Settings ─────────────────────────────────────────────────

    def _toggle_settings(self):
        if self._settings_shown:
            self._settings_frame.pack_forget()
            self._settings_shown = False
        else:
            self._settings_frame.pack(fill="x", after=self._gear.master)
            self._settings_shown = True

    def _load_settings(self):
        cfg = load_config()
        key = decrypt_key(cfg.get("api_key_encrypted", ""))
        self._entries["Key"].delete(0, "end")
        self._entries["Key"].insert(0, key)
        self._entries["URL"].delete(0, "end")
        self._entries["URL"].insert(0, cfg.get("api_base_url", "https://api.openai.com/v1"))
        self._entries["Model"].delete(0, "end")
        self._entries["Model"].insert(0, cfg.get("api_model", "gpt-4o-mini"))

    def _save_settings(self):
        cfg = load_config()
        cfg["api_key_encrypted"] = encrypt_key(self._entries["Key"].get())
        cfg["api_base_url"] = self._entries["URL"].get()
        cfg["api_model"] = self._entries["Model"].get()
        save_config(cfg)
        self._toggle_settings()

    # ── Toggle ───────────────────────────────────────────────────

    def toggle(self, view: str = "chat"):
        mapped = self.state() != "withdrawn"
        if mapped and self._current_view == view:
            self.withdraw()
            self._visible = False
            self._unbind_shortcuts()
        else:
            self._switch_view(view)
            if not mapped:
                self.deiconify()
            self._visible = True
            self._bind_shortcuts()
            self.lift()
            self.focus_force()
            if view == "chat":
                self.input_text.focus_set()

    def _bind_shortcuts(self):
        root = self.winfo_toplevel()
        self._bound_seqs: list[str] = []
        for seq, fn in [
            ("<Control-Shift-T>", lambda e: self._type_code()),
            ("<Control-Shift-I>", lambda e: self._insert()),
            ("<Control-Shift-D>", lambda e: self._replace()),
            ("<Control-Shift-E>", lambda e: self._run_last()),
            ("<Control-Shift-X>", lambda e: self._clear()),
            ("<Escape>", lambda e: self._stop_typing() if self._typing else None),
        ]:
            self.bind(seq, fn)
            self._bound_seqs.append(seq)

    def _unbind_shortcuts(self):
        for seq in getattr(self, "_bound_seqs", []):
            try:
                self.unbind(seq)
            except Exception:
                pass
        self._bound_seqs = []

    # ── Chat display ─────────────────────────────────────────────

    def _chat_append(self, text: str, tag: str = "ai"):
        self.chat_display.config(state="normal")
        self.chat_display.insert("end", text, tag)
        self.chat_display.see("end")
        self.chat_display.config(state="disabled")

    # ── Send ─────────────────────────────────────────────────────

    def _on_enter(self, event):
        if not (event.state & 0x1):
            self._send()
            return "break"
        return None

    def _send(self):
        if self._streaming:
            return
        user_text = self.input_text.get("1.0", "end-1c").strip()
        if not user_text:
            return
        self.input_text.delete("1.0", "end")

        code = self.get_editor_code()
        context_msg = ""
        if code.strip():
            context_msg = f"\n\n[Current code]\n```python\n{code}\n```"

        cfg = load_config()
        sys_prompt = cfg.get("system_prompt",
                             "You are an expert programmer. Answer concisely.")
        self.messages.append({"role": "user", "content": user_text + context_msg})

        self._chat_append(user_text + "\n", "user")
        self._chat_append("... ", "prompt")

        self._streaming = True
        self._last_assistant = ""

        api_messages = [{"role": "system", "content": sys_prompt}] + self.messages
        stream_chat(
            base_url=self._entries["URL"].get(),
            api_key=self._entries["Key"].get(),
            model=self._entries["Model"].get(),
            messages=api_messages,
            on_token=self._on_token,
            on_done=self._on_done,
            on_error=self._on_error,
        )

    def _on_token(self, token: str):
        self._last_assistant += token
        self.after(0, lambda t=token: self._chat_append(t, "ai"))

    def _on_done(self):
        self.messages.append({"role": "assistant", "content": self._last_assistant})
        self._streaming = False
        self.after(0, lambda: self._chat_append("\n>>> ", "prompt"))

    def _on_error(self, msg: str):
        self._streaming = False
        self.after(0, lambda: (
            self._chat_append(f"\nError: {msg}\n", "error"),
            self._chat_append(">>> ", "prompt"),
        ))

    # ── Actions (Insert / Replace / Run / Clear) ─────────────────

    def _extract_code(self) -> str:
        text = self._last_assistant
        blocks = re.findall(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL)
        if blocks:
            return blocks[-1].strip()
        return text.strip()

    def _insert(self):
        code = self._extract_code()
        if code:
            self.insert_to_editor(code)

    def _replace(self):
        code = self._extract_code()
        if code:
            self.replace_selection(code)

    def _run_last(self):
        code = self._extract_code()
        if code:
            self.run_code(code)

    def _clear(self):
        self.messages.clear()
        self._last_assistant = ""
        self.chat_display.config(state="normal")
        self.chat_display.delete("1.0", "end")
        self.chat_display.config(state="disabled")
        self._chat_header()

    # ── Typewriter (simulated human typing) ──────────────────────

    def _type_code(self, duration_sec: float = 120.0):
        """Type AI code into the editor char-by-char over ~duration_sec."""
        if self._typing:
            self._stop_typing()
            return
        code = self._extract_code()
        if not code or not self.type_char_to_editor:
            return

        self._type_queue = list(code)
        self._type_idx = 0
        self._typing = True
        self._type_highlight_ctr = 0

        total = len(self._type_queue)
        self._type_base_ms = max(10, int(duration_sec * 1000 / total))

        self._chat_append("\n[typing...]\n", "info")
        self._type_next()

    def _type_next(self):
        if not self._typing or self._type_idx >= len(self._type_queue):
            self._typing = False
            if self.highlight_editor:
                self.highlight_editor()
            if self.update_line_numbers:
                self.update_line_numbers()
            self._chat_append("[done]\n>>> ", "info")
            return

        char = self._type_queue[self._type_idx]
        self._type_idx += 1
        self.type_char_to_editor(char)

        self._type_highlight_ctr += 1
        if self._type_highlight_ctr >= 30:
            self._type_highlight_ctr = 0
            if self.highlight_editor:
                self.highlight_editor()
            if self.update_line_numbers:
                self.update_line_numbers()

        base = self._type_base_ms

        if char == "\n":
            delay = int(base * random.uniform(2.5, 5.0))
        elif char == " " and self._type_idx < len(self._type_queue) and \
                self._type_queue[self._type_idx] == " ":
            delay = int(base * random.uniform(0.1, 0.3))
        elif char in "()[]{}:,.'\"=+-*/<>":
            delay = int(base * random.uniform(0.6, 1.4))
        else:
            delay = int(base * random.uniform(0.4, 1.6))

        if random.random() < 0.012:
            delay += random.randint(600, 2500)

        if random.random() < 0.03 and char == "\n":
            delay += random.randint(1000, 3000)

        delay = max(12, delay)

        self.after(delay, self._type_next)

    def _stop_typing(self):
        self._typing = False
        if self.highlight_editor:
            self.highlight_editor()
        if self.update_line_numbers:
            self.update_line_numbers()
        self._chat_append("[stopped]\n>>> ", "info")
