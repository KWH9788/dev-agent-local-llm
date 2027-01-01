#!/usr/bin/env python3
"""Mechanical guardrails for dev-agent-local-llm.

Replaces sprawling prose rules with deterministic checks:
1. Python syntax check across src/, tests/, scripts/
2. CORE-005 cloud AI SDK & eval-fixture leak prevention
3. API container Docker isolation check
4. Domain architecture boundaries (backend + frontend) with shrinking ratchet
5. Markdown / AGENTS.md budget & zero-dead-link enforcement
"""

from __future__ import annotations

import argparse
import ast
import json
import pathlib
import re
import sys

CLOUD_AI_PACKAGES = {
    "openai",
    "anthropic",
    "cohere",
    "mistralai",
    "google.genai",
    "google.generativeai",
}

HOST_ONLY_DOCKER_ALLOWLIST = {
    "platform/models/model_manager.py",
}

BACKWARD_ENGINE_PAIRS = {
    ("engines.requirements", "engines.development"),
    ("engines.requirements", "engines.qa"),
    ("engines.development", "engines.qa"),
}

MAX_ROOT_AGENTS_LINES = 100
MAX_SUB_AGENTS_LINES = 40
MAX_PROJECT_MARKDOWN_FILES = 20
FORBIDDEN_DOC_DIRS = ("docs/implementation", "docs/agent-guidelines")

JS_IMPORT_RE = re.compile(r"""(?:import|from)\s+['"]([^'"]+)['"]""")
MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
DOCKER_SUBPROCESS_RE = re.compile(r"""\bsubprocess\b[^\n]*docker|['"]docker['"]""")
EVAL_LEAK_RE = re.compile(r"""config/evals|eval-001-cases\.json|scripts/eval""")


def iter_files(root: pathlib.Path, subdirs: tuple[str, ...], suffixes: set[str]) -> list[pathlib.Path]:
    result: list[pathlib.Path] = []
    for sub in subdirs:
        base = root / sub
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.is_file() and p.suffix in suffixes and ".git" not in p.parts and "node_modules" not in p.parts:
                result.append(p)
    return result


def check_python_syntax(root: pathlib.Path, failures: list[str]) -> None:
    for p in iter_files(root, ("src/backend", "tests/backend", "scripts"), {".py"}):
        try:
            ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
        except SyntaxError as exc:
            rel = p.relative_to(root).as_posix()
            failures.append(f"[syntax] {rel}:{exc.lineno}: {exc.msg}")


def backend_area(mod: str) -> str:
    parts = mod.split(".")
    if parts and parts[0] == "dev_agent":
        parts = parts[1:]
    if not parts:
        return "root"
    if parts[0] == "engines" and len(parts) >= 2:
        return f"engines.{parts[1]}"
    if parts[0] == "platform":
        return "platform"
    return parts[0]


def frontend_area(rel_posix: str) -> str:
    parts = rel_posix.split("/")
    if parts[0] == "engines" and len(parts) >= 2:
        return f"engines.{parts[1]}"
    if parts[0] == "platform":
        return "platform"
    return "main" if parts[0] == "main.jsx" else parts[0]


def check_backend_isolation_and_boundaries(
    root: pathlib.Path, ratchet: set[str], failures: list[str]
) -> None:
    broot = root / "src/backend/dev_agent"
    if not broot.exists():
        return

    observed_backward: set[str] = set()

    for p in sorted(broot.rglob("*.py")):
        rel = p.relative_to(broot).as_posix()
        rel_mod = p.relative_to(broot).with_suffix("")
        mod = "dev_agent." + ".".join(rel_mod.parts)
        src_area = backend_area(mod)
        text = p.read_text(encoding="utf-8")
        try:
            tree = ast.parse(text, filename=str(p))
        except SyntaxError:
            continue

        # Docker isolation check (API container must never invoke docker directly)
        if rel not in HOST_ONLY_DOCKER_ALLOWLIST and DOCKER_SUBPROCESS_RE.search(text):
            failures.append(
                f"[isolation] src/backend/dev_agent/{rel}: references 'docker' command/subprocess. "
                "Keep Docker execution in host workers (scripts/runtime/) or platform/models/model_manager.py."
            )

        # EVAL-001 isolation check (product code must never read benchmark cases)
        if EVAL_LEAK_RE.search(text):
            failures.append(
                f"[eval-boundary] src/backend/dev_agent/{rel}: references benchmark dataset/runner. "
                "Keep EVAL-001 cases strictly outside product code."
            )

        for node in ast.walk(tree):
            if (src_area.startswith("engines.") and isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute) and node.func.attr.startswith("register_")
                    and isinstance(node.func.value, ast.Name) and node.func.value.id == "lifecycle"):
                failures.append(f"[boundary] {rel}:{node.lineno}: register lifecycle hooks in wiring.py in dependency order.")
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                sql = node.value.lower()
                if src_area == "engines.qa" and re.search(
                    r"\b(?:update|insert\s+into|delete\s+from|alter\s+table(?:\s+if\s+exists)?|create\s+table(?:\s+if\s+not\s+exists)?)"
                    r'\s+(?:public\.)?"?(?:code_generation|execution_run|generated_check)\b', sql
                ):
                    failures.append(f"[ownership] {rel}:{node.lineno}: use development storage APIs for writes.")
                if src_area == "engines.requirements" and re.search(
                    r"\b(?:code_generation|execution_run|generated_check|verification_session|qa_next_run)\b", sql
                ):
                    failures.append(f"[ownership] {rel}:{node.lineno}: coordinate other engines through wiring.")
            targets: list[str] = []
            if isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    base = mod.split(".")[: -node.level]
                    if node.module:
                        targets.append(".".join(base + [node.module]))
                elif node.module:
                    targets.append(node.module)
            elif isinstance(node, ast.Import):
                targets.extend(alias.name for alias in node.names)

            for target in targets:
                top = target.split(".")[0]
                prefix2 = ".".join(target.split(".")[:2])

                # CORE-005: no cloud LLM SDKs in backend
                if top in CLOUD_AI_PACKAGES or prefix2 in CLOUD_AI_PACKAGES:
                    failures.append(
                        f"[CORE-005] src/backend/dev_agent/{rel}:{node.lineno}: "
                        f"forbidden cloud AI SDK import '{target}'. Use local DGX model endpoints only."
                    )

                # Isolation: no docker Python SDK in API container code
                if top == "docker" and rel not in HOST_ONLY_DOCKER_ALLOWLIST:
                    failures.append(
                        f"[isolation] src/backend/dev_agent/{rel}:{node.lineno}: "
                        "forbidden 'docker' import in API package."
                    )

                # Eval anti-cheating: product code must never import tests or fixtures
                if top == "tests":
                    failures.append(
                        f"[eval-boundary] src/backend/dev_agent/{rel}:{node.lineno}: "
                        f"product code must not import '{target}'."
                    )

                # Internal architecture boundaries
                if target.startswith("dev_agent."):
                    dst_area = backend_area(target)
                    if src_area in {"engines.development", "engines.qa"} and target.startswith(
                        "dev_agent.engines.requirements.conversation"
                    ):
                        failures.append(f"[ownership] {rel}:{node.lineno}: use shared database or requirements.projects.")
                    if dst_area == "application" and (src_area.startswith("engines.") or src_area == "platform"):
                        failures.append(f"[boundary] {rel}:{node.lineno}: inject application callbacks through wiring.")
                    if dst_area == src_area:
                        continue
                    if src_area == "platform" and (dst_area.startswith("engines.") or dst_area in {"main", "wiring"}):
                        failures.append(
                            f"[boundary] src/backend/dev_agent/{rel}:{node.lineno}: "
                            f"platform must never import {dst_area} ('{target}'). Move shared types into platform/shared."
                        )
                    elif src_area.startswith("engines.") and dst_area in {"main", "wiring"}:
                        failures.append(
                            f"[boundary] src/backend/dev_agent/{rel}:{node.lineno}: "
                            f"engine module must never import dev_agent.{dst_area}."
                        )
                    elif (src_area, dst_area) in BACKWARD_ENGINE_PAIRS:
                        edge = f"{rel} -> {target}"
                        observed_backward.add(edge)
                        if edge not in ratchet:
                            failures.append(
                                f"[boundary] New backward engine import: {edge} "
                                f"({src_area} -> {dst_area}). Respect requirements -> development -> qa flow "
                                "or extract shared contract into platform/shared."
                            )

    stale = sorted(ratchet - observed_backward)
    for edge in stale:
        failures.append(
            f"[ratchet] Resolved legacy backend edge still listed in config/architecture-ratchet.json: "
            f"'{edge}'. Remove it to lock in the improvement."
        )


def check_frontend_boundaries(
    root: pathlib.Path, ratchet: set[str], failures: list[str]
) -> None:
    froot = root / "src/frontend/src"
    if not froot.exists():
        return

    observed_backward: set[str] = set()
    froot_resolved = froot.resolve()

    for p in sorted(froot.rglob("*")):
        if not p.is_file() or p.suffix not in {".js", ".jsx"}:
            continue
        rel = p.relative_to(froot).as_posix()
        src_area = frontend_area(rel)
        text = p.read_text(encoding="utf-8")

        if src_area in {"platform", "engines.requirements"} and re.search(r"/generations\b|\breserveGeneration\b", text):
            failures.append(f"[ownership] {rel}: keep generation requests in development and inject callbacks.")
        for spec in JS_IMPORT_RE.findall(text):
            if not spec.startswith("."):
                continue
            resolved = (p.parent / spec).resolve()
            try:
                dst_rel = resolved.relative_to(froot_resolved).as_posix()
            except ValueError:
                continue
            dst_area = frontend_area(dst_rel)
            if dst_area == src_area:
                continue
            if src_area == "platform" and (dst_area.startswith("engines.") or dst_area == "main"):
                failures.append(
                    f"[boundary] src/frontend/src/{rel}: platform must never import {dst_area} ('{dst_rel}')."
                )
            elif src_area.startswith("engines.") and dst_area == "main":
                failures.append(
                    f"[boundary] src/frontend/src/{rel}: engine module must never import main.jsx."
                )
            elif (src_area, dst_area) in BACKWARD_ENGINE_PAIRS:
                edge = f"{rel} -> {dst_rel}"
                observed_backward.add(edge)
                if edge not in ratchet:
                    failures.append(
                        f"[boundary] New backward frontend import: {edge} "
                        f"({src_area} -> {dst_area}). Lift orchestration to main.jsx or platform/shared."
                    )

    stale = sorted(ratchet - observed_backward)
    for edge in stale:
        failures.append(
            f"[ratchet] Resolved legacy frontend edge still listed in config/architecture-ratchet.json: "
            f"'{edge}'. Remove it to lock in the improvement."
        )


def strip_code_fences(text: str) -> str:
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append(line)
    return "\n".join(out)


def check_markdown_budget_and_links(root: pathlib.Path, failures: list[str]) -> None:
    # 1. Forbid sprawling doc directories from returning
    for rel_dir in FORBIDDEN_DOC_DIRS:
        if (root / rel_dir).exists():
            failures.append(
                f"[doc-budget] Forbidden directory exists: '{rel_dir}'. "
                "Keep history in Git/PRs and rules in mechanical checks, not markdown logs."
            )

    # 2. Enforce AGENTS.md line budgets
    root_agents = root / "AGENTS.md"
    if root_agents.exists():
        lines = len(root_agents.read_text(encoding="utf-8").splitlines())
        if lines > MAX_ROOT_AGENTS_LINES:
            failures.append(
                f"[doc-budget] AGENTS.md has {lines} lines (limit {MAX_ROOT_AGENTS_LINES}). "
                "Convert repeat instructions into lint/test rules instead of growing AGENTS.md."
            )

    for sub_agents in sorted(root.rglob("AGENTS.md")):
        if sub_agents == root_agents or ".git" in sub_agents.parts or "node_modules" in sub_agents.parts:
            continue
        lines = len(sub_agents.read_text(encoding="utf-8").splitlines())
        if lines > MAX_SUB_AGENTS_LINES:
            rel = sub_agents.relative_to(root).as_posix()
            failures.append(
                f"[doc-budget] {rel} has {lines} lines (limit {MAX_SUB_AGENTS_LINES})."
            )

    # 3. Enforce total project markdown file budget & zero dead relative links
    md_files: list[pathlib.Path] = []
    counted_md: list[pathlib.Path] = []
    for p in sorted(root.rglob("*.md")):
        if ".git" in p.parts or "node_modules" in p.parts:
            continue
        md_files.append(p)
        if p.name in {"CLAUDE.md", "NOTICE.md"}:
            continue
        counted_md.append(p)

    if len(counted_md) > MAX_PROJECT_MARKDOWN_FILES:
        failures.append(
            f"[doc-budget] Found {len(counted_md)} project markdown files (limit {MAX_PROJECT_MARKDOWN_FILES}). "
            "Consolidate existing docs or encode rules in code/tests instead of adding .md files."
        )

    for p in md_files:
        if p.name == "NOTICE.md":
            continue
        rel = p.relative_to(root).as_posix()
        body = strip_code_fences(p.read_text(encoding="utf-8"))
        for raw_target in MD_LINK_RE.findall(body):
            target = raw_target.strip().split()[0]
            if not target or target.startswith(("#", "http://", "https://", "mailto:")):
                continue
            path_part = target.split("#", 1)[0].split("?", 1)[0]
            if not path_part:
                continue
            resolved = (p.parent / path_part).resolve()
            if not resolved.exists():
                failures.append(f"[dead-link] {rel}: broken relative link '{raw_target}'")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run mechanical guardrails.")
    parser.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    args = parser.parse_args()
    root = pathlib.Path(args.root).resolve()

    ratchet_path = root / "config/architecture-ratchet.json"
    backend_ratchet: set[str] = set()
    frontend_ratchet: set[str] = set()
    if ratchet_path.exists():
        data = json.loads(ratchet_path.read_text(encoding="utf-8"))
        backend_ratchet = set(data.get("backend_backward_imports", []))
        frontend_ratchet = set(data.get("frontend_backward_imports", []))

    failures: list[str] = []
    document_model = root / "config/compose/model.yaml"
    if document_model.exists() and "--language-model-only" in document_model.read_text(encoding="utf-8"):
        failures.append("[QA vision] Remove --language-model-only from config/compose/model.yaml "
                        "so the managed document model accepts browser screenshots.")
    check_python_syntax(root, failures)
    check_backend_isolation_and_boundaries(root, backend_ratchet, failures)
    check_frontend_boundaries(root, frontend_ratchet, failures)
    check_markdown_budget_and_links(root, failures)

    if failures:
        for item in failures:
            print(f"FAIL: {item}")
        return 1

    print("PASS: mechanical guardrails (syntax, isolation, boundaries, doc budget, links).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
