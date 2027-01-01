# SPDX-License-Identifier: MIT
"""File reads under a movable root, so tests can use a made-up /proc and /sys."""
import glob
import os


class Fs:
    def __init__(self, root="/"):
        self.root = root.rstrip("/")
        self._hot = {}

    def path(self, p):
        return self.root + p

    def read(self, p, size=65536):
        """Whole text of a file, or None. Kernel files answer ENODATA, ENODEV, EIO..."""
        try:
            fd = os.open(self.root + p, os.O_RDONLY | os.O_CLOEXEC)
        except OSError:
            return None
        try:
            parts = []
            while chunk := os.read(fd, size):
                parts.append(chunk)
            return b"".join(parts).decode("utf-8", "replace")
        except OSError:
            return None
        finally:
            os.close(fd)

    def hot(self, p, size=8192):
        """Like read, but keeps the file open: for small files read every tick."""
        fd = self._hot.get(p)
        if fd is None:
            try:
                fd = os.open(self.root + p, os.O_RDONLY | os.O_CLOEXEC)
            except OSError:
                return None
            self._hot[p] = fd
        try:
            return os.pread(fd, size, 0).decode("utf-8", "replace")
        except OSError:
            os.close(self._hot.pop(p))
            return None

    def num(self, p, hot=False):
        s = self.hot(p) if hot else self.read(p)
        try:
            return int(s)
        except (TypeError, ValueError):
            return None

    def glob(self, p):
        n = len(self.root)
        return sorted(x[n:] for x in glob.glob(self.root + p))
