# Agent-specific skills

Skills are stored separately for each agent under
`web_app/data/agents/<agent-id>/skills/`. The Agent setup panel shows the exact
folder for the selected agent. Add a Markdown file (`.md`) there, then click
**Refresh** in the Skills section to load it. A file named `SKILL.md` is
displayed using its parent folder name; other files use their file name.

Select the skill and save the agent. Only that agent can see or load the skill.
The app reads attached skill files for each chat request, so edits take effect
without restarting the server. Skills are instructions for the model; this
version does not execute tools or code from a skill.
