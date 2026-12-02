import asyncio
from types import SimpleNamespace

import pytest
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.input.vt100_parser import Vt100Parser
from prompt_toolkit.output import DummyOutput

from agnt.theme import (
    BACKGROUND_QUERY,
    DISABLE_REPORTS,
    ReportParser,
    TerminalTheme,
    background_theme,
)
from agnt.ui import Screen


@pytest.mark.parametrize(
    "payload,mode",
    [
        ("rgb:ffff/ffff/ffff", "light"),
        ("rgb:f1/f3/f5", "light"),
        ("rgb:f/f/f", "light"),
        ("rgb:2020/2424/2b2b", "dark"),
        ("rgb:0/0/0", "dark"),
        ("rgb:FFFF/FFFF/FFFF", "light"),
        ("rgb:nope", None),
    ],
)
def test_background_detection_supports_terminal_channel_formats(payload, mode):
    assert background_theme(payload) == mode


@pytest.mark.parametrize("ending", ["\x07", "\x1b\\"])
def test_fragmented_colour_reports_are_not_inserted_into_task(ending):
    keys, backgrounds, schemes = [], [], []
    parser = ReportParser(Vt100Parser(keys.append), backgrounds.append, schemes.append)
    stream = "hello\x1b]11;rgb:ffff/ffff/ffff" + ending + "\x1b[?997;2n world\x1b[A"
    for char in stream:
        parser.feed(char)
    parser.flush()
    assert backgrounds == ["rgb:ffff/ffff/ffff"]
    assert schemes == ["light"]
    assert "".join(key.data for key in keys) == "hello world\x1b[A"


def test_pasted_terminal_sequences_are_preserved_even_across_flushes():
    keys, backgrounds, schemes = [], [], []
    parser = ReportParser(Vt100Parser(keys.append), backgrounds.append, schemes.append)
    text = "example: \x1b]11;rgb:0/0/0\x07\n\x1b[?997;1n"
    parser.feed("\x1b[200~" + text + "\x1b[20")
    parser.flush()
    parser.feed("1~\x1b]11;rgb:f/f/f\x07")
    parser.flush()
    assert len(keys) == 1
    assert keys[0].data == text
    assert backgrounds == ["rgb:f/f/f"]
    assert schemes == []


def test_escape_and_alt_enter_are_not_delayed_indefinitely():
    keys = []
    parser = ReportParser(Vt100Parser(keys.append), lambda _: None, lambda _: None)
    parser.feed("\x1b")
    parser.flush()
    assert len(keys) == 1 and keys[0].data == "\x1b"
    parser.feed("\x1b\r")
    parser.flush()
    assert [key.data for key in keys[1:]] == ["\x1b", "\r"]


def test_unknown_terminal_uses_its_default_colours(monkeypatch):
    monkeypatch.delenv("AGNT_THEME", raising=False)
    monkeypatch.delenv("COLORFGBG", raising=False)
    theme = TerminalTheme()
    style = theme.style.get_attrs_for_style_str("class:editor")
    assert style.bgcolor == "" and style.color == ""


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_explicit_theme_override(monkeypatch, mode):
    monkeypatch.setenv("AGNT_THEME", mode)
    theme = TerminalTheme()
    assert theme.mode == mode and theme.forced == mode


def test_live_theme_changes_update_editor_without_changing_task(monkeypatch):
    monkeypatch.delenv("AGNT_THEME", raising=False)
    monkeypatch.delenv("COLORFGBG", raising=False)

    async def scenario(pipe):
        original_parser = pipe.vt100_parser
        screen = Screen()

        async def discovery():
            return [], None

        async def exercise():
            try:
                await asyncio.sleep(0.04)
                pipe.send_text("my task\x1b]11;rgb:ffff/ffff/ffff\x07")
                await asyncio.sleep(0.04)
                assert screen.theme.mode == "light"
                light = screen.app.style.get_attrs_for_style_str("class:editor")
                pipe.send_text("\x1b[?997;1n\x1b]11;rgb:2020/2424/2b2b\x1b\\")
                await asyncio.sleep(0.04)
                assert screen.theme.mode == "dark"
                dark = screen.app.style.get_attrs_for_style_str("class:editor")
                assert light.bgcolor != dark.bgcolor
                assert light.color != dark.color
                assert screen.editor.text == "my task"
                # A conflicting OS appearance hint must not override the actual background.
                pipe.send_text("\x1b[?997;2n")
                await asyncio.sleep(0.04)
                assert screen.theme.mode == "dark"
                assert screen.editor.text == "my task"
            finally:
                screen.app.exit()

        task = asyncio.create_task(exercise())
        await asyncio.wait_for(screen.run(lambda _: None, discovery()), 3)
        await task
        assert pipe.vt100_parser is original_parser
        assert not screen.theme.active

    with create_pipe_input() as pipe, create_app_session(input=pipe, output=DummyOutput()):
        asyncio.run(scenario(pipe))


def recording_theme(monkeypatch):
    monkeypatch.delenv("AGNT_THEME", raising=False)
    monkeypatch.delenv("COLORFGBG", raising=False)
    output = []
    app = SimpleNamespace(
        input=SimpleNamespace(vt100_parser=Vt100Parser(lambda _: None)),
        output=SimpleNamespace(write_raw=output.append, flush=lambda: None),
        invalidate=lambda: None,
    )
    theme = TerminalTheme()
    theme.start(app)
    return theme, output


@pytest.mark.parametrize("background_first", [False, True])
def test_initial_scheme_reply_does_not_start_another_background_query(
    monkeypatch, background_first
):
    theme, output = recording_theme(monkeypatch)
    callbacks = [lambda: theme.on_scheme("light"), lambda: theme.on_background("rgb:f/f/f")]
    for callback in reversed(callbacks) if background_first else callbacks:
        callback()
    theme.on_scheme("light")  # Duplicate notifications should also be harmless.
    assert "".join(output).count(BACKGROUND_QUERY) == 1
    assert not theme.pending
    theme.on_scheme("dark")
    assert "".join(output).count(BACKGROUND_QUERY) == 2
    assert theme.pending == {"background"}


def test_suspension_waits_for_delayed_replies_without_querying_again(monkeypatch):
    theme, output = recording_theme(monkeypatch)

    async def scenario():
        shutdown = asyncio.create_task(theme.suspend())
        await asyncio.sleep(0.01)
        assert not theme.active and not shutdown.done()
        assert output[-1] == DISABLE_REPORTS
        theme.on_scheme("light")
        await asyncio.sleep(0.01)
        assert not shutdown.done()
        theme.on_background("rgb:f/f/f")
        await asyncio.wait_for(shutdown, 0.2)
        assert not theme.pending

    asyncio.run(scenario())
    assert "".join(output).count(BACKGROUND_QUERY) == 1
    assert theme.mode is None  # Cleanup consumes replies without repainting.


def test_unresponsive_terminal_does_not_block_shutdown(monkeypatch):
    monkeypatch.setattr("agnt.theme.REPORT_TIMEOUT", 0.02)
    theme, output = recording_theme(monkeypatch)
    asyncio.run(asyncio.wait_for(theme.suspend(), 0.2))
    assert not theme.active
    assert output[-1] == DISABLE_REPORTS
