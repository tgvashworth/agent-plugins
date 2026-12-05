# context

Start a session or pick up a task, ticket, branch, pull request, or plan.
The skill inspects the relevant state without changing files or switching
branches. It uses a structured report to explain the task, branch, current state, and
next steps. It also loads guidance and playbooks for the rest of the session.

For complex work, the agreements default to a disposable prototype. Bring
meaningful choices about user experience, UI, design system use, or app shape
to the user before implementing that direction. Carry the full experience
into implementation and verification.

Ask an agent to use the context skill, for example:

```text
Use context to get up to speed on https://linear.app/acme/issue/ABC-728
```

Edit the session guidance in [SKILL.md](SKILL.md) for defaults that apply
across tasks, or its linked playbook for a specific workflow.
The guidance draws on [Poteto Mode](https://github.com/cursor/plugins/blob/main/pstack/skills/poteto-mode/SKILL.md).
