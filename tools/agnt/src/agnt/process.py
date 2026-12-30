from __future__ import annotations

import errno
import os
import pty
import re
import select
import signal
import subprocess
import sys
import termios
import tty
from dataclasses import dataclass
from pathlib import Path

OUTPUT_LIMIT = 16 * 1024
ANSI = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]")


@dataclass
class AgentExit:
    code: int
    output: str = ""

    @property
    def interrupted(self) -> bool:
        return self.code in {129, 130, 143, -signal.SIGHUP, -signal.SIGINT, -signal.SIGTERM}

    def message(self, name: str) -> str:
        # TUI redraws and colour codes aren't useful in the error panel. Keep a
        # bounded tail while displaying the original output in the terminal.
        plain = ANSI.sub("", self.output).replace("\r", "\n")
        plain = "".join(c for c in plain if c in "\n\t" or c.isprintable())
        lines = [line.strip() for line in plain.splitlines() if line.strip()]
        details = "\n".join(lines[-5:])[-2000:]
        return (
            f"{name} exited with status {self.code}."
            + ("\n" + details if details else "")
            + "\nAdd clarification to your prompt, then press Enter to try again."
        )


def _terminal(command: list[str], cwd: Path, input_fd: int, output_fd: int) -> AgentExit:
    """Relay a real terminal, retaining output without turning the agent into a pipe."""
    attributes = termios.tcgetattr(input_fd)
    size = termios.tcgetwinsize(input_fd)
    pid, master = pty.fork()
    if pid == 0:
        try:
            termios.tcsetwinsize(0, size)
            os.chdir(cwd)
            os.execvp(command[0], command)
        except OSError as exc:
            os.write(2, f"Cannot start {command[0]}: {exc}\n".encode())
            os._exit(127)

    captured = bytearray()
    previous_resize = signal.getsignal(signal.SIGWINCH)

    def resize(*_):
        try:
            termios.tcsetwinsize(master, termios.tcgetwinsize(input_fd))
        except OSError:
            pass  # The agent may already have closed its terminal.

    def write_all(fd, data):
        while data:
            count = os.write(fd, data)
            data = data[count:]

    try:
        resize()
        signal.signal(signal.SIGWINCH, resize)
        tty.setraw(input_fd, when=termios.TCSANOW)
        readers = [input_fd, master]
        while True:
            ready, _, _ = select.select(readers, [], [])
            if master in ready:
                try:
                    data = os.read(master, 65536)
                except OSError as exc:
                    if exc.errno != errno.EIO:
                        raise
                    data = b""
                if not data:
                    break
                captured.extend(data)
                del captured[:-OUTPUT_LIMIT]
                write_all(output_fd, data)
            if input_fd in ready:
                data = os.read(input_fd, 65536)
                if data:
                    write_all(master, data)
                else:
                    readers.remove(input_fd)
        _, status = os.waitpid(pid, 0)
        return AgentExit(os.waitstatus_to_exitcode(status), captured.decode(errors="replace"))
    except BaseException:
        try:
            os.killpg(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        os.waitpid(pid, 0)
        raise
    finally:
        signal.signal(signal.SIGWINCH, previous_resize)
        termios.tcsetattr(input_fd, termios.TCSANOW, attributes)
        os.close(master)


def run_agent(command: list[str], cwd: Path, *, interactive: bool) -> AgentExit:
    if interactive:
        sys.stdout.flush()
        sys.stderr.flush()
        return _terminal(command, cwd, sys.stdin.fileno(), sys.stdout.fileno())
    try:
        return AgentExit(subprocess.call(command, cwd=cwd))
    except OSError as exc:
        return AgentExit(127, f"Cannot start {command[0]}: {exc}")
