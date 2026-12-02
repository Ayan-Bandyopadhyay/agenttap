"""agenttap command line."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from . import __version__, adapters, config


def _cfg(args) -> config.Config:
    cfg = config.load()
    if getattr(args, "out", None):
        cfg.output_dir = args.out
    return cfg


def cmd_init(args) -> int:
    cfg = config.load()
    if args.out:
        cfg.output_dir = str(Path(args.out).expanduser().resolve())
    if args.no_redact:
        cfg.redact = False
    if args.include_raw:
        cfg.include_raw = True
    if args.max_gb is not None:
        cfg.max_output_gb = args.max_gb
    if args.out or args.no_redact or args.include_raw or args.max_gb is not None:
        p = config.save(cfg)
        cfg.out.mkdir(parents=True, exist_ok=True)
        print(f"config written to {p}\ntraces will be written to {cfg.out}")
    if not args.no_commands:
        from .install import install_status_commands

        lines = install_status_commands()
        if lines:
            print("added the /agenttap command to:\n  " + "\n  ".join(lines))
    print(
        "\nnext: choose where traces go and which agents to capture:\n"
        "  - in your coding agent: `/agenttap configure` (Codex: `/prompts:agenttap configure` in a new session)\n"
        "  - in a terminal: `agenttap configure` (interactive)\n"
        "  - as an agent without slash commands: `agenttap configure --json`, ask the user for the folder and agents, "
        "then `agenttap configure --out <folder> --only <comma-separated agents>`"
    )
    return 0


def cmd_sync(args) -> int:
    from .pipeline import sync

    cfg = _cfg(args)
    agents = [adapters.ALIASES.get(a, a) for a in args.agent] if args.agent else None
    counts = sync(cfg, agents, full=args.full, verbose=args.verbose)
    if not args.quiet:
        for a, n in counts.items():
            print(f"{a:12s} {n:6d} session(s) written")
        print(f"-> {cfg.out}")
    return 0


def cmd_ingest(args) -> int:
    from .pipeline import ingest_path

    cfg = _cfg(args)
    rows = []
    for p in args.paths:
        rows += ingest_path(adapters.ALIASES.get(args.agent, args.agent), Path(p), cfg)
    if not args.quiet:
        for r in rows:
            print(f"{r['agent']} {r['session_id']}: {r['num_steps']} steps, {r['num_turns']} turns")
    return 0


def cmd_hook(args) -> int:
    from .hooks import run

    return run(args.agent, args.rest)


def cmd_install(args) -> int:
    from .install import INSTALLERS

    if "all" in args.targets:  # every selected agent (see `agenttap configure`) + the watcher
        targets = [a for a in config.load().agents if a in INSTALLERS] + ["watcher"]
    else:
        targets = [adapters.ALIASES.get(t, t) for t in args.targets]
    for t in targets:
        if t == "antigravity":
            t = "watcher"
        if t not in INSTALLERS:
            print(f"unknown target {t}; choose from: all, {', '.join(INSTALLERS)}, antigravity", file=sys.stderr)
            return 2
        print(INSTALLERS[t](dry=args.dry_run))
    return 0


def cmd_configure(args) -> int:
    from .configure import run

    return run(args)


def cmd_doctor(args) -> int:
    from .doctor import run

    return run()


def cmd_pause(args) -> int:
    cfg = config.load()
    cfg.enabled = False
    config.save(cfg)
    print("agenttap paused: hooks and the watcher now do nothing. `agenttap resume` to continue.")
    return 0


def cmd_resume(args) -> int:
    from .store import SyncState

    cfg = config.load()
    cfg.enabled = True
    config.save(cfg)
    if args.skip_paused:
        # mark every session that exists right now as already handled, so nothing from the pause is captured
        state = SyncState()
        for name in cfg.agents:
            for src in adapters.get(name).discover():
                if not state.unchanged(src.key, src.fingerprint):
                    state.mark(src.key, src.fingerprint)
        state.save()
        print("agenttap resumed. Sessions from while it was paused were skipped.")
    else:
        print("agenttap resumed. Sessions from while it was paused will be backfilled on the next sync "
              "(use `agenttap resume --skip-paused` to leave them out).")
    return 0


def cmd_uninstall(args) -> int:
    from .install import UNINSTALLERS

    targets = list(UNINSTALLERS) if "all" in args.targets else [adapters.ALIASES.get(t, t) for t in args.targets]
    for t in targets:
        if t == "antigravity":
            t = "watcher"
        if t not in UNINSTALLERS:
            print(f"unknown target {t}; choose from: all, {', '.join(UNINSTALLERS)}, antigravity", file=sys.stderr)
            return 2
        print(UNINSTALLERS[t](dry=args.dry_run))
    print("captured traces were left in place:", config.load().out)
    return 0


def _start_heartbeat(interval: int) -> None:
    """Rewrite ~/.agenttap/watcher.json every 30s so `agenttap doctor` can tell the watcher is alive
    without asking launchd/systemd (which sandboxes hide)."""
    import json
    import os
    import threading

    path = config.state_dir() / "watcher.json"
    started = time.time()

    def beat() -> None:
        while True:
            try:
                tmp = path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"pid": os.getpid(), "started": started, "last_beat": time.time(), "interval": interval}))
                os.replace(tmp, path)
            except OSError:
                pass
            time.sleep(30)

    threading.Thread(target=beat, daemon=True, name="agenttap-heartbeat").start()


def cmd_watch(args) -> int:
    from .pipeline import sync

    cfg = _cfg(args)
    if not args.once:
        _start_heartbeat(args.interval)
    while True:
        try:
            counts = sync(cfg)
            if any(counts.values()):
                print(time.strftime("%Y-%m-%d %H:%M:%S"), counts, flush=True)
        except Exception as e:  # keep the daemon alive
            print("sync error:", e, file=sys.stderr, flush=True)
        if args.once:
            return 0
        time.sleep(args.interval)


def cmd_status(args) -> int:
    import pyarrow.dataset as ds

    cfg = _cfg(args)
    root = cfg.out / "sessions"
    print(f"output dir: {cfg.out}")
    size = config.output_size_bytes(cfg) if cfg.out.exists() else 0
    cap = f" / cap {cfg.max_output_gb} GB" if cfg.max_output_gb else " (no cap)"
    print(f"state:      {'PAUSED' if not cfg.enabled else 'capturing'}")
    print(f"size:       {size / 1e6:.1f} MB{cap}")
    if why := config.blocked_reason(cfg):
        print(f"NOT CAPTURING: {why}")
    if not root.exists():
        print("no sessions yet")
        return 0
    files = list(root.rglob("*.parquet"))
    if not files:
        print("no sessions yet")
        return 0
    t = ds.dataset([str(f) for f in files], format="parquet").to_table(
        columns=["agent", "num_steps", "num_turns", "num_tool_calls", "started_at"]
    )
    rows = t.to_pylist()
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["agent"], []).append(r)
    print(f"{'agent':12s} {'sessions':>9s} {'turns':>8s} {'steps':>9s} {'tool calls':>11s}  latest")
    for a, rs in sorted(by.items()):
        latest = max((r["started_at"] for r in rs if r["started_at"]), default=None)
        print(
            f"{a:12s} {len(rs):9d} {sum(r['num_turns'] or 0 for r in rs):8d} {sum(r['num_steps'] or 0 for r in rs):9d} "
            f"{sum(r['num_tool_calls'] or 0 for r in rs):11d}  {latest:%Y-%m-%d %H:%M}" if latest else ""
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agenttap", description="Capture coding-agent traces as Parquet.")
    ap.add_argument("--version", action="version", version=f"agenttap {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="add the /agenttap command to your agents (then run `agenttap configure`)")
    p.add_argument("--out", help="folder where Parquet traces go (or choose it in `agenttap configure`)")
    p.add_argument("--no-redact", action="store_true", help="disable secret scrubbing")
    p.add_argument("--max-gb", type=float, help="stop writing once the folder reaches this many GB")
    p.add_argument("--include-raw", action="store_true", help="keep each original record in steps.raw")
    p.add_argument("--no-commands", action="store_true", help="don't add the /agenttap slash command to your agents")
    p.set_defaults(fn=cmd_init)

    p = sub.add_parser("sync", help="ingest new/changed sessions from every agent's local store")
    p.add_argument("--agent", action="append", help="limit to an agent (repeatable)")
    p.add_argument("--full", action="store_true", help="re-ingest everything, ignoring sync state")
    p.add_argument("--out", help="override output folder")
    p.add_argument("--quiet", action="store_true")
    p.add_argument("--verbose", action="store_true")
    p.set_defaults(fn=cmd_sync)

    p = sub.add_parser("ingest", help="ingest specific session files")
    p.add_argument("paths", nargs="+")
    p.add_argument("--agent", required=True, help=f"one of: {', '.join(adapters.ADAPTERS)}")
    p.add_argument("--out")
    p.add_argument("--quiet", action="store_true")
    p.set_defaults(fn=cmd_ingest)

    p = sub.add_parser("hook", help="(called by agent hooks) capture the session that just progressed")
    p.add_argument("agent")
    p.add_argument("rest", nargs=argparse.REMAINDER)
    p.set_defaults(fn=cmd_hook)

    p = sub.add_parser("install", help="wire agenttap into agents: all | claude-code | codex | cursor | gemini-cli | opencode | antigravity | watcher")
    p.add_argument("targets", nargs="+")
    p.add_argument("--dry-run", action="store_true", help="print the changes without writing")
    p.set_defaults(fn=cmd_install)

    p = sub.add_parser("configure", help="choose which coding agents to capture (lists the ones on this machine)")
    p.add_argument("--out", help="folder where Parquet traces go")
    p.add_argument("--only", help="comma-separated agents to capture, e.g. claude-code,cursor (everything else is unhooked)")
    p.add_argument("--enable", nargs="+", help="start capturing these agents")
    p.add_argument("--disable", nargs="+", help="stop capturing these agents")
    p.add_argument("--json", action="store_true", help="print the agent list as JSON")
    p.set_defaults(fn=cmd_configure)

    p = sub.add_parser("doctor", help="check that capture is on: hooks per agent, watcher, last capture times")
    p.set_defaults(fn=cmd_doctor)

    p = sub.add_parser("pause", help="temporarily stop capturing (hooks stay installed but do nothing)")
    p.set_defaults(fn=cmd_pause)

    p = sub.add_parser("resume", help="resume capturing after `agenttap pause`")
    p.add_argument("--skip-paused", action="store_true", help="don't backfill sessions that happened while paused")
    p.set_defaults(fn=cmd_resume)

    p = sub.add_parser("uninstall", help="stop capturing: remove hooks/plugins/watcher (all | claude-code | codex | ...)")
    p.add_argument("targets", nargs="+")
    p.add_argument("--dry-run", action="store_true", help="print the changes without writing")
    p.set_defaults(fn=cmd_uninstall)

    p = sub.add_parser("watch", help="poll all agents and sync periodically (for agents without hooks)")
    p.add_argument("--interval", type=int, default=120)
    p.add_argument("--once", action="store_true")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_watch)

    p = sub.add_parser("status", help="summarize what has been captured")
    p.add_argument("--out")
    p.set_defaults(fn=cmd_status)

    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="agenttap: %(message)s")
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
