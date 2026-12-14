#!/usr/bin/env python3
"""Lint the prompt of every profile and pack (feature 20.23). Exit 1 if any error."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

import business_profile as bp  # noqa: E402
import prompt  # noqa: E402
import promptlint  # noqa: E402
import tools  # noqa: E402
import tools_ext  # noqa: E402


def lint_profile(p):
    text = prompt.build_instructions(False, p)
    names = {t.info.name for t in [*tools.tools_for(p), *tools_ext.ext_tools_for(p)]}
    return promptlint.lint(text, names, p)


def main() -> int:
    bad = 0
    for path in sorted([*(ROOT / "profiles").glob("*.yaml"), *(ROOT / "profiles" / "packs").glob("*.yaml")]):
        findings = lint_profile(bp.load_profile_file(path))
        print(f"{path.relative_to(ROOT)}: {len(findings)} finding(s)")
        for f in findings:
            print(f"  [{f.level}] {f.code}: {f.text}")
            bad += f.level == "error"
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
