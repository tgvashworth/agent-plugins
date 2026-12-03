from pathlib import Path

from .attachments import Draft
from .core import Config, LaunchError


def check_image_support(config: Config, draft: Draft, text: str) -> str:
    if not draft.active(text):
        return "none"
    mode = config.agent_images
    if mode == "auto":
        mode = "codex" if Path(config.agent[0]).name in {"codex", "codex.exe"} else "none"
    if mode == "none":
        raise LaunchError(
            "This agent has no image adapter. Set agent_images = 'codex' for a Codex wrapper, "
            "or 'paths' for an agent that reads image files. Your draft is kept."
        )
    if mode == "codex" and "--" in config.agent:
        raise LaunchError("Remove the '--' separator from the configured agent command for images")
    return mode


def agent_command(config: Config, draft: Draft, text: str, prompt: str) -> list[str]:
    mode = check_image_support(config, draft, text)
    args = list(config.agent)
    if mode == "codex":
        for image in draft.active(text):
            args.extend(["--image", str(draft.path(image))])
        args.append("--")
    return [*args, prompt + draft.image_facts(text, native=mode == "codex")]
