"""Repository hygiene, layout, no-emoji, no-internal-leak, and synthetic-data compliance tests."""

from __future__ import annotations

import re
from pathlib import Path

TEXT_SUFFIXES = {".md", ".py", ".json", ".s1p", ".txt", ".css", ".js", ".html"}
SKIP_DIRS = {".venv", "venv", "__pycache__", ".pytest_cache", "node_modules", ".git"}

# Unicode emoji and pictograph ranges (plus dingbats/variation selectors).
EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002600-\U000027BF"
    "\U0000FE0E-\U0000FE0F"
    "\U0001F1E6-\U0001F1FF"
    "]"
)

INTERNAL_RE = re.compile(
    r"(corp\.google\.com|googleplex\.com|/google/src/|/google/cog/|(?<![A-Za-z0-9/])go/[A-Za-z0-9_-]+|cl/\d{6,}|b/\d{6,})",
    re.IGNORECASE,
)

HARDCODED_PATH_RE = re.compile(r"(/usr/local/google/home/|/Users/[A-Za-z0-9_.-]+/|C:\\\\Users\\\\)")
AI_BOILERPLATE_RE = re.compile(r"\b(it is worth noting that|in conclusion|let's delve into)\b", re.IGNORECASE)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")


def _iter_repo_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.is_file() and path.suffix in TEXT_SUFFIXES:
            files.append(path)
    return files


def test_required_layout(repo_root: Path) -> None:
    expected = [
        "SKILL.md",
        "README.md",
        "DESIGN.md",
        "requirements.txt",
        "documents/prd.md",
        "scripts/__init__.py",
        "scripts/antenna_catalog.py",
        "scripts/design_store.py",
        "scripts/em_physics.py",
        "scripts/exporters.py",
        "scripts/theme_detect.py",
        "scripts/dashboard_builder.py",
        "scripts/antenna_designer.py",
        "scripts/serve_dashboard.py",
        "references/antenna_theory.md",
        "references/visualization_guide.md",
        "references/regulatory_safety.md",
        "assets/catalog.json",
        "assets/design_schema.json",
        "assets/designs/predefined/dipole-40m-ref.json",
        "assets/designs/predefined/inverted-v-40m-ref.json",
        "assets/designs/predefined/vertical-20m-ref.json",
        "assets/designs/predefined/efhw-40m-ref.json",
        "assets/designs/predefined/nvis-80m-ref.json",
        "assets/designs/predefined/yagi-20m-3el-ref.json",
        "assets/designs/predefined/ocfd-40m-ref.json",
        "assets/designs/predefined/delta-loop-40m-ref.json",
        "designs/.gitkeep",
        "assets/input_schema.json",
        "assets/output_schema.json",
        "assets/dashboard_template.html",
        "assets/ui/styles.css",
        "assets/ui/renderer3d.js",
        "assets/ui/charts2d.js",
        "assets/ui/app.js",
        "assets/samples/dipole_40m_100w.json",
        "assets/samples/nvis_80m_emcomm.json",
        "assets/samples/yagi_20m_3el_dx.json",
        "assets/samples/efhw_40m_1500w.json",
        "assets/samples/vertical_20m_qrp.json",
        "assets/samples/synthetic_dipole_40m.s1p",
    ]
    for rel in expected:
        assert (repo_root / rel).is_file(), f"Missing required file: {rel}"
    pre_files = sorted((repo_root / "assets" / "designs" / "predefined").glob("*.json"))
    assert len(pre_files) == 74


def test_skill_readme_prd_structure(repo_root: Path) -> None:
    skill = (repo_root / "SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\n")
    fm = skill.split("---\n", 2)[1]
    assert "name: antenna-designer" in fm
    assert "description:" in fm

    readme = (repo_root / "README.md").read_text(encoding="utf-8")
    for heading in ("Overview", "Prerequisites", "Local Execution", "Harness Usage"):
        assert re.search(rf"^##\s+(\d+\.\s+)?{heading}\b", readme, re.MULTILINE), f"README missing {heading}"

    prd = (repo_root / "documents" / "prd.md").read_text(encoding="utf-8")
    for heading in (
        "User Stories and Scope",
        "Technical Architecture",
        "Functional Requirements",
        "Non-Functional Requirements",
        "Error Handling and Edge Cases Matrix",
    ):
        assert heading in prd, f"PRD missing {heading}"
    assert "```text" in prd and "+---" in prd


def test_no_emojis_internal_links_hardcoded_paths_or_boilerplate(repo_root: Path) -> None:
    self_path = Path(__file__).resolve()
    for path in _iter_repo_files(repo_root):
        if path.resolve() == self_path or path.name == "dashboard.html":
            continue
        text = path.read_text(encoding="utf-8")
        if path.name != "DESIGN.md":
            assert text.isascii(), f"Non-ASCII character found in {path.relative_to(repo_root)}"
        assert not EMOJI_RE.search(text), f"Emoji/pictograph found in {path.relative_to(repo_root)}"
        assert not INTERNAL_RE.search(text), f"Internal link/reference found in {path.relative_to(repo_root)}"
        assert not HARDCODED_PATH_RE.search(text), f"Hardcoded user path found in {path.relative_to(repo_root)}"
        if path.suffix == ".md":
            assert not AI_BOILERPLATE_RE.search(text), f"AI boilerplate phrase found in {path.relative_to(repo_root)}"


def test_no_git_commands_in_scripts(repo_root: Path) -> None:
    for path in (repo_root / "scripts").glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"['\"]git['\"]|\bgit\s+(init|add|commit|push|pull|status|diff|checkout)\b", text), (
            f"Unexpected git command in {path.name}"
        )


def test_synthetic_samples_free_of_pii(repo_root: Path) -> None:
    for path in (repo_root / "assets" / "samples").iterdir():
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        assert not EMAIL_RE.search(text), f"Email found in sample {path.name}"
        assert not SSN_RE.search(text), f"SSN pattern found in sample {path.name}"
