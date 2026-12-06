"""Prompt packs: the resume-writing know-how the agent follows. Plain markdown, easy to edit."""

from importlib.resources import files


def load_prompt(name: str) -> str:
    return (files("resume_kit.prompts") / f"{name}.md").read_text(encoding="utf-8")


def list_prompts() -> list[str]:
    return sorted(p.name.removesuffix(".md") for p in files("resume_kit.prompts").iterdir() if p.name.endswith(".md"))
