"""`agenttap configure`: choose which coding agents to capture.

    agenttap configure                    # list agents found on this machine (interactive toggle in a terminal)
    agenttap configure --json             # same list, machine-readable (for coding agents)
    agenttap configure --only claude-code,cursor
    agenttap configure --enable codex --disable gemini-cli

Applying a selection updates the config, installs hooks for the selected agents, removes them from the rest,
and keeps the background watcher running while anything is selected.
"""

from __future__ import annotations

import json
import sys

from . import config
from .config import ALL_AGENTS

LABELS = {
    "claude-code": "Claude Code",
    "codex": "Codex CLI",
    "cursor": "Cursor",
    "gemini-cli": "Gemini CLI",
    "opencode": "OpenCode",
    "antigravity": "Antigravity",
}


def listing() -> list[dict]:
    from .doctor import agent_rows

    cfg = config.load()
    out = []
    for agent, present, _where, cmd in agent_rows():
        out.append(
            {
                "agent": agent,
                "name": LABELS.get(agent, agent),
                "installed_on_machine": present,
                "selected": agent in cfg.agents,
                "hooked": bool(cmd) and agent != "antigravity",
            }
        )
    return out


def folder_info() -> dict:
    cfg = config.load()
    chosen = config.config_path().exists()
    return {"output_dir": str(cfg.out), "output_dir_chosen": chosen, "default_output_dir": str(config.Config().out)}


def set_folder(path: str) -> str:
    from pathlib import Path

    cfg = config.load()
    cfg.output_dir = str(Path(path).expanduser().resolve())
    config.save(cfg)
    cfg.out.mkdir(parents=True, exist_ok=True)
    return f"traces will be saved in {cfg.out}"


def apply(selected: list[str], quiet: bool = False, backfill: bool = True) -> int:
    from . import install

    unknown = [a for a in selected if a not in ALL_AGENTS]
    if unknown:
        print(f"unknown agent(s): {', '.join(unknown)}. choose from: {', '.join(ALL_AGENTS)}", file=sys.stderr)
        return 2
    cfg = config.load()
    cfg.disabled_agents = [a for a in ALL_AGENTS if a not in selected]
    cfg.agents = [a for a in ALL_AGENTS if a in selected]
    config.save(cfg)
    present = {r["agent"]: r["installed_on_machine"] for r in listing()}
    lines = []
    for a in ALL_AGENTS:
        if a == "antigravity":
            continue  # watcher-only
        if a in selected and present.get(a):
            lines.append(install.INSTALLERS[a]())
        elif a not in selected:
            msg = install.UNINSTALLERS[a](keep_command=True)
            if "removed" in msg:
                lines.append(msg)
    if selected:
        lines.append(install.install_watcher())
    else:
        lines.append(install.uninstall_watcher())
    if selected and backfill:
        _spawn_backfill()
        lines.append("backfilling existing sessions in the background (check progress with `agenttap doctor`)")
    if not quiet:
        print("\n".join(lines))
        print(f"\ncapturing: {', '.join(LABELS[a] for a in selected) or 'nothing'}")
    return 0


def _spawn_backfill() -> None:
    import os
    import subprocess

    if os.environ.get("AGENTTAP_NO_BACKFILL"):  # tests
        return
    log = open(config.state_dir() / "agenttap.log", "a")
    subprocess.Popen(
        [sys.executable, "-m", "agenttap", "sync", "--quiet"],
        stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
    )


def _print_table(rows: list[dict]) -> None:
    for i, r in enumerate(rows, 1):
        box = "[x]" if r["selected"] else "[ ]"
        note = "" if r["installed_on_machine"] else "  (not installed on this machine)"
        print(f"  {i}. {box} {r['name']}{note}")


def interactive() -> int:
    info = folder_info()
    shown = info["output_dir"]
    ans = input(f"Where should traces be saved? [{shown}]: ").strip()
    print(set_folder(ans or shown))
    rows = listing()
    while True:
        print("\nWhich coding agents should agenttap capture?\n")
        _print_table(rows)
        ans = input("\nType numbers to toggle (e.g. 2 4), 'a' = all installed, Enter = save: ").strip().lower()
        if not ans:
            break
        if ans == "a":
            for r in rows:
                r["selected"] = r["installed_on_machine"]
            continue
        for tok in ans.replace(",", " ").split():
            if tok.isdigit() and 1 <= int(tok) <= len(rows):
                r = rows[int(tok) - 1]
                r["selected"] = not r["selected"]
    return apply([r["agent"] for r in rows if r["selected"]])


def run(args) -> int:
    if getattr(args, "out", None):
        print(set_folder(args.out))
        if args.only is None and not (args.enable or args.disable):
            return 0
    if args.only is not None:
        return apply([a.strip() for a in args.only.split(",") if a.strip()])
    if args.enable or args.disable:
        current = set(config.load().agents)
        current |= set(args.enable or [])
        current -= set(args.disable or [])
        return apply([a for a in ALL_AGENTS if a in current])
    if args.json:
        print(json.dumps({**folder_info(), "agents": listing()}, indent=2))
        return 0
    if sys.stdin.isatty() and sys.stdout.isatty():
        return interactive()
    info = folder_info()
    print(f"Traces folder: {info['output_dir']}{'' if info['output_dir_chosen'] else '  (default, not chosen yet)'}\n")
    print("Coding agents (selected = captured):\n")
    _print_table(listing())
    print("\nChange with: agenttap configure --out <folder> --only claude-code,cursor   (or --enable X / --disable Y)")
    return 0
