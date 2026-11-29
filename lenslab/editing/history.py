from __future__ import annotations

from copy import deepcopy


class EditHistory:
    def __init__(self, initial: dict | None = None, limit: int = 100):
        self.states = [deepcopy(initial or {})]
        self.position = 0
        self.limit = limit

    @property
    def current(self) -> dict:
        return deepcopy(self.states[self.position])

    def push(self, state: dict) -> None:
        if state == self.current:
            return
        self.states = self.states[:self.position + 1] + [deepcopy(state)]
        if len(self.states) > self.limit:
            self.states.pop(0)
        self.position = len(self.states) - 1

    def undo(self) -> dict:
        self.position = max(0, self.position - 1)
        return self.current

    def redo(self) -> dict:
        self.position = min(len(self.states) - 1, self.position + 1)
        return self.current
