"""GoodBot's desktop window, built with Tkinter from the standard library.

Layout: projects and conversations on the left, the transcript in the
middle, activity and Git on the right, a log panel at the bottom and a
status bar. All model and command work happens on a worker thread; the
worker only puts events on a queue, and the Tk thread drains that queue
every few milliseconds. Tk widgets are never touched from another thread.
"""

import logging
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from . import APP_NAME, __version__, config as config_module, git, projects, sandbox
from .agent import Agent
from .ollama import Client, OllamaError

log = logging.getLogger("goodbot")

POLL_MS = 40  # how often the Tk thread drains worker events
HEALTH_SECONDS = 15  # how often the Ollama connection is re-checked
MAX_RESULT_LINES = 30  # tool output lines shown inline; the Activity panel has the rest

COLORS = {
    "paper": "#ffffff", "ink": "#1d1d1d", "muted": "#6a6a6a", "user": "#1f4e9c",
    "bot": "#2c6a2f", "tool": "#7a5410", "tool_bg": "#f6f1e3", "ok_bg": "#eef5ee",
    "fail_bg": "#fbecec", "error": "#b00020", "code_bg": "#f2f2f2", "summary_bg": "#eef2f8",
    "diff_add": "#1a7f37", "diff_del": "#c0392b", "diff_hunk": "#5a3fa0",
}

WELCOME = """Welcome to GoodBot.

Chat: select "Chats" on the left and type below. GoodBot talks to a local model through Ollama.
Projects: File > New Project (Ctrl+Shift+N) creates a folder with Git in your projects directory. \
Select a project and describe a task; GoodBot reads, writes and runs files in that folder only.
Memory: Tools > Memory (Ctrl+M) shows what GoodBot remembers about you. Edit or delete anything.
Control: Esc stops the current answer or command. GoodBot asks before running commands.

Enter sends, Shift+Enter adds a line. Settings: Tools > Settings (Ctrl+Comma).
"""


class App:
    """The main window and its event handling."""

    def __init__(self, root, store, settings):
        """Build the window, load the sidebar and start background checks."""
        self.root = root
        self.store = store
        self.config = settings
        self.events = queue.Queue()
        self.agent = None
        self.running_cid = None
        self.started_at = None
        self.current_cid = None
        self.current_project = None
        self.approval_dialog = None
        self.ollama_ok = None
        self.models = []
        self.activity = []  # (name, args, ok, result) rows for the Activity list

        root.title(APP_NAME)
        root.geometry(self.config.geometry or "1280x800")
        root.minsize(760, 480)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self._fonts()
        self._style()
        self._menu()
        self._layout()
        self._keys()
        self.refresh_tree()
        self.show_welcome()
        self.update_status()
        self.check_ollama()
        self.jobs = {"poll": root.after(POLL_MS, self.poll), "tick": root.after(1000, self.tick)}
        self.input.focus_set()

    # Construction --------------------------------------------------------------
    def _fonts(self):
        base = tkfont.nametofont("TkDefaultFont").actual()
        mono = tkfont.nametofont("TkFixedFont").actual()
        size = self.config.font_size
        self.font = tkfont.Font(family=base["family"], size=size)
        self.font_bold = tkfont.Font(family=base["family"], size=size, weight="bold")
        self.font_small = tkfont.Font(family=base["family"], size=max(7, size - 1), slant="italic")
        self.font_mono = tkfont.Font(family=mono["family"], size=size)
        self.font_mono_small = tkfont.Font(family=mono["family"], size=max(7, size - 1))

    def _style(self):
        style = ttk.Style(self.root)
        if "clam" in style.theme_names():
            style.theme_use("clam")  # identical look on every desktop environment
        style.configure("Treeview", rowheight=int(self.font.metrics("linespace") * 1.35))
        style.configure("Status.TLabel", padding=(6, 1))
        style.configure("Small.TButton", padding=(4, 1), width=0)
        style.configure("Bad.TLabel", foreground=COLORS["error"], padding=(6, 1))
        style.configure("Good.TLabel", foreground=COLORS["bot"], padding=(6, 1))

    def _menu(self):
        bar = tk.Menu(self.root)
        file = tk.Menu(bar, tearoff=False)
        file.add_command(label="New Conversation", accelerator="Ctrl+N", command=self.new_conversation)
        file.add_command(label="New Project...", accelerator="Ctrl+Shift+N", command=self.new_project)
        file.add_command(label="Open Folder as Project...", accelerator="Ctrl+O", command=self.open_folder)
        file.add_separator()
        file.add_command(label="Rename Conversation...", accelerator="F2", command=self.rename_conversation)
        file.add_command(label="Delete Conversation", accelerator="Delete", command=self.delete_conversation)
        file.add_separator()
        file.add_command(label="Quit", accelerator="Ctrl+Q", command=self.quit)
        bar.add_cascade(label="File", menu=file, underline=0)

        edit = tk.Menu(bar, tearoff=False)
        edit.add_command(label="Copy", accelerator="Ctrl+C", command=self.copy_selection)
        edit.add_command(label="Copy Last Code Block", command=self.copy_last_code)
        edit.add_command(label="Select All in Transcript", command=self.select_all_transcript)
        bar.add_cascade(label="Edit", menu=edit, underline=0)

        view = tk.Menu(bar, tearoff=False)
        self.show_log = tk.BooleanVar(value=False)
        self.show_side = tk.BooleanVar(value=True)
        view.add_checkbutton(label="Activity and Git Panel", accelerator="Ctrl+B", variable=self.show_side,
                             command=self.toggle_side)
        view.add_checkbutton(label="Log Panel", accelerator="Ctrl+J", variable=self.show_log,
                             command=self.toggle_log)
        view.add_separator()
        view.add_command(label="Larger Text", accelerator="Ctrl++", command=lambda: self.zoom(1))
        view.add_command(label="Smaller Text", accelerator="Ctrl+-", command=lambda: self.zoom(-1))
        view.add_command(label="Refresh Models", accelerator="F5", command=self.check_ollama)
        bar.add_cascade(label="View", menu=view, underline=0)

        tools = tk.Menu(bar, tearoff=False)
        tools.add_command(label="Memory...", accelerator="Ctrl+M", command=self.open_memory)
        tools.add_command(label="Run Project Tests", accelerator="Ctrl+T", command=self.run_tests)
        tools.add_command(label="Open Project Folder", command=self.open_project_folder)
        tools.add_separator()
        tools.add_command(label="Settings...", accelerator="Ctrl+,", command=self.open_settings)
        bar.add_cascade(label="Tools", menu=tools, underline=0)

        gitmenu = tk.Menu(bar, tearoff=False)
        gitmenu.add_command(label="Status", command=lambda: self.git_action("status"))
        gitmenu.add_command(label="Diff", accelerator="Ctrl+D", command=lambda: self.git_action("diff"))
        gitmenu.add_command(label="Log", command=lambda: self.git_action("log"))
        gitmenu.add_command(label="Commit All...", command=lambda: self.git_action("commit"))
        gitmenu.add_separator()
        gitmenu.add_command(label="Initialize Repository", command=lambda: self.git_action("init"))
        bar.add_cascade(label="Git", menu=gitmenu, underline=0)

        helpmenu = tk.Menu(bar, tearoff=False)
        helpmenu.add_command(label="Getting Started", command=self.show_welcome)
        helpmenu.add_command(label="About GoodBot", command=self.about)
        bar.add_cascade(label="Help", menu=helpmenu, underline=0)
        self.root.config(menu=bar)

    def _layout(self):
        outer = ttk.PanedWindow(self.root, orient="vertical")
        outer.pack(fill="both", expand=True)
        self.outer = outer
        main = ttk.PanedWindow(outer, orient="horizontal")
        outer.add(main, weight=1)
        self.main = main

        # Left: projects and conversations.
        left = ttk.Frame(main)
        self.tree = ttk.Treeview(left, show="tree", selectmode="browse")
        self.tree.column("#0", width=190, minwidth=120)
        tree_scroll = ttk.Scrollbar(left, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        buttons = ttk.Frame(left)
        ttk.Button(buttons, text="New Chat", command=self.new_conversation).pack(side="left", padx=1)
        ttk.Button(buttons, text="New Project", command=self.new_project).pack(side="left", padx=1)
        buttons.pack(side="bottom", fill="x", pady=2)
        tree_scroll.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.on_tree_select)
        self.tree.bind("<Button-3>", self.tree_menu)
        # A mouse click chooses where to type; the keyboard can still navigate the tree.
        self.tree.bind("<ButtonRelease-1>", lambda e: self.input.focus_set(), add="+")
        main.add(left, weight=0)

        # Center: model bar, transcript, input.
        center = ttk.Frame(main)
        top = ttk.Frame(center)
        ttk.Label(top, text="Model:").pack(side="left", padx=(2, 2))
        self.model_var = tk.StringVar(value=self.config.model)
        self.model_box = ttk.Combobox(top, textvariable=self.model_var, state="readonly", width=28)
        self.model_box.pack(side="left")
        self.model_box.bind("<<ComboboxSelected>>", self.on_model)
        ttk.Button(top, text="Refresh", command=self.check_ollama).pack(side="left", padx=2)
        self.title_label = ttk.Label(top, text="", font=self.font_bold)
        self.title_label.pack(side="left", padx=10)
        top.pack(fill="x", pady=2)

        body = ttk.PanedWindow(center, orient="vertical")
        transcript_frame = ttk.Frame(body)
        self.text = tk.Text(transcript_frame, wrap="word", font=self.font, background=COLORS["paper"],
                            foreground=COLORS["ink"], padx=8, pady=6, borderwidth=1, relief="sunken",
                            state="disabled", cursor="xterm", undo=False, spacing1=1, spacing3=1)
        scroll = ttk.Scrollbar(transcript_frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.text.pack(fill="both", expand=True)
        self._text_tags()
        self.text.bind("<Button-1>", lambda e: self.text.focus_set(), add="+")
        self.text.bind("<Button-3>", self.text_menu)
        self.text.bind("<Control-c>", lambda e: self.copy_selection() or "break")
        self.text.bind("<Control-a>", lambda e: self.select_all_transcript() or "break")
        body.add(transcript_frame, weight=1)

        entry_frame = ttk.Frame(body)
        self.input = tk.Text(entry_frame, height=4, wrap="word", font=self.font, undo=True,
                             borderwidth=1, relief="sunken", padx=6, pady=4)
        side = ttk.Frame(entry_frame)
        self.send_button = ttk.Button(side, text="Send", command=self.send)
        self.stop_button = ttk.Button(side, text="Stop (Esc)", command=self.stop, state="disabled")
        self.send_button.pack(fill="x", pady=(0, 2))
        self.stop_button.pack(fill="x")
        side.pack(side="right", fill="y", padx=(4, 0))
        self.input.pack(fill="both", expand=True)
        self.input.bind("<Return>", self.on_enter)
        self.input.bind("<KP_Enter>", self.on_enter)
        body.add(entry_frame, weight=0)
        body.pack(fill="both", expand=True)
        main.add(center, weight=1)

        # Right: activity and Git.
        self.side = ttk.Notebook(main, width=280)
        activity = ttk.PanedWindow(self.side, orient="vertical")
        list_frame = ttk.Frame(activity)
        self.activity_list = ttk.Treeview(list_frame, columns=("tool", "target", "result"), show="headings",
                                          selectmode="browse", height=12)
        for column, title, width in (("tool", "Tool", 80), ("target", "Target", 120), ("result", "Result", 70)):
            self.activity_list.heading(column, text=title, anchor="w")
            self.activity_list.column(column, width=width, stretch=column == "target", anchor="w")
        self.activity_list.tag_configure("failed", foreground=COLORS["error"])
        act_scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.activity_list.yview)
        self.activity_list.configure(yscrollcommand=act_scroll.set)
        act_scroll.pack(side="right", fill="y")
        self.activity_list.pack(fill="both", expand=True)
        self.activity_list.bind("<<TreeviewSelect>>", self.on_activity_select)
        activity.add(list_frame, weight=1)
        self.activity_detail = self._readonly_text(activity, mono=True)
        activity.add(self.activity_detail.master, weight=1)
        self.side.add(activity, text="Activity")

        gitframe = ttk.Frame(self.side)
        gitbar = ttk.Frame(gitframe)
        for label, action in (("Status", "status"), ("Diff", "diff"), ("Log", "log"), ("Commit", "commit")):
            ttk.Button(gitbar, text=label, style="Small.TButton",
                       command=lambda a=action: self.git_action(a)).pack(side="left", padx=1)
        ttk.Button(gitbar, text="Tests", style="Small.TButton", command=self.run_tests).pack(side="left", padx=1)
        gitbar.pack(fill="x", pady=2)
        self.git_text = self._readonly_text(gitframe, mono=True)
        self.git_text.master.pack(fill="both", expand=True)
        for name in ("diff_add", "diff_del", "diff_hunk"):
            self.git_text.tag_configure(name, foreground=COLORS[name])
        self.side.add(gitframe, text="Git / Tests")
        main.add(self.side, weight=0)

        # Bottom: log panel (hidden until View > Log Panel).
        self.log_text = self._readonly_text(outer, mono=True, height=8)
        self.log_frame = self.log_text.master

        # Status bar.
        status = ttk.Frame(self.root, relief="groove", borderwidth=1)
        self.status_model = ttk.Label(status, style="Status.TLabel")
        self.status_ollama = ttk.Label(status, style="Status.TLabel")
        self.status_sandbox = ttk.Label(status, style="Status.TLabel")
        self.status_approval = ttk.Label(status, style="Status.TLabel")
        self.status_op = ttk.Label(status, style="Status.TLabel", anchor="w")
        self.status_stats = ttk.Label(status, style="Status.TLabel")
        for widget in (self.status_model, self.status_ollama, self.status_sandbox, self.status_approval):
            widget.pack(side="left")
            ttk.Separator(status, orient="vertical").pack(side="left", fill="y", padx=1)
        self.status_stats.pack(side="right")
        self.status_op.pack(side="left", fill="x", expand=True)
        status.pack(side="bottom", fill="x", before=outer)

    def _readonly_text(self, parent, mono=False, height=10):
        frame = ttk.Frame(parent)
        widget = tk.Text(frame, wrap="none" if mono else "word", height=height, state="disabled",
                         font=self.font_mono_small if mono else self.font, borderwidth=1, relief="sunken",
                         background=COLORS["paper"])
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=widget.yview)
        xscroll = ttk.Scrollbar(frame, orient="horizontal", command=widget.xview)
        widget.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)
        yscroll.pack(side="right", fill="y")
        xscroll.pack(side="bottom", fill="x")
        widget.pack(fill="both", expand=True)
        widget.bind("<Button-1>", lambda e: widget.focus_set(), add="+")
        widget.bind("<Control-c>", lambda e: self._copy_from(widget) or "break")
        return widget

    def _text_tags(self):
        t = self.text
        t.tag_configure("user_head", foreground=COLORS["user"], font=self.font_bold, spacing1=10)
        t.tag_configure("bot_head", foreground=COLORS["bot"], font=self.font_bold, spacing1=10)
        t.tag_configure("time", foreground=COLORS["muted"], font=self.font_small)
        t.tag_configure("thinking", foreground=COLORS["muted"], font=self.font_small, lmargin1=12, lmargin2=12)
        t.tag_configure("code", font=self.font_mono, background=COLORS["code_bg"], lmargin1=12, lmargin2=12,
                        wrap="char")
        t.tag_configure("inline_code", font=self.font_mono, background=COLORS["code_bg"])
        t.tag_configure("tool_call", foreground=COLORS["tool"], background=COLORS["tool_bg"], font=self.font_mono_small,
                        lmargin1=12, lmargin2=24, spacing1=3)
        t.tag_configure("tool_ok", font=self.font_mono_small, background=COLORS["ok_bg"], lmargin1=24, lmargin2=24,
                        wrap="char")
        t.tag_configure("tool_fail", font=self.font_mono_small, background=COLORS["fail_bg"], lmargin1=24,
                        lmargin2=24, wrap="char")
        t.tag_configure("welcome", foreground=COLORS["muted"], spacing3=4)
        t.tag_configure("note", foreground=COLORS["muted"], font=self.font_small, spacing1=4)
        t.tag_configure("error", foreground=COLORS["error"], font=self.font_bold, spacing1=4)
        t.tag_configure("summary", font=self.font_mono_small, background=COLORS["summary_bg"], lmargin1=4,
                        lmargin2=4, spacing1=0, spacing3=0, wrap="word")
        t.tag_raise("sel")

    def _keys(self):
        shortcuts = {
            "<Control-n>": self.new_conversation, "<Control-N>": self.new_project,
            "<Control-o>": self.open_folder, "<Control-q>": self.quit, "<Control-m>": self.open_memory,
            "<Control-comma>": self.open_settings, "<Control-d>": lambda: self.git_action("diff"),
            "<Control-t>": self.run_tests, "<Control-plus>": lambda: self.zoom(1),
            "<Control-equal>": lambda: self.zoom(1), "<Control-minus>": lambda: self.zoom(-1),
            "<Control-j>": lambda: (self.show_log.set(not self.show_log.get()), self.toggle_log()),
            "<Control-b>": lambda: (self.show_side.set(not self.show_side.get()), self.toggle_side()),
            "<F5>": self.check_ollama, "<Escape>": self.stop,
        }
        def make_handler(action):
            def handler(event):
                # Only the main window: Esc in the Memory window must close it, not stop a task.
                # A widget that no longer exists belongs to a dialog that just closed itself.
                try:
                    if event.widget.winfo_toplevel() is not self.root:
                        return None
                except (AttributeError, tk.TclError):
                    return None
                action()
                return "break"
            return handler

        for sequence, action in shortcuts.items():
            handler = make_handler(action)
            self.root.bind_all(sequence, handler)
            # Text widgets have Emacs-style class bindings (Ctrl+D deletes, Ctrl+T transposes,
            # Ctrl+O inserts a line...). A widget binding that returns "break" runs first and
            # stops them, so shortcuts never edit what the user typed.
            for widget in (self.input, self.text):
                widget.bind(sequence, handler)
        self.tree.bind("<Delete>", lambda e: self.delete_conversation())
        self.tree.bind("<F2>", lambda e: self.rename_conversation())

    # Sidebar ---------------------------------------------------------------------
    def project_paths(self):
        """Return all known project folders."""
        return projects.list_projects(self.config.projects_dir, self.store.external_projects())

    def refresh_tree(self, select=None):
        """Rebuild the sidebar, keeping (or setting) the selection."""
        select = select or (self.tree.selection()[0] if self.tree.selection() else None)
        self.tree.delete(*self.tree.get_children())
        self.tree.insert("", "end", iid="chats", text="Chats", open=True)
        for row in self.store.conversations():
            self.tree.insert("chats", "end", iid=f"c:{row['id']}", text=row["title"])
        known = set()
        for path in self.project_paths():
            known.add(str(path))
            self.tree.insert("", "end", iid=f"p:{path}", text=f"[{path.name}]", open=True)
            for row in self.store.conversations(path):
                self.tree.insert(f"p:{path}", "end", iid=f"c:{row['id']}", text=row["title"])
        # Conversations whose project folder disappeared stay reachable.
        orphans = [r for r in self.store.conversations(all_projects=True) if r["project"] and r["project"] not in known]
        if orphans:
            self.tree.insert("", "end", iid="orphans", text="Missing project folders", open=False)
            for row in orphans:
                self.tree.insert("orphans", "end", iid=f"c:{row['id']}", text=f"{row['title']} ({row['project']})")
        if select and self.tree.exists(select):
            self.tree.selection_set(select)
            self.tree.see(select)

    def on_tree_select(self, _event=None):
        """Show the selected conversation, project or chat list."""
        selection = self.tree.selection()
        if not selection:
            return
        iid = selection[0]
        if self.agent is not None:
            wanted = f"c:{self.running_cid}"
            if iid != wanted and self.tree.exists(wanted):
                self.set_op("A task is running. Stop it (Esc) before switching conversations.")
                self.tree.selection_set(wanted)
            return
        if iid.startswith("c:"):
            row = self.store.conversation(int(iid[2:]))
            if row:
                self.current_cid = row["id"]
                self.current_project = Path(row["project"]) if row["project"] else None
                self.render_conversation()
        else:
            self.current_cid = None
            self.current_project = Path(iid[2:]) if iid.startswith("p:") else None
            self.show_welcome()
        self.update_title()

    def tree_menu(self, event):
        """Right-click menu for the sidebar."""
        iid = self.tree.identify_row(event.y)
        if iid:
            self.tree.selection_set(iid)
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="New Conversation Here", command=self.new_conversation)
        if iid.startswith("c:"):
            menu.add_command(label="Rename...", command=self.rename_conversation)
            menu.add_command(label="Delete", command=self.delete_conversation)
        if iid.startswith("p:"):
            menu.add_command(label="Open Folder", command=self.open_project_folder)
            if iid[2:] in self.store.external_projects():
                menu.add_command(label="Remove from List", command=lambda: self.forget_project(iid[2:]))
        menu.add_separator()
        menu.add_command(label="New Project...", command=self.new_project)
        menu.tk_popup(event.x_root, event.y_root)

    # Transcript ------------------------------------------------------------------
    def _write(self, text, *tags):
        """Append to the transcript, following the end only if the user was already there."""
        follow = self.text.yview()[1] >= 0.999
        if self.text.compare("end-1c", "==", "1.0"):
            text = text.lstrip("\n")  # no blank lines at the very top
        self.text.configure(state="normal")
        self.text.insert("end", text, tags)
        self.text.configure(state="disabled")
        if follow:
            self.text.see("end")

    def clear_transcript(self):
        """Empty the transcript and activity panels."""
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self.activity = []
        self.activity_list.delete(*self.activity_list.get_children())
        self._set_text(self.activity_detail, "")

    def show_welcome(self):
        """Show getting-started text and the selected project's location."""
        self.clear_transcript()
        self._write(WELCOME, "welcome")
        if self.current_project:
            self._write(f"\nProject folder: {self.current_project}\nType a task below to start a conversation "
                        "in this project.\n", "bot_head")
        self.update_title()

    def render_conversation(self):
        """Draw the whole stored conversation."""
        self.clear_transcript()
        for message in self.store.messages(self.current_cid):
            self.render_message(message)
        self.text.see("end")

    def render_message(self, message):
        """Draw one stored message."""
        role, meta, content = message["role"], message["meta"], message["content"]
        stamp = time.strftime("%H:%M", time.localtime(message["created"]))
        if role == "user":
            if meta.get("auto"):
                self._write(f"\nGoodBot to model ({meta.get('kind', 'reminder')}): {content}\n", "note")
                return
            self._write("\nYou ", "user_head")
            self._write(stamp + "\n", "time")
            self._write(content.rstrip() + "\n")
        elif role == "assistant":
            if meta.get("thinking"):
                self._write("\nThinking:\n", "note")
                self._write(meta["thinking"].strip()[:3000] + "\n", "thinking")
            if content.strip() or not meta.get("tool_calls"):
                self._bot_header(meta.get("model", ""), stamp)
                self._write_formatted(content or "(empty reply)")
            for call in meta.get("tool_calls", []):
                self._write_call(call["name"], call["arguments"])
        elif role == "tool":
            self._write_result(meta.get("name", "?"), meta.get("arguments", {}), meta.get("ok", True), content)
        elif role == "note":
            kind = meta.get("kind", "info")
            self._write(("\n" if kind != "summary" else "\n") + content.rstrip() + "\n",
                        {"error": "error", "summary": "summary"}.get(kind, "note"))

    def _bot_header(self, model, stamp):
        self._write("\nGoodBot ", "bot_head")
        self._write(f"{model}  {stamp}\n".lstrip(), "time")

    def _write_formatted(self, text):
        """Render fenced code blocks and inline code; everything else is plain text."""
        parts = re.split(r"```[^\n`]*\n?(.*?)(?:```|$)", text.strip(), flags=re.DOTALL)
        for index, part in enumerate(parts):
            if index % 2:
                self._write(part.rstrip("\n") + "\n", "code")
                continue
            for piece_index, piece in enumerate(re.split(r"`([^`\n]+)`", part)):
                if piece:
                    self._write(piece, "inline_code" if piece_index % 2 else ())
        self._write("\n")

    def _write_call(self, name, args):
        summary = describe_call(name, args)
        self._write(f"> {name} {summary}\n", "tool_call")

    def _write_result(self, name, args, ok, result):
        lines = result.rstrip().splitlines() or ["(no output)"]
        shown = lines[:MAX_RESULT_LINES]
        if len(lines) > MAX_RESULT_LINES:
            shown.append(f"... {len(lines) - MAX_RESULT_LINES} more lines (see Activity panel)")
        self._write("\n".join(shown) + "\n", "tool_ok" if ok else "tool_fail")
        self.add_activity(name, args, ok, result)

    def add_activity(self, name, args, ok, result):
        """Add a row to the Activity list."""
        self.activity.append((name, args, ok, result))
        first = result.splitlines()[1] if name in ("run_command", "run_tests") and "\n" in result else ""
        status = first.strip("[]").split(",")[0] if first else ("ok" if ok else "failed")
        iid = str(len(self.activity) - 1)
        self.activity_list.insert("", "end", iid=iid, values=(name, describe_call(name, args), status),
                                  tags=() if ok else ("failed",))
        self.activity_list.see(iid)

    def on_activity_select(self, _event=None):
        """Show the full arguments and result of a tool call."""
        selection = self.activity_list.selection()
        if not selection:
            return
        name, args, ok, result = self.activity[int(selection[0])]
        detail = [f"{name}  ({'ok' if ok else 'FAILED'})"]
        for key, value in args.items():
            detail.append(f"--- {key} ---\n{value}")
        detail.append(f"--- result ---\n{result}")
        self._set_text(self.activity_detail, "\n".join(detail))

    def text_menu(self, event):
        """Right-click menu for the transcript."""
        menu = tk.Menu(self.root, tearoff=False)
        menu.add_command(label="Copy", command=self.copy_selection)
        menu.add_command(label="Copy Last Code Block", command=self.copy_last_code)
        menu.add_command(label="Select All", command=self.select_all_transcript)
        menu.tk_popup(event.x_root, event.y_root)

    def copy_selection(self):
        """Copy the selected text from the focused text widget."""
        widget = self.root.focus_get()
        self._copy_from(widget if isinstance(widget, tk.Text) else self.text)

    def _copy_from(self, widget):
        try:
            selected = widget.get("sel.first", "sel.last")
        except tk.TclError:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(selected)

    def copy_last_code(self):
        """Copy the last code block in the transcript."""
        ranges = self.text.tag_ranges("code")
        if ranges:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.text.get(ranges[-2], ranges[-1]).rstrip("\n"))
            self.set_op("Code block copied.")

    def select_all_transcript(self):
        """Select the whole transcript."""
        self.text.focus_set()
        self.text.tag_add("sel", "1.0", "end-1c")

    # Sending and receiving -----------------------------------------------------
    def on_enter(self, event):
        """Enter sends; Shift+Enter inserts a newline."""
        if event.state & 0x1:
            return None
        self.send()
        return "break"

    def send(self):
        """Start the agent on the typed message."""
        prompt = self.input.get("1.0", "end").strip()
        if not prompt or self.agent is not None:
            return
        if self.current_cid is None:
            title = "New task" if self.current_project else "New conversation"
            self.current_cid = self.store.create_conversation(title, project=self.current_project)
            self.clear_transcript()
            self.refresh_tree(select=f"c:{self.current_cid}")
        self.input.delete("1.0", "end")
        self._write("\nYou ", "user_head")
        self._write(time.strftime("%H:%M") + "\n", "time")
        self._write(prompt + "\n")
        self.text.see("end")
        try:
            agent = Agent(self.store, self.config, self.current_cid, *worker_callbacks(self.events))
        except Exception as error:  # e.g. the conversation was deleted meanwhile
            self._write(f"\n{error}\n", "error")
            return
        self.agent, self.running_cid, self.started_at = agent, self.current_cid, time.monotonic()
        self.send_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.log_line(f"Request started in conversation {self.current_cid}")
        threading.Thread(target=agent.run, args=(prompt,), daemon=True, name="goodbot-agent").start()

    def stop(self):
        """Stop the running request (Esc)."""
        if self.agent is not None:
            self.agent.cancel()
            self.set_op("Stopping...")
            if self.approval_dialog is not None:
                self.approval_dialog.answer("no")

    def poll(self):
        """Drain worker events on the Tk thread."""
        try:
            for _ in range(500):
                kind, data = self.events.get_nowait()
                self.handle(kind, data)
        except queue.Empty:
            pass
        self.jobs["poll"] = self.root.after(POLL_MS, self.poll)

    def handle(self, kind, data):
        """Apply one worker event to the interface."""
        visible = self.running_cid == self.current_cid
        if kind == "assistant_start":
            if visible:
                self._bot_header(data["model"], time.strftime("%H:%M"))
                self.text.mark_set("stream", "end-1c")
                self.text.mark_gravity("stream", "left")
                self.streamed_thinking = False
                self.stream_text, self.stream_think_done = "", False
        elif kind == "thinking" and visible:
            if not getattr(self, "streamed_thinking", False):
                self._write("Thinking: ", "note")
                self.streamed_thinking = True
            self._write(data["text"], "thinking")
        elif kind == "text" and visible:
            self._write(data["text"])
            self.stream_text = getattr(self, "stream_text", "") + data["text"]
            if "</think>" in self.stream_text and not getattr(self, "stream_think_done", False):
                # Bare reasoning from a thinking-only model: dim what came before </think>.
                self.stream_think_done = True
                self.text.tag_add("thinking", "stream", "end")
        elif kind == "assistant_done" and visible:
            # Replace the raw streamed text with the formatted final reply.
            follow = self.text.yview()[1] >= 0.999
            self.text.configure(state="normal")
            if "stream" in self.text.mark_names():
                self.text.delete("stream", "end-1c")
            self.text.configure(state="disabled")
            if data["content"].strip():
                self._write_formatted(data["content"])
            elif not data["has_calls"]:
                self._write("(empty reply)\n", "note")
            if follow:
                self.text.see("end")
        elif kind == "tool_call":
            if visible:
                self._write_call(data["name"], data["args"])
            self.pending_args = data["args"]
            self.log_line(f"tool {data['name']} {describe_call(data['name'], data['args'])}")
        elif kind == "tool_result":
            args = getattr(self, "pending_args", {})
            if visible:
                self._write_result(data["name"], args, data["ok"], data["result"])
            self.log_line(f"  -> {'ok' if data['ok'] else 'FAILED'}: {data['result'].splitlines()[0][:150] if data['result'] else ''}")
        elif kind == "status":
            self.set_op(data["text"])
        elif kind == "stats":
            self.status_stats.configure(text=data["text"])
        elif kind in ("note", "error", "summary"):
            if visible:
                self._write("\n" + data["text"].rstrip() + "\n", {"note": "note", "error": "error"}.get(kind, "summary"))
            self.log_line(("ERROR: " if kind == "error" else "") + data["text"].splitlines()[0])
            if kind == "summary" and self.show_side.get():
                self.side.select(1)
                self.git_action("status", quiet=True)
        elif kind == "memory":
            self.set_op("Memory saved.")
            self.log_line("Memory saved by the model.")
        elif kind == "renamed":
            self.refresh_tree()
            self.update_title()
        elif kind == "approval":
            self.show_approval(data)
        elif kind == "done":
            elapsed = time.monotonic() - (self.started_at or time.monotonic())
            self.agent, self.running_cid, self.started_at = None, None, None
            self.send_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            labels = {"finished": "Done", "cancelled": "Stopped", "error": "Failed", "limit": "Round limit reached",
                      "invalid": "Stopped: invalid tool calls", "loop": "Stopped: repeated action"}
            self.set_op(f"{labels.get(data['reason'], data['reason'])} ({elapsed:.0f}s)")
            self.log_line(f"Request ended: {data['reason']} after {elapsed:.1f}s")
            self.refresh_tree()
            self.input.focus_set()
        elif kind == "models":
            self.apply_models(data)
        elif kind == "git":
            self.show_git_output(data["text"], data.get("diff", False))

    def show_approval(self, data):
        """Open the modal approval dialog for a worker request."""
        if self.agent is None or self.agent.cancel_event.is_set():
            data["holder"]["done"].set()  # stopped before the question was shown: answer "no"
            return

        def answered(answer):
            data["holder"]["answer"] = answer
            data["holder"]["done"].set()
            self.approval_dialog = None
            self.log_line(f"Approval '{data['title']}': {answer}")
        self.approval_dialog = ApprovalDialog(self.root, data["title"], data["detail"], answered, self.font_mono_small)

    # Status --------------------------------------------------------------------
    def set_op(self, text):
        """Show the current operation in the status bar."""
        self.op_text = text
        self.status_op.configure(text=text)

    def tick(self):
        """Refresh the elapsed time while a request runs; re-check Ollama now and then."""
        if self.started_at is not None:
            elapsed = int(time.monotonic() - self.started_at)
            self.status_op.configure(text=f"{getattr(self, 'op_text', '')}   [{elapsed // 60:02}:{elapsed % 60:02}]")
        if int(time.monotonic()) % HEALTH_SECONDS == 0 and self.agent is None:
            self.check_ollama(quiet=True)
        self.jobs["tick"] = self.root.after(1000, self.tick)

    def update_status(self):
        """Refresh the static parts of the status bar."""
        self.status_model.configure(text=f"Model: {self.config.model or '(first available)'}")
        active = sandbox.sandbox_active(self.config.sandbox)
        self.status_sandbox.configure(text=f"Sandbox: {'Bubblewrap' if active else 'OFF'}",
                                      style="Status.TLabel" if active else "Bad.TLabel")
        self.status_approval.configure(text=f"Approval: {self.config.approval}")
        if self.ollama_ok is None:
            self.status_ollama.configure(text="Ollama: checking...", style="Status.TLabel")
        elif self.ollama_ok:
            self.status_ollama.configure(text=f"Ollama: connected ({len(self.models)} models)", style="Good.TLabel")
        else:
            self.status_ollama.configure(text="Ollama: unavailable", style="Bad.TLabel")

    def update_title(self):
        """Show where the next message goes."""
        if self.current_cid:
            row = self.store.conversation(self.current_cid)
            where = f"{self.current_project.name} / " if self.current_project else ""
            self.title_label.configure(text=where + (row["title"] if row else ""))
        elif self.current_project:
            self.title_label.configure(text=f"{self.current_project.name} / (new task)")
        else:
            self.title_label.configure(text="(new chat)")
        self.root.title(f"{APP_NAME} - {self.title_label.cget('text')}")

    def check_ollama(self, quiet=False):
        """Ask Ollama for its model list on a background thread."""
        start_worker(fetch_models, self.events, self.config.ollama_url, quiet)

    def apply_models(self, data):
        """Update the model selector and status after a health check."""
        changed = data["ok"] != self.ollama_ok
        self.ollama_ok = data["ok"]
        if data["ok"]:
            self.models = data["models"]
            self.model_box.configure(values=self.models)
            if self.models and self.config.model not in self.models:
                if self.config.model:
                    self.log_line(f"Model {self.config.model} is not installed; using {self.models[0]}.")
                self.config.model = self.models[0]
                config_module.save(self.config)
            self.model_var.set(self.config.model)
            if not self.models:
                self.set_op("Ollama has no models. Run: ollama pull qwen3:8b")
        elif changed or not data["quiet"]:
            self.log_line(data["error"])
            self.set_op("Ollama is not reachable. Chats need it; projects, memory and Git still work.")
        self.update_status()

    def on_model(self, _event=None):
        """Remember the chosen model."""
        self.config.model = self.model_var.get()
        config_module.save(self.config)
        self.update_status()

    def log_line(self, text):
        """Append to the log panel and the log file."""
        log.info(text)
        widget = self.log_text
        widget.configure(state="normal")
        widget.insert("end", time.strftime("%H:%M:%S ") + text + "\n")
        if int(widget.index("end-1c").split(".")[0]) > 3000:
            widget.delete("1.0", "500.0")
        widget.configure(state="disabled")
        widget.see("end")

    # Conversations and projects -----------------------------------------------------
    def new_conversation(self):
        """Prepare a new conversation in the selected project (or chat)."""
        if self.agent is not None:
            return
        self.current_cid = None
        self.tree.selection_set(f"p:{self.current_project}" if self.current_project and
                                self.tree.exists(f"p:{self.current_project}") else "chats")
        self.show_welcome()
        self.input.focus_set()

    def rename_conversation(self):
        """Rename the selected conversation."""
        if not self.current_cid:
            return
        row = self.store.conversation(self.current_cid)
        title = simpledialog.askstring("Rename", "Conversation title:", initialvalue=row["title"], parent=self.root)
        if title:
            self.store.rename_conversation(self.current_cid, title)
            self.refresh_tree()
            self.update_title()

    def delete_conversation(self):
        """Delete the selected conversation after confirmation."""
        if not self.current_cid or self.agent is not None:
            return
        row = self.store.conversation(self.current_cid)
        if row and messagebox.askyesno("Delete conversation", f"Delete \"{row['title']}\" and its messages?\n"
                                       "Project files are not affected.", parent=self.root):
            self.store.delete_conversation(self.current_cid)
            self.current_cid = None
            self.refresh_tree(select=f"p:{self.current_project}" if self.current_project else "chats")
            self.show_welcome()

    def new_project(self):
        """Create a new project folder with Git."""
        name = simpledialog.askstring("New project", f"Project name (created in {self.config.projects_dir}):",
                                      parent=self.root)
        if not name:
            return
        try:
            path = projects.create(self.config.projects_dir, name)
        except (projects.ProjectError, OSError, git.GitError) as error:
            messagebox.showerror("New project", str(error), parent=self.root)
            return
        self.log_line(f"Created project {path}")
        self.current_project, self.current_cid = path, None
        self.refresh_tree(select=f"p:{path}")
        self.show_welcome()
        self.input.focus_set()

    def open_folder(self):
        """Open an existing folder as a project."""
        folder = filedialog.askdirectory(title="Open folder as project", mustexist=True, parent=self.root)
        if not folder:
            return
        try:
            path = projects.check_location(folder)
        except projects.ProjectError as error:
            messagebox.showerror("Open folder", str(error), parent=self.root)
            return
        if not path.is_relative_to(Path(self.config.projects_dir).expanduser().resolve()):
            self.store.add_external_project(path)
        self.current_project, self.current_cid = path, None
        self.refresh_tree(select=f"p:{path}")
        self.show_welcome()
        self.input.focus_set()

    def forget_project(self, path):
        """Remove an opened folder from the list (files untouched)."""
        self.store.remove_external_project(path)
        self.current_project = None
        self.refresh_tree(select="chats")

    def open_project_folder(self):
        """Open the project folder in the desktop file manager."""
        if self.current_project:
            try:
                subprocess.Popen(["xdg-open", str(self.current_project)], start_new_session=True,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError as error:
                self.set_op(f"Cannot open file manager: {error}")

    # Git and tests --------------------------------------------------------------
    def git_action(self, action, quiet=False):
        """Run a Git command for the current project on a background thread."""
        project = self.current_project
        if project is None:
            if not quiet:
                self.show_git_output("Select a project first. Git actions apply to project folders.")
            return
        message = None
        if action == "commit":
            message = simpledialog.askstring("Commit", "Commit message for all current changes:", parent=self.root)
            if not message:
                return
        self.side.select(1)

        start_worker(run_git, self.events, project, action, message)
        self.log_line(f"git {action} in {project.name}")

    def show_git_output(self, text, diff=False):
        """Show Git or test output in the right panel, coloring diffs."""
        widget = self.git_text
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        for line in text.splitlines():
            tag = ()
            if diff or line.startswith(("+", "-", "@@")):
                if line.startswith("+") and not line.startswith("+++"):
                    tag = "diff_add"
                elif line.startswith("-") and not line.startswith("---"):
                    tag = "diff_del"
                elif line.startswith("@@"):
                    tag = "diff_hunk"
            widget.insert("end", line + "\n", tag)
        widget.configure(state="disabled")
        if not self.show_side.get():
            self.show_side.set(True)
            self.toggle_side()

    def run_tests(self):
        """Run the project's tests directly (no model involved) and show the result."""
        project = self.current_project
        if project is None:
            self.show_git_output("Select a project to run its tests.")
            return
        command = sandbox.detect_test_command(project)
        if not command:
            self.show_git_output("No test suite detected in this project.")
            return
        isolate = sandbox.sandbox_active(self.config.sandbox)
        if not isolate and not messagebox.askyesno(
                "Run tests", f"Bubblewrap is not available. Run without a sandbox?\n\n{command}", parent=self.root):
            return
        self.side.select(1)
        self.show_git_output(f"Running: {command} ...")
        self.set_op(f"Running tests: {command}")

        start_worker(run_test_command, self.events, command, project, self.config.command_timeout, isolate)

    # Panels and settings -----------------------------------------------------------
    def toggle_side(self):
        """Show or hide the right panel."""
        panes = self.main.panes()
        if self.show_side.get() and str(self.side) not in panes:
            self.main.add(self.side, weight=0)
        elif not self.show_side.get() and str(self.side) in panes:
            self.main.forget(self.side)

    def toggle_log(self):
        """Show or hide the bottom log panel."""
        panes = self.outer.panes()
        if self.show_log.get() and str(self.log_frame) not in panes:
            self.outer.add(self.log_frame, weight=0)
        elif not self.show_log.get() and str(self.log_frame) in panes:
            self.outer.forget(self.log_frame)

    def zoom(self, step):
        """Change the text size and remember it."""
        size = max(7, min(24, self.config.font_size + step))
        self.config.font_size = size
        for font in (self.font, self.font_bold, self.font_mono):
            font.configure(size=size)
        for font in (self.font_small, self.font_mono_small):
            font.configure(size=max(7, size - 1))
        config_module.save(self.config)

    def open_memory(self):
        """Open the memory editor."""
        MemoryWindow(self.root, self.store, self.font)

    def open_settings(self):
        """Open the settings dialog and apply changes."""
        if SettingsDialog(self.root, self.config).saved:
            config_module.save(self.config)
            self.refresh_tree()
            self.update_status()
            self.check_ollama()

    def about(self):
        """Show version information."""
        messagebox.showinfo("About GoodBot", f"GoodBot {__version__}\nA small local assistant for conversation "
                            "and software projects.\nMIT License. Original author: Rodrigo de Oliveira.",
                            parent=self.root)

    def quit(self):
        """Stop any running work, save the window size and close."""
        if self.agent is not None:
            if not messagebox.askyesno("Quit", "A task is running. Stop it and quit?", parent=self.root):
                return
            self.stop()
        self.config.geometry = self.root.winfo_geometry().split("+")[0]
        config_module.save(self.config)
        self.shutdown()

    def shutdown(self):
        """Cancel timers and close the window."""
        for job in self.jobs.values():
            try:
                self.root.after_cancel(job)
            except tk.TclError:
                pass
        self.root.destroy()

    @staticmethod
    def _set_text(widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("end", text)
        widget.configure(state="disabled")


# Worker-thread helpers ----------------------------------------------------------
# These run off the Tk thread. They receive plain values and the event queue
# only: holding a reference to the App (and so to Tk objects) from another
# thread lets the garbage collector destroy Tk objects there, which aborts Tcl.

def start_worker(function, *args):
    """Run function(*args) on a daemon thread."""
    threading.Thread(target=function, args=args, daemon=True).start()


def worker_callbacks(events):
    """Return (emit, approver) for an Agent, both talking only to the queue."""
    def emit(kind, data):
        events.put((kind, data))

    def approver(kind, title, detail):
        holder = {"answer": "no", "done": threading.Event()}
        events.put(("approval", {"kind": kind, "title": title, "detail": detail, "holder": holder}))
        holder["done"].wait()  # the Tk thread always answers, also on Stop and Quit
        return holder["answer"]
    return emit, approver


def fetch_models(events, url, quiet):
    """Query Ollama and report the result as a 'models' event."""
    try:
        events.put(("models", {"ok": True, "models": Client(url).models(), "quiet": quiet}))
    except OllamaError as error:
        events.put(("models", {"ok": False, "error": str(error), "quiet": quiet}))


def run_git(events, project, action, message):
    """Run one Git action and report its output as a 'git' event."""
    try:
        if action == "init":
            text = git.init(project)
        elif not git.is_repo(project):
            text = "This project is not a Git repository. Use Git > Initialize Repository."
        elif action == "status":
            text = git.status(project) + "\n\n" + git.diff_stat(project)
        elif action == "diff":
            text = git.diff(project)
        elif action == "log":
            text = git.log(project)
        else:
            text = "Committed: " + git.commit(project, message)
    except git.GitError as error:
        text = f"Git error: {error}"
    events.put(("git", {"text": text, "diff": action == "diff"}))


def run_test_command(events, command, project, timeout, isolate):
    """Run the project's test command and report the output."""
    from .tools import format_report
    report = sandbox.run(command, project, timeout, isolate)
    events.put(("git", {"text": format_report(command, report)}))
    events.put(("status", {"text": f"Tests finished: exit code {report['exit_code']}"}))


def describe_call(name, args):
    """One-line description of a tool call for lists and transcripts."""
    if not isinstance(args, dict):
        return ""
    if name in ("write_file", "edit_file", "read_file", "list_dir"):
        return args.get("path", ".")
    if name == "run_command":
        return args.get("command", "")[:200]
    if name == "search":
        return f"{args.get('pattern', '')!r} in {args.get('path', '.')}"
    if name == "save_memory":
        return args.get("text", "")[:120]
    return ", ".join(f"{k}={str(v)[:40]}" for k, v in args.items())


class ApprovalDialog:
    """Modal question: may GoodBot perform this action?"""

    def __init__(self, root, title, detail, callback, font):
        """Show the dialog; callback receives "yes", "all" or "no" exactly once."""
        self.callback = callback
        self.window = tk.Toplevel(root)
        self.window.title("Approve action")
        self.window.transient(root)
        self.window.geometry("680x420")
        self.window.protocol("WM_DELETE_WINDOW", lambda: self.answer("no"))
        ttk.Label(self.window, text=title, font=("TkDefaultFont", 11, "bold"), padding=6).pack(anchor="w")
        frame = ttk.Frame(self.window)
        text = tk.Text(frame, wrap="none", font=font, height=14)
        yscroll = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=yscroll.set)
        yscroll.pack(side="right", fill="y")
        text.pack(fill="both", expand=True)
        text.insert("end", detail)
        text.configure(state="disabled")
        frame.pack(fill="both", expand=True, padx=6)
        buttons = ttk.Frame(self.window, padding=6)
        ttk.Button(buttons, text="Deny (Esc)", command=lambda: self.answer("no")).pack(side="right", padx=2)
        ttk.Button(buttons, text="Approve All for This Request",
                   command=lambda: self.answer("all")).pack(side="right", padx=2)
        approve = ttk.Button(buttons, text="Approve", command=lambda: self.answer("yes"))
        approve.pack(side="right", padx=2)
        buttons.pack(fill="x")
        self.window.bind("<Escape>", lambda e: self.answer("no"))
        self.window.bind("<Alt-a>", lambda e: self.answer("yes"))
        approve.focus_set()
        self.window.grab_set()

    def answer(self, value):
        """Close the dialog and report the answer."""
        if self.callback is None:
            return
        callback, self.callback = self.callback, None
        try:
            self.window.grab_release()
            self.window.destroy()
        except tk.TclError:
            pass
        callback(value)


class MemoryWindow:
    """List, add, edit and delete memories."""

    def __init__(self, root, store, font):
        """Open the window and load memories."""
        self.store = store
        self.window = tk.Toplevel(root)
        self.window.title("GoodBot Memory")
        self.window.geometry("700x440")
        self.window.transient(root)
        ttk.Label(self.window, padding=6, text="GoodBot includes these notes in every conversation. "
                  "Edit or delete anything you do not want it to know.").pack(anchor="w")
        panes = ttk.PanedWindow(self.window, orient="horizontal")
        list_frame = ttk.Frame(panes)
        self.listbox = tk.Listbox(list_frame, font=font, activestyle="dotbox", exportselection=False)
        scroll = ttk.Scrollbar(list_frame, orient="vertical", command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.listbox.pack(fill="both", expand=True)
        self.listbox.bind("<<ListboxSelect>>", self.on_select)
        panes.add(list_frame, weight=1)
        editor = ttk.Frame(panes)
        self.editor = tk.Text(editor, wrap="word", font=font, height=8, undo=True)
        self.editor.pack(fill="both", expand=True)
        buttons = ttk.Frame(editor)
        ttk.Button(buttons, text="Add as New", command=self.add).pack(side="left", padx=2, pady=4)
        ttk.Button(buttons, text="Save Changes", command=self.save).pack(side="left", padx=2)
        ttk.Button(buttons, text="Delete", command=self.delete).pack(side="left", padx=2)
        ttk.Button(buttons, text="Close", command=self.window.destroy).pack(side="right", padx=2)
        buttons.pack(fill="x")
        panes.add(editor, weight=1)
        panes.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        self.window.bind("<Escape>", lambda e: self.window.destroy())
        self.rows = []
        self.load()

    def load(self, select=None):
        """Reload memories from the database."""
        self.rows = self.store.memories()
        self.listbox.delete(0, "end")
        for row in self.rows:
            self.listbox.insert("end", row["content"].replace("\n", " ")[:120])
        if select is not None and self.rows:
            index = min(select, len(self.rows) - 1)
            self.listbox.selection_set(index)
            self.on_select()

    def selected(self):
        """Return the selected memory row or None."""
        selection = self.listbox.curselection()
        return self.rows[selection[0]] if selection else None

    def on_select(self, _event=None):
        """Show the selected memory in the editor."""
        row = self.selected()
        if row:
            self.editor.delete("1.0", "end")
            self.editor.insert("end", row["content"])

    def add(self):
        """Store the editor text as a new memory."""
        try:
            self.store.add_memory(self.editor.get("1.0", "end"))
        except ValueError as error:
            messagebox.showerror("Memory", str(error), parent=self.window)
            return
        self.load(select=len(self.rows))

    def save(self):
        """Replace the selected memory with the editor text."""
        row = self.selected()
        if not row:
            return self.add()
        try:
            self.store.update_memory(row["id"], self.editor.get("1.0", "end"))
        except ValueError as error:
            messagebox.showerror("Memory", str(error), parent=self.window)
            return
        self.load(select=self.listbox.curselection()[0])

    def delete(self):
        """Delete the selected memory."""
        row = self.selected()
        if row and messagebox.askyesno("Memory", "Delete this memory?", parent=self.window):
            self.store.delete_memory(row["id"])
            self.editor.delete("1.0", "end")
            self.load()


class SettingsDialog:
    """Edit config values. `saved` is True when the user pressed Save."""

    APPROVAL_HELP = {"ask": "Ask before writing files and before running commands",
                     "auto-edit": "Write files freely; ask before running commands",
                     "auto": "Never ask (commands still ask when no sandbox is available)"}

    def __init__(self, root, settings):
        """Show the dialog and block until it closes."""
        self.config = settings
        self.saved = False
        window = self.window = tk.Toplevel(root)
        window.title("Settings")
        window.transient(root)
        window.resizable(False, False)
        form = ttk.Frame(window, padding=10)
        form.pack(fill="both", expand=True)
        self.vars = {}
        rows = [("ollama_url", "Ollama address", "entry"), ("projects_dir", "Projects folder", "entry"),
                ("approval", "Approval", list(self.APPROVAL_HELP)), ("sandbox", "Sandbox", list(config_module.SANDBOX_MODES)),
                ("think", "Show model thinking (slower)", "check"), ("command_timeout", "Command timeout (s)", "int"),
                ("max_steps", "Max rounds per request", "int"), ("context_tokens", "Context size (tokens)", "int")]
        for index, (name, label, kind) in enumerate(rows):
            ttk.Label(form, text=label + ":").grid(row=index, column=0, sticky="w", pady=2, padx=(0, 8))
            value = getattr(settings, name)
            if kind == "check":
                var = tk.BooleanVar(value=value)
                ttk.Checkbutton(form, variable=var).grid(row=index, column=1, sticky="w")
            else:
                var = tk.StringVar(value=str(value))
                if isinstance(kind, list):
                    ttk.Combobox(form, textvariable=var, values=kind, state="readonly", width=14).grid(
                        row=index, column=1, sticky="w")
                else:
                    ttk.Entry(form, textvariable=var, width=46 if kind == "entry" else 10).grid(
                        row=index, column=1, sticky="w")
            self.vars[name] = (var, kind)
        self.help = ttk.Label(form, foreground=COLORS["muted"], wraplength=420)
        self.help.grid(row=len(rows), column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.vars["approval"][0].trace_add("write", lambda *a: self.explain())
        self.explain()
        buttons = ttk.Frame(window, padding=(10, 0, 10, 10))
        ttk.Button(buttons, text="Cancel", command=window.destroy).pack(side="right", padx=2)
        ttk.Button(buttons, text="Save", command=self.save).pack(side="right", padx=2)
        buttons.pack(fill="x")
        window.bind("<Escape>", lambda e: window.destroy())
        window.grab_set()
        root.wait_window(window)

    def explain(self):
        """Describe the selected approval mode and sandbox state."""
        mode = self.vars["approval"][0].get()
        state = "available" if sandbox.bwrap_works() else "NOT available on this system"
        self.help.configure(text=f"{self.APPROVAL_HELP.get(mode, '')}.\nBubblewrap sandbox: {state}.")

    def save(self):
        """Validate and store the values."""
        for name, (var, kind) in self.vars.items():
            value = var.get()
            if kind == "int":
                try:
                    value = int(value)
                except ValueError:
                    messagebox.showerror("Settings", f"{name} must be a whole number.", parent=self.window)
                    return
            setattr(self.config, name, value)
        self.config.validate()
        self.saved = True
        self.window.destroy()


def run(store, settings):
    """Create the Tk root and run the main loop."""
    try:
        root = tk.Tk(className="GoodBot")
    except tk.TclError as error:
        print(f"Cannot open a window ({error}). Use 'goodbot --cli' without a display.")
        return 1
    icon = Path(__file__).with_name("icon.png")
    if icon.is_file():
        try:
            root.iconphoto(True, tk.PhotoImage(file=str(icon)))
        except tk.TclError:
            pass
    App(root, store, settings)
    root.mainloop()
    return 0
