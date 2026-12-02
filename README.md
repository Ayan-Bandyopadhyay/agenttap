<p align="center">
  <img src="assets/banner.svg" alt="agenttap: coding-agent sessions captured as Parquet" width="100%">
</p>

# agenttap

agenttap saves your coding-agent sessions as Parquet files in a folder you choose. Each session records your prompts, what the agent thought, said and did, and how you replied. The data is meant for building RL environments.

It works with Claude Code, Codex, Cursor, Gemini CLI, OpenCode and Antigravity.

## Quick install

Paste this into your coding agent:

```text
Install agenttap from https://github.com/Ayan-Bandyopadhyay/agenttap (read its README) and run `agenttap init`.
Then configure it with me: if you can invoke slash commands, run `/agenttap configure`. Otherwise run
`agenttap configure --json`, ask me which folder to save traces in (offer its `output_dir` as the default) and which
of the listed coding agents to capture (as a checklist or numbered list), then apply my answers with
`agenttap configure --out <folder> --only <comma-separated agents>` and show me `agenttap doctor`.
```

Setup asks you two things: where to save traces (default `~/agent-traces`) and which coding agents to capture. It then hooks the agents you picked, starts the background watcher and backfills your history. Agents with a picker, like Claude Code, show a form with checkboxes; others, like Codex, ask in chat.

To change these later, type `/agenttap configure` in your agent (Codex: `/prompts:agenttap configure`) or run `agenttap configure` in a terminal.

Everything stays on your machine. Secrets are redacted by default, but review the data before you share it.

## Choosing which agents to capture

```bash
agenttap configure                         # asks for the folder, then lists your agents to toggle
agenttap configure --out ~/agent-traces --only claude-code,cursor
agenttap configure --enable codex          # or --disable codex
```

Or type **`/agenttap configure`** in your agent: it shows the agents as a checklist and applies your choice. Unselected agents are unhooked. Agents supported by future versions are captured automatically unless you unselect them.

## Is it on?

Type **`/agenttap`** in your agent. It works like `/mcp`: it shows whether capture is on, whether that agent is hooked, and when it last captured a session. In Codex the command is `/prompts:agenttap`; with the Claude Code plugin it's `/agenttap:status`. From a terminal, run:

```bash
agenttap doctor
```

```
capture       ✓ ON
watcher       ✓ running (pid 43875), starts at login
agent        live hook                              hook last fired  last captured
claude-code  ✓ hooks in ~/.claude/settings.json     2m ago           2m ago
codex        ✓ notify in ~/.codex/config.toml       1h ago           1h ago
cursor       ✗ not hooked (`agenttap install cursor`) never          never
```

**It survives restarts.** The hooks live in each agent's own config files, and the watcher is a login service (launchd on macOS, systemd on Linux) that starts again on its own. Restart Cursor once after installing so it loads its hook.

## Pausing, storage, turning it off

```bash
agenttap pause                 # stop capturing; hooks stay installed but do nothing
agenttap resume                # continue (backfills what happened while paused)
agenttap resume --skip-paused  # continue, but leave out sessions from the pause
agenttap status                # paused or not, folder size, what's captured
```

**How much space?** Expect about 10 MB per day of heavy agent use (about 3–4 GB a year). That's about 8% of the agents' own logs, which are already on your disk. To set a hard limit, use `agenttap init --out <FOLDER_PATH> --max-gb 20` or set `max_output_gb` in the config. Once the folder reaches the limit, agenttap stops writing, and `agenttap status` tells you so. It never deletes anything. To make files smaller, set `max_field_chars = 20000`, which truncates huge tool outputs.

### Turning it off

```bash
agenttap uninstall all        # removes every hook/plugin agenttap added + stops the watcher
```

Or just tell your agent: *"Turn off agenttap."* Only agenttap's own entries are removed; your other hooks and settings stay as they were. If you installed the Claude Code plugin, also run `/plugin uninstall agenttap`.

Captured traces are kept. To delete everything, remove your traces folder, `~/.agenttap` (sync state) and `~/.config/agenttap` (config), then `pipx uninstall agenttap`.

---

## How it works

```
you ─▶ agent ─▶ native session log ─▶ agenttap hook (instant) / watcher (polling) ─▶ <your folder>/*.parquet
```

agenttap does not proxy or intercept API traffic. Each agent already writes a complete local transcript; agenttap parses it into one shared schema. Capture is triggered by:

1. **the agent's own hook or plugin system** (Claude Code hooks/plugin, Codex `notify`, Gemini CLI hooks, OpenCode plugin), so each turn lands within about a second; and
2. **a background watcher** (`agenttap watch`, which runs as a launchd/systemd service). It covers agents without hooks (Antigravity) and anything a hook missed. It also backfills your history.

Hooks never block or fail the agent. They take a git snapshot, start a detached ingest process and exit 0.

## Manual install

```bash
pipx install git+https://github.com/Ayan-Bandyopadhyay/agenttap   # or: uv tool install git+https://...
agenttap init                               # adds the /agenttap command to your agents
agenttap configure                          # choose the folder + agents (hooks them, starts the watcher, backfills)
agenttap doctor                             # check it's on
```

`agenttap install <target> --dry-run` prints each change before anything is written. Existing config files are backed up as `*.agenttap.bak`.

| Agent | How it's captured | Source it reads |
|---|---|---|
| Claude Code | `Stop` / `SubagentStop` / `SessionEnd` hooks, or the plugin below | `~/.claude/projects/*/<session>.jsonl` (+ `subagents/`) |
| Codex CLI | `notify` program in `~/.codex/config.toml` | `~/.codex/sessions/**/rollout-*.jsonl` |
| Cursor | `stop` hook in `~/.cursor/hooks.json` — **experimental** | Cursor's chat DB (`…/Cursor/User/globalStorage/state.vscdb`) |
| Gemini CLI | `AfterAgent` / `SessionEnd` hooks in `~/.gemini/settings.json` | `~/.gemini/tmp/*/chats/session-*.json` |
| OpenCode | JS plugin on `session.idle` (`~/.config/opencode/plugin/agenttap.js`) | `~/.local/share/opencode/storage/**` or `opencode.db` |
| Antigravity | watcher (no hook API) — **experimental** | `~/.gemini/antigravity-cli/conversations/*.db` |
| anything else | `agenttap ingest file.jsonl --agent generic` | canonical JSONL / OpenAI-style messages |

### Claude Code as a plugin

```
/plugin marketplace add Ayan-Bandyopadhyay/agenttap
/plugin install agenttap@agenttap
```

The plugin's hook uses an installed `agenttap` if one is on your PATH. Otherwise it runs from the plugin checkout via `uv`.

### Codex note

Codex allows only one `notify` program. If you already have one, the installer leaves it alone and tells you. In that case, rely on the watcher or chain the two commands yourself.

## Output

```
<out>/
  sessions/<agent>/<YYYY-MM-DD>/<session_id>.parquet   1 row / session  (episode)
  turns/<agent>/<YYYY-MM-DD>/<session_id>.parquet      1 row / user prompt
  steps/<agent>/<YYYY-MM-DD>/<session_id>.parquet      1 row / event     (trajectory)
```

Each file is rewritten atomically whenever its session grows, so re-running is idempotent. You can query everything at once:

```sql
-- duckdb
select agent, count(*), sum(num_tool_calls) from '~/agent-traces/sessions/**/*.parquet' group by 1;

-- (prompt, response, user's next message) triples for reward modelling
select user_prompt, assistant_response, next_user_message, interrupted, num_tool_errors
from '~/agent-traces/turns/**/*.parquet' where next_user_message is not null;
```

```python
import pandas as pd
steps = pd.read_parquet("~/agent-traces/steps")   # pyarrow reads the whole tree
```

### `steps` (the trajectory)
`session_id, agent, seq, turn_index, timestamp, role (user|assistant|tool|system), kind, text, tool_name, tool_call_id, tool_input (JSON), tool_output, is_error, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens, is_sidechain, step_id, parent_id, raw`

`kind` is one of: `user_message` (a human prompt or reply; it starts a new turn), `user_command` (slash/local commands), `assistant_message`, `reasoning`, `tool_call`, `tool_result`, `system` (injected context, compaction summaries, notices, errors), `other`.

### `turns` (per prompt, with the signals RL needs)
`user_prompt, assistant_response, assistant_text_all, num_tool_calls, num_tool_errors, tool_names, output_tokens, duration_s,` **`next_user_message`** (how you responded, which works as an implicit reward or critique), **`interrupted`** (you hit Esc or aborted the turn), `is_last_turn`.

### `sessions` (the episode and its end result)
`title, model, models_used, cwd, git_branch, git_repo_url, git_commit_start, started_at, ended_at, duration_s, num_turns, num_steps, num_tool_calls, num_tool_errors, num_interruptions, token totals, first_user_prompt, final_assistant_message,` and, when a live hook fired, the **end-of-session repo state**: `end_git_head, end_git_dirty_files, end_git_diff_stat, end_git_diff` (`git diff HEAD`, capped by `max_diff_chars`).

## Configuration

`~/.config/agenttap/config.toml` (written by `agenttap init`):

```toml
output_dir = "/Users/me/agent-traces"
enabled = true           # false = paused (agenttap pause / resume)
max_output_gb = 0        # stop writing at this size (0 = no limit)
disabled_agents = []     # e.g. ["cursor"] to never capture an agent
redact = true            # scrub API keys, tokens, private keys, passwords (best effort!)
include_raw = false      # keep each original record in steps.raw (bigger, but re-parseable)
capture_git = true       # snapshot git HEAD/diff when hooks fire
max_diff_chars = 500000
max_field_chars = 0      # truncate huge tool outputs (0 = keep everything)
include_sidechains = true
```

Environment overrides: `AGENTTAP_OUT`, `AGENTTAP_CONFIG`, `AGENTTAP_STATE_DIR`, `CLAUDE_CONFIG_DIR`, `CODEX_HOME`, `GEMINI_HOME`, `ANTIGRAVITY_HOME`, `OPENCODE_DATA_DIR`.

## Privacy

Everything stays on your machine. agenttap never uploads anything. Traces can still contain code, file contents, paths and secrets that the redaction patterns miss, so **review the data before you share it**.

## Generic JSONL (other agents)

```jsonl
{"type": "session", "session_id": "s1", "agent": "my-agent", "model": "x", "cwd": "/repo"}
{"session_id": "s1", "timestamp": "2026-01-01T00:00:00Z", "role": "user", "text": "fix the failing test"}
{"session_id": "s1", "role": "assistant", "kind": "tool_call", "tool_name": "bash", "tool_call_id": "c1", "tool_input": {"cmd": "pytest"}}
{"session_id": "s1", "role": "tool", "kind": "tool_result", "tool_call_id": "c1", "tool_output": "1 failed", "is_error": true}
{"session_id": "s1", "role": "assistant", "text": "Fixed it."}
```

`agenttap ingest run.jsonl --agent generic`

## Related projects

Several tools convert agent logs **after the fact**. agenttap's focus is **always-on, drop-in capture across agents**, with a schema built for RL: turns, next-user-message feedback, interruptions and the end git state.

- [DataClaw](https://github.com/banodoco/dataclaw): exports Claude Code / Codex / Gemini CLI / OpenCode history to Hugging Face, with redaction
- [davanstrien/agent-traces](https://github.com/davanstrien/agent-traces): parses Claude Code / Codex / Pi / ATIF into Polars and Parquet
- [Infatoshi/traces](https://github.com/Infatoshi/traces): local history into distillation datasets
- [TraceLab](https://github.com/uw-syfi/TraceLab): collects, sanitizes and analyzes traces, plus a public dataset
- [Hugging Face agent traces](https://huggingface.co/docs/hub/agent-traces): Hub viewer for raw session JSONL

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e '.[dev]' && .venv/bin/pytest
```

Session formats change between agent releases. Each adapter is one small file in `src/agenttap/adapters/`, and PRs with new fixtures are welcome.
