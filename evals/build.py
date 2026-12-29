"""Writes the evaluation cases to disk: uv run python -m evals.build

Each folder holds what the system may read (email.txt, part.*, drawing.pdf) and answer.yaml, which
it must not. `inputs()` in evals/score.py lists the readable files.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import yaml

from .cases_dev import CASES, Case
from .parts import draw

OUT = Path(__file__).parent / "dev"


def write(case: Case, out: Path) -> None:
    folder = out / case.id
    folder.mkdir(parents=True)
    (folder / "email.txt").write_text(case.email.strip() + "\n", encoding="utf-8")
    case.part.save(folder / f"part{case.part.suffix}")
    if case.drawing:
        draw(folder / "drawing.pdf", case.part, case.drawing, case.notes)
    claims = [
        {"field": name, "value": value, "source": source}
        for source, values in (("email", case.email_says), ("drawing", case.drawing_says))
        for name, value in values.items()
    ]
    answer = {
        "group": case.group,
        "tests": case.tests,
        "decision": {"clear": "quote", "incomplete": "ask", "outside": "refer"}[case.group],
        "issues": case.expect,
        "claims": claims,
    }
    text = yaml.safe_dump(answer, sort_keys=False, allow_unicode=True)
    (folder / "answer.yaml").write_text(text, encoding="utf-8")


def main() -> None:
    shutil.rmtree(OUT, ignore_errors=True)
    for case in CASES:
        write(case, OUT)
    print(f"{len(CASES)} cases in {OUT}")


if __name__ == "__main__":
    main()
