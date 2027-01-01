"""Run the skill checks from a source checkout with the current Python."""

from pathlib import Path
import subprocess
import sys


TESTS = (
    "test_civil_feedback.py",
    "test_civil_visuals.py",
    "test_figure_print.py",
    "test_figure_terms.py",
    "test_figure_atlas.py",
    "test_numeric_consistency.py",
    "test_research_claims.py",
    "test_pcsp.py",
    "test_research_agent.py",
    "test_research_inquiry.py",
    "test_research_development.py",
    "test_research_choices.py",
    "test_research_methods.py",
    "test_agent_install.py",
    "test_validate_distribution.py",
)
CHECKS = ("validate_skill_contracts.py", "validate_distribution.py")


def main(root: Path) -> int:
    scripts = root / "scripts"
    jobs = [(scripts / name, [root]) for name in CHECKS]
    jobs.extend((scripts / name, []) for name in TESTS)
    jobs.append((root / "references" / "mechanics" / "自测.py", []))
    official = root.parent / ".system/skill-creator/scripts/quick_validate.py"
    if official.is_file():
        jobs.append((official, [root]))
    else:
        print("Optional skill-creator validator unavailable.")
    failed = []
    for script, args in jobs:
        print(f"\n== {script.name} ==", flush=True)
        result = subprocess.run([sys.executable, "-B", "-X", "utf8", script, *args], cwd=root)
        if result.returncode:
            failed.append(script.name)
    if failed:
        print("Failed:", ", ".join(failed))
        return 1
    print("All validations passed.")
    return 0


if __name__ == "__main__":
    location = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    raise SystemExit(main(location.resolve()))
