from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from prompt_toolkit.filters import Condition, has_selection
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.keys import Keys
from prompt_toolkit.layout import Dimension
from prompt_toolkit.layout.processors import Processor, Transformation
from prompt_toolkit.layout.screen import Char
from prompt_toolkit.widgets import TextArea

from .attachments import Draft, image_paths


class AttachmentProcessor(Processor):
    def __init__(self, draft: Draft):
        self.draft = draft

    def apply_transformation(self, transformation_input):
        output, positions, inverse = [], [0], [0]
        source = 0
        for style, text, *_ in transformation_input.fragments:
            for char in text:
                image = self.draft.attachments.get(char)
                display = image.badge if image else char
                extra = " class:attachment" if image else ""
                if image and "class:selected" in style:
                    extra += " class:attachment-selected"
                output.append((style + extra, display))
                for offset in range(1, len(display) + 1):
                    inverse.append(source if offset < len(display) / 2 else source + 1)
                positions.append(positions[-1] + len(display))
                source += 1
        return Transformation(
            output,
            source_to_display=lambda index: positions[max(0, min(index, len(positions) - 1))],
            display_to_source=lambda index: inverse[max(0, min(index, len(inverse) - 1))],
        )


@lru_cache(maxsize=8)
def visual_rows(
    text: str, width: int, badges: tuple = ()
) -> tuple[tuple[tuple[int, int], ...], ...]:
    """Map cursor positions to wrapped rows, including each line's end cursor cell."""
    width = max(1, width)
    rows: list[list[tuple[int, int]]] = [[]]
    offset = 0
    displays = dict(badges)
    for number, line in enumerate(text.split("\n")):
        if number:
            rows.append([])
        x = 0
        for column, char in enumerate(line + " "):
            for index, visible in enumerate(displays.get(char, char)):
                cells = Char(visible).width
                if x + cells > width:
                    rows.append([])
                    x = 0
                if index == 0:
                    rows[-1].append((offset + column, x))
                x += cells
        offset += len(line) + 1
    return tuple(tuple(row) for row in rows if row)


class TaskEditor(TextArea):
    prefix_width = 2

    def __init__(
        self,
        text: str,
        editable: Condition,
        *,
        draft: Draft | None = None,
        cwd: Path | None = None,
        on_import=None,
    ):
        self.draft = draft or Draft()
        self.cwd = cwd or Path.cwd()
        self.on_import = on_import
        super().__init__(
            text=text,
            multiline=True,
            wrap_lines=True,
            scrollbar=False,
            focus_on_click=True,
            dont_extend_height=True,
            height=Dimension(min=1),
            read_only=~editable,
            style="class:editor",
            input_processors=[AttachmentProcessor(self.draft)],
            get_line_prefix=lambda line, wrap: [
                ("class:prompt", "› " if line == 0 and wrap == 0 else "  ")
            ],
        )
        self.buffer.cursor_position = len(text)
        keys = KeyBindings()

        @keys.add("up", filter=editable, eager=True)
        def up(event):
            self.move_vertical(-event.arg)

        @keys.add("down", filter=editable, eager=True)
        def down(event):
            self.move_vertical(event.arg)

        @keys.add("s-up", filter=editable, eager=True)
        def select_up(event):
            self.move_vertical(-event.arg, select=True)

        @keys.add("s-down", filter=editable, eager=True)
        def select_down(event):
            self.move_vertical(event.arg, select=True)

        @keys.add("backspace", filter=editable & has_selection, eager=True)
        @keys.add("delete", filter=editable & has_selection, eager=True)
        def delete_selection(event):
            self.buffer.cut_selection()

        @keys.add(Keys.Any, filter=editable & has_selection)
        def replace_selection(event):
            self.buffer.cut_selection()
            self.buffer.insert_text(event.data)

        @keys.add(Keys.BracketedPaste, filter=editable, eager=True)
        def paste(event):
            if self.buffer.selection_state:
                self.buffer.cut_selection()
            self.insert_input(event.data.replace("\r\n", "\n").replace("\r", "\n"))

        @keys.add("c-z", filter=editable, eager=True, save_before=lambda _: False)
        @keys.add("c-_", filter=editable, eager=True, save_before=lambda _: False)
        def undo(event):
            self.buffer.undo()

        @keys.add("escape", "_", filter=editable, eager=True, save_before=lambda _: False)
        def redo(event):
            self.buffer.redo()

        @keys.add("c-y", filter=editable, eager=True)
        def yank(event):
            if self.buffer.selection_state:
                self.buffer.cut_selection()
            self.insert_input(event.app.clipboard.get_data().text)

        self.control.key_bindings = keys

    def insert_input(self, text: str):
        paths = image_paths(text, self.cwd)
        if not paths:
            self.buffer.insert_text(text)
            return
        images = [self.draft.reserve(path) for path in paths]
        self.buffer.insert_text(" ".join(image.token for image in images))
        for image in images:
            if self.on_import:
                self.on_import(image)

    def move_vertical(self, delta: int, *, select: bool = False) -> None:
        info = self.window.render_info
        if not info:
            return
        badges = tuple((token, image.badge) for token, image in self.draft.attachments.items())
        rows = visual_rows(self.text, info.window_width - self.prefix_width, badges)
        buffer = self.buffer
        cursor = next(
            (
                (row_index, x)
                for row_index, row in enumerate(rows)
                for index, x in row
                if index == buffer.cursor_position
            ),
            None,
        )
        if cursor is None:
            return
        row_index, position = cursor
        desired = buffer.preferred_column if buffer.preferred_column is not None else position
        target = rows[max(0, min(len(rows) - 1, row_index + delta))]
        # Prefer the cell to the left of the desired column for double-width characters.
        index, _ = min(target, key=lambda point: (abs(point[1] - desired), point[1] > desired))
        if select:
            if not buffer.selection_state and index != buffer.cursor_position:
                buffer.start_selection()
                buffer.selection_state.enter_shift_mode()
        else:
            buffer.exit_selection()
        buffer.cursor_position = index
        buffer.preferred_column = desired
        if buffer.selection_state and index == buffer.selection_state.original_cursor_position:
            buffer.exit_selection()
