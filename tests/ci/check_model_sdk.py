#!/usr/bin/env python3
"""No library of an AI provider anywhere (D-62; S04 design section 4.2; ADR-007).

S04 has the model port and the mock adapter only. The real adapter needs a provider, a spending approval and a new ruling.
Until then this check refuses the known client, agent and tracing libraries of AI providers:
  * as a package in ``uv.lock``, also one that another package brings in;
  * as a requirement in any ``pyproject.toml`` (groups, extras and build requirements too) or ``requirements*.txt``;
  * as an import in any ``*.py`` of the repository, tests and scripts included, also through ``import_module("…")`` and
    ``__import__("…")``. Of ``temporalio.contrib``, which holds Temporal's adapters for such libraries, only the modules in
    ``CONTRIB`` are allowed.

It knows names, so it finds an honest mistake, not somebody who hides a library. An HTTP call without a library is the
subject of ``check_no_outbound.py``, and an unknown name in the lock file shows in every review.

Exit codes: 0 clean; 1 findings (file:line); 2 no lock file, no Python file, or a file that cannot be read.
Usage: check_model_sdk.py [--root DIR]
"""

from __future__ import annotations

import argparse
import ast
import os
import re
import sys
import tomllib
from collections.abc import Iterator
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
SKIP = {".git", ".venv", ".tools", ".mypy_cache", ".pytest_cache", ".ruff_cache", "__pycache__", "build", "node_modules"}
# Names of distributions. Each one also stands for its family: ``langchain`` for ``langchain-openai`` and the others.
DISTS = (
    "ag2", "ai21", "aisuite", "anthropic", "autogen", "azure-ai", "cerebras-cloud-sdk", "claude-agent-sdk", "claude-code-sdk",
    "cohere", "crewai", "dashscope", "deepagents", "dspy", "fireworks-ai", "google-adk", "google-cloud-aiplatform", "google-genai",
    "google-generativeai", "groq", "haystack-ai", "huggingface-hub", "instructor", "langchain", "langfuse", "langgraph",
    "langsmith", "litellm", "llama-cpp-python", "llama-index", "mistralai", "ollama", "openai", "openrouter", "portkey-ai",
    "pyautogen", "pydantic-ai", "replicate", "semantic-kernel", "sentence-transformers", "smolagents", "strands-agents", "tiktoken",
    "together", "transformers", "vertexai", "vllm", "voyageai", "xai-sdk", "zhipuai",
)
FAMILIES = tuple(d.replace("-", "_") for d in DISTS)  # as module names: ``langchain`` for ``langchain_openai``
# Modules whose name is not the one of their distribution. ``agents`` is the module of openai-agents.
MODULES = (
    "agents", "azure.ai", "cerebras.cloud", "fireworks", "google.adk", "google.cloud.aiplatform", "google.genai",
    "google.generativeai", "haystack", "llama_cpp", "strands",
)
CONTRIB = ("temporalio.contrib.pydantic",)


def is_dist(name: str) -> bool:
    plain = re.sub(r"[-_.]+", "-", name).lower()
    return any(plain == d or plain.startswith(d + "-") for d in DISTS)


def is_module(name: str) -> bool:
    if f"{name}.".startswith("temporalio.contrib."):
        return not f"{name}.".startswith(tuple(f"{c}." for c in CONTRIB))
    return f"{name}.".startswith(tuple(f"{m}." for m in MODULES + FAMILIES)) or name.startswith(tuple(f"{m}_" for m in FAMILIES))


def files(root: Path) -> Iterator[Path]:
    for folder, inner, names in os.walk(root):
        inner[:] = sorted(d for d in inner if d not in SKIP)
        yield from (Path(folder) / n for n in sorted(names))


def imported(tree: ast.AST) -> Iterator[tuple[int, str]]:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((node.lineno, a.name) for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            yield from ((node.lineno, f"{node.module}.{a.name}") for a in node.names)
        elif isinstance(node, ast.Call) and node.args:
            called = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            first = node.args[0]
            if called in {"import_module", "__import__"} and isinstance(first, ast.Constant):
                yield node.lineno, str(first.value)


def strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        yield from (s for v in value.values() for s in strings(v))
    elif isinstance(value, list):
        yield from (s for v in value for s in strings(v))


def required(project: dict[str, Any]) -> list[str]:
    """The names in every list of requirements of a ``pyproject.toml``."""
    table = project.get("project", {})
    lists = [project.get("build-system", {}).get("requires"), table.get("dependencies"), table.get("optional-dependencies"),
             project.get("dependency-groups"), project.get("tool", {}).get("uv", {})]
    return [m[0] for s in strings(lists) if (m := re.match(r"[A-Za-z0-9][A-Za-z0-9._-]*", s.strip()))]


def line_of(text: str, name: str) -> int:
    return next((n for n, line in enumerate(text.splitlines(), 1) if re.search(rf"[\"'\s]{re.escape(name)}\b", line)), 1)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=REPO)
    root = ap.parse_args(argv).root.resolve()
    findings: list[str] = []
    locks = packages = modules = 0
    for path in files(root):
        shown = path.relative_to(root).as_posix()
        try:
            if path.name == "uv.lock":
                text = path.read_text(encoding="utf-8")
                names = [p["name"] for p in tomllib.loads(text)["package"]]
                locks, packages = locks + 1, packages + len(names)
                findings += [f"{shown}:{line_of(text, n)}: {n}: library of an AI provider in the lock file" for n in names if is_dist(n)]
            elif path.name == "pyproject.toml":
                text = path.read_text(encoding="utf-8")
                findings += [f"{shown}:{line_of(text, n)}: {n}: library of an AI provider" for n in required(tomllib.loads(text)) if is_dist(n)]
            elif re.fullmatch(r"requirements.*\.(txt|in|lock)", path.name):
                for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                    if (m := re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", line)) and is_dist(m[1]):
                        findings.append(f"{shown}:{number}: {m[1]}: library of an AI provider")
            elif path.suffix == ".py":
                modules += 1
                findings += [f"{shown}:{line}: import of {n}: library of an AI provider"
                             for line, n in imported(ast.parse(path.read_text(encoding="utf-8"), shown)) if is_module(n)]
        except (OSError, ValueError, SyntaxError, KeyError, TypeError) as exc:
            print(f"model-sdk-check: {shown} cannot be read: {type(exc).__name__}", file=sys.stderr)
            return 2
    findings = sorted(set(findings))
    for f in findings:
        print(f"FINDING {f}")
    print(f"model-sdk-check: {packages} locked package(s), {modules} Python file(s), {len(findings)} finding(s)")
    if not packages or not modules:
        print("model-sdk-check: no lock file or no Python file; refusing to pass", file=sys.stderr)
        return 2
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
