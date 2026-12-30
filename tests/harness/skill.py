"""Text of the Fire skill for the guards: `SKILL.md` with the stage files in the place of the stage table."""
from __future__ import annotations

import re
from pathlib import Path

FIRE = Path(__file__).resolve().parents[2] / "skills/fire"
STAGES = ("collect", "contract", "worktree", "round", "complete")  # order of the run


def whole() -> str:
    """`SKILL.md` followed by the stages, each as `### N. <title>`, between `## Stages` and `## Alternate base`."""
    core = (FIRE / "SKILL.md").read_text(encoding="utf-8")
    stages = "\n".join(re.sub(r"^# Stage (\d\. )", r"### \1", (FIRE / "stages" / f"{name}.md").read_text(encoding="utf-8"),
                              flags=re.M) for name in STAGES)
    before, mark, after = core.partition("## Alternate base (epic in sequence)")
    return f"{before}{stages}\n{mark}{after}"
