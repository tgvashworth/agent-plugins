import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from PIL import Image
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from agnt import cli
from agnt.attachments import Draft
from agnt.core import Config, Plan, Repo
from agnt.process import AgentExit
from agnt.ui import Screen


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    draft = Draft()
    text = "Investigate the behaviour"
    repo = Repo("repo", tmp_path, "example")
    plan = Plan(repo, text, "feature", True, base="origin/main")
    return plan, tmp_path, Config(), draft, text


def test_clarification_edits_original_and_preserves_images(prepared, monkeypatch, tmp_path):
    plan, path, config, draft, text = prepared
    source = tmp_path / "screenshot.png"
    Image.new("RGB", (10, 10)).save(source)
    image = draft.reserve(source)

    async def original_import():
        job = asyncio.create_task(draft.import_image(image))
        draft.jobs[image.token] = job
        await job

    asyncio.run(original_import())
    source.unlink()
    text += " " + image.token
    prepared = plan, path, config, draft, text
    args = cli.parser().parse_args([])
    failure = AgentExit(1, "Please clarify which environment you mean.")
    shown = []

    class ObservedScreen(Screen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            shown.append(self)

    monkeypatch.setattr("agnt.ui.Screen", ObservedScreen)

    async def scenario(pipe):
        async def type_clarification():
            while not shown or not shown[0].app.is_running:
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.03)
            screen = shown[0]
            assert screen.phase == "error"
            assert screen.editor.text == text
            assert "which environment" in screen.messages[0]
            assert draft.path(image).is_file()
            pipe.send_text("\x1b[13;2uThis is the staging environment.\r")

        typing = asyncio.create_task(type_clarification())
        result = await asyncio.wait_for(cli.clarify(args, prepared, failure), 3)
        await typing
        return result

    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        result = asyncio.run(scenario(pipe))
    assert result[1] == path
    assert result[4] == text + "\nThis is the staging environment."
    assert result[0].instructions.endswith("[Image A]\nThis is the staging environment.")
    assert draft.active(result[4]) == [image]
    saved = json.loads(cli.state_file().read_text())
    assert saved["instructions"] == plan.instructions
    assert saved["options"]["branch"] == "feature"
    assert saved["status"] == "ready"


def test_main_relaunches_same_worktree_with_combined_prompt(prepared, monkeypatch):
    monkeypatch.setattr("sys.argv", ["agnt"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    launch = AsyncMock(return_value=prepared)
    monkeypatch.setattr(cli, "launch", launch)
    run = Mock(
        side_effect=[AgentExit(1, "Please clarify"), AgentExit(2, "More detail"), AgentExit(0)]
    )
    monkeypatch.setattr(cli, "run_agent", run)
    retries = []

    async def clarify(args, result, failure):
        retries.append(failure.code)
        plan, path, config, draft, text = result
        text += "\nMore context"
        plan.instructions = text
        return plan, path, config, draft, text

    monkeypatch.setattr(cli, "clarify", clarify)
    assert cli.main() == 0
    assert launch.await_count == 1
    assert retries == [1, 2]
    assert all(call.args[1] == prepared[1] for call in run.call_args_list)
    prompts = [call.args[0][-1] for call in run.call_args_list]
    assert prompts[1].endswith("Investigate the behaviour\nMore context")
    assert prompts[2].endswith("Investigate the behaviour\nMore context\nMore context")


@pytest.mark.parametrize("code", [0, 130, -2])
def test_normal_exit_or_interrupt_does_not_reopen_editor(prepared, monkeypatch, code):
    monkeypatch.setattr("sys.argv", ["agnt"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.setattr(cli, "launch", AsyncMock(return_value=prepared))
    monkeypatch.setattr(cli, "run_agent", Mock(return_value=AgentExit(code)))
    retry = AsyncMock()
    monkeypatch.setattr(cli, "clarify", retry)
    assert cli.main() == (130 if code == -2 else code)
    retry.assert_not_called()


def test_no_ui_failure_saves_retry_without_opening_editor(prepared, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["agnt", "--no-ui"])
    monkeypatch.setattr(cli, "launch", AsyncMock(return_value=prepared))
    monkeypatch.setattr(cli, "run_agent", Mock(return_value=AgentExit(42, "Please clarify")))
    retry = AsyncMock()
    monkeypatch.setattr(cli, "clarify", retry)
    assert cli.main() == 42
    retry.assert_not_called()
    assert "agnt --retry" in capsys.readouterr().err
    saved = json.loads(cli.state_file().read_text())
    assert saved["status"] == "agent_error"
    assert saved["agent_output"] == "Please clarify"
    assert saved["options"]["branch"] == "feature"


def test_cancelling_recovery_does_not_relaunch(prepared, monkeypatch):
    monkeypatch.setattr("sys.argv", ["agnt"])
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.setattr(cli, "launch", AsyncMock(return_value=prepared))
    run = Mock(return_value=AgentExit(42, "Please clarify"))
    monkeypatch.setattr(cli, "run_agent", run)
    monkeypatch.setattr(cli, "clarify", AsyncMock(return_value=None))
    assert cli.main() == 42
    assert run.call_count == 1


def test_long_error_keeps_question_visible_with_images(prepared):
    _, path, _, draft, text = prepared
    for n in range(4):
        text += draft.reserve(path / f"{n}.png").token
    with create_pipe_input(), create_app_session(output=DummyOutput()):
        screen = Screen(text, draft=draft)
        screen.phase = "error"
        screen.progress(AgentExit(1, "Diagnostic " * 500 + "\nWhich environment?").message("agent"))
        status = "".join(fragment[1] for fragment in screen.status())
    assert "Which environment?" in status
    assert "press Enter to try again" in status
    assert len(status.splitlines()) <= 8


def test_retry_after_agent_error_opens_editor_before_any_git_preparation(prepared, monkeypatch):
    args = cli.parser().parse_args(["--retry", "--no-model"])
    cli.save_agent_result(args, prepared, failure=AgentExit(42, "Which environment?"))
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("sys.stdout.isatty", lambda: True)
    monkeypatch.setattr(cli.Config, "load", lambda _: Config())
    monkeypatch.setattr(cli.shutil, "which", lambda _: "/bin/true")
    monkeypatch.setattr(cli, "discover", lambda *_: ([prepared[0].repo], "repo"))
    resolve = AsyncMock()
    monkeypatch.setattr(cli, "resolve", resolve)

    class RetryScreen(Screen):
        async def run(self, submit, discovery, auto_submit=False):
            await discovery
            assert not auto_submit
            assert self.phase == "error"
            assert self.editor.text == prepared[4]
            assert "Which environment?" in self.messages[0]
            return None

    monkeypatch.setattr("agnt.ui.Screen", RetryScreen)
    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        assert asyncio.run(cli.launch(args)) is None
    resolve.assert_not_called()
