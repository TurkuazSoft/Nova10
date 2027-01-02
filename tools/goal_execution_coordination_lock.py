# 📄 Dosya Yolu: /nova9/tools/goal_execution_coordination_lock.py
# 📌 Amac: Goal dispatch ve coordinated cancellation akislarini process icinde ayni kritik bolgede seri hale getirmek
# 📌 Tool - Python
# Version: 1.18.0
# Aciklama: Reentrant lock ile dispatch/poll/reclaim ve cancellation arasindaki execution ownership yarismasini engeller.

# Bagimli Oldugu Katman: Tool

from contextlib import contextmanager
from threading import RLock
from typing import Iterator


class GoalExecutionCoordinationLock:
    def __init__(self) -> None:
        self._lock = RLock()

    @contextmanager
    def hold(self) -> Iterator[None]:
        with self._lock:
            yield
