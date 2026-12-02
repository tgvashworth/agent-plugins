from __future__ import annotations

import asyncio
import os
import re

from prompt_toolkit.styles import DynamicStyle, Style

BACKGROUND_QUERY = "\x1b]11;?\x1b\\"
ENABLE_REPORTS = "\x1b[?2031h\x1b[?996n"
DISABLE_REPORTS = "\x1b[?2031l"
OSC_BACKGROUND = "\x1b]11;"
PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"
SCHEMES = {"\x1b[?997;1n": "dark", "\x1b[?997;2n": "light"}
SHIFT_ENTER = ("\x1b[13;2u", "\x1b[13;2:1u", "\x1b[27;2;13~")
REPORT_TIMEOUT = 0.35
REPORT_QUIET = 0.05

PALETTES = {
    "dark": Style.from_dict(
        {
            "title": "bold #86bdb4",
            "prompt": "bold #86bdb4",
            "editor": "bg:#24282f #e6e8eb",
            "muted": "#89929f",
            "error": "#ee929b",
            "selected": "bold #86bdb4",
            "selected-text": "bg:#526b83 #ffffff",
            "attachment": "bg:#3d4f63 #ffffff",
            "attachment-selected": "bg:#b6d6f4 #152536",
        }
    ),
    "light": Style.from_dict(
        {
            "title": "bold #256e63",
            "prompt": "bold #256e63",
            "editor": "bg:#f1f3f5 #24292f",
            "muted": "#57606a",
            "error": "#b4232c",
            "selected": "bold #256e63",
            "selected-text": "bg:#c9ddf1 #172b4d",
            "attachment": "bg:#dce5ef #172b4d",
            "attachment-selected": "bg:#526b83 #ffffff",
        }
    ),
    None: Style.from_dict(
        {
            "title": "bold",
            "prompt": "bold",
            "editor": "",
            "muted": "",
            "error": "ansired",
            "selected": "bold",
            "selected-text": "reverse",
            "attachment": "reverse",
            "attachment-selected": "bold underline",
        }
    ),
}


def background_theme(payload: str) -> str | None:
    match = re.fullmatch(r"rgb:([0-9a-f]{1,4})/([0-9a-f]{1,4})/([0-9a-f]{1,4})", payload, re.I)
    if not match:
        return None
    channels = [int(part, 16) / (16 ** len(part) - 1) for part in match.groups()]
    brightness = sum(
        value * weight for value, weight in zip(channels, (0.2126, 0.7152, 0.0722), strict=True)
    )
    return "light" if brightness > 0.5 else "dark"


class ReportParser:
    """Handle colour reports and modified Enter before prompt_toolkit decodes input."""

    def __init__(self, parser, background, scheme):
        self.parser, self.background, self.scheme = parser, background, scheme
        self.pending = ""
        self.paste = False

    def feed(self, data: str):
        self.pending += data
        while self.pending:
            if self.paste:
                end = self.pending.find(PASTE_END)
                if end >= 0:
                    end += len(PASTE_END)
                    self.parser.feed(self.pending[:end])
                    self.pending = self.pending[end:]
                    self.paste = False
                    continue
                # Keep only a possible partial end marker; paste content stays untouched.
                keep = next(
                    (
                        n
                        for n in range(len(PASTE_END) - 1, 0, -1)
                        if self.pending.endswith(PASTE_END[:n])
                    ),
                    0,
                )
                count = len(self.pending) - keep
                self.parser.feed(self.pending[:count])
                self.pending = self.pending[count:]
                return
            if self.pending.startswith(OSC_BACKGROUND):
                terminator = re.search(r"\x07|\x1b\\", self.pending[len(OSC_BACKGROUND) :])
                if not terminator:
                    if len(self.pending) > 256:
                        self.pending = ""
                    return
                start = len(OSC_BACKGROUND)
                self.background(self.pending[start : start + terminator.start()])
                self.pending = self.pending[start + terminator.end() :]
                continue
            report = next((value for value in SCHEMES if self.pending.startswith(value)), None)
            if report:
                self.scheme(SCHEMES[report])
                self.pending = self.pending[len(report) :]
                continue
            newline = next((value for value in SHIFT_ENTER if self.pending.startswith(value)), None)
            if newline:
                self.parser.feed("\n")
                self.pending = self.pending[len(newline) :]
                continue
            if self.pending.startswith(PASTE_START):
                self.parser.feed(PASTE_START)
                self.pending = self.pending[len(PASTE_START) :]
                self.paste = True
                continue
            if any(
                prefix.startswith(self.pending)
                for prefix in (OSC_BACKGROUND, PASTE_START, *SCHEMES, *SHIFT_ENTER)
            ):
                return
            # Batch ordinary text, keeping escape sequences for the parser above.
            end = self.pending.find("\x1b", 1)
            if end < 0:
                end = len(self.pending)
            # An unknown escape may be followed by a partial recognised sequence.
            if self.pending.startswith("\x1b"):
                end = 1
            self.parser.feed(self.pending[:end])
            self.pending = self.pending[end:]

    def flush(self):
        if self.paste:
            self.parser.flush()
            return
        if not self.pending.startswith(OSC_BACKGROUND):
            self.parser.feed(self.pending)
        self.pending = ""
        self.parser.flush()

    def __getattr__(self, name):
        return getattr(self.parser, name)


class TerminalTheme:
    def __init__(self):
        override = os.environ.get("AGNT_THEME", "auto").lower()
        self.forced = override if override in {"light", "dark"} else None
        self.mode = self.forced
        if not self.mode:
            background = os.environ.get("COLORFGBG", "").split(";")[-1]
            if background in {"0", "8"}:
                self.mode = "dark"
            elif background in {"7", "15"}:
                self.mode = "light"
        self.style = DynamicStyle(lambda: PALETTES[self.mode])
        self.app = None
        self.original_parser = None
        self.active = False
        self.background_known = False
        self.pending: set[str] = set()
        self.responses = asyncio.Event()
        self.last_scheme = None

    def start(self, app):
        self.app = app
        self.original_parser = getattr(app.input, "vt100_parser", None)
        if self.original_parser is not None:
            app.input.vt100_parser = ReportParser(
                self.original_parser,
                self.on_background,
                self.on_scheme,
            )
            self.resume()

    def write(self, text):
        self.app.output.write_raw(text)
        self.app.output.flush()

    def resume(self):
        if self.original_parser is not None and not self.forced:
            self.active = True
            self.pending.update({"scheme", "background"})
            self.write(ENABLE_REPORTS + BACKGROUND_QUERY)

    def pause(self):
        if self.active:
            self.active = False
            self.write(DISABLE_REPORTS)

    async def suspend(self):
        """Disable reports and settle in-flight replies while input is still raw."""
        if not self.active and not self.pending:
            return
        self.pause()
        loop = asyncio.get_running_loop()
        quiet_since = loop.time()
        deadline = quiet_since + REPORT_TIMEOUT
        while True:
            now = loop.time()
            remaining = deadline - now
            if not self.pending:
                remaining = min(remaining, REPORT_QUIET - (now - quiet_since))
            if remaining <= 0:
                return  # Unsupported terminals must not hold up exit indefinitely.
            self.responses.clear()
            try:
                await asyncio.wait_for(self.responses.wait(), remaining)
            except TimeoutError:
                pass
            else:
                quiet_since = loop.time()

    def stop(self):
        self.pause()
        if self.original_parser is not None:
            self.app.input.vt100_parser = self.original_parser

    def update(self, mode):
        if mode != self.mode:
            self.mode = mode
            self.app.invalidate()

    def on_background(self, payload):
        self.pending.discard("background")
        self.responses.set()
        if self.active and (mode := background_theme(payload)):
            self.background_known = True
            self.update(mode)

    def on_scheme(self, mode):
        initial = "scheme" in self.pending
        changed = mode != self.last_scheme
        self.last_scheme = mode
        self.pending.discard("scheme")
        self.responses.set()
        if self.active:
            # The actual background takes precedence over an OS appearance hint.
            if not self.background_known:
                self.update(mode)
            # Startup already queries the background. Don't create a second
            # reply just because the initial scheme hint arrived afterwards.
            if not initial and changed and "background" not in self.pending:
                self.pending.add("background")
                self.write(BACKGROUND_QUERY)
