from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Callable
from pathlib import Path

from .core import LaunchError, Plan, run


async def worktrees(repo: Path) -> dict[str, Path]:
    output = await run("git", "worktree", "list", "--porcelain", "-z", cwd=repo)
    result = {}
    path = None
    for item in output.split("\0"):
        if item.startswith("worktree "):
            path = Path(item.removeprefix("worktree "))
        elif item.startswith("branch refs/heads/") and path:
            result[item.removeprefix("branch refs/heads/")] = path
    return result


async def exists(repo: Path, ref: str) -> bool:
    try:
        await run("git", "show-ref", "--verify", ref, cwd=repo)
        return True
    except LaunchError as exc:
        if "not a valid ref" in str(exc) or "failed:" in str(exc):
            return False
        raise


async def default_base(repo: Path) -> str:
    # Read the remote's actual HEAD rather than a potentially stale origin/HEAD.
    output = await run("git", "ls-remote", "--symref", "origin", "HEAD", cwd=repo)
    match = re.search(r"^ref: refs/heads/(.+)\tHEAD$", output, re.M)
    if not match:
        raise LaunchError("Cannot discover origin's default branch. Supply --base BRANCH.")
    return "origin/" + match[1]


async def switch(plan: Plan) -> None:
    args = ["wt", "switch", "--no-cd"]
    if plan.create:
        args.extend(["--create", "--base", plan.base])
    args.append(plan.pr or plan.branch)
    # Inherit the terminal so Worktrunk can display existing hook-trust prompts.
    proc = await asyncio.create_subprocess_exec(*args, cwd=plan.repo.path)
    try:
        await proc.wait()
    except asyncio.CancelledError:
        if proc.returncode is None:
            proc.terminate()
            await proc.wait()
        raise
    if proc.returncode:
        raise LaunchError("Worktrunk could not prepare the worktree. See its output above; retry.")


async def prepare(plan: Plan, progress: Callable[[str], None]) -> Path:
    repo = plan.repo.path
    remotes = (await run("git", "remote", cwd=repo)).splitlines()
    if "origin" in remotes:
        progress(f"Fetching {plan.repo.name}…")
        await run("git", "fetch", "--prune", "origin", cwd=repo, timeout=120)
    if plan.create:
        if await exists(repo, f"refs/heads/{plan.branch}") or await exists(
            repo, f"refs/remotes/origin/{plan.branch}"
        ):
            raise LaunchError(f"Branch {plan.branch!r} now exists. Retry to reuse it.")
        if not plan.base:
            if "origin" not in remotes:
                raise LaunchError("This repository has no origin. Supply --base BRANCH.")
            plan.base = await default_base(repo)
        # This also rejects a missing or ambiguous explicit base before invoking Worktrunk.
        await run("git", "rev-parse", "--verify", f"{plan.base}^{{commit}}", cwd=repo)
    progress(f"{'Creating' if plan.create else 'Reusing'} {plan.branch}…")
    await switch(plan)
    trees = await worktrees(repo)
    if plan.branch not in trees:
        raise LaunchError(f"Worktrunk returned without a worktree for {plan.branch}")
    path = trees[plan.branch]
    if not path.is_dir():
        raise LaunchError(f"Worktree directory is missing: {path}")
    if not plan.create:
        await refresh_existing(plan, path, progress)
    progress(f"Ready: {path}")
    return path


async def refresh_existing(plan: Plan, path: Path, progress: Callable[[str], None]) -> None:
    status = await run("git", "status", "--porcelain", cwd=path)
    if status:
        plan.notes.append(
            "Worktree has uncommitted changes; preserved without updating the branch."
        )
        return
    # A branch checked out by another invocation during preparation must not be merged.
    branch = await run("git", "branch", "--show-current", cwd=path)
    if branch != plan.branch:
        raise LaunchError("Worktree branch changed during launch. Retry.")
    try:
        upstream = await run("git", "rev-parse", "--symbolic-full-name", "@{upstream}", cwd=path)
    except LaunchError:
        plan.notes.append("Branch has no upstream; preserved its current commit.")
        return
    counts = await run("git", "rev-list", "--left-right", "--count", f"HEAD...{upstream}", cwd=path)
    ahead, behind = map(int, counts.split())
    if ahead and behind:
        plan.notes.append("Branch has diverged from its upstream; preserved without merging.")
    elif behind:
        if not upstream.startswith("refs/remotes/origin/"):
            plan.notes.append("Upstream is not origin; preserved without updating it.")
            return
        progress(f"Fast-forwarding {plan.branch}…")
        await run("git", "merge", "--ff-only", upstream, cwd=path)


def initial_prompt(plan: Plan, path: Path) -> str:
    facts = [
        f"Repository: {plan.repo.github or plan.repo.name}",
        f"Worktree: {path}",
        f"Branch: {plan.branch}",
        f"Action: {'created from ' + str(plan.base) if plan.create else 'reused existing branch'}",
    ]
    if plan.pr:
        facts.append(f"Target PR: {plan.pr}")
    if plan.issue:
        facts.extend(
            [
                f"Issue: {plan.issue.get('url', plan.issue['identifier'])}",
                f"Title: {plan.issue['title']}",
            ]
        )
    facts.extend(plan.notes)
    return (
        "Launch facts:\n"
        + "\n".join(facts)
        + ("\n\nUser instructions (preserved verbatim):\n" + plan.instructions)
    )


def write_shell_directory(path: Path) -> None:
    if target := os.environ.get("AGNT_CWD_FILE"):
        Path(target).write_text(str(path) + "\n")
