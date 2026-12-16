"""Locate GoodBot's directories and load or save the user's settings.

GoodBot follows the XDG base directory convention:

- settings:  $XDG_CONFIG_HOME/goodbot/config.json  (default ~/.config/goodbot)
- data:      $XDG_DATA_HOME/goodbot/               (default ~/.local/share/goodbot)
- projects:  ~/GoodBotProjects/                    (configurable)

Nothing is ever written inside the GoodBot source checkout.
"""

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

APPROVAL_MODES = ("ask", "auto-edit", "auto")
SANDBOX_MODES = ("auto", "bubblewrap", "off")


def config_dir() -> Path:
    """Return the settings directory, honoring XDG_CONFIG_HOME."""
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "goodbot"


def data_dir() -> Path:
    """Return the data directory (database and logs), honoring XDG_DATA_HOME."""
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "goodbot"


@dataclass
class Config:
    """User settings. Unknown keys in the file are ignored; missing keys use defaults."""

    ollama_url: str = "http://127.0.0.1:11434"
    model: str = ""  # empty: use the first model Ollama reports
    projects_dir: str = field(default_factory=lambda: str(Path.home() / "GoodBotProjects"))
    # ask: approve file writes and commands; auto-edit: approve commands only;
    # auto: approve nothing (commands still run in the sandbox when available).
    approval: str = "auto-edit"
    sandbox: str = "auto"
    think: bool = False
    command_timeout: int = 120  # seconds per run_command / run_tests call
    max_steps: int = 24  # model rounds per agent task
    context_messages: int = 40  # stored messages sent back to the model
    context_tokens: int = 8192  # Ollama num_ctx; tool output needs more than the 2-4k default
    font_size: int = 10
    geometry: str = "1280x800"

    def validate(self) -> "Config":
        """Clamp or reset invalid values so a hand-edited file cannot break startup."""
        defaults = Config()
        if self.approval not in APPROVAL_MODES:
            self.approval = defaults.approval
        if self.sandbox not in SANDBOX_MODES:
            self.sandbox = defaults.sandbox
        for name, low, high in (("command_timeout", 5, 3600), ("max_steps", 1, 200),
                                ("context_messages", 4, 400), ("font_size", 7, 24),
                                ("context_tokens", 2048, 262144)):
            value = getattr(self, name)
            if not isinstance(value, int) or isinstance(value, bool):
                value = getattr(defaults, name)
            setattr(self, name, max(low, min(high, value)))
        for name in ("ollama_url", "model", "projects_dir", "geometry"):
            if not isinstance(getattr(self, name), str):
                setattr(self, name, getattr(defaults, name))
        self.think = bool(self.think)
        return self


def config_path() -> Path:
    """Return the settings file path."""
    return config_dir() / "config.json"


def load() -> Config:
    """Read settings from disk, falling back to defaults for anything unreadable."""
    try:
        raw = json.loads(config_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    known = {f.name for f in fields(Config)}
    return Config(**{k: v for k, v in raw.items() if k in known}).validate()


def save(config: Config) -> None:
    """Write settings atomically so a crash cannot leave a half-written file."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(asdict(config), indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)
