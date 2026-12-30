import errno
import json
import os
import pty
import select
import subprocess
import sys
import time

from agnt.theme import BACKGROUND_QUERY, DISABLE_REPORTS


def test_ctrl_c_consumes_delayed_theme_replies_before_restoring_shell(tmp_path):
    """Emulate a terminal replying only after Ctrl+C has closed the editor."""
    program = tmp_path / "probe.py"
    result = tmp_path / "result.json"
    program.write_text(
        "import asyncio, json, os, select, termios\n"
        "from pathlib import Path\n"
        "from agnt.ui import Screen\n"
        "async def main():\n"
        "    screen = Screen()\n"
        "    await screen.run(lambda _: None, asyncio.sleep(0, result=([], None)))\n"
        "    flags = termios.tcgetattr(0)[3]\n"
        "    with screen.app.input.raw_mode():\n"
        "        ready, _, _ = select.select([0], [], [], .15)\n"
        "        leaked = os.read(0, 4096) if ready else b''\n"
        f"    Path({str(result)!r}).write_text(json.dumps({{\n"
        "        'leaked': leaked.decode(),\n"
        "        'echo': bool(flags & termios.ECHO),\n"
        "        'canonical': bool(flags & termios.ICANON),\n"
        "        'pending': sorted(screen.theme.pending),\n"
        "    }))\n"
        "asyncio.run(main())\n"
    )
    env = dict(os.environ, TERM="xterm-256color", XDG_STATE_HOME=str(tmp_path / "state"))
    for variable in ["AGNT_THEME", "COLORFGBG"]:
        env.pop(variable, None)
    master, slave = pty.openpty()
    child = subprocess.Popen(
        [sys.executable, str(program)], stdin=slave, stdout=slave, stderr=slave, env=env
    )
    output = bytearray()
    cancelled = False
    replies = [b"\x1b[?997;2n\x1b]11;rgb:fefe/", b"ffff/ffff\x1b\\"]
    reply_at = None
    deadline = time.monotonic() + 4
    try:
        while time.monotonic() < deadline and child.poll() is None:
            now = time.monotonic()
            if reply_at is not None and now >= reply_at and replies:
                os.write(master, replies.pop(0))
                reply_at = now + 0.01
            readable, _, _ = select.select([master], [], [], 0.005)
            if readable:
                try:
                    data = os.read(master, 65536)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    break
                output.extend(data)
            if not cancelled and BACKGROUND_QUERY.encode() in output:
                os.write(master, b"\x03")
                cancelled = True
            if reply_at is None and DISABLE_REPORTS.encode() in output:
                reply_at = now + 0.03
        child.wait(timeout=1)
        assert child.returncode == 0, output.decode(errors="replace")
        assert cancelled and not replies
        assert json.loads(result.read_text()) == {
            "leaked": "",
            "echo": True,
            "canonical": True,
            "pending": [],
        }
        assert output.count(BACKGROUND_QUERY.encode()) == 1
    finally:
        if child.poll() is None:
            child.kill()
            child.wait()
        os.close(master)
        os.close(slave)
