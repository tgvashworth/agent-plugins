# agnt

Describe a task, prepare its Git worktree, and start your coding agent.

Run `agnt` in a new terminal workspace. A fullscreen editor opens immediately.
Type or paste the task and press Enter. The launcher resolves the repository and
branch, creates or reuses a Worktrunk worktree, then opens your configured agent
with your original instructions and the launch facts. Codex is the default.
You can switch away while it works.

The padded editor grows with your text. Up/down follow wrapped screen rows,
keeping your horizontal position across paragraphs. Shift+arrows select text;
you can also click and drag. Typing or pasting replaces a selection. Ctrl+C
copies selected text (including to the macOS clipboard), Ctrl+X cuts, and Ctrl+Y
pastes the last copied or cut selection.

Drop image files into the editor to insert inline `[Image A]` badges at the
text cursor. Click to position the cursor before dropping; the terminal does
not report the drop location. You can move past a badge, select it, delete it,
or cut and paste it like one character. Ctrl+Z undoes edits, including deleting
an attachment. Badges keep their labels when moved or removed. Filenames,
dimensions, loading progress and errors appear below the editor.

PNG, JPEG, GIF and WebP files up to 32 MiB each are supported. Other formats
produce an error badge; convert them first or delete the badge to continue.
Pasting image file paths also works, including quoted paths with spaces and
multiple paths. This uses file drops, not image pixels copied to the clipboard.
Whether a screenshot can be dragged directly depends on your terminal; cmux
provides a file path for those drops. Include a brief task description with
your images.

The editor detects the terminal's background and uses a light or dark palette.
Terminals with colour-scheme notifications update the palette while the editor
is open. Other terminals inherit their default colours when detection is
unavailable. Set `AGNT_THEME=light` or `AGNT_THEME=dark` to override detection.

Enter submits, Shift+Enter or Ctrl+J adds a newline, and Ctrl+C cancels when there
is no selection. Multiline paste is supported. Errors keep your input for
editing and retry. Ambiguous repositories
or branch matches appear as a list: use the arrow keys and Enter to choose.

If the coding agent exits with an error, the editor reopens with your original
prompt and attachments. Its recent error output appears below the prompt. Add
the requested clarification (Shift+Enter adds a new line), then press Enter to
launch again with the combined instructions. This reuses the worktree already
prepared for the task. Successful exits and Ctrl+C end the launcher normally.
The reopened editor waits for you to submit; it never retries the failed agent
automatically. Failed interactive launches retain the most recent 16 KiB of
agent output in the private launch record for error display and retry.

With `--no-ui` or redirected input/output, an agent error returns its exit status
and saves the task instead of opening an editor. Run `agnt --retry` in a terminal
to edit that failed prompt before another attempt.

## Install

Requires Git, [Worktrunk](https://worktrunk.dev/), and your chosen coding agent's
CLI. Codex CLI with a working sign-in handles task resolution, even when another
agent handles the coding task. GitHub CLI authentication is needed for PRs.
Install [uv](https://docs.astral.sh/uv/) first.

```sh
git clone git@github.com:tgvashworth/agent-plugins.git
cd agent-plugins
uv tool install --editable ./tools/agnt --python 3.14
mkdir -p ~/.config/agnt
cp -n tools/agnt/config.example.toml ~/.config/agnt/config.toml
```

The copy command preserves an existing config. For an existing agnt installation,
run `uv tool install --force --editable ./tools/agnt --python 3.14` to switch its
source to this checkout. Update your `.zshrc` source path as shown below if you
previously installed from the standalone agnt repository.

For the shell to remain in the selected worktree when Codex exits, source
`agnt.zsh` from your `.zshrc`. Replace any existing `agnt` shell function with:

```sh
source /path/to/agent-plugins/tools/agnt/agnt.zsh
```

The wrapper expects the installed executable at `~/.local/bin/agnt`. The CLI also
works on its own, including from other shells, but cannot change its parent
shell's directory.

## Usage

```sh
agnt
agnt "Pick up https://github.com/owner/repo/pull/123"
agnt "TEAM-123 — I think the issue is in token refresh"
agnt --repo backend "Investigate the token refresh bug"
agnt --repo backend --branch existing-feature "Continue this work"
agnt --base origin/release "Fix the release build"
agnt --image ~/Desktop/screenshot.png "Fix this layout"
agnt "TEAM-123 — implement the fix"
agnt --dry-run "Investigate the auth proxy"
agnt --retry
agnt --list-repos
```

Your instructions determine what the agent does. The launcher adds repository,
branch, and worktree facts without requesting skills or restricting the initial
turn. Your text is passed verbatim as an argument; it is never evaluated as shell code.
Image badges become labelled references in the prompt. Codex receives the actual
image files as native attachments, in prompt order, with a label-to-file mapping.
Repeat `--image` / `-i` for multiple files when using arguments or `--no-ui`.

`--dry-run` prints the resolved plan as JSON. It performs read-only lookups but
does not fetch, create branches, write launch records, or start the agent.
`--no-ui` prints progress instead of opening a fullscreen interface. Instructions
can also be piped on stdin. `--no-model` uses explicit references and a slug of
the task title, without language-model calls.

## Repository and branch selection

Repositories are discovered under `~/code` and from zoxide when installed.
Linked worktrees share one repository entry. Separate clones stay separate.
Use `--repo` with an alias, `owner/name`, or a local path to disambiguate them.

Explicit options take precedence. A target PR chooses its repository and branch.
Linear issues can select a repository by team mapping or linked PR. Otherwise,
the current repository is the default; task interpretation can identify another
repository named in your instructions. A PR mentioned as background does not
have to become the target.

Branch existence is checked against local branches and fresh origin metadata.
Exact issue identifiers are matched with boundaries, so `TEAM-123` does not
match `TEAM-1234`. Multiple matching branches need a choice. A missing explicit
branch or failed reference lookup produces an error rather than a new branch.

For new work, agnt fetches origin and branches from the remote's actual default
branch, unless `--base` is set. It does not pull the branch you happened to be on.
Existing worktrees are reused. Clean branches tracking origin can fast-forward;
dirty or diverged branches are preserved and their state is included in the
initial agent prompt. Worktrunk retains its usual hooks and trust prompts.

## Configuration

Set the launch command and your aliases in `~/.config/agnt/config.toml`:

```toml
agent = ["codex"]
agent_images = "auto"
roots = ["~/code"]
resolver_model = "gpt-6-luna"
timeout = 180

[repos.backend]
path = "~/code/github.com/my-org/backend"
aliases = ["api"]
description = "API server and authentication"

[linear_teams]
TEAM = "backend"
```

`agent` accepts an executable name or an argument list. For example,
`agent = "claude"` launches Claude Code; `agent = ["claude", "--model", "sonnet"]`
also supplies agent options. The complete prompt is appended as one final
argument. Use an executable path or wrapper script for agents with a different
CLI interface. These values are passed directly to the program, without shell
evaluation. Codex remains the default when `agent` is omitted.

`agent_images = "auto"` enables native attachments when the executable is named
`codex`. Use `"codex"` explicitly for a Codex wrapper. Set `"paths"` for an agent
that can open local images from paths in its prompt; this adds the saved paths
without native image flags. `"none"` rejects attachments. Other executables in
auto mode report a clear error before any Git changes, keeping your draft.

Task interpretation uses an ephemeral, read-only `codex exec` run with structured
output, existing Codex authentication, and no user MCP/plugin configuration.
Only repository names/descriptions, task text, and reference metadata are sent.
Local paths serve as repository identifiers. Model output is validated before
any Git changes. No separate model API key is needed.

Linear metadata uses `LINEAR_API_KEY` when available. Otherwise, agnt tries the
authenticated integrations configured in Codex with a read-only lookup prompt.
That fallback loads your Codex integrations and may take longer. It must verify
the issue before proceeding. Configure `linear_command` for a dedicated reader
instead, or use an API key with `--no-model`. Its argument-list and JSON contract
are documented in `config.example.toml`.

Failed lookups remain visible; configure the relevant integration or edit the
task and press Enter to retry. Fullscreen mode is optional, and cmux is not a
dependency. There is no background service: work continues in the terminal when
you select another workspace.

Launch records, including the original instructions, are stored with owner-only
permissions at `~/.local/state/agnt/last.json`. `--retry` reloads the last launch;
after successful preparation it reuses the recorded branch. XDG config/state
directory overrides are supported. Avoid putting secrets in task instructions.

Attachments are copied immediately to private files under
`~/.local/state/agnt/drafts/<draft-id>/`, outside the repository. Retry uses those
copies, so moving the original screenshot or switching worktrees is safe. Copies
and draft manifests have owner-only permissions. Removed images stay in their
draft for undo, but are excluded from the agent launch. Drafts are retained until
you delete their directories; there is no automatic cleanup. Deleting a draft
referenced by `last.json` disables retry for that launch. Dry runs use temporary
copies and do not retain an image draft. The routing model receives task text
and image labels, not the image files.

## Development

```sh
cd tools/agnt
uv sync
uv run pytest
uv run ruff check .
uv run ruff format --check .
```

Tests use temporary Git repositories. Worktrunk integration tests run when `wt`
is installed. They cover fresh remote defaults, remote-only branches and worktree
reuse. Other tests cover branch preservation, routing, fullscreen input, errors,
and dry runs. Live model and Linear access are not required by the test suite.
