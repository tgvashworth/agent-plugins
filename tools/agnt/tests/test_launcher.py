import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from agnt import gitops
from agnt.core import Config, LaunchError, Plan, Repo, discover, github_name, inspect_repo, run
from agnt.gitops import initial_prompt, prepare, refresh_existing, worktrees
from agnt.resolve import Options, resolve
from agnt.ui import Screen


def call(*args, cwd=None):
    return subprocess.check_output(args, cwd=cwd, text=True, stderr=subprocess.PIPE).strip()


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    origin, seed, repo = (tmp_path / p for p in ["origin.git", "seed", "repo with spaces"])
    call("git", "init", "--bare", "--initial-branch=master", str(origin))
    call("git", "clone", str(origin), str(seed))
    for path in [seed]:
        call("git", "config", "user.email", "test@example.com", cwd=path)
        call("git", "config", "user.name", "Test", cwd=path)
    (seed / "file").write_text("initial\n")
    call("git", "add", ".", cwd=seed)
    call("git", "commit", "-m", "Initial", cwd=seed)
    call("git", "push", "origin", "master", cwd=seed)
    call("git", "clone", str(origin), str(repo))
    call("git", "config", "user.email", "test@example.com", cwd=repo)
    call("git", "config", "user.name", "Test", cwd=repo)
    return repo, seed


async def no_choice(question, choices):
    raise AssertionError(f"Unexpected choice: {question}: {choices}")


def test_discovery_deduplicates_worktrees(checkout, tmp_path):
    repo, _ = checkout
    other = tmp_path / "linked"
    call("git", "worktree", "add", "-b", "linked", str(other), cwd=repo)
    config = Config(roots=[str(tmp_path)], repos={"backend": {"path": str(other)}})
    repos, current = discover(config, other)
    matches = [r for r in repos if r.id == current]
    assert len(matches) == 1
    assert matches[0].path == repo
    assert "backend" in matches[0].aliases


@pytest.mark.parametrize("branch", ["-evil", "../bad", "refs..bad", "{{branch}}", "bad name", "@"])
def test_invalid_branches_rejected_before_lookups(branch):
    with pytest.raises(LaunchError, match="Invalid branch"):
        asyncio.run(resolve("task", [], None, Config(), Options(branch=branch), print, no_choice))


def test_remote_only_branch_reused(checkout):
    repo, seed = checkout
    call("git", "switch", "-c", "remote-feature", cwd=seed)
    call("git", "push", "origin", "remote-feature", cwd=seed)
    r = inspect_repo(repo)
    plan = asyncio.run(
        resolve(
            "Continue",
            [r],
            r.id,
            Config(),
            Options(branch="remote-feature", no_model=True),
            print,
            no_choice,
        )
    )
    assert plan.branch == "remote-feature"
    assert plan.create is False
    assert "remote-feature" not in call("git", "branch", cwd=repo)


def test_missing_explicit_branch_never_creates(checkout):
    repo, _ = checkout
    r = inspect_repo(repo)
    with pytest.raises(LaunchError, match="does not exist"):
        asyncio.run(
            resolve(
                "Continue",
                [r],
                r.id,
                Config(),
                Options(branch="missing", no_model=True),
                print,
                no_choice,
            )
        )


def test_model_cannot_select_unknown_repo(checkout, monkeypatch):
    repo, _ = checkout
    r = inspect_repo(repo)
    monkeypatch.setattr("agnt.resolve.codex_json", AsyncMock(return_value={"repo_id": "unknown"}))
    with pytest.raises(LaunchError, match="unknown repo"):
        asyncio.run(resolve("Fix the proxy", [r], r.id, Config(), Options(), print, no_choice))


@pytest.mark.parametrize(
    "remote,expected",
    [
        ("git@github.com:Owner/Repo.git", "owner/repo"),
        ("ssh://git@github.com/Owner/Repo.git", "owner/repo"),
        ("https://github.com/Owner/Repo.git", "owner/repo"),
        ("git@notgithub.com:Owner/Repo.git", ""),
        ("https://github.com.example.test/Owner/Repo.git", ""),
    ],
)
def test_github_remote_matching_uses_exact_host(remote, expected):
    assert github_name(remote) == expected


def test_background_pr_does_not_override_current_repo(checkout, monkeypatch):
    repo, _ = checkout
    r = inspect_repo(repo)
    url = "https://github.com/elsewhere/other/pull/12"
    monkeypatch.setattr(
        "agnt.resolve.codex_json",
        AsyncMock(
            return_value={
                "repo_id": None,
                "target_pr": None,
                "target_branch": None,
                "branch_slug": "fix-proxy",
            }
        ),
    )
    lookup = AsyncMock()
    monkeypatch.setattr("agnt.resolve.get_pr", lookup)
    plan = asyncio.run(
        resolve(
            f"Fix the proxy, background: {url}", [r], r.id, Config(), Options(), print, no_choice
        )
    )
    assert plan.repo.id == r.id
    assert plan.pr is None
    assert plan.create
    lookup.assert_not_called()


def test_target_pr_changes_repo(checkout, monkeypatch):
    repo, _ = checkout
    current = inspect_repo(repo)
    target = Repo("other", repo, "other", "owner/other")
    url = "https://github.com/owner/other/pull/12"
    monkeypatch.setattr("agnt.resolve.get_pr", AsyncMock(return_value={"headRefName": "feature"}))
    plan = asyncio.run(
        resolve(url, [current, target], current.id, Config(), Options(), print, no_choice)
    )
    assert plan.repo.id == target.id
    assert plan.branch == "feature"
    assert not plan.create


def test_failed_pr_lookup_never_creates(checkout, monkeypatch):
    repo, _ = checkout
    r = inspect_repo(repo)
    r.github = "owner/repo"
    monkeypatch.setattr("agnt.resolve.get_pr", AsyncMock(side_effect=LaunchError("No access")))
    with pytest.raises(LaunchError, match="No access"):
        asyncio.run(
            resolve(
                "https://github.com/owner/repo/pull/12",
                [r],
                r.id,
                Config(),
                Options(),
                print,
                no_choice,
            )
        )


def test_issue_matching_is_exact(checkout, monkeypatch):
    repo, seed = checkout
    for branch in ["tom/aai-123-fix", "aai-1234-other"]:
        call("git", "branch", branch, cwd=seed)
        call("git", "push", "origin", branch, cwd=seed)
    r = inspect_repo(repo)
    monkeypatch.setattr(
        "agnt.resolve.get_issue",
        AsyncMock(
            return_value={
                "identifier": "AAI-123",
                "title": "Proxy fix",
                "prs": [],
                "verified": True,
            }
        ),
    )
    plan = asyncio.run(
        resolve("AAI-123", [r], r.id, Config(), Options(no_model=True), print, no_choice)
    )
    assert plan.branch == "tom/aai-123-fix"
    assert not plan.create


def test_multiple_issue_branches_require_choice(checkout, monkeypatch):
    repo, _ = checkout
    for branch in ["aai-123-one", "aai-123-two"]:
        call("git", "branch", branch, cwd=repo)
    r = inspect_repo(repo)
    monkeypatch.setattr(
        "agnt.resolve.get_issue",
        AsyncMock(
            return_value={
                "identifier": "AAI-123",
                "title": "Proxy fix",
                "prs": [],
            }
        ),
    )
    choice = AsyncMock(return_value="aai-123-two")
    plan = asyncio.run(
        resolve("AAI-123", [r], r.id, Config(), Options(no_model=True), print, choice)
    )
    assert plan.branch == "aai-123-two"
    choice.assert_awaited_once()


@pytest.mark.skipif(not shutil.which("wt"), reason="Worktrunk not installed")
def test_real_worktrunk_new_branch_uses_fresh_remote_default(checkout):
    repo, seed = checkout
    (seed / "file").write_text("new remote commit\n")
    call("git", "commit", "-am", "Update remote", cwd=seed)
    call("git", "push", cwd=seed)
    original = call("git", "rev-parse", "HEAD", cwd=repo)
    plan = Plan(inspect_repo(repo), "Fix proxy", "fix-proxy", True)
    path = asyncio.run(prepare(plan, print))
    assert path.is_dir()
    assert plan.base == "origin/master"
    assert call("git", "rev-parse", "HEAD", cwd=path) == call("git", "rev-parse", "HEAD", cwd=seed)
    assert call("git", "rev-parse", "HEAD", cwd=repo) == original


@pytest.mark.skipif(not shutil.which("wt"), reason="Worktrunk not installed")
def test_real_worktrunk_reuses_remote_branch_and_worktree(checkout):
    repo, seed = checkout
    call("git", "switch", "-c", "existing", cwd=seed)
    call("git", "push", "origin", "existing", cwd=seed)
    plan = Plan(inspect_repo(repo), "Continue", "existing", False)
    first = asyncio.run(prepare(plan, print))
    second = asyncio.run(prepare(plan, print))
    assert first == second
    assert len(asyncio.run(worktrees(repo))) == 2
    assert call("git", "rev-parse", "--abbrev-ref", "@{upstream}", cwd=first) == "origin/existing"


def test_dirty_worktree_is_preserved(checkout):
    repo, _ = checkout
    (repo / "file").write_text("my local changes")
    plan = Plan(inspect_repo(repo), "Continue", "master", False)
    head = call("git", "rev-parse", "HEAD", cwd=repo)
    asyncio.run(refresh_existing(plan, repo, print))
    assert call("git", "rev-parse", "HEAD", cwd=repo) == head
    assert (repo / "file").read_text() == "my local changes"
    assert "uncommitted" in plan.notes[0]


def test_diverged_worktree_is_preserved(checkout):
    repo, seed = checkout
    (repo / "local").write_text("local")
    call("git", "add", ".", cwd=repo)
    call("git", "commit", "-m", "Local commit", cwd=repo)
    (seed / "remote").write_text("remote")
    call("git", "add", ".", cwd=seed)
    call("git", "commit", "-m", "Remote commit", cwd=seed)
    call("git", "push", cwd=seed)
    call("git", "fetch", cwd=repo)
    plan = Plan(inspect_repo(repo), "Continue", "master", False)
    head = call("git", "rev-parse", "HEAD", cwd=repo)
    asyncio.run(refresh_existing(plan, repo, print))
    assert call("git", "rev-parse", "HEAD", cwd=repo) == head
    assert "diverged" in plan.notes[0]


def test_clean_branch_fast_forwards(checkout):
    repo, seed = checkout
    (seed / "file").write_text("new version")
    call("git", "commit", "-am", "Remote commit", cwd=seed)
    call("git", "push", cwd=seed)
    call("git", "fetch", cwd=repo)
    plan = Plan(inspect_repo(repo), "Continue", "master", False)
    asyncio.run(refresh_existing(plan, repo, print))
    assert call("git", "rev-parse", "HEAD", cwd=repo) == call("git", "rev-parse", "HEAD", cwd=seed)


def test_branch_collision_after_resolution_never_switches(checkout, monkeypatch):
    repo, _ = checkout
    call("git", "branch", "collision", cwd=repo)
    switch = AsyncMock()
    monkeypatch.setattr(gitops, "switch", switch)
    with pytest.raises(LaunchError, match="now exists"):
        asyncio.run(prepare(Plan(inspect_repo(repo), "task", "collision", True), print))
    switch.assert_not_called()


@pytest.mark.parametrize(
    "raw",
    [
        "Fix `$(touch /tmp/never)`\nhttps://example.test?q=1&x=2",
        "$u:context\nInvestigate this issue",
    ],
)
def test_prompt_contains_only_launch_facts_and_user_instructions(tmp_path, raw):
    plan = Plan(Repo("id", tmp_path, "repo"), raw, "task", True, base="origin/master")
    prompt = initial_prompt(plan, tmp_path)
    assert prompt == (
        f"Launch facts:\nRepository: repo\nWorktree: {tmp_path}\nBranch: task\n"
        "Action: created from origin/master\n\n"
        "User instructions (preserved verbatim):\n" + raw
    )


def test_process_timeout_cleans_up():
    with pytest.raises(LaunchError, match="timed out"):
        asyncio.run(run(sys.executable, "-c", "import time; time.sleep(30)", timeout=0.05))


def test_fullscreen_multiline_paste_and_submit():
    async def scenario(pipe):
        screen = Screen()
        received = []

        async def work(text):
            received.append(text)
            return "ready"

        async def discovery():
            await asyncio.sleep(0.01)
            return [], None

        async def type_text():
            await asyncio.sleep(0.05)
            pipe.send_text("\x1b[200~Fix proxy\nKeep this thought\x1b[201~\r")

        typing = asyncio.create_task(type_text())
        result = await asyncio.wait_for(screen.run(work, discovery()), 3)
        await typing
        assert result == "ready"
        assert received == ["Fix proxy\nKeep this thought"]

    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        asyncio.run(scenario(pipe))


def test_ui_failure_retains_input_for_retry():
    async def scenario(pipe):
        screen = Screen("task")
        attempts = []

        async def work(text):
            attempts.append(text)
            if len(attempts) == 1:
                raise LaunchError("Network unavailable")
            return "ready"

        async def discovery():
            return [], None

        async def retry():
            while screen.phase != "error":
                await asyncio.sleep(0.01)
            assert screen.editor.text == "task"
            pipe.send_text("\r")

        typing = asyncio.create_task(retry())
        result = await asyncio.wait_for(screen.run(work, discovery(), auto_submit=True), 3)
        await typing
        assert result == "ready"
        assert attempts == ["task", "task"]

    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        asyncio.run(scenario(pipe))


def test_dry_run_does_not_write_refs_or_launch_codex(checkout, tmp_path):
    repo, _ = checkout
    config = tmp_path / "agnt.toml"
    config.write_text("roots = []\n")
    refs = call("git", "show-ref", cwd=repo)
    output = call(
        sys.executable,
        "-m",
        "agnt.cli",
        "--config",
        str(config),
        "--dry-run",
        "--no-model",
        "Fix auth proxy",
        cwd=repo,
    )
    plan = json.loads(output)
    assert plan["branch"] == "fix-auth-proxy"
    assert plan["create"]
    assert call("git", "show-ref", cwd=repo) == refs


@pytest.mark.skipif(not shutil.which("wt"), reason="Worktrunk not installed")
@pytest.mark.parametrize("agent", [["codex"], ["custom-agent", "--profile", "test profile"]])
def test_full_cli_handoff_and_retry(checkout, tmp_path, agent):
    repo, _ = checkout
    tools = tmp_path / "bin"
    tools.mkdir()
    log = tmp_path / "codex.json"
    stub = tools / agent[0]
    stub.write_text(
        f"#!{sys.executable}\n"
        "import json, os, pathlib, sys\n"
        "pathlib.Path(os.environ['CODEX_LOG']).write_text(json.dumps({"
        "'cwd':os.getcwd(),'args':sys.argv[1:]}))\n"
    )
    stub.chmod(0o755)
    config = tmp_path / "agnt.toml"
    config.write_text("roots = []\nagent = " + json.dumps(agent) + "\n")
    directory_file = tmp_path / "cwd.txt"
    env = dict(
        os.environ,
        PATH=str(tools) + os.pathsep + os.environ["PATH"],
        CODEX_LOG=str(log),
        AGNT_CWD_FILE=str(directory_file),
        XDG_STATE_HOME=str(tmp_path / "state"),
    )
    raw = "Fix auth proxy\nKeep these thoughts: `$(touch do-not-create)`"
    args = [sys.executable, "-m", "agnt.cli", "--no-ui", "--no-model", "--config", str(config)]
    subprocess.run([*args, raw], cwd=repo, env=env, capture_output=True, check=True, timeout=30)
    first = json.loads(log.read_text())
    path = Path(first["cwd"])
    assert path.is_dir() and path != repo
    assert first["args"][:-1] == agent[1:]
    assert first["args"][-1].endswith(raw)
    assert directory_file.read_text().strip() == str(path)
    assert not (path / "do-not-create").exists()
    state = tmp_path / "state/agnt/last.json"
    assert state.stat().st_mode & 0o777 == 0o600
    assert json.loads(state.read_text())["status"] == "ready"
    subprocess.run(
        [*args, "--retry"], cwd=repo, env=env, capture_output=True, check=True, timeout=30
    )
    assert json.loads(log.read_text())["cwd"] == str(path)
    assert len(asyncio.run(worktrees(repo))) == 2


@pytest.mark.parametrize(
    "value,expected",
    [
        ('"codex"', ["codex"]),
        ('["codex", "--model", "custom-model"]', ["codex", "--model", "custom-model"]),
        ('["claude"]', ["claude"]),
    ],
)
def test_configured_agent_command(tmp_path, value, expected):
    config = tmp_path / "agnt.toml"
    config.write_text(f"agent = {value}\n")
    assert Config.load(config).agent == expected


def test_codex_is_the_default_agent(tmp_path):
    assert Config.load(tmp_path / "missing.toml").agent == ["codex"]
    config = tmp_path / "agnt.toml"
    config.write_text("roots = []\n")
    assert Config.load(config).agent == ["codex"]


@pytest.mark.parametrize("value", ["[]", '""', '[""]', '["   "]', "42", '["codex", 42]'])
def test_invalid_agent_config_is_rejected(tmp_path, value):
    config = tmp_path / "agnt.toml"
    config.write_text(f"agent = {value}\n")
    with pytest.raises(LaunchError, match="agent must be"):
        Config.load(config)


def test_missing_agent_executable_is_rejected_before_git_changes(checkout, tmp_path):
    repo, _ = checkout
    config = tmp_path / "agnt.toml"
    config.write_text('roots = []\nagent = ["agnt-test-missing-agent"]\n')
    refs = call("git", "show-ref", cwd=repo)
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "agnt.cli",
            "--no-ui",
            "--no-model",
            "--config",
            str(config),
            "Fix auth proxy",
        ],
        cwd=repo,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 1
    assert "Configured agent executable not found" in result.stderr
    assert call("git", "show-ref", cwd=repo) == refs


def test_cancellation_terminates_lookup_process(tmp_path):
    pidfile = tmp_path / "pid"

    async def scenario():
        code = (
            "import os, pathlib, time; "
            f"pathlib.Path({str(pidfile)!r}).write_text(str(os.getpid())); time.sleep(30)"
        )
        task = asyncio.create_task(run(sys.executable, "-c", code))
        for _ in range(100):
            if pidfile.exists():
                break
            await asyncio.sleep(0.01)
        assert pidfile.exists()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(ProcessLookupError):
            os.kill(int(pidfile.read_text()), 0)

    asyncio.run(scenario())


@pytest.fixture
def image_launch(checkout, tmp_path):
    from PIL import Image

    repo, _ = checkout
    tools = tmp_path / "bin"
    tools.mkdir()
    log = tmp_path / "agent.json"
    for name in ["codex", "other-agent"]:
        stub = tools / name
        stub.write_text(
            f"#!{sys.executable}\nimport json, os, pathlib, sys\n"
            f"pathlib.Path({str(log)!r}).write_text(json.dumps("
            "{'cwd':os.getcwd(), 'args':sys.argv[1:]}))\n"
        )
        stub.chmod(0o755)
    config = tmp_path / "agnt.toml"
    config.write_text('roots = []\nagent = ["codex"]\n')
    image = tmp_path / "Screenshot with spaces.png"
    Image.new("RGB", (20, 10), "green").save(image)
    state = tmp_path / "state"
    env = dict(
        os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"], XDG_STATE_HOME=str(state)
    )
    args = [sys.executable, "-m", "agnt.cli", "--no-ui", "--no-model", "--config", str(config)]

    def launch(*extra, success=True):
        result = subprocess.run(
            [*args, *extra], cwd=repo, env=env, capture_output=True, text=True, timeout=30
        )
        assert result.returncode == (0 if success else 1), result.stderr
        return result

    return launch, repo, image, log, config, state


@pytest.mark.skipif(not shutil.which("wt"), reason="Worktrunk not installed")
def test_image_cli_native_handoff_and_retry_without_original(image_launch):
    launch, repo, image, log, _, state = image_launch
    launch("--image", str(image), "Fix the screenshot")
    first = json.loads(log.read_text())
    assert first["args"][0] == "--image"
    managed = Path(first["args"][1])
    assert managed.is_relative_to(state) and managed.read_bytes() == image.read_bytes()
    assert first["args"][2] == "--"
    assert "Fix the screenshot [Image A]" in first["args"][-1]
    assert "Image A: Screenshot with spaces.png; attached image #1" in first["args"][-1]
    assert str(managed) in first["args"][-1]
    assert not list(Path(first["cwd"]).glob("*.png"))
    image.unlink()
    launch("--retry")
    second = json.loads(log.read_text())
    assert second["cwd"] == first["cwd"]
    assert second["args"][1] == str(managed)
    assert len(asyncio.run(worktrees(repo))) == 2


def test_image_adapter_error_keeps_retry_draft_before_git_changes(image_launch):
    launch, repo, image, log, config, state = image_launch
    config.write_text('roots = []\nagent = ["other-agent"]\n')
    refs = call("git", "show-ref", cwd=repo)
    result = launch("--image", str(image), "Fix screenshot", success=False)
    assert "no image adapter" in result.stderr
    assert not log.exists()
    assert call("git", "show-ref", cwd=repo) == refs
    record = json.loads((state / "agnt/last.json").read_text())
    assert record["draft_id"]
    image.unlink()
    config.write_text('roots = []\nagent = ["other-agent"]\nagent_images = "paths"\n')
    launch("--retry")
    args = json.loads(log.read_text())["args"]
    assert len(args) == 1
    assert "Image A:" in args[0] and "file:" in args[0]
    assert "attached image #" not in args[0]


def test_image_dry_run_does_not_keep_copies_or_change_git(image_launch):
    launch, repo, image, log, _, state = image_launch
    refs = call("git", "show-ref", cwd=repo)
    result = launch("--dry-run", "--image", str(image), "Fix screenshot")
    preview = json.loads(result.stdout)
    assert preview["images"] == [{"label": "A", "source": str(image)}]
    assert not state.exists()
    assert not log.exists()
    assert call("git", "show-ref", cwd=repo) == refs


def test_bad_image_keeps_saved_draft_before_git_changes(image_launch):
    launch, repo, image, log, _, state = image_launch
    refs = call("git", "show-ref", cwd=repo)
    image.write_text("invalid")
    result = launch("--image", str(image), "Fix screenshot", success=False)
    assert "Image A" in result.stderr
    assert not log.exists()
    record = json.loads((state / "agnt/last.json").read_text())
    assert (state / "agnt/drafts" / record["draft_id"] / "draft.json").exists()
    assert call("git", "show-ref", cwd=repo) == refs
