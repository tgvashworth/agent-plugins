from __future__ import annotations

import asyncio
import shutil
import subprocess
import textwrap
from collections.abc import Awaitable, Callable
from pathlib import Path

from prompt_toolkit.application import Application, in_terminal
from prompt_toolkit.filters import Condition
from prompt_toolkit.input.typeahead import store_typeahead
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.layout import Dimension, HSplit, Layout, VSplit, Window, WindowAlign
from prompt_toolkit.layout.controls import FormattedTextControl
from prompt_toolkit.widgets import Box

from .attachments import Draft, ImageInputParser
from .core import LaunchError
from .editor import TaskEditor
from .theme import TerminalTheme


class Screen:
    def __init__(self, initial: str = "", *, draft: Draft | None = None, cwd: Path | None = None):
        self.draft = draft or Draft()
        self.original_parser = None
        self.theme = TerminalTheme()
        self.phase = "input"
        self.messages: list[str] = []
        self.choices: list[str] = []
        self.selection = 0
        self.question = ""
        self.answer: asyncio.Future | None = None
        self.task: asyncio.Task | None = None
        self.repo_summary = "Finding repositories…"
        editable = Condition(lambda: self.phase in {"input", "error"})
        self.editor = TaskEditor(
            initial,
            editable,
            draft=self.draft,
            cwd=cwd,
            on_import=self.import_image,
        )
        self.submit: Callable[[str], Awaitable] | None = None
        keys = KeyBindings()

        @keys.add("enter", eager=True)
        def enter(event):
            if self.phase == "choice":
                if self.answer and not self.answer.done():
                    self.answer.set_result(self.choices[self.selection])
                return
            if self.phase not in {"input", "error"} or not self.editor.text.strip():
                return
            self.editor.buffer.exit_selection()
            self.phase = "working"
            self.messages.clear()
            self.task = self.app.create_background_task(self._work())

        @keys.add("escape", "enter", eager=True)
        @keys.add("c-j", eager=True)
        def newline(event):
            if self.phase in {"input", "error"}:
                if self.editor.buffer.selection_state:
                    self.editor.buffer.cut_selection()
                self.editor.buffer.insert_text("\n")

        @keys.add("up", filter=Condition(lambda: self.phase == "choice"), eager=True)
        def up(event):
            self.selection = (self.selection - 1) % len(self.choices)

        @keys.add("down", filter=Condition(lambda: self.phase == "choice"), eager=True)
        def down(event):
            self.selection = (self.selection + 1) % len(self.choices)

        @keys.add("c-c", eager=True)
        def cancel(event):
            if self.editor.buffer.selection_state:
                data = self.editor.buffer.copy_selection()
                self.app.clipboard.set_data(data)
                if executable := shutil.which("pbcopy"):
                    self.app.create_background_task(
                        self.copy_to_system(executable, self.draft.clipboard_text(data.text))
                    )
                return
            if self.task and not self.task.done():
                self.task.cancel()
            else:
                self.app.exit(result=None)

        @keys.add("c-d", eager=True)
        def quit_editor(event):
            if self.task and not self.task.done():
                self.task.cancel()
            else:
                self.app.exit(result=None)

        @keys.add("c-x", filter=editable, eager=True)
        def cut(event):
            if self.editor.buffer.selection_state:
                data = self.editor.buffer.cut_selection()
                self.app.clipboard.set_data(data)
                if executable := shutil.which("pbcopy"):
                    self.app.create_background_task(
                        self.copy_to_system(executable, self.draft.clipboard_text(data.text))
                    )

        body = HSplit(
            [
                VSplit(
                    [
                        Window(FormattedTextControl([("class:title", "agnt")]), width=8),
                        Window(
                            FormattedTextControl(lambda: [("class:muted", self.repo_summary)]),
                            align=WindowAlign.RIGHT,
                        ),
                    ],
                    height=1,
                ),
                Window(height=1),
                Box(
                    self.editor,
                    padding_top=1,
                    padding_bottom=1,
                    padding_left=1,
                    padding_right=2,
                    style="class:editor",
                ),
                Window(height=1),
                Window(
                    FormattedTextControl(self.status),
                    wrap_lines=True,
                    height=Dimension(min=1, max=8),
                    dont_extend_height=True,
                ),
                Window(),
                Window(
                    FormattedTextControl(self.footer),
                    height=1,
                    style="class:muted",
                ),
            ]
        )
        self.app = Application(
            layout=Layout(
                Box(body, padding_top=1, padding_bottom=1, padding_left=2, padding_right=2),
                focused_element=self.editor,
            ),
            key_bindings=keys,
            full_screen=True,
            mouse_support=True,
            style=self.theme.style,
        )

    async def copy_to_system(self, executable: str, text: str):
        def copy():
            try:
                subprocess.run(
                    [executable],
                    input=text.encode(),
                    timeout=2,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except (OSError, subprocess.TimeoutExpired):
                pass

        await asyncio.to_thread(copy)

    def import_image(self, image):
        async def load():
            try:
                await self.draft.import_image(image)
            finally:
                self.draft.save(self.editor.text)
                self.app.invalidate()

        self.draft.jobs[image.token] = self.app.create_background_task(load())

    def start_input(self):
        self.original_parser = getattr(self.app.input, "vt100_parser", None)
        if self.original_parser is not None:
            self.app.input.vt100_parser = ImageInputParser(self.original_parser, self.editor.cwd)
        self.theme.start(self.app)

    def stop_input(self):
        self.theme.stop()
        if self.original_parser is not None:
            self.app.input.vt100_parser = self.original_parser
        self.draft.save(self.editor.text)

    def status(self):
        if self.phase == "choice":
            start = max(0, self.selection - 4)
            return [("", self.question + "\n")] + [
                (
                    "class:selected" if i == self.selection else "",
                    (" › " if i == self.selection else "   ") + self.choices[i] + "\n",
                )
                for i in range(start, min(len(self.choices), start + 6))
            ]
        style = "class:error" if self.phase == "error" else ""
        details = []
        for image in self.draft.active(self.editor.text)[:4]:
            state = image.error or (
                f"{image.width} × {image.height}" if image.filename else "loading…"
            )
            details.append(
                (
                    "class:error" if image.error else "class:muted",
                    f"Image {image.label} · {image.name} · {state}\n",
                )
            )
        message = "\n".join(self.messages[-7:])
        if self.phase == "error":
            width = max(10, self.app.output.get_size().columns - 4)
            lines = [
                part
                for line in message.splitlines()
                for part in (textwrap.wrap(line, width) or [""])
            ]
            budget = max(2, 8 - len(details))
            if len(lines) > budget:
                # Keep the failure heading and the final question/instructions
                # visible even with a long CLI diagnostic and attached images.
                lines = lines[:1] + lines[-(budget - 1) :]
            message = "\n".join(lines)
        return details + [(style, message)]

    def footer(self):
        if self.phase == "choice":
            return " ↑/↓ choose · Enter select · Ctrl+C cancel"
        if self.phase == "working":
            return " Working here; you can switch away · Ctrl+C cancel"
        if self.editor.buffer.selection_state:
            return "Ctrl+C copy · Ctrl+X cut · Type to replace · Ctrl+Y paste"
        if self.app.output.get_size().columns < 58:
            return "Enter launch · Shift+Enter ↵ · ^C quit"
        if self.app.output.get_size().columns < 72:
            return "Enter launch · Shift+Enter ↵ · Shift+arrows select · ^C quit"
        return "Enter launch · Shift+Enter newline · Shift+arrows select · Ctrl+C quit"

    def progress(self, message: str):
        self.messages.append(message)
        self.app.invalidate()

    async def choose(self, question: str, choices: list[str]) -> str:
        self.phase = "choice"
        self.question, self.choices, self.selection = question, choices, 0
        self.answer = asyncio.get_running_loop().create_future()
        self.app.invalidate()
        try:
            return await self.answer
        finally:
            self.phase = "working"
            self.app.invalidate()

    async def terminal(self, operation):
        # Restore cooked input for Worktrunk's own hook prompts; return to the
        # fullscreen error screen if preparation fails.
        await self.theme.suspend()
        try:
            async with in_terminal():
                return await operation()
        except Exception:
            self.theme.resume()
            raise

    async def _work(self):
        try:
            result = await self.submit(self.editor.text)
        except asyncio.CancelledError:
            self.app.exit(result=None)
        except LaunchError as exc:
            self.phase = "error"
            self.progress(str(exc))
        except Exception as exc:
            self.phase = "error"
            self.progress(f"Unexpected error: {exc}. Your instructions are kept; edit and retry.")
        else:
            self.app.exit(result=result)

    async def run(self, submit, discovery: Awaitable, auto_submit: bool = False):
        self.submit = submit

        async def load():
            try:
                repos, current = await discovery
                name = next((r.name for r in repos if r.id == current), "choose from instructions")
                self.repo_summary = f"{name} · {len(repos)} repos"
                self.app.invalidate()
            except Exception as exc:
                self.progress(f"Repository discovery: {exc}")

        def ready():
            self.start_input()
            for image in self.draft.active(self.editor.text):
                if not image.filename and not image.error:
                    self.import_image(image)
            self.app.create_background_task(load())
            if auto_submit:
                self.phase = "working"
                self.task = self.app.create_background_task(self._work())

        # The outer raw scope covers both startup queries and shutdown. The
        # application's own raw scope ends before its background tasks settle.
        # Restoring cooked input earlier would echo late terminal replies into
        # the shell (or Worktrunk/agent) as if the user had typed them.
        with self.app.input.raw_mode():
            try:
                return await self.app.run_async(pre_run=ready)
            finally:

                def drain_reports():
                    keys = self.app.input.read_keys()
                    store_typeahead(self.app.input, keys)

                try:
                    with self.app.input.attach(drain_reports):
                        await self.theme.suspend()
                finally:
                    self.stop_input()
