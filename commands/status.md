---
description: agenttap status - is trace capture on and collecting?
allowed-tools: Bash(*/bin/agenttap doctor*)
---
!`"${CLAUDE_PLUGIN_ROOT}/bin/agenttap" doctor 2>&1`

Summarize this agenttap status for me in at most 4 short lines: is capture ON or OFF, is the agent I'm using right now hooked, when it last captured a session, and the exact command to fix anything marked ✗. Do not run any other commands.
