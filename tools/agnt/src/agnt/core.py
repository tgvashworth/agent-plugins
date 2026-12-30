from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import subprocess
import tempfile
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


class LaunchError(Exception):
    """An actionable error that can be displayed without a traceback."""


@dataclass
class Config:
    agent: list[str] = field(default_factory=lambda: ["codex"])
    agent_images: str = "auto"
    roots: list[str] = field(default_factory=lambda: ["~/code"])
    repos: dict[str, dict[str, Any]] = field(default_factory=dict)
    linear_teams: dict[str, str] = field(default_factory=dict)
    resolver_model: str = "gpt-6-luna"
    linear_command: list[str] = field(default_factory=list)
    timeout: int = 180

    @classmethod
    def load(cls, path: Path | None = None) -> Config:
        path = path or Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / (
            "agnt/config.toml"
        )
        if not path.exists():
            return cls()
        try:
            data = tomllib.loads(path.read_text())
            config = cls(**data)
            if isinstance(config.agent, str):
                config.agent = [config.agent]
            if (
                not isinstance(config.agent, list)
                or not config.agent
                or not all(isinstance(arg, str) for arg in config.agent)
                or not config.agent[0].strip()
            ):
                raise ValueError("agent must be an executable name or a non-empty argument list")
            config.agent[0] = os.path.expanduser(config.agent[0])
            if config.agent_images not in {"auto", "codex", "paths", "none"}:
                raise ValueError("agent_images must be auto, codex, paths or none")
            if not isinstance(config.roots, list) or not all(
                isinstance(p, str) for p in config.roots
            ):
                raise ValueError("roots must be a list of paths")
            if not isinstance(config.timeout, int) or config.timeout < 1:
                raise ValueError("timeout must be a positive number of seconds")
            if not isinstance(config.linear_command, list) or not all(
                isinstance(p, str) for p in config.linear_command
            ):
                raise ValueError("linear_command must be an argument list")
            return config
        except (TypeError, ValueError, tomllib.TOMLDecodeError) as exc:
            raise LaunchError(f"Invalid configuration at {path}: {exc}") from exc


async def run(
    *args: str, cwd: Path | None = None, input: str | None = None, timeout: int = 60
) -> str:
    """Run an argument vector, cancelling the whole process group on timeout or Ctrl-C."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *map(str, args),
            cwd=cwd,
            stdin=asyncio.subprocess.PIPE if input is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
    except OSError as exc:
        raise LaunchError(f"Cannot run {args[0]}: {exc}") from exc
    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(input.encode() if input is not None else None), timeout
        )
    except (asyncio.CancelledError, TimeoutError) as exc:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            await asyncio.wait_for(proc.wait(), 2)
        except TimeoutError:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise LaunchError(f"{args[0]} timed out after {timeout}s. Retry when available.") from exc
    if proc.returncode:
        detail = stderr.decode(errors="replace").strip() or stdout.decode(errors="replace").strip()
        raise LaunchError(f"{args[0]} failed: {detail[-3000:]}")
    return stdout.decode(errors="replace").strip()


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=15
    )
    if result.returncode:
        raise LaunchError(result.stderr.strip() or "Not a Git repository")
    return result.stdout.strip()


def github_name(remote: str) -> str:
    if "://" in remote:
        parsed = urlparse(remote)
        if parsed.hostname != "github.com":
            return ""
        path = parsed.path.lstrip("/")
    else:
        match = re.fullmatch(r"(?:[^@]+@)?github\.com:(.+)", remote)
        if not match:
            return ""
        path = match[1]
    path = path.rstrip("/").removesuffix(".git")
    return path.lower() if re.fullmatch(r"[\w.-]+/[\w.-]+", path) else ""


@dataclass
class Repo:
    id: str
    path: Path
    name: str
    github: str = ""
    aliases: list[str] = field(default_factory=list)
    description: str = ""

    def evidence(self) -> dict:
        return dict(
            id=self.id,
            name=self.name,
            github=self.github,
            aliases=self.aliases,
            description=self.description,
        )


def inspect_repo(path: Path) -> Repo | None:
    try:
        common = Path(git(path, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        # The first entry is the main worktree, regardless of which linked worktree was found.
        first = git(path, "worktree", "list", "--porcelain").splitlines()[0]
        root = Path(first.removeprefix("worktree "))
        try:
            remote = git(path, "remote", "get-url", "origin")
        except LaunchError:
            remote = ""
        return Repo(str(common.resolve()), root, root.name, github_name(remote))
    except (LaunchError, OSError, subprocess.TimeoutExpired, IndexError):
        return None


def discover(config: Config, cwd: Path) -> tuple[list[Repo], str | None]:
    current = inspect_repo(cwd)
    found = {current.id: current} if current else {}
    paths = [Path(p).expanduser() for p in config.roots]
    try:
        result = subprocess.run(
            ["zoxide", "query", "--list"], capture_output=True, text=True, timeout=3
        )
        candidates = [Path(p) for p in result.stdout.splitlines()] if result.returncode == 0 else []
    except (OSError, subprocess.TimeoutExpired):
        candidates = []
    for root in paths:
        for base, dirs, _ in os.walk(root):
            path = Path(base)
            if (path / ".git").exists():
                candidates.append(path)
                dirs[:] = []
            else:
                dirs[:] = [
                    d
                    for d in dirs
                    if not d.startswith(".")
                    and d
                    not in {"node_modules", "vendor", "output", "dist", "target", "__pycache__"}
                ]
                if len(path.relative_to(root).parts) >= 4:
                    dirs[:] = []
    for item in config.repos.values():
        if not isinstance(item, dict) or "path" not in item:
            raise LaunchError("Each [repos.NAME] needs a path")
        candidates.append(Path(item["path"]).expanduser())
    for path in dict.fromkeys(candidates):
        # Do not run git for every remembered subdirectory of the same checkout.
        if any(path == r.path or r.path in path.parents for r in found.values()):
            continue
        repo = inspect_repo(path)
        if repo:
            found.setdefault(repo.id, repo)
    for alias, item in config.repos.items():
        repo = inspect_repo(Path(item["path"]).expanduser())
        if repo:
            selected = found[repo.id]
            selected.aliases.extend([alias, *item.get("aliases", [])])
            selected.description = item.get("description", "")
    return sorted(found.values(), key=lambda r: str(r.path)), current.id if current else None


@dataclass
class Plan:
    repo: Repo
    instructions: str
    branch: str
    create: bool
    pr: str | None = None
    base: str | None = None
    issue: dict | None = None
    reason: str = ""
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["repo"]["path"] = str(self.repo.path)
        return data


PR_PATTERN = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/pull/(\d+)\b")
ISSUE_PATTERN = re.compile(r"(?<![\w-])([A-Z][A-Z0-9]{1,12}-[1-9]\d*)\b", re.I)


def pr_urls(text: str) -> list[str]:
    return list(dict.fromkeys(m[0] for m in PR_PATTERN.finditer(text)))


def slug(text: str) -> str:
    text = re.sub(r"https?://\S+", "", text.lower())
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:64].rstrip("-") or "task"


def validate_branch(name: str) -> None:
    if not name or name == "@" or name.startswith("-") or "{{" in name or len(name) > 180:
        raise LaunchError(f"Invalid branch name: {name!r}")
    try:
        result = subprocess.run(
            ["git", "check-ref-format", "--branch", name], capture_output=True, timeout=5
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise LaunchError(f"Cannot validate branch: {exc}") from exc
    if result.returncode:
        raise LaunchError(f"Invalid branch name: {name!r}")


def private_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix=".launch-", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, indent=2)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
