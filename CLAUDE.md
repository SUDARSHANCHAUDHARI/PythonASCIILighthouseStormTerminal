# Claude Code — PythonASCIILighthouseStormTerminal

Shared instructions live in `AGENTS.md`. Claude Code does not read `AGENTS.md` by itself, so the import below is what loads it.

@AGENTS.md

Claude-only working rules:

- Edit for existing files, Write only for new files or a full rewrite.
- Never route a file write through Bash to get past a hook. If a hook blocks a change, report it and stop.
