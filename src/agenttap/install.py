"""Wire agenttap into each agent's native hook/plugin system. Every installer is idempotent."""

from __future__ import annotations

import json
import os
import platform
import re
import shlex
import shutil
import sys
from pathlib import Path

from .adapters.claude_code import claude_home
from .adapters.codex import codex_home
from .adapters.gemini_cli import gemini_home

MARK = "agenttap"


def agenttap_cmd() -> list[str]:
    exe = shutil.which("agenttap")
    if exe:
        return [exe]
    return [sys.executable, "-m", "agenttap"]


def _cmd_str(*args: str) -> str:
    return " ".join(shlex.quote(x) for x in [*agenttap_cmd(), *args])


def _load_json(p: Path) -> dict:
    if p.exists():
        txt = p.read_text().strip()
        return json.loads(txt) if txt else {}
    return {}


def _save_json(p: Path, data: dict, dry: bool) -> None:
    if dry:
        print(f"--- would write {p} ---\n{json.dumps(data, indent=2)}")
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        shutil.copy2(p, p.with_suffix(p.suffix + ".agenttap.bak"))
    p.write_text(json.dumps(data, indent=2) + "\n")


def _add_hook(hooks: dict, event: str, command: str, matcher: str | None = None) -> None:
    groups = hooks.setdefault(event, [])
    for g in groups:
        for h in g.get("hooks", []):
            if MARK in h.get("command", ""):
                h["command"] = command  # refresh path
                return
    group: dict = {"hooks": [{"type": "command", "command": command, "timeout": 30}]}
    if matcher is not None:
        group["matcher"] = matcher
    groups.append(group)


# --- /agenttap status command for each agent (like /mcp) --------------------------
_SUMMARY = (
    "Summarize this agenttap status for me in at most 4 short lines: is capture ON or OFF, "
    "is the agent I'm using right now hooked, when it last captured a session, and the exact command "
    "to fix anything marked ✗. Do not run any other commands."
)


def _configure_instructions(cmd: str) -> str:
    return (
        "If I asked to configure agenttap (e.g. `/agenttap configure`), do this instead of the status summary. "
        f"Run `{cmd} configure --json`. Then ask me two things, ideally in one form: "
        "(1) which folder to save traces in: offer `output_dir` as the default (say whether I chose it before, see "
        "`output_dir_chosen`) and let me type another path; "
        "(2) which coding agents to capture: list `agents` as a checklist with `selected` ones checked and note any "
        "that aren't `installed_on_machine`. Use your question/multi-select tool if you have one; otherwise a "
        "numbered list I can answer with numbers like `1 2 6`. "
        f"Apply with `{cmd} configure --out <folder> --only <comma-separated agents>` (it hooks the agents, starts "
        "the background watcher and backfills my existing sessions in the background) and show me the result."
    )


def _status_commands() -> dict[str, tuple[Path, str]]:
    run = _cmd_str("doctor")
    base = _cmd_str()
    conf = _configure_instructions(base)
    xdg = Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser()
    cursor_home = Path(os.environ.get("CURSOR_HOME", "~/.cursor")).expanduser()
    return {
        "claude-code": (
            claude_home() / "commands" / "agenttap.md",
            f"---\ndescription: agenttap status - is trace capture on and collecting?\nargument-hint: [configure]\nallowed-tools: Bash({base}:*)\n---\n"
            f"!`{run} 2>&1`\n\nArguments: $ARGUMENTS\n\n{_SUMMARY}\n\n{conf}\n",
        ),
        "gemini-cli": (
            gemini_home() / "commands" / "agenttap.toml",
            f'description = "agenttap status - is trace capture on and collecting?"\nprompt = """\n!{{{run} 2>&1}}\n\nArguments: {{{{args}}}}\n\n{_SUMMARY}\n\n{conf}\n"""\n',
        ),
        "opencode": (
            xdg / "opencode" / "command" / "agenttap.md",
            f"---\ndescription: agenttap status - is trace capture on and collecting?\n---\n!`{run} 2>&1`\n\nArguments: $ARGUMENTS\n\n{_SUMMARY}\n\n{conf}\n",
        ),
        "codex": (
            codex_home() / "prompts" / "agenttap.md",
            f"---\ndescription: agenttap status - is trace capture on and collecting?\n---\n"
            f"Run `{run}` in the shell and show me its output. Then: {_SUMMARY}\n\nArguments: $ARGUMENTS\n\n{conf}\n",
        ),
        "cursor": (
            cursor_home / "commands" / "agenttap.md",
            f"Run `{run}` in the terminal and show me its output. Then: {_SUMMARY}\n\n{conf}\n",
        ),
    }


def _install_status_command(agent: str, dry: bool) -> str:
    path, body = _status_commands()[agent]
    if dry:
        print(f"--- would write {path} ---\n{body}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
    slash = {"codex": "/prompts:agenttap"}.get(agent, "/agenttap")
    return f"  status command: {slash}  ({path})"


def _uninstall_status_command(agent: str, dry: bool) -> str:
    path, _ = _status_commands()[agent]
    if path.exists():
        if not dry:
            path.unlink()
        return f"  removed status command {path}"
    return ""


def install_claude_code(dry: bool = False) -> str:
    p = claude_home() / "settings.json"
    data = _load_json(p)
    hooks = data.setdefault("hooks", {})
    cmd = _cmd_str("hook", "claude-code")
    for ev in ("Stop", "SubagentStop", "SessionEnd"):
        _add_hook(hooks, ev, cmd)
    _save_json(p, data, dry)
    cmd_note = _install_status_command("claude-code", dry)
    return f"claude-code: hooks Stop/SubagentStop/SessionEnd -> {p}\n  (alternative: install as a plugin, see README)" + "\n" + cmd_note


def install_gemini_cli(dry: bool = False) -> str:
    p = gemini_home() / "settings.json"
    data = _load_json(p)
    hooks = data.setdefault("hooks", {})
    cmd = _cmd_str("hook", "gemini-cli")
    for ev in ("AfterAgent", "SessionEnd"):
        _add_hook(hooks, ev, cmd, matcher="*")
    _save_json(p, data, dry)
    cmd_note = _install_status_command("gemini-cli", dry)
    return f"gemini-cli: hooks AfterAgent/SessionEnd -> {p}" + "\n" + cmd_note


def cursor_hooks_file() -> Path:
    return Path(os.environ.get("CURSOR_HOME", "~/.cursor")).expanduser() / "hooks.json"


def install_cursor(dry: bool = False) -> str:
    p = cursor_hooks_file()
    data = _load_json(p)
    data.setdefault("version", 1)
    hooks = data.setdefault("hooks", {})
    cmd = _cmd_str("hook", "cursor")
    entries = hooks.setdefault("stop", [])
    for e in entries:
        if MARK in e.get("command", ""):
            e["command"] = cmd
            break
    else:
        entries.append({"command": cmd})
    _save_json(p, data, dry)
    cmd_note = _install_status_command("cursor", dry)
    return f"cursor: stop hook -> {p} (restart Cursor to pick it up)" + "\n" + cmd_note


def install_codex(dry: bool = False) -> str:
    p = codex_home() / "config.toml"
    txt = p.read_text() if p.exists() else ""
    argv = [*agenttap_cmd(), "hook", "codex"]
    line = "notify = [" + ", ".join(json.dumps(a) for a in argv) + "]"
    m = re.search(r"^notify\s*=.*$", txt, flags=re.M)
    if m and MARK not in m.group(0):
        return (
            f"codex: SKIPPED - {p} already has a notify program:\n    {m.group(0)}\n"
            f"  Codex allows only one. Chain it yourself, or rely on `agenttap install watcher` / `agenttap sync`."
        )
    if m:
        new = txt[: m.start()] + line + txt[m.end() :]
    else:  # notify must be a top-level key: insert before the first [table]
        t = re.search(r"^\[", txt, flags=re.M)
        pos = t.start() if t else len(txt)
        new = txt[:pos] + ("" if pos == 0 or txt[:pos].endswith("\n") else "\n") + line + "\n" + ("\n" if t else "") + txt[pos:]
    if dry:
        print(f"--- would set in {p} ---\n{line}")
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        if p.exists():
            shutil.copy2(p, p.with_suffix(".toml.agenttap.bak"))
        p.write_text(new)
    return f"codex: notify -> {p}\n" + _install_status_command("codex", dry)


OPENCODE_PLUGIN = """// agenttap: capture OpenCode sessions as Parquet traces. Installed by `agenttap install opencode`.
export const AgentTap = async ({ $, directory }) => {
  const cmd = %s;
  return {
    event: async ({ event }) => {
      if (event.type !== "session.idle") return;
      const sid = event.properties?.sessionID;
      if (!sid) return;
      try {
        await $`${cmd} hook opencode --session ${sid} --cwd ${directory}`.quiet().nothrow();
      } catch (_) {}
    },
  };
};
"""


def install_opencode(dry: bool = False) -> str:
    base = Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser() / "opencode"
    pdir = base / "plugin" if (base / "plugin").exists() or not (base / "plugins").exists() else base / "plugins"
    p = pdir / "agenttap.js"
    cmd = json.dumps(agenttap_cmd())
    body = OPENCODE_PLUGIN % cmd
    if dry:
        print(f"--- would write {p} ---\n{body}")
    else:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
    cmd_note = _install_status_command("opencode", dry)
    return f"opencode: plugin -> {p}" + "\n" + cmd_note


def watcher_unit_path() -> Path:
    """launchd plist (macOS) or systemd user unit (Linux). AGENTTAP_SERVICE_DIR redirects it (tests)."""
    name = "ai.agenttap.watch.plist" if platform.system() == "Darwin" else "agenttap-watch.service"
    if d := os.environ.get("AGENTTAP_SERVICE_DIR"):
        return Path(d) / name
    if platform.system() == "Darwin":
        return Path("~/Library/LaunchAgents").expanduser() / name
    return Path("~/.config/systemd/user").expanduser() / name


def _service_managed() -> bool:
    return not os.environ.get("AGENTTAP_SERVICE_DIR")


def install_watcher(dry: bool = False, interval: int = 120) -> str:
    """Background poller: covers agents without hooks (Antigravity) and anything hooks missed."""
    argv = [*agenttap_cmd(), "watch", "--interval", str(interval)]
    if platform.system() == "Darwin":
        p = watcher_unit_path()
        args = "\n".join(f"    <string>{a}</string>" for a in argv)
        log = Path("~/.agenttap/watch.log").expanduser()
        body = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>ai.agenttap.watch</string>
  <key>ProgramArguments</key><array>
{args}
  </array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>LowPriorityIO</key><true/>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>{log}</string>
  <key>StandardErrorPath</key><string>{log}</string>
</dict></plist>
"""
        start = [["launchctl", "bootout", f"gui/{os.getuid()}", str(p)], ["launchctl", "bootstrap", f"gui/{os.getuid()}", str(p)]]
    else:
        p = watcher_unit_path()
        body = f"""[Unit]
Description=agenttap trace watcher

[Service]
ExecStart={' '.join(shlex.quote(a) for a in argv)}
Restart=always
Nice=10

[Install]
WantedBy=default.target
"""
        start = [["systemctl", "--user", "daemon-reload"], ["systemctl", "--user", "enable", "--now", "agenttap-watch"]]
    if dry:
        print(f"--- would write {p} ---\n{body}")
        return f"watcher: would write {p} and start it (it also starts automatically at every login)"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(body)
    import subprocess

    ok = True
    for c in start if _service_managed() else []:
        try:
            r = subprocess.run(c, capture_output=True, text=True, timeout=20)
            ok = r.returncode == 0 if c is start[-1] else ok
        except (OSError, subprocess.TimeoutExpired):
            ok = False
    state = "started" if ok else "written, but could not be started automatically; run: " + " && ".join(" ".join(c) for c in start)
    return f"watcher: {p} {state} (starts automatically at every login)"


INSTALLERS = {
    "claude-code": install_claude_code,
    "codex": install_codex,
    "cursor": install_cursor,
    "gemini-cli": install_gemini_cli,
    "opencode": install_opencode,
    "watcher": install_watcher,
}


# --- uninstall ----------------------------------------------------------------
def _remove_hooks(p: Path, dry: bool) -> bool:
    if not p.exists():
        return False
    data = _load_json(p)
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        return False
    changed = False
    for ev in list(hooks):
        groups = []
        for g in hooks[ev]:
            kept = [h for h in g.get("hooks", []) if MARK not in h.get("command", "")]
            changed |= len(kept) != len(g.get("hooks", []))
            if kept:
                groups.append({**g, "hooks": kept})
        if groups:
            hooks[ev] = groups
        else:
            del hooks[ev]
    if not hooks:
        del data["hooks"]
    if changed:
        _save_json(p, data, dry)
    return changed


def uninstall_claude_code(dry: bool = False, keep_command: bool = False) -> str:
    note = "" if keep_command else _uninstall_status_command("claude-code", dry)
    return _uninstall_claude_code(dry) + ("\n" + note if note else "")


def _uninstall_claude_code(dry: bool = False) -> str:
    p = claude_home() / "settings.json"
    done = _remove_hooks(p, dry)
    return f"claude-code: {'removed hooks from' if done else 'no agenttap hooks in'} {p}\n  (if you installed the plugin: /plugin uninstall agenttap)"


def uninstall_cursor(dry: bool = False, keep_command: bool = False) -> str:
    note = "" if keep_command else _uninstall_status_command("cursor", dry)
    return _uninstall_cursor(dry) + ("\n" + note if note else "")


def _uninstall_cursor(dry: bool = False) -> str:
    p = cursor_hooks_file()
    if not p.exists():
        return "cursor: no hooks file"
    data = _load_json(p)
    hooks = data.get("hooks") or {}
    changed = False
    for ev in list(hooks):
        kept = [e for e in hooks[ev] if MARK not in e.get("command", "")]
        changed |= len(kept) != len(hooks[ev])
        if kept:
            hooks[ev] = kept
        else:
            del hooks[ev]
    if changed:
        _save_json(p, data, dry)
    return f"cursor: {'removed hook from' if changed else 'no agenttap hook in'} {p}"


def uninstall_gemini_cli(dry: bool = False, keep_command: bool = False) -> str:
    note = "" if keep_command else _uninstall_status_command("gemini-cli", dry)
    return _uninstall_gemini_cli(dry) + ("\n" + note if note else "")


def _uninstall_gemini_cli(dry: bool = False) -> str:
    p = gemini_home() / "settings.json"
    return f"gemini-cli: {'removed hooks from' if _remove_hooks(p, dry) else 'no agenttap hooks in'} {p}"


def uninstall_codex(dry: bool = False, keep_command: bool = False) -> str:
    note = "" if keep_command else _uninstall_status_command("codex", dry)
    return _uninstall_codex(dry) + ("\n" + note if note else "")


def _uninstall_codex(dry: bool = False) -> str:
    p = codex_home() / "config.toml"
    txt = p.read_text() if p.exists() else ""
    m = re.search(r"^notify\s*=.*agenttap.*\n?", txt, flags=re.M)
    if not m:
        return f"codex: no agenttap notify in {p}"
    if dry:
        print(f"--- would remove from {p} ---\n{m.group(0).strip()}")
    else:
        p.write_text(txt[: m.start()] + txt[m.end() :])
    return f"codex: removed notify from {p}"


def uninstall_opencode(dry: bool = False, keep_command: bool = False) -> str:
    note = "" if keep_command else _uninstall_status_command("opencode", dry)
    return _uninstall_opencode(dry) + ("\n" + note if note else "")


def _uninstall_opencode(dry: bool = False) -> str:
    base = Path(os.environ.get("XDG_CONFIG_HOME", "~/.config")).expanduser() / "opencode"
    removed = []
    for p in (base / "plugin" / "agenttap.js", base / "plugins" / "agenttap.js"):
        if p.exists():
            removed.append(str(p))
            if not dry:
                p.unlink()
    return f"opencode: {'removed ' + ', '.join(removed) if removed else 'no agenttap plugin found'}"


def uninstall_watcher(dry: bool = False) -> str:
    import subprocess

    p = watcher_unit_path()
    if platform.system() == "Darwin":
        stop = ["launchctl", "bootout", f"gui/{os.getuid()}", str(p)]
    else:
        stop = ["systemctl", "--user", "disable", "--now", "agenttap-watch"]
    if not p.exists():
        return "watcher: not installed"
    if dry:
        return f"watcher: would run `{' '.join(stop)}` and delete {p}"
    if _service_managed():
        try:
            subprocess.run(stop, capture_output=True, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            pass
    p.unlink()
    return f"watcher: stopped and removed {p}"


UNINSTALLERS = {
    "claude-code": uninstall_claude_code,
    "codex": uninstall_codex,
    "cursor": uninstall_cursor,
    "gemini-cli": uninstall_gemini_cli,
    "opencode": uninstall_opencode,
    "watcher": uninstall_watcher,
}


def install_status_commands(dry: bool = False) -> list[str]:
    """Add the /agenttap command to every agent on this machine (no hooks). Used by `agenttap init`."""
    from .doctor import agent_rows

    out = []
    for agent, present, _where, _cmd in agent_rows():
        if present and agent in _status_commands():
            out.append(f"{agent}:" + _install_status_command(agent, dry).replace("  status command:", ""))
    return out
