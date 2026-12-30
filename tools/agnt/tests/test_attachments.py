import asyncio
import json
import os
import shlex
import threading

import pytest
from PIL import Image
from prompt_toolkit.input.vt100_parser import Vt100Parser
from prompt_toolkit.keys import Keys

from agnt.agents import agent_command
from agnt.attachments import Draft, ImageInputParser, attachment_label, image_paths
from agnt.core import Config, LaunchError
from agnt.theme import ReportParser


@pytest.fixture
def picture(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "screen shot 漢字.png"
    Image.new("RGB", (24, 12), "red").save(path)
    return path


def test_path_payloads(picture, tmp_path):
    for value in [
        str(picture),
        shlex.quote(str(picture)),
        str(picture).replace(" ", "\\ "),
        picture.as_uri(),
    ]:
        assert image_paths(value, tmp_path) == [picture]
    second = tmp_path / "other.jpg"
    Image.new("RGB", (4, 4)).save(second)
    assert image_paths(f"{shlex.quote(str(picture))} {second}", tmp_path) == [picture, second]
    assert image_paths("other.jpg", tmp_path) == [second]
    assert image_paths("Please look at something.png", tmp_path) is None
    assert image_paths("file://remote-host/image.png", tmp_path) is None
    assert image_paths("'$(touch hacked).png'", tmp_path) is None
    assert not (tmp_path / "hacked").exists()


def test_snapshot_survives_source_removal_and_retry(picture):
    draft = Draft()
    image = draft.reserve(picture)
    asyncio.run(draft.import_image(image))
    assert not image.error
    snapshot = draft.path(image)
    assert snapshot.read_bytes() == picture.read_bytes()
    assert snapshot.stat().st_mode & 0o777 == 0o600
    assert draft.directory.stat().st_mode & 0o777 == 0o700
    assert snapshot.parent.stat().st_mode & 0o777 == 0o700
    picture.unlink()
    text = f"Fix this {image.token} please"
    draft.save(text)
    restored = Draft.load(draft.id)
    assert restored.text == text
    assert asyncio.run(restored.wait_ready(text))[0].width == 24
    assert draft.clipboard_text(image.token) == shlex.quote(str(snapshot))
    assert restored.routing_text(text) == "Fix this [Image A] please"


@pytest.mark.parametrize("kind", ["missing", "corrupt", "unsupported", "empty", "large", "fifo"])
def test_unreadable_image_is_an_editable_error(picture, kind):
    if kind == "missing":
        picture.unlink()
    elif kind == "corrupt":
        picture.write_bytes(b"not an image")
    elif kind == "empty":
        picture.write_bytes(b"")
    elif kind == "large":
        with picture.open("wb") as file:
            file.truncate(33 * 1024 * 1024)
    elif kind == "fifo":
        picture.unlink()
        os.mkfifo(picture)
    else:
        Image.new("RGB", (4, 4)).save(picture, format="BMP")
    draft = Draft()
    image = draft.reserve(picture)
    asyncio.run(draft.import_image(image))
    assert image.error
    assert image.badge == "[Image A!]"
    assert not list((draft.directory / "images").iterdir())
    with pytest.raises(LaunchError, match="Image A"):
        asyncio.run(draft.wait_ready(image.token))
    assert asyncio.run(draft.wait_ready("Remove the image")) == []


def test_cancel_during_copy_keeps_completed_snapshot(picture, monkeypatch):
    draft = Draft()
    image = draft.reserve(picture)
    copying = threading.Event()
    release = threading.Event()
    original = draft._copy

    def delayed(image):
        copying.set()
        release.wait(2)
        return original(image)

    monkeypatch.setattr(draft, "_copy", delayed)

    async def scenario():
        task = asyncio.create_task(draft.import_image(image))
        await asyncio.to_thread(copying.wait, 2)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    assert draft.path(image).is_file()


def test_cancel_launch_wait_does_not_cancel_import(picture, monkeypatch):
    draft = Draft()
    image = draft.reserve(picture)
    release = asyncio.Event()
    original = draft.import_image

    async def delayed():
        await release.wait()
        await original(image)

    async def scenario():
        draft.jobs[image.token] = asyncio.create_task(delayed())
        launch = asyncio.create_task(draft.wait_ready(image.token))
        await asyncio.sleep(0)
        launch.cancel()
        with pytest.raises(asyncio.CancelledError):
            await launch
        assert not draft.jobs[image.token].cancelled()
        release.set()
        assert await draft.wait_ready(image.token) == [image]

    asyncio.run(scenario())
    assert draft.path(image).is_file()


def test_native_argv_tracks_order_without_changing_stable_labels(picture):
    draft = Draft()
    a, b = draft.reserve(picture), draft.reserve(picture)
    for image in [a, b]:
        asyncio.run(draft.import_image(image))
    text = f"Compare {b.token} with {a.token} then {b.token}"
    args = agent_command(
        Config(agent=["/bin/codex", "--profile", "my profile"]), draft, text, "task"
    )
    assert args[:-1] == [
        "/bin/codex",
        "--profile",
        "my profile",
        "--image",
        str(draft.path(b)),
        "--image",
        str(draft.path(a)),
        "--",
    ]
    assert "Image B:" in args[-1] and "attached image #1" in args[-1]
    assert draft.display_text(text) == "Compare [Image B] with [Image A] then [Image B]"
    assert draft.active(a.token) == [a]
    assert attachment_label(27) == "AA"


def test_explicit_agent_adapters(picture):
    draft = Draft()
    image = draft.reserve(picture)
    asyncio.run(draft.import_image(image))
    with pytest.raises(LaunchError, match="no image adapter"):
        agent_command(Config(agent=["other"]), draft, image.token, "task")
    paths = agent_command(Config(agent=["other"], agent_images="paths"), draft, image.token, "task")
    assert len(paths) == 2 and str(draft.path(image)) in paths[-1]
    assert "attached image #" not in paths[-1]
    wrapper = agent_command(
        Config(agent=["wrapper"], agent_images="codex"), draft, image.token, "task"
    )
    assert wrapper[1] == "--image"
    assert agent_command(Config(agent=["other"]), draft, "Just text", "task") == ["other", "task"]


@pytest.mark.parametrize("split", [None, 3, 13])
def test_native_terminal_drop_input(picture, tmp_path, split):
    keys = []
    parser = ReportParser(
        ImageInputParser(Vt100Parser(keys.append), tmp_path), lambda _: None, lambda _: None
    )
    value = shlex.quote(str(picture)) + " "
    for chunk in [value] if split is None else [value[:split], value[split:]]:
        parser.feed(chunk)
    parser.feed("\r")
    parser.flush()
    assert keys[0].key == Keys.BracketedPaste
    assert image_paths(keys[0].data, tmp_path) == [picture]
    assert keys[-1].key == Keys.ControlM


def test_bracketed_paste_and_ordinary_text_are_unchanged(tmp_path):
    keys = []
    parser = ReportParser(
        ImageInputParser(Vt100Parser(keys.append), tmp_path), lambda _: None, lambda _: None
    )
    parser.feed("\x1b[200~/tmp/a.png\nSome text\x1b[201~")
    assert keys[0].key == Keys.BracketedPaste
    assert keys[0].data == "/tmp/a.png\nSome text"
    keys.clear()
    for chunk in ["/not/", "a/file and some thoughts", "\x1b[D"]:
        parser.feed(chunk)
    parser.flush()
    assert "".join(k.data for k in keys[:-1]) == "/not/a/file and some thoughts"
    assert keys[-1].key == Keys.Left


def test_bad_saved_paths_are_rejected(picture):
    draft = Draft()
    image = draft.reserve(picture)
    image.filename = "../../outside.png"
    draft.save(image.token)
    with pytest.raises(LaunchError, match="restore"):
        Draft.load(draft.id)
    manifest = json.loads((draft.directory / "draft.json").read_text())
    assert manifest["attachments"][0]["source"] == str(picture)
