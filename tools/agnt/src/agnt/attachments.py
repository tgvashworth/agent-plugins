from __future__ import annotations

import asyncio
import json
import os
import re
import shlex
import stat
import uuid
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

from .core import LaunchError, private_json

TOKEN_START = 0xF0000
IMAGE_EXTENSIONS = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".heic",
    ".heif",
    ".bmp",
    ".tif",
    ".tiff",
}
MAX_BYTES = 32 * 1024 * 1024
PASTE_START, PASTE_END = "\x1b[200~", "\x1b[201~"


def state_root() -> Path:
    return Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "agnt"


def image_paths(payload: str, cwd: Path) -> list[Path] | None:
    """Recognise a path-only payload; shell quoting is parsed, never evaluated."""
    text = payload.strip()
    if not text or any(ord(c) < 32 and c not in "\n\t\r" for c in text):
        return None

    def path(value):
        if value.startswith("file://"):
            url = urlparse(value)
            if url.netloc not in {"", "localhost"}:
                return None
            value = unquote(url.path)
        p = Path(value).expanduser()
        if p.suffix.lower() not in IMAGE_EXTENSIONS:
            return None
        return p if p.is_absolute() else cwd / p

    # A copied Finder path can contain unescaped spaces without surrounding quotes.
    single = path(text)
    if single and single.is_file():
        return [single]
    try:
        values = shlex.split(text)
    except ValueError:
        return None
    if not values or len(values) > 32:
        return None
    paths = [path(value) for value in values]
    if any(p is None for p in paths):
        return None
    # Relative filenames must exist; don't turn prose ending in .png into an attachment.
    if any(
        not p.is_file() and not value.startswith(("/", "~/", "./", "file://"))
        for p, value in zip(paths, values, strict=True)
    ):
        return None
    return paths


def attachment_label(number: int) -> str:
    label = ""
    while number:
        number, rest = divmod(number - 1, 26)
        label = chr(65 + rest) + label
    return label


@dataclass
class Attachment:
    token: str
    label: str
    name: str
    source: str
    filename: str | None = None
    width: int = 0
    height: int = 0
    error: str | None = None

    @property
    def badge(self) -> str:
        suffix = "!" if self.error else "…" if not self.filename else ""
        return f"[Image {self.label}{suffix}]"


class Draft:
    def __init__(self, identifier: str | None = None):
        self.id = identifier or uuid.uuid4().hex
        self.directory = state_root() / "drafts" / self.id
        self.attachments: dict[str, Attachment] = {}
        self.jobs: dict[str, asyncio.Task] = {}
        self.text = ""

    def reserve(self, source: Path) -> Attachment:
        token = chr(TOKEN_START + len(self.attachments))
        image = Attachment(
            token, attachment_label(len(self.attachments) + 1), source.name, str(source)
        )
        self.attachments[token] = image
        return image

    def active(self, text: str) -> list[Attachment]:
        return [
            self.attachments[token] for token in dict.fromkeys(text) if token in self.attachments
        ]

    def display_text(self, text: str) -> str:
        return "".join(self.attachments[c].badge if c in self.attachments else c for c in text)

    def clipboard_text(self, text: str) -> str:
        return "".join(
            shlex.quote(str(self.path(self.attachments[c])))
            if c in self.attachments and self.attachments[c].filename
            else self.display_text(c)
            for c in text
        )

    def routing_text(self, text: str) -> str:
        return "".join(
            f"[Image {self.attachments[c].label}]" if c in self.attachments else c for c in text
        )

    def has_instructions(self, text: str) -> bool:
        return bool("".join(c for c in text if c not in self.attachments).strip())

    def path(self, image: Attachment) -> Path:
        return self.directory / "images" / (image.filename or "pending")

    def save(self, text: str):
        self.text = text
        if self.attachments:
            private_json(
                self.directory / "draft.json",
                {
                    "id": self.id,
                    "text": text,
                    "attachments": [asdict(image) for image in self.attachments.values()],
                },
            )

    @classmethod
    def load(cls, identifier: str) -> Draft:
        if not re.fullmatch(r"[0-9a-f]{32}", identifier):
            raise LaunchError("Invalid saved image draft")
        draft = cls(identifier)
        try:
            saved = json.loads((draft.directory / "draft.json").read_text())
            for item in saved["attachments"]:
                image = Attachment(**item)
                if len(image.token) != 1 or not TOKEN_START <= ord(image.token) <= 0xFFFFD:
                    raise ValueError("invalid image token")
                if image.filename and Path(image.filename).name != image.filename:
                    raise ValueError("invalid saved image path")
                draft.attachments[image.token] = image
            draft.text = saved["text"]
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise LaunchError("Cannot restore saved image draft") from exc
        return draft

    def _copy(self, image: Attachment) -> tuple[str, int, int]:
        from PIL import Image, UnidentifiedImageError

        directory = self.directory / "images"
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = directory / f"{uuid.uuid4().hex}.part"
        try:
            descriptor = os.open(image.source, os.O_RDONLY | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as source, temporary.open("xb") as target:
                metadata = os.fstat(source.fileno())
                if not stat.S_ISREG(metadata.st_mode) or not 0 < metadata.st_size <= MAX_BYTES:
                    raise LaunchError("Image must be a non-empty file of at most 32 MiB")
                os.chmod(temporary, 0o600)
                total = 0
                while chunk := source.read(64 * 1024):
                    total += len(chunk)
                    if total > MAX_BYTES:
                        raise LaunchError("Image exceeds 32 MiB")
                    target.write(chunk)
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(temporary) as decoded:
                    formats = {"PNG": ".png", "JPEG": ".jpg", "GIF": ".gif", "WEBP": ".webp"}
                    extension = formats.get(decoded.format)
                    if not extension:
                        raise LaunchError(
                            "Convert this image to PNG, JPEG, GIF or WebP before attaching"
                        )
                    width, height = decoded.size
                    decoded.verify()
            filename = f"{uuid.uuid4().hex}{extension}"
            temporary.replace(directory / filename)
            return filename, width, height
        except (
            OSError,
            ValueError,
            UnidentifiedImageError,
            Image.DecompressionBombError,
            Image.DecompressionBombWarning,
        ) as exc:
            raise LaunchError(f"Cannot read image {image.name}: {exc}") from exc
        finally:
            temporary.unlink(missing_ok=True)

    async def import_image(self, image: Attachment):
        copy = asyncio.create_task(asyncio.to_thread(self._copy, image))
        try:
            try:
                result = await asyncio.shield(copy)
            except asyncio.CancelledError:
                # The file worker cannot be stopped. Keep its result before the
                # application's shutdown saves the draft, rather than orphaning it.
                image.filename, image.width, image.height = await copy
                raise
            image.filename, image.width, image.height = result
            image.error = None
        except LaunchError as exc:
            image.error = str(exc)

    async def wait_ready(self, text: str) -> list[Attachment]:
        images = self.active(text)
        await asyncio.gather(
            *(asyncio.shield(self.jobs[i.token]) for i in images if i.token in self.jobs)
        )
        for image in images:
            if image.error:
                raise LaunchError(
                    f"Image {image.label}: {image.error}. Remove it or drop it again."
                )
            if not image.filename or not self.path(image).is_file():
                raise LaunchError(
                    f"Image {image.label} is unavailable. Remove it or drop it again."
                )
        return images

    def image_facts(self, text: str, *, native: bool = True) -> str:
        images = self.active(text)
        if not images:
            return ""
        return "\n\nAttachments:\n" + "\n".join(
            f"Image {i.label}: {i.name}; "
            + (f"attached image #{n}; " if native else "")
            + f"file: {self.path(i)}"
            for n, i in enumerate(images, 1)
        )


class ImageInputParser:
    """Convert path-only terminal input bursts to paste events, including split reads."""

    def __init__(self, parser, cwd: Path):
        self.parser, self.cwd = parser, cwd
        self.pending = ""

    def feed(self, data: str):
        if getattr(self.parser, "_in_bracketed_paste", False):
            self.parser.feed(data)
            return
        looks_like_path = len(data) > 1 and data.lstrip(" '").startswith(("/", "~/", "file://"))
        looks_like_path |= len(data) > 1 and data.lstrip(' "').startswith(("/", "~/", "file://"))
        if not self.pending and not looks_like_path:
            self.parser.feed(data)
            return
        self.pending += data
        control = re.search(r"[\x00-\x1f\x7f]", self.pending)
        payload = self.pending[: control.start()] if control else self.pending
        if image_paths(payload, self.cwd):
            self.parser.feed(PASTE_START + payload + PASTE_END)
            rest = self.pending[len(payload) :]
            self.pending = ""
            if rest:
                self.parser.feed(rest)
        elif control or len(self.pending) > 65536:
            self.parser.feed(self.pending)
            self.pending = ""

    def flush(self):
        if self.pending:
            self.parser.feed(self.pending)
            self.pending = ""
        self.parser.flush()

    def __getattr__(self, name):
        return getattr(self.parser, name)
