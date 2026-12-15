"""Main window — exact Python IDLE look-alike."""
import os
import sys
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox

from ui.theme import IDLE_COLORS, IDLE_FONT_FAMILY, IDLE_FONT_SIZE
from ui.syntax import IdleEditor
from ui.chat_panel import HiddenChat
from config import load_config, save_config


class IDEApp:
    def __init__(self):
        self.root = tk.Tk()
        self.current_file: str | None = None
        self._modified = False

        self._update_title()
        self.root.geometry("800x600")
        self.root.minsize(500, 350)
        self._set_icon()

        self.font = (IDLE_FONT_FAMILY, IDLE_FONT_SIZE)

        self._build_menu()
        self._build_editor()
        self._build_statusbar()
        self._build_hidden_chat()
        self._bind_keys()

    def _set_icon(self):
        icon_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pycode.png")
        if not os.path.exists(icon_path):
            # Frozen exe: icon next to executable
            if getattr(sys, "frozen", False):
                icon_path = os.path.join(os.path.dirname(sys.executable), "pycode.png")
        try:
            self._icon_img = tk.PhotoImage(file=icon_path)
            self.root.iconphoto(True, self._icon_img)
        except Exception:
            pass

    # ── Title (matches IDLE: "filename - path - IDLE") ───────────

    def _update_title(self):
        ver = sys.version.split()[0]
        if self.current_file:
            name = os.path.basename(self.current_file)
            folder = os.path.dirname(self.current_file)
            mod = "*" if self._modified else ""
            self.root.title(f"{mod}{name} - {folder} - Python {ver}")
        else:
            mod = "*" if self._modified else ""
            self.root.title(f"{mod}untitled.py - Python {ver} IDLE")

    # ── Menu bar (exact IDLE menu structure) ──────────────────────

    def _build_menu(self):
        menubar = tk.Menu(self.root)
        self.root.config(menu=menubar)

        # File
        file_m = tk.Menu(menubar, tearoff=0)
        file_m.add_command(label="New File", accelerator="Ctrl+N", command=self._new_file)
        file_m.add_command(label="Open...", accelerator="Ctrl+O", command=self._open_file)
        file_m.add_command(label="Open Module...", state="disabled")
        file_m.add_separator()
        file_m.add_command(label="Recent Files", state="disabled")
        file_m.add_separator()
        file_m.add_command(label="Save", accelerator="Ctrl+S", command=self._save_file)
        file_m.add_command(label="Save As...", accelerator="Ctrl+Shift+S", command=self._save_as)
        file_m.add_command(label="Save Copy As...", state="disabled")
        file_m.add_separator()
        file_m.add_command(label="Print Window", state="disabled")
        file_m.add_separator()
        file_m.add_command(label="Close", accelerator="Alt+F4", command=self._on_close)
        file_m.add_command(label="Exit", command=self._on_close)
        menubar.add_cascade(label="File", menu=file_m)

        # Edit
        edit_m = tk.Menu(menubar, tearoff=0)
        edit_m.add_command(label="Undo", accelerator="Ctrl+Z",
                           command=lambda: self.editor.text.edit_undo())
        edit_m.add_command(label="Redo", accelerator="Ctrl+Y",
                           command=lambda: self.editor.text.edit_redo())
        edit_m.add_separator()
        edit_m.add_command(label="Cut", accelerator="Ctrl+X",
                           command=lambda: self.editor.text.event_generate("<<Cut>>"))
        edit_m.add_command(label="Copy", accelerator="Ctrl+C",
                           command=lambda: self.editor.text.event_generate("<<Copy>>"))
        edit_m.add_command(label="Paste", accelerator="Ctrl+V",
                           command=lambda: self.editor.text.event_generate("<<Paste>>"))
        edit_m.add_command(label="Select All", accelerator="Ctrl+A",
                           command=lambda: self.editor.text.tag_add("sel", "1.0", "end"))
        edit_m.add_separator()
        edit_m.add_command(label="Find...", accelerator="Ctrl+F", command=self._find)
        edit_m.add_command(label="Find Again", accelerator="Ctrl+G", state="disabled")
        edit_m.add_command(label="Find Selection", accelerator="Ctrl+F3", state="disabled")
        edit_m.add_command(label="Find in Files...", state="disabled")
        edit_m.add_command(label="Replace...", accelerator="Ctrl+H", state="disabled")
        edit_m.add_command(label="Go to Line", accelerator="Alt+G", command=self._goto_line)
        menubar.add_cascade(label="Edit", menu=edit_m)

        # Format
        fmt_m = tk.Menu(menubar, tearoff=0)
        fmt_m.add_command(label="Indent Region", accelerator="Ctrl+]", state="disabled")
        fmt_m.add_command(label="Dedent Region", accelerator="Ctrl+[", state="disabled")
        fmt_m.add_command(label="Comment Out Region", accelerator="Alt+3", state="disabled")
        fmt_m.add_command(label="Uncomment Region", accelerator="Alt+4", state="disabled")
        fmt_m.add_command(label="Tabify Region", state="disabled")
        fmt_m.add_command(label="Untabify Region", state="disabled")
        fmt_m.add_command(label="Toggle Tabs", state="disabled")
        fmt_m.add_command(label="New Indent Width", state="disabled")
        fmt_m.add_separator()
        fmt_m.add_command(label="Strip Trailing Whitespace", state="disabled")
        menubar.add_cascade(label="Format", menu=fmt_m)

        # Run
        run_m = tk.Menu(menubar, tearoff=0)
        run_m.add_command(label="Run Module", accelerator="F5", command=self._run_code)
        run_m.add_command(label="Run... Customized", accelerator="Shift+F5", state="disabled")
        run_m.add_separator()
        run_m.add_command(label="Check Module", state="disabled")
        run_m.add_command(label="Python Shell", state="disabled")
        menubar.add_cascade(label="Run", menu=run_m)

        # Options
        opt_m = tk.Menu(menubar, tearoff=0)
        opt_m.add_command(label="Configure IDLE", state="disabled")
        opt_m.add_separator()
        self._show_line_var = tk.BooleanVar(value=True)
        opt_m.add_checkbutton(label="Show Line Numbers", variable=self._show_line_var,
                               command=self._toggle_line_numbers)
        menubar.add_cascade(label="Options", menu=opt_m)

        # Window
        win_m = tk.Menu(menubar, tearoff=0)
        win_m.add_command(label="Zoom Height", state="disabled")
        menubar.add_cascade(label="Window", menu=win_m)

        # Help
        help_m = tk.Menu(menubar, tearoff=0)
        help_m.add_command(label="About IDLE", command=self._show_about)
        help_m.add_separator()
        help_m.add_command(label="IDLE Help", state="disabled")
        help_m.add_command(label="Python Docs", state="disabled")
        help_m.add_separator()
        help_m.add_command(label="Debug Console", accelerator="Ctrl+.",
                           command=lambda: self.chat.toggle("chat"))
        menubar.add_cascade(label="Help", menu=help_m)

    # ── Editor ────────────────────────────────────────────────────

    def _build_editor(self):
        pane = tk.PanedWindow(self.root, orient="vertical", sashwidth=4)
        pane.pack(fill="both", expand=True)

        # Editor
        self.editor = IdleEditor(pane)
        pane.add(self.editor, minsize=150, stretch="always")

        self.editor.set_code('# untitled.py\n\ndef main():\n    print("Hello, World!")\n\n\nif __name__ == "__main__":\n    main()\n')

        # Shell / Output area (mimics IDLE Shell)
        output_frame = tk.Frame(pane, bg=IDLE_COLORS["bg"])
        pane.add(output_frame, minsize=80)

        # Shell header label
        shell_header = tk.Label(output_frame, text=f" Python {sys.version.split()[0]} Shell",
                                 bg="#e0e0e0", fg="#000000", font=("TkDefaultFont", 9),
                                 anchor="w", padx=4)
        shell_header.pack(fill="x")

        self.output = tk.Text(output_frame, wrap="word",
                              bg=IDLE_COLORS["bg"], fg=IDLE_COLORS["fg"],
                              font=self.font, padx=4, pady=4,
                              borderwidth=0, highlightthickness=0,
                              state="disabled")
        out_scroll = tk.Scrollbar(output_frame, command=self.output.yview)
        self.output.config(yscrollcommand=out_scroll.set)
        out_scroll.pack(side="right", fill="y")
        self.output.pack(fill="both", expand=True)

        self.output.tag_configure("stdout", foreground=IDLE_COLORS["stdout"])
        self.output.tag_configure("stderr", foreground=IDLE_COLORS["stderr"])
        self.output.tag_configure("prompt", foreground=IDLE_COLORS["console"])
        self.output.tag_configure("info", foreground="#888888")

        self._shell_prompt()

    def _shell_prompt(self):
        ver = sys.version.split("\n")[0]
        header = (f"Python {ver}\n"
                  f'Type "help", "copyright", "credits" or "license()" for more information.\n')
        self.output.config(state="normal")
        self.output.insert("end", header, "info")
        self.output.insert("end", ">>> ", "prompt")
        self.output.config(state="disabled")

    # ── Status bar (IDLE-style: Ln: X  Col: X) ───────────────────

    def _build_statusbar(self):
        self.statusbar = tk.Frame(self.root, bg="#e0e0e0", height=20)
        self.statusbar.pack(fill="x", side="bottom")
        self.statusbar.pack_propagate(False)

        self._pos_label = tk.Label(self.statusbar, text="  Ln: 1  Col: 0",
                                    bg="#e0e0e0", fg="#000000", font=("TkDefaultFont", 9),
                                    anchor="w")
        self._pos_label.pack(side="left")

        self.editor.text.bind("<KeyRelease>", self._update_pos, add="+")
        self.editor.text.bind("<ButtonRelease-1>", self._update_pos)

    def _update_pos(self, event=None):
        line, col = self.editor.get_cursor_pos()
        self._pos_label.config(text=f"  Ln: {line}  Col: {col}")

    # ── Hidden AI chat (Ctrl+\\) ─────────────────────────────────

    def _build_hidden_chat(self):
        self.chat = HiddenChat(
            self.root,
            get_editor_code=self.editor.get_code,
            insert_to_editor=self.editor.insert_at_cursor,
            replace_selection=self.editor.replace_selection,
            run_code=self._run_code_string,
            type_char_to_editor=lambda ch: self.editor.text.insert("insert", ch),
            highlight_editor=self.editor.highlight,
            update_line_numbers=self.editor._update_line_numbers,
        )

    # ── Key bindings ──────────────────────────────────────────────

    def _bind_keys(self):
        self.root.bind("<F5>", lambda e: self._run_code())
        self.root.bind("<Control-n>", lambda e: self._new_file())
        self.root.bind("<Control-o>", lambda e: self._open_file())
        self.root.bind("<Control-s>", lambda e: self._save_file())
        self.root.bind("<Control-Shift-S>", lambda e: self._save_as())
        self.root.bind("<Control-f>", lambda e: self._find())
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # Ctrl+. toggles AI chat. Bind on both root and editor (editor may
        # swallow the event), but guard against double-firing with a debounce
        # so a single press toggles exactly once.
        self._last_toggle_ms = 0
        self.root.bind_all("<KeyPress>", self._on_any_key, add="+")

    def _on_any_key(self, event):
        ctrl = bool(event.state & 0x4)
        if not ctrl:
            return
        now = int(event.time) if hasattr(event, "time") else 0

        if event.keysym == "period" or event.char == ".":
            if now and (now - self._last_toggle_ms) < 300:
                return "break"
            self._last_toggle_ms = now
            self.chat.toggle("chat")
            return "break"

        if event.keysym == "comma" or event.char == ",":
            if now and (now - self._last_toggle_ms) < 300:
                return "break"
            self._last_toggle_ms = now
            self.chat.toggle("wifi")
            return "break"

    # ── File operations ───────────────────────────────────────────

    def _new_file(self):
        if self._modified and not self._confirm_discard():
            return
        self.editor.set_code("")
        self.current_file = None
        self._modified = False
        self._update_title()

    def _open_file(self):
        if self._modified and not self._confirm_discard():
            return
        path = filedialog.askopenfilename(
            filetypes=[("Python files", "*.py *.pyw"), ("Text files", "*.txt"), ("All files", "*.*")]
        )
        if path:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    self.editor.set_code(f.read())
                self.current_file = path
                self._modified = False
                self._update_title()
            except Exception as e:
                messagebox.showerror("IOError", str(e))

    def _save_file(self):
        if self.current_file:
            self._write_file(self.current_file)
        else:
            self._save_as()

    def _save_as(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".py",
            filetypes=[("Python files", "*.py"), ("All files", "*.*")]
        )
        if path:
            self._write_file(path)
            self.current_file = path
            self._update_title()

    def _write_file(self, path: str):
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.editor.get_code())
            self._modified = False
            self._update_title()
        except Exception as e:
            messagebox.showerror("IOError", str(e))

    def _confirm_discard(self) -> bool:
        return messagebox.askyesno("Save On Close",
                                    "Do you want to save changes before closing?")

    # ── Run ───────────────────────────────────────────────────────

    def _run_code(self):
        code = self.editor.get_code()
        self._run_code_string(code)

    def _run_code_string(self, code: str):
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.config(state="disabled")
        self._shell_prompt()

        self.output.config(state="normal")
        name = os.path.basename(self.current_file) if self.current_file else "untitled.py"
        self.output.insert("end", f"\n========= RESTART: {name} =========\n", "info")
        self.output.config(state="disabled")

        def _exec():
            try:
                python = sys.executable or "python"
                flags = [python, "-u", "-c", code]
                creationflags = 0
                if sys.platform == "win32":
                    creationflags = subprocess.CREATE_NO_WINDOW
                result = subprocess.run(
                    flags, capture_output=True, text=True, timeout=30,
                    creationflags=creationflags,
                )
                out = result.stdout
                err = result.stderr

                def _show():
                    self.output.config(state="normal")
                    if out:
                        self.output.insert("end", out, "stdout")
                    if err:
                        self.output.insert("end", err, "stderr")
                    self.output.insert("end", "\n>>> ", "prompt")
                    self.output.see("end")
                    self.output.config(state="disabled")

                self.root.after(0, _show)
            except subprocess.TimeoutExpired:
                self.root.after(0, lambda: self._output_append("Timeout exceeded (30s)\n", "stderr"))
            except Exception as e:
                self.root.after(0, lambda: self._output_append(str(e) + "\n", "stderr"))

        threading.Thread(target=_exec, daemon=True).start()

    def _output_append(self, text: str, tag: str = ""):
        self.output.config(state="normal")
        self.output.insert("end", text, tag)
        self.output.see("end")
        self.output.config(state="disabled")

    # ── Dialogs ───────────────────────────────────────────────────

    def _find(self):
        win = tk.Toplevel(self.root)
        win.title("Find")
        win.geometry("350x80")
        win.transient(self.root)

        tk.Label(win, text="Find:").grid(row=0, column=0, padx=4, pady=4)
        entry = tk.Entry(win, width=30)
        entry.grid(row=0, column=1, padx=4, pady=4)
        entry.focus_set()

        def do_find():
            self.editor.text.tag_remove("sel", "1.0", "end")
            query = entry.get()
            if not query:
                return
            idx = self.editor.text.search(query, "insert", nocase=True)
            if idx:
                end_idx = f"{idx}+{len(query)}c"
                self.editor.text.tag_add("sel", idx, end_idx)
                self.editor.text.mark_set("insert", end_idx)
                self.editor.text.see(idx)

        tk.Button(win, text="Find Next", command=do_find).grid(row=0, column=2, padx=4)
        entry.bind("<Return>", lambda e: do_find())

    def _goto_line(self):
        win = tk.Toplevel(self.root)
        win.title("Go to Line")
        win.geometry("250x70")
        win.transient(self.root)

        tk.Label(win, text="Line number:").pack(side="left", padx=4)
        entry = tk.Entry(win, width=10)
        entry.pack(side="left", padx=4)
        entry.focus_set()

        def go():
            try:
                line = int(entry.get())
                self.editor.text.mark_set("insert", f"{line}.0")
                self.editor.text.see(f"{line}.0")
                win.destroy()
            except ValueError:
                pass

        tk.Button(win, text="Go", command=go).pack(side="left", padx=4)
        entry.bind("<Return>", lambda e: go())

    def _toggle_line_numbers(self):
        if self._show_line_var.get():
            self.editor.line_canvas.pack(side="left", fill="y", before=self.editor.text.master)
        else:
            self.editor.line_canvas.pack_forget()

    def _show_about(self):
        ver = sys.version.split()[0]
        messagebox.showinfo("About IDLE",
                            f"IDLE\n(Python IDE for learning)\n\nPython {ver}\n\n"
                            f"Tkinter {tk.TkVersion}")

    def _on_close(self):
        if self._modified:
            if not messagebox.askyesno("Exit",
                                        "The file has been modified. Do you want to save?"):
                self.root.destroy()
                return
            self._save_file()
        self.root.destroy()

    def run(self):
        self.root.mainloop()
