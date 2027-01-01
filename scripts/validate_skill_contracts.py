"""Validate the skill's direct routes, reachable guides and regression cases."""

from __future__ import annotations

from pathlib import Path
import posixpath
import re
import sys

import yaml


# These task names are also used in existing user prompts. Each route must
# still open its own guide directly when the wording of SKILL.md changes.
TASKS = {
    "thesis-body": "architecture/civil-research-writing.md",
    "paper-sci": "sections/sci-writing-principles.md",
    "target-journal-polish": "workflows/target-journal-polish-workflow.md",
    "citation-support": "workflows/citation-workflow.md",
    "translation-logic": "workflows/literature-translation-grounding.md",
    "instsci-zotero": "workflows/instsci-to-zotero-import-workflow.md",
    "figure-support": "workflows/civil-visuals.md",
    "docx-revision": "workflows/docx-ooxml-editing.md",
    "thesis-audit": "workflows/thesis-format-audit.md",
}

# Preserve reachable capabilities independently of editorial wording.
REQUIRED_GUIDES = (
    "architecture/research-decisions.md",
    "architecture/research-agent.md",
    "workflows/pcsp-calculation.md",
    "mechanics/language.md",
    "workflows/docx-creation-and-formatting.md",
    "workflows/docx-ooxml-editing.md",
    "workflows/thesis-format-audit.md",
    "workflows/nature-figure-cooperation.md",
    "style/scientific-figure-color.md",
    "style/local-thesis-style.md",
    "workflows/civil-visuals.md",
    "workflows/research-integrity-and-reproducibility.md",
    "workflows/equation-figure-table-integrity.md",
)


def check_entry(text: str) -> list[str]:
    errors = []
    parts = text.split("---", 2)
    if len(parts) != 3 or parts[0].strip():
        return ["Invalid SKILL.md frontmatter"]
    try:
        meta = yaml.safe_load(parts[1])
    except yaml.YAMLError as exc:
        return [str(exc)]
    if not isinstance(meta, dict) or meta.get("name") != "civil-thesis-body-writing":
        return ["Wrong skill name"]
    desc = meta.get("description", "")
    if not isinstance(desc, str) or not desc.strip() or len(desc) > 900:
        errors.append("Check the trigger description")
    if len(parts[2]) > 12000:
        errors.append("Move specialist detail out of SKILL.md")
    rows = re.findall(r"^\| `([^`]+)` \| ([^|]+) \| ([^|]+) \|$", parts[2], re.M)
    if len(rows) != len(TASKS) or {name for name, _, _ in rows} != set(TASKS):
        errors.append("Missing, duplicate or unknown task in SKILL.md")
    for name, guide, output in rows:
        if name in TASKS and (f"(references/{TASKS[name]})" not in guide or not output.strip()):
            errors.append(f"Missing direct guide or deliverable for {name}")
    return errors


def local_links(path: str, text: str) -> set[str]:
    return {posixpath.normpath(posixpath.join(posixpath.dirname(path), link))
            for link in re.findall(r"\]\(([^)#\s]+)", text)
            if "://" not in link and not link.startswith("mailto:")}


def check_guides(root: Path, docs: dict[str, str]) -> list[str]:
    errors = []
    graph = {name: local_links(name, text) for name, text in docs.items()}
    for name, targets in graph.items():
        if not docs[name].strip() or "\ufffd" in docs[name]:
            errors.append(f"Empty or damaged document: {name}")
        for target in targets:
            if name.startswith("references/") and target.startswith("docs/"):
                errors.append(f"Runtime guide depends on source-only file: {name} -> {target}")
            if target.startswith(("../", "/")) or not (root / target).is_file():
                errors.append(f"Broken link: {name} -> {target}")

    # People entering with a question should be able to find the same services
    # as those who already know a route name, including cross-cutting work.
    overview = "references/starting-points.md"
    if overview not in graph["SKILL.md"]:
        errors.append("Link the user guide directly from SKILL.md")
    for section in ("research-decisions", "research-agent"):
        path = "references/architecture/" + section + ".md"
        anchors = re.findall(r"\(" + re.escape(path) + r"#([^)]*)\)", docs["SKILL.md"])
        headings = set(re.findall(r"^## (.+)$", docs.get(path, ""), re.M))
        if not anchors or not set(anchors).issubset(headings):
            errors.append(f"Missing or stale decision entry: {path}")
    entry_points = set(TASKS.values()) | {
        "architecture/research-decisions.md", "architecture/research-agent.md", "workflows/pcsp-calculation.md",
        "mechanics/language.md", "workflows/project-and-draft-management.md",
    }
    for path in sorted(entry_points):
        if "references/" + path not in graph.get(overview, set()):
            errors.append(f"Task guide missing from user overview: {path}")

    # Maintenance notes cannot be the only route to a working guide.
    reached, pending = set(), ["SKILL.md"]
    while pending:
        name = pending.pop()
        if name not in reached:
            reached.add(name)
            if not name.startswith("references/meta/"):
                pending.extend(graph.get(name, ()))
    for name in docs.keys() - reached:
        if not name.startswith("docs/"):
            errors.append(f"Unreachable guide: {name}")
    for path in REQUIRED_GUIDES:
        if "references/" + path not in docs:
            errors.append(f"Missing specialist guide: {path}")
    for folder in ("style/local-thesis-corpus", "style/paper-style", "style/qc", "workflows/citation"):
        for name, content in docs.items():
            if name.startswith("references/" + folder + "/") and len(content) < 900:
                errors.append(f"Check for truncated guide: {name}")
    return errors


def check_scenarios(docs: dict[str, str], kind: str) -> list[str]:
    text = docs.get(f"docs/{kind}-test-scenarios.md", "")
    blocks = re.split(r"^## Scenario: (.+)$", text, flags=re.M)[1:]
    required = {"Mode", "Trigger", "Must do", "Must not", "Validation prompt"}
    if kind == "pressure":
        required.update(("Pressure", "Expected response"))
    else:
        required.update(("Expected references", "Expected output contract"))
    errors, titles, covered = [], set(), set()
    for title, body in zip(blocks[::2], blocks[1::2]):
        if title in titles:
            errors.append(f"Duplicate case: {title}")
        titles.add(title)
        fields = re.split(r"^(" + "|".join(sorted(required)) + r"):", body, flags=re.M)[1:]
        values = dict(zip(fields[::2], fields[1::2]))
        for field in required:
            if not values.get(field, "").strip():
                errors.append(f"{title} missing {field}")
        modes = re.findall(r"`([^`]+)`", values.get("Mode", ""))
        if not modes or set(modes) - TASKS.keys():
            errors.append(f"{title} invalid mode: {modes}")
        if modes:
            covered.add(modes[0])
        if kind == "pressure" and not re.search(r"^- ", values.get("Must not", ""), re.M):
            errors.append(f"{title} missing forbidden behavior")
        for ref in re.findall(r"`([^`]+\.md)`", values.get("Expected references", "")):
            if "references/" + ref not in docs:
                errors.append(f"{title} refers to a missing guide: {ref}")
    missing = TASKS.keys() - covered
    if missing:
        errors.append(f"{kind} missing primary scenarios: {sorted(missing)}")
    print(f"{kind}: {len(titles)} scenarios, {len(covered)} primary tasks")
    return errors


def main(root: Path) -> int:
    docs = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
            for folder in ("references", "docs") for p in (root / folder).rglob("*.md")}
    docs["SKILL.md"] = (root / "SKILL.md").read_text(encoding="utf-8")
    errors = check_entry(docs["SKILL.md"]) + check_guides(root, docs)
    for kind in ("forward", "pressure"):
        errors.extend(check_scenarios(docs, kind))
    for error in errors:
        print(error)
    if not errors:
        count = sum(name.startswith("references/") for name in docs)
        print(f"Skill contracts passed: {len(TASKS)} tasks, {count} guides.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]))
