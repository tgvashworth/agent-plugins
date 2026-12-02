from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path

from .agents import agent_command, check_image_support
from .attachments import Draft
from .core import Config, LaunchError, discover, private_json
from .gitops import initial_prompt, prepare, write_shell_directory
from .process import AgentExit, run_agent
from .resolve import Options, resolve


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        description="Describe a task, prepare its worktree, and launch your configured agent."
    )
    result.add_argument("instructions", nargs="*", help="Task text; omit for fullscreen input")
    result.add_argument("--repo", help="Repository alias, owner/name, or local path")
    result.add_argument("--branch", help="Existing local or origin branch")
    result.add_argument("--base", help="Explicit base for a new branch")
    result.add_argument(
        "--image",
        "-i",
        action="append",
        default=[],
        help="Attach an image file; repeat for multiple images",
    )
    # Keep accepting --do for existing invocations and saved retries.
    result.add_argument("--do", dest="do_work", action="store_true", help=argparse.SUPPRESS)
    result.add_argument(
        "--dry-run", action="store_true", help="Resolve and print JSON; no Git writes"
    )
    result.add_argument(
        "--no-model", action="store_true", help="Use explicit refs and a title slug"
    )
    result.add_argument(
        "--no-ui", action="store_true", help="Print progress without a fullscreen UI"
    )
    result.add_argument("--retry", action="store_true", help="Retry the last launch")
    result.add_argument("--list-repos", action="store_true", help="List known repositories as JSON")
    result.add_argument("--config", type=Path, help="Configuration TOML path")
    result.add_argument("--version", action="version", version="agnt 0.1.0")
    return result


def state_file() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "agnt/last.json"


async def launch(args) -> tuple | None:
    config = Config.load(args.config)
    cwd = Path.cwd()
    text = " ".join(args.instructions)
    draft = Draft()
    previous = {}
    options = Options(args.repo, args.branch, args.base, args.no_model, args.do_work)
    if args.retry:
        if text or args.image:
            raise LaunchError("Use --retry without instructions or images, or start a new launch")
        try:
            previous = json.loads(state_file().read_text())
            text = previous["instructions"]
            if previous.get("draft_id"):
                draft = Draft.load(previous["draft_id"])
                text = draft.text
            cwd = Path(previous["cwd"])
            old = Options(**previous["options"])
            options = Options(
                args.repo or old.repo,
                args.branch or old.branch,
                args.base or old.base,
                args.no_model or old.no_model,
                args.do_work or old.do_work,
            )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise LaunchError("No valid previous launch. Run agnt with a task first.") from exc
    if not sys.stdin.isatty() and not text and not args.list_repos:
        text = sys.stdin.read()
    for image in args.image:
        path = Path(image).expanduser()
        if not path.is_absolute():
            path = cwd / path
        token = draft.reserve(path).token
        text += (" " if text else "") + token
    if not shutil.which("git"):
        raise LaunchError("Install git first")
    discovery = asyncio.create_task(asyncio.to_thread(discover, config, cwd))
    if args.list_repos:
        repos, current = await discovery
        print(
            json.dumps(
                [dict(**r.evidence(), path=str(r.path), current=r.id == current) for r in repos],
                indent=2,
            )
        )
        return None
    if not options.no_model and not shutil.which("codex"):
        raise LaunchError("Install Codex for task resolution, or use --no-model")
    if not args.dry_run:
        if not shutil.which("wt"):
            raise LaunchError("Install Worktrunk (wt) first")
        executable = shutil.which(config.agent[0])
        if not executable:
            raise LaunchError(f"Configured agent executable not found: {config.agent[0]}")
        # Resolve relative executable paths before changing to the target worktree.
        config.agent[0] = os.path.abspath(executable)
    fullscreen = not args.no_ui and not args.dry_run and sys.stdin.isatty() and sys.stdout.isatty()
    screen = None
    if fullscreen:
        from .ui import Screen

        screen = Screen(text, draft=draft, cwd=cwd)
        if previous.get("status") == "agent_error":
            screen.phase = "error"
            screen.progress(
                AgentExit(
                    previous.get("agent_exit_code", 1), previous.get("agent_output", "")
                ).message(Path(config.agent[0]).name)
            )

    def progress(message):
        if screen:
            screen.progress(message)
        else:
            print(message, file=sys.stderr, flush=True)

    async def choose(question, choices):
        if screen:
            return await screen.choose(question, choices)
        raise LaunchError(
            question
            + ":\n"
            + "\n".join(f"  {c}" for c in choices)
            + "\nRun interactively, or supply --repo / --branch."
        )

    async def work(instructions):
        record = dict(
            instructions=draft.routing_text(instructions),
            cwd=str(cwd),
            options=asdict(options),
            status="resolving",
            draft_id=draft.id if draft.attachments else None,
        )
        if not args.dry_run:
            draft.save(instructions)
            private_json(state_file(), record)
        await draft.wait_ready(instructions)
        check_image_support(config, draft, instructions)
        if not draft.has_instructions(instructions):
            raise LaunchError("Add a short task description alongside your images")
        repos, current = await asyncio.shield(discovery)
        plan = await resolve(
            draft.routing_text(instructions), repos, current, config, options, progress, choose
        )
        if args.dry_run:
            preview = plan.to_dict()
            preview["images"] = [
                {"label": image.label, "source": image.source}
                for image in draft.active(instructions)
            ]
            print(json.dumps(preview, indent=2))
            return None
        record.update(status="preparing", plan=plan.to_dict())
        private_json(state_file(), record)

        async def preparation():
            def terminal_progress(message):
                print(message, flush=True)

            return await prepare(plan, terminal_progress)

        path = await screen.terminal(preparation) if screen else await preparation()
        record.update(status="ready", plan=plan.to_dict(), worktree=str(path))
        # Retry a prepared launch by branch so it cannot create a second worktree.
        record["options"].update(repo=str(plan.repo.path), branch=plan.branch, base=None)
        private_json(state_file(), record)
        return plan, path, config, draft, instructions

    if screen:
        return await screen.run(
            work, discovery, auto_submit=bool(text) and previous.get("status") != "agent_error"
        )
    if not text.strip():
        raise LaunchError("Supply instructions, pipe them on stdin, or run agnt in a terminal")
    temporary = None
    try:
        if args.dry_run and args.image:
            temporary = tempfile.TemporaryDirectory(prefix="agnt-preview-")
            draft.directory = Path(temporary.name) / draft.id
        for image in draft.active(text):
            if not image.filename:
                await draft.import_image(image)
        return await work(text)
    finally:
        if temporary:
            temporary.cleanup()


def save_agent_result(args, result, *, failure: AgentExit | None = None):
    plan, path, _, draft, text = result
    draft.save(text)
    record = dict(
        instructions=draft.routing_text(text),
        cwd=str(path),
        options=asdict(
            Options(str(plan.repo.path), plan.branch, None, args.no_model, args.do_work)
        ),
        status="agent_error" if failure else "ready",
        draft_id=draft.id if draft.attachments else None,
        plan=plan.to_dict(),
        worktree=str(path),
    )
    if failure:
        record.update(agent_exit_code=failure.code, agent_output=failure.output)
    private_json(state_file(), record)


async def clarify(args, result, failure: AgentExit):
    from .ui import Screen

    plan, path, config, draft, text = result
    # The first screen's event loop is closed; its completed import jobs must
    # not be awaited on this screen's loop. The owned image files are retained.
    draft.jobs.clear()
    screen = Screen(text, draft=draft, cwd=path)
    screen.phase = "error"
    screen.progress(failure.message(Path(config.agent[0]).name))

    async def resubmit(instructions):
        await draft.wait_ready(instructions)
        check_image_support(config, draft, instructions)
        if not draft.has_instructions(instructions):
            raise LaunchError("Add a short task description alongside your images")
        plan.instructions = draft.routing_text(instructions)
        updated = plan, path, config, draft, instructions
        save_agent_result(args, updated)
        return updated

    discovery = asyncio.sleep(0, result=([plan.repo], plan.repo.id))
    return await screen.run(resubmit, discovery)


def main() -> int:
    args = parser().parse_args()
    try:
        result = asyncio.run(launch(args))
        interactive = not args.no_ui and sys.stdin.isatty() and sys.stdout.isatty()
        while result:
            plan, path, config, draft, text = result
            write_shell_directory(path)
            print(f"Starting {Path(config.agent[0]).name} in {path}", flush=True)
            outcome = run_agent(
                agent_command(config, draft, text, initial_prompt(plan, path)),
                path,
                interactive=interactive,
            )
            if outcome.code == 0 or outcome.interrupted:
                return outcome.code if outcome.code >= 0 else 128 - outcome.code
            save_agent_result(args, result, failure=outcome)
            if not interactive:
                print(outcome.message(Path(config.agent[0]).name), file=sys.stderr)
                print("Run agnt --retry in a terminal to edit the saved prompt.", file=sys.stderr)
                return outcome.code if outcome.code >= 0 else 128 - outcome.code
            retry = asyncio.run(clarify(args, result, outcome))
            if retry is None:
                return outcome.code if outcome.code >= 0 else 128 - outcome.code
            result = retry
        return 0
    except KeyboardInterrupt:
        return 130
    except (LaunchError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"agnt: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
