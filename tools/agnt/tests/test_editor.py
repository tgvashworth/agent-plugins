import asyncio
import shlex

import pytest
from PIL import Image
from prompt_toolkit.application import create_app_session
from prompt_toolkit.data_structures import Size
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from agnt.ui import Screen


class TerminalOutput(DummyOutput):
    def __init__(self, columns=42, rows=24):
        self.columns = columns
        self.rows = rows

    def get_size(self):
        return Size(rows=self.rows, columns=self.columns)


def editor_session(text, actions, *, columns=42, rows=24):
    async def scenario(pipe):
        screen = Screen(text)

        async def perform():
            try:
                await asyncio.sleep(0.04)

                async def press(sequence):
                    pipe.send_text(sequence)
                    await asyncio.sleep(0.04)

                await actions(screen, press)
            finally:
                if not screen.app.is_done:
                    screen.app.exit()

        task = asyncio.create_task(perform())
        try:
            await asyncio.wait_for(screen.app.run_async(pre_run=screen.start_input), 4)
        finally:
            screen.stop_input()
        await task

    with (
        create_pipe_input() as pipe,
        create_app_session(input=pipe, output=TerminalOutput(columns, rows)),
    ):
        asyncio.run(scenario(pipe))


@pytest.mark.parametrize("columns", [42, 63])
@pytest.mark.parametrize("text", ["abcdefghij" * 10, "漢字あいうえお" * 12, "cafe\u0301 " * 25])
def test_arrows_follow_rendered_rows(text, columns):
    async def actions(screen, press):
        original_index = screen.editor.buffer.cursor_position
        before = screen.editor.window.render_info.cursor_position
        await press("\x1b[A")
        above = screen.editor.window.render_info.cursor_position
        assert above.y == before.y - 1
        assert abs(above.x - before.x) <= 1  # A wide character may occupy the desired cell.
        assert screen.editor.buffer.cursor_position < original_index
        await press("\x1b[B")
        assert screen.editor.buffer.cursor_position == original_index

    editor_session(text, actions, columns=columns)


def test_column_is_restored_after_crossing_short_logical_line():
    text = "A" * 95 + "\nx\n" + "B" * 50

    async def actions(screen, press):
        screen.editor.buffer.cursor_position = 98 + 20
        await press("")
        before = screen.editor.window.render_info.cursor_position
        await press("\x1b[A")
        assert screen.editor.buffer.document.current_line == "x"
        await press("\x1b[A")
        above = screen.editor.window.render_info.cursor_position
        assert above.x == before.x
        assert above.y == before.y - 2
        await press("\x1b[B\x1b[B")
        assert screen.editor.buffer.cursor_position == 118

    editor_session(text, actions)


def test_shift_up_selects_wrapped_row_and_shift_down_shrinks_it():
    text = "abcdefghij" * 10

    async def actions(screen, press):
        buffer = screen.editor.buffer
        original = buffer.cursor_position
        await press("\x1b[1;2A")
        assert buffer.selection_state.original_cursor_position == original
        assert buffer.cursor_position < original
        assert buffer.document.selection_range() == (buffer.cursor_position, original)
        await press("\x1b[1;2B")
        assert buffer.cursor_position == original
        assert buffer.selection_state is None

    editor_session(text, actions)


def test_shift_arrow_selection_can_be_replaced():
    async def actions(screen, press):
        await press("\x1b[1;2D\x1b[1;2D")
        assert screen.editor.buffer.document.selection_range() == (3, 5)
        await press("XY")
        assert screen.editor.text == "abcXY"
        assert screen.editor.buffer.selection_state is None

    editor_session("abcde", actions)


def test_paste_replaces_selection_and_preserves_newlines():
    async def actions(screen, press):
        await press("\x1b[1;2D\x1b[1;2D")
        await press("\x1b[200~new\r\nparagraph\x1b[201~")
        assert screen.editor.text == "abcnew\nparagraph"

    editor_session("abcde", actions)


def test_copy_selection_does_not_quit(monkeypatch):
    monkeypatch.setattr("agnt.ui.shutil.which", lambda _: None)

    async def actions(screen, press):
        await press("\x1b[1;2D\x1b[1;2D")
        await press("\x03")
        assert not screen.app.is_done
        assert screen.app.clipboard.get_data().text == "de"
        assert screen.editor.text == "abcde"

    editor_session("abcde", actions)


def test_backspace_removes_selection():
    async def actions(screen, press):
        await press("\x1b[1;2D\x1b[1;2D")
        await press("\x7f")
        assert screen.editor.text == "abc"

    editor_session("abcde", actions)


@pytest.mark.parametrize("sequence", ["\x1b[13;2u", "\x1b[27;2;13~"])
def test_shift_enter_inserts_a_real_newline(sequence):
    async def actions(screen, press):
        await press(sequence + "next paragraph")
        assert screen.editor.text == "first\nnext paragraph"

    editor_session("first", actions)


def test_panel_grows_with_text_and_has_padding():
    async def actions(screen, press):
        before = screen.editor.window.render_info.window_height
        assert before == 1
        await press("\x1b[200~" + "Long paragraph " * 12 + "\x1b[201~")
        assert screen.editor.window.render_info.window_height > before
        rendered = screen.app.renderer.last_rendered_screen
        lines = ["".join(rendered.data_buffer[y][x].char for x in range(80)) for y in range(24)]
        input_row = next(i for i, line in enumerate(lines) if "›" in line)
        assert input_row >= 3
        assert lines[input_row - 1].strip() == ""
        assert lines[input_row].startswith("   › ")

    editor_session("", actions, columns=80)


def test_wrapped_navigation_after_terminal_resize():
    async def actions(screen, press):
        output = screen.app.output
        output.columns = 52
        screen.app.invalidate()
        await press("")
        before = screen.editor.window.render_info.cursor_position
        await press("\x1b[A")
        after = screen.editor.window.render_info.cursor_position
        assert after.y == before.y - 1
        assert after.x == before.x

    editor_session("abcdefghij" * 12, actions, columns=80)


def test_mouse_selection_can_be_replaced():
    async def actions(screen, press):
        rendered = screen.app.renderer.last_rendered_screen
        lines = ["".join(rendered.data_buffer[y][x].char for x in range(42)) for y in range(24)]
        row = next(y for y, line in enumerate(lines) if "abcde" in line)
        column = lines[row].index("abcde")
        # SGR mouse coordinates are 1-based, relative to the terminal screen.
        await press(f"\x1b[<0;{column + 2};{row + 1}M")
        await press(f"\x1b[<0;{column + 5};{row + 1}m")
        assert screen.editor.buffer.document.selection_range() == (1, 4)
        await press("X")
        assert screen.editor.text == "aXe"

    editor_session("abcde", actions)


def test_vertical_navigation_scrolls_through_long_input():
    text = "abcdefghij" * 100

    async def actions(screen, press):
        buffer = screen.editor.buffer
        original = buffer.cursor_position
        assert screen.editor.window.render_info.vertical_scroll > 0 or (
            screen.editor.window.vertical_scroll_2 > 0
        )
        # A burst of keypresses also exercises navigation before the next redraw.
        await press("\x1b[A" * 25)
        assert buffer.cursor_position < original - 500
        await press("\x1b[B" * 25)
        assert buffer.cursor_position == original

    editor_session(text, actions, rows=16)


@pytest.fixture
def dropped_image(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "Screenshot with spaces.png"
    Image.new("RGB", (30, 20), "blue").save(path)
    return path


@pytest.mark.parametrize("bracketed", [False, True])
def test_drop_badge_delete_undo_and_native_cursor_movement(dropped_image, bracketed):
    async def actions(screen, press):
        payload = shlex.quote(str(dropped_image))
        await press("\x1b[200~" + payload + "\x1b[201~" if bracketed else payload)
        await screen.draft.wait_ready(screen.editor.text)
        await press("")
        image = next(iter(screen.draft.attachments.values()))
        assert screen.editor.text == "Fix " + image.token
        assert screen.draft.display_text(screen.editor.text) == "Fix [Image A]"
        rendered = screen.app.renderer.last_rendered_screen
        lines = ["".join(rendered.data_buffer[y][x].char for x in range(80)) for y in range(24)]
        assert any("› Fix [Image A]" in line for line in lines)
        assert any("30 × 20" in line for line in lines)
        await press("\x1b[D")
        assert screen.editor.buffer.cursor_position == 4
        await press("\x1b[C")
        assert screen.editor.buffer.cursor_position == 5
        await press("\x7f")
        assert screen.editor.text == "Fix "
        assert not screen.draft.active(screen.editor.text)
        await press("\x1a")
        assert screen.editor.text == "Fix " + image.token
        assert screen.draft.path(image).is_file()

    editor_session("Fix ", actions, columns=80)


def test_image_cut_and_yank_are_atomic(dropped_image, monkeypatch):
    monkeypatch.setattr("agnt.ui.shutil.which", lambda _: None)

    async def actions(screen, press):
        await press(shlex.quote(str(dropped_image)))
        image = next(iter(screen.draft.attachments.values()))
        await screen.draft.wait_ready(screen.editor.text)
        await press("\x1b[1;2D")
        assert screen.editor.buffer.document.selection_range() == (4, 5)
        await press("\x18")
        assert screen.editor.text == "Fix "
        await press("prefix \x19 suffix")
        assert screen.editor.text == "Fix prefix " + image.token + " suffix"
        assert len(screen.draft.attachments) == 1

    editor_session("Fix ", actions, columns=80)


def test_mouse_can_place_cursor_on_both_sides_of_badge(dropped_image):
    async def actions(screen, press):
        await press(shlex.quote(str(dropped_image)))
        await screen.draft.wait_ready(screen.editor.text)
        await press(" after")
        rendered = screen.app.renderer.last_rendered_screen
        lines = ["".join(rendered.data_buffer[y][x].char for x in range(80)) for y in range(24)]
        row = next(y for y, line in enumerate(lines) if "› Fix [Image A]" in line)
        column = lines[row].index("[Image A]")
        await press(f"\x1b[<0;{column + 2};{row + 1}M\x1b[<0;{column + 2};{row + 1}m")
        assert screen.editor.buffer.cursor_position == 4
        await press(f"\x1b[<0;{column + 8};{row + 1}M\x1b[<0;{column + 8};{row + 1}m")
        assert screen.editor.buffer.cursor_position == 5

    editor_session("Fix ", actions, columns=80)


def test_wrapped_cursor_navigation_accounts_for_badge_width(dropped_image):
    async def actions(screen, press):
        await press(shlex.quote(str(dropped_image)))
        await screen.draft.wait_ready(screen.editor.text)
        await press(" rest of this paragraph " * 4)
        original = screen.editor.buffer.cursor_position
        before = screen.editor.window.render_info.cursor_position
        await press("\x1b[A")
        above = screen.editor.window.render_info.cursor_position
        assert above.y == before.y - 1
        assert above.x == before.x
        await press("\x1b[B")
        assert screen.editor.buffer.cursor_position == original

    editor_session("Fix " + "x" * 20, actions)
