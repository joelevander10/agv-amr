"""
core/branch_counter.py — take the branch by COUNTING marker pairs (backup for
a missed fork RFID tag)
============================================================================
Before the forks every fork has a LEFT + RIGHT marker pair; the first pair
(HIGH -> MEDIUM) is count 1, the pair before CABANG 1 is count 2, CABANG 2 is
count 3 ... (profile "branch_markers": "COUNT_FOR": {"point_1": 2, ...}).

  * reset(valid) at every AUTO START. The count is only trusted ("valid") when
    the run started ON the homepost marker pair (or the homepost tag 0000 was
    read): after a START in the middle of the route nobody knows how many pairs
    are behind the AGV, so marker branching waits for a fork tag first.
  * on_pair() for every new LEFT + RIGHT strip: count + 1. When the count is
    the one of the CABANG the operator picked -> take that branch (returns the
    target, e.g. "point_3"); afterwards nothing more until the next reset.
  * on_tag() for every RFID read: a fork tag (00AA ... 00B5, picked or not)
    sets the count to that fork's number and makes it valid, so one missed
    marker is corrected at the next fork tag. Reading the picked fork's tag
    means the branch is taken (by the tag) -> no marker branching after it.
Pure logic, no I/O; the SequenceEngine owns one and runs the fork sequence.
"""

from __future__ import annotations


class BranchCounter:
    HOMEPOST_TAG = "0000"

    def __init__(self, count_for: dict, fork_tags: dict, enabled: bool = True):
        self.enabled = enabled
        self.count_for = {str(k): int(v) for k, v in (count_for or {}).items()}
        self.fork_tags = dict(fork_tags or {})       # tag -> "point_n"
        self.count = 0
        self.valid = False
        self.taken = None                            # target taken this run (tag or marker)
        self.by = None                               # "tag" | "marker"

    def reset(self, valid: bool) -> None:
        self.count, self.valid, self.taken, self.by = 0, bool(valid), None, None

    def status(self) -> dict:
        return {"enabled": self.enabled, "count": self.count, "valid": self.valid,
                "taken": self.taken, "by": self.by}

    def on_pair(self, selected) -> str | None:
        """A new LEFT + RIGHT strip. Returns the target to take now, or None."""
        self.count += 1
        if not (self.enabled and self.valid) or self.taken or not selected:
            return None
        if self.count_for.get(selected) == self.count:
            self.taken, self.by = selected, "marker"
            return selected
        return None

    def on_tag(self, tag: str, selected) -> None:
        if tag == self.HOMEPOST_TAG:
            if self.count == 0:
                self.valid = True        # standing on the homepost at START
            return
        point = self.fork_tags.get(tag)
        if point is None:
            return
        n = self.count_for.get(point)
        if n is not None:
            self.count, self.valid = n, True
        if point == selected and not self.taken:
            self.taken, self.by = point, "tag"
