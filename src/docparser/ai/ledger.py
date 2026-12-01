"""The spending ledger. Money is reserved on disk before a call, so a crash can only overcount."""

import json
import os
import threading
import uuid
from decimal import Decimal
from pathlib import Path

from filelock import FileLock

from docparser.ai.types import BudgetExceeded

OPENAI_CAP_USD = Decimal("4.50")
CONFIRM_ABOVE_USD = Decimal("0.25")


def home() -> Path:
    """Outside the repo, so a fresh clone or worktree cannot reset the budget."""
    return Path(os.environ.get("DOCPARSER_HOME") or Path.home() / ".docparser")


class Ledger:
    def __init__(self, path: Path | None = None, cap: Decimal = OPENAI_CAP_USD):
        self.path = path or home() / "ledger.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.cap = cap
        self._thread_lock = threading.Lock()
        self._file_lock = FileLock(f"{self.path}.lock", thread_local=False)

    def reserve(self, usd: Decimal, note: str) -> str:
        with self._thread_lock, self._file_lock:
            spent = self._spent()
            if spent + usd > self.cap:
                raise BudgetExceeded(f"spent {spent:.4f}, this call may cost {usd:.4f}, cap {self.cap}")
            reservation = uuid.uuid4().hex
            self._append({"event": "reserve", "id": reservation, "usd": str(usd), "note": note})
            return reservation

    def settle(self, reservation: str, usd: Decimal) -> None:
        with self._thread_lock, self._file_lock:
            if reservation not in self._amounts():
                raise KeyError(reservation)
            self._append({"event": "settle", "id": reservation, "usd": str(usd)})

    def spent(self) -> Decimal:
        """Settled costs plus every reservation that was never settled."""
        with self._thread_lock, self._file_lock:
            return self._spent()

    def _spent(self) -> Decimal:
        return sum(self._amounts().values(), Decimal(0))

    def _amounts(self) -> dict[str, Decimal]:
        if not self.path.exists():
            return {}
        found: dict[str, Decimal] = {}
        for number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                entry = json.loads(line)
                found[entry["id"]] = Decimal(entry["usd"])
            except (ValueError, KeyError, ArithmeticError) as error:
                raise RuntimeError(f"ledger line {number} is damaged; refusing to spend") from error
        return found

    def _append(self, entry: dict[str, str]) -> None:
        with self.path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(entry) + "\n")
            file.flush()
            os.fsync(file.fileno())
