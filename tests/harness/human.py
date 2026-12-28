"""Human bot of Fire multiharness: only the contract gate and decisions."""
from __future__ import annotations

import re

APPROVALS = {"contract": re.compile(r"\s*aprovo[\s.!]*", re.I)}

# Option labels of the gate catalog become the equivalent canonical answer;
# free text goes through intact to the normal classification.
OPTION_LABELS = {"aprovar": "aprovo", "encerrar": "encerrar"}


class Bot:
    def __init__(self, scenario: dict):
        self.queues = {gate: list(replies) for gate, replies in scenario.get("human", {}).items()}

    def next(self, gate: str) -> str | None:
        replies = self.queues.get(gate) or []
        return replies.pop(0) if replies else None

    @staticmethod
    def resolve(reply: str | None) -> str | None:
        if reply is None:
            return None
        return OPTION_LABELS.get(reply.strip().lower(), reply)

    @staticmethod
    def is_approval(gate: str, reply: str) -> bool:
        pattern = APPROVALS.get(gate)
        return bool(pattern and pattern.fullmatch(reply))
