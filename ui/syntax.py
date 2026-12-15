import keyword
import builtins
import re
import tkinter as tk
from ui.theme import IDLE_COLORS, IDLE_FONT_FAMILY, IDLE_FONT_SIZE

KW_PATTERN = r"\b(" + "|".join(re.escape(k) for k in keyword.kwlist) + r")\b"
BUILTIN_PATTERN = r"\b(" + "|".join(re.escape(b) for b in dir(builtins) if not b.startswith("_")) + r")\b"

PATTERNS: list[tuple[str, str]] = [
    ("comment", r"#[^\n]*"),
    ("string", r'"""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''),
    ("definition", r"(?<=\bdef\s)\w+|(?<=\bclass\s)\w+"),
    ("keyword", KW_PATTERN),
    ("builtin", BUILTIN_PATTERN),
]


class IdleEditor(tk.Frame):
    """Editor widget mimicking IDLE's look exactly."""

    def __init__(self, master, **kw):
        super().__init__(master, bg=IDLE_COLORS["bg"], **kw)

        self.font = (IDLE_FONT_FAMILY, IDLE_FONT_SIZE)

        # Line numbers (IDLE shows them when enabled in Options)
        self.line_canvas = tk.Canvas(self, width=40, bg="#e0e0e0", highlightthickness=0, bd=0)
        self.line_canvas.pack(side="left", fill="y")

        self.text = tk.Text(
            self, wrap="none", undo=True,
            bg=IDLE_COLORS["bg"], fg=IDLE_COLORS["fg"],
            insertbackground=IDLE_COLORS["cursor"],
            selectbackground=IDLE_COLORS["select_bg"],
            selectforeground=IDLE_COLORS["select_fg"],
            font=self.font,
            padx=4, pady=4,
            borderwidth=0, highlightthickness=0,
            tabs="4c",
        )

        vscroll = tk.Scrollbar(self, command=self._on_yscroll)
        hscroll = tk.Scrollbar(self, orient="horizontal", command=self.text.xview)
        self.text.config(yscrollcommand=vscroll.set, xscrollcommand=hscroll.set)

        vscroll.pack(side="right", fill="y")
        hscroll.pack(side="bottom", fill="x")
        self.text.pack(side="left", fill="both", expand=True)

        for tag in ["keyword", "builtin", "comment", "string", "definition"]:
            self.text.tag_configure(tag, foreground=IDLE_COLORS[tag])

        self.text.bind("<KeyRelease>", self._on_change)
        self.text.bind("<Return>", self._auto_indent)
        self.text.bind("<Tab>", self._insert_spaces)
        self.text.bind("<<Modified>>", self._on_modified)
        self.text.bind("<MouseWheel>", lambda e: self.after(1, self._update_line_numbers))
        self.text.bind("<Configure>", lambda e: self._update_line_numbers())

        self._update_line_numbers()

    def _on_yscroll(self, *args):
        self.text.yview(*args)
        self._update_line_numbers()

    def _on_modified(self, _event=None):
        if self.text.edit_modified():
            self._update_line_numbers()
            self.text.edit_modified(False)

    def _on_change(self, _event=None):
        self.highlight()
        self._update_line_numbers()

    def _update_line_numbers(self):
        self.line_canvas.delete("all")
        i = self.text.index("@0,0")
        while True:
            dline = self.text.dlineinfo(i)
            if dline is None:
                break
            y = dline[1]
            linenum = str(i).split(".")[0]
            self.line_canvas.create_text(36, y + 2, anchor="ne", text=linenum,
                                          font=self.font, fill="#606060")
            i = self.text.index(f"{i}+1line")
            if int(i.split(".")[0]) > int(self.text.index("end-1c").split(".")[0]):
                break

    def _auto_indent(self, _event):
        line = self.text.get("insert linestart", "insert lineend")
        indent = len(line) - len(line.lstrip())
        if line.rstrip().endswith(":"):
            indent += 4
        self.text.insert("insert", "\n" + " " * indent)
        self._on_change()
        return "break"

    def _insert_spaces(self, _event):
        self.text.insert("insert", "    ")
        return "break"

    def highlight(self):
        code = self.text.get("1.0", "end-1c")
        for tag in ["keyword", "builtin", "comment", "string", "definition"]:
            self.text.tag_remove(tag, "1.0", "end")
        for tag, pattern in PATTERNS:
            for m in re.finditer(pattern, code):
                self.text.tag_add(tag, f"1.0+{m.start()}c", f"1.0+{m.end()}c")
        self.text.tag_raise("definition")
        self.text.tag_raise("string")
        self.text.tag_raise("comment")

    def get_code(self) -> str:
        return self.text.get("1.0", "end-1c")

    def set_code(self, code: str):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", code)
        self.highlight()
        self._update_line_numbers()

    def get_selection(self) -> str:
        try:
            return self.text.get("sel.first", "sel.last")
        except tk.TclError:
            return ""

    def replace_selection(self, new: str):
        try:
            self.text.delete("sel.first", "sel.last")
            self.text.insert("insert", new)
        except tk.TclError:
            self.text.insert("insert", new)
        self.highlight()

    def insert_at_cursor(self, text: str):
        self.text.insert("insert", text)
        self.highlight()

    def get_cursor_pos(self) -> tuple[int, int]:
        pos = self.text.index("insert")
        line, col = pos.split(".")
        return int(line), int(col)
