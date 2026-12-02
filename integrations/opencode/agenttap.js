// agenttap: capture OpenCode sessions as Parquet traces. Installed by `agenttap install opencode`.
export const AgentTap = async ({ $, directory }) => {
  const cmd = ["agenttap"];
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
