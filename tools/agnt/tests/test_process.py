import os
import pty
import signal
import sys
import termios

import pytest

from agnt.process import AgentExit, _terminal, run_agent


def assert_restored(fd, expected):
    actual = termios.tcgetattr(fd)
    # macOS can set this transient kernel flag when canonical mode is restored.
    actual[3] &= ~getattr(termios, "PENDIN", 0)
    expected[3] &= ~getattr(termios, "PENDIN", 0)
    assert actual == expected


def test_agent_gets_a_terminal_and_error_is_captured(tmp_path):
    master, slave = pty.openpty()
    attributes = termios.tcgetattr(slave)
    termios.tcsetwinsize(slave, (31, 97))
    program = (
        "import os, sys; "
        "print([os.isatty(i) for i in range(3)], os.get_terminal_size()); "
        "print(os.getcwd()); "
        "sys.stderr.write('\\x1b[31mPlease clarify the target environment.\\x1b[0m\\n'); "
        "sys.exit(42)"
    )
    try:
        with (tmp_path / "output").open("wb") as output:
            result = _terminal([sys.executable, "-c", program], tmp_path, slave, output.fileno())
        assert result.code == 42
        assert "[True, True, True]" in result.output
        assert "columns=97, lines=31" in result.output
        assert str(tmp_path) in result.output
        assert "Please clarify the target environment." in result.message("agent")
        assert "\x1b" not in result.message("agent")
        assert "Please clarify" in (tmp_path / "output").read_text()
        assert_restored(slave, attributes)
    finally:
        os.close(master)
        os.close(slave)


def test_terminal_relays_input_and_bounds_saved_output(tmp_path):
    master, slave = pty.openpty()
    os.write(master, b"clarification\n")
    program = "import sys; text=input(); print('x'*30000); print('Got: '+text); sys.exit(1)"
    try:
        with (tmp_path / "output").open("wb") as output:
            result = _terminal([sys.executable, "-c", program], tmp_path, slave, output.fileno())
        assert result.code == 1
        assert len(result.output.encode()) <= 16 * 1024
        assert "Got: clarification" in result.output
        assert (tmp_path / "output").stat().st_size > 30000
    finally:
        os.close(master)
        os.close(slave)


def test_missing_executable_keeps_terminal_usable(tmp_path):
    master, slave = pty.openpty()
    attributes = termios.tcgetattr(slave)
    try:
        with (tmp_path / "output").open("wb") as output:
            result = _terminal(["/agnt/missing-executable"], tmp_path, slave, output.fileno())
        assert result.code == 127
        assert "Cannot start" in result.output
        assert_restored(slave, attributes)
    finally:
        os.close(master)
        os.close(slave)
    assert run_agent(["/agnt/missing-executable"], tmp_path, interactive=False).code == 127


@pytest.mark.parametrize("code", [130, 143, -signal.SIGINT, -signal.SIGTERM, -signal.SIGHUP])
def test_user_interrupt_is_not_an_agent_failure(code):
    assert AgentExit(code).interrupted
    assert not AgentExit(1).interrupted


def test_error_message_keeps_the_final_clarification_request():
    result = AgentExit(1, "log line\n" * 1000 + "Which environment is this for?\n")
    message = result.message("agent")
    assert "Which environment is this for?" in message
    assert len(message.splitlines()) == 7
