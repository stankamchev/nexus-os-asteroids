# SPDX-License-Identifier: MIT
"""The black box: the last two minutes, always."""
from collections import deque


class Ring:
    def __init__(self, seconds=120):
        self.keep = seconds
        self.points = deque()

    def add(self, now, psi, mw, gpu, temp, fps=None):
        """fps: only while something scrolls. A still screen draws nothing, and that is no fault."""
        self.points.append((now, psi, mw, gpu, temp, fps))
        while self.points[0][0] < now - self.keep:
            self.points.popleft()

    def last(self, seconds=30):
        """Points with their age as a negative number of seconds."""
        if not self.points:
            return []
        end = self.points[-1][0]
        return [{"t": round(t - end, 1), "psi": round(p, 2), "mw": mw, "gpu": gpu, "temp": temp, "fps": fps}
                for t, p, mw, gpu, temp, fps in self.points if t >= end - seconds]
