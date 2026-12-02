"""Configuration: ~/.config/agenttap/config.toml, overridable with env vars."""

from __future__ import annotations

import os
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

ALL_AGENTS = ["claude-code", "codex", "cursor", "gemini-cli", "opencode", "antigravity"]


def config_path() -> Path:
    if p := os.environ.get("AGENTTAP_CONFIG"):
        return Path(p).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(base).expanduser() / "agenttap" / "config.toml"


def state_dir() -> Path:
    p = Path(os.environ.get("AGENTTAP_STATE_DIR", "~/.agenttap")).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


@dataclass
class Config:
    output_dir: str = "~/agent-traces"
    enabled: bool = True  # `agenttap pause` / `agenttap resume`
    max_output_gb: float = 0  # stop writing once the output folder reaches this size (0 = no limit)
    agents: list[str] = field(default_factory=lambda: list(ALL_AGENTS))
    disabled_agents: list[str] = field(default_factory=list)
    redact: bool = True  # scrub API keys / tokens / private keys before writing
    include_raw: bool = False  # keep the original record JSON in steps.raw
    capture_git: bool = True  # snapshot git HEAD / diff when a live hook fires
    max_diff_chars: int = 500_000
    max_field_chars: int = 0  # truncate any single text field (0 = unlimited)
    include_sidechains: bool = True  # keep sub-agent / sidechain steps

    @property
    def out(self) -> Path:
        return Path(os.environ.get("AGENTTAP_OUT") or self.output_dir).expanduser()


def load() -> Config:
    cfg = Config()
    p = config_path()
    if p.exists():
        data = tomllib.loads(p.read_text())
        for k, v in data.items():
            if hasattr(cfg, k):
                setattr(cfg, k, v)
        # `agents` used to be written out in full; treat it as "everything except disabled_agents" so
        # agents supported by newer agenttap versions are captured automatically.
        cfg.agents = [a for a in ALL_AGENTS if a not in cfg.disabled_agents]
    return cfg


def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    s = str(v).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def save(cfg: Config) -> Path:
    p = config_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# agenttap configuration", ""]
    lines += [f"{k} = {_toml_value(v)}" for k, v in asdict(cfg).items() if k != "agents"]
    p.write_text("\n".join(lines) + "\n")
    return p


def output_size_bytes(cfg: Config) -> int:
    total = 0
    for root, _, files in os.walk(cfg.out):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(root, f))
            except OSError:
                pass
    return total


def blocked_reason(cfg: Config) -> str | None:
    """Why capture should not run right now (paused / over the size cap), or None."""
    if not cfg.enabled:
        return "paused (run `agenttap resume`)"
    if cfg.max_output_gb and output_size_bytes(cfg) >= cfg.max_output_gb * 1e9:
        return f"output folder reached max_output_gb = {cfg.max_output_gb} (raise it in {config_path()} or free space)"
    return None
