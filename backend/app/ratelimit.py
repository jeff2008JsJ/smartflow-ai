import time
from collections import defaultdict, deque
from threading import Lock


class FailureLimiter:
    """Bloqueio simples em memória após falhas repetidas (por processo; use Redis ao escalar para vários workers)."""

    def __init__(self, max_failures: int = 5, window_seconds: int = 900, max_keys: int = 10_000):
        self.max_failures, self.window, self.max_keys = max_failures, window_seconds, max_keys
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = Lock()

    def _trim(self, key: str) -> deque:
        q = self._hits.get(key)
        if q is None:
            return deque()
        now = time.monotonic()
        while q and now - q[0] > self.window:
            q.popleft()
        if not q:
            self._hits.pop(key, None)
        return q

    def _prune_if_needed(self) -> None:
        if len(self._hits) < self.max_keys:
            return
        now = time.monotonic()
        expired = [k for k, q in self._hits.items() if not q or now - q[-1] > self.window]
        for k in expired:
            self._hits.pop(k, None)

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._trim(key)) >= self.max_failures

    def fail(self, key: str) -> None:
        with self._lock:
            self._prune_if_needed()
            q = self._trim(key)
            q.append(time.monotonic())
            self._hits[key] = q

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            self._hits.clear() if key is None else self._hits.pop(key, None)


login_limiter = FailureLimiter()
reset_limiter = FailureLimiter()
demo_limiter = FailureLimiter(max_failures=15, window_seconds=900)
