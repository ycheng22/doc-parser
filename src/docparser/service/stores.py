"""Postgres versions of the ledger and the recordings, for the cloud (Cloud Run's disk does not last), and the
factories that pick file or Postgres by setting. Locally the file stores are the default, so the service shares the one
ledger the CLI uses."""

import uuid
from decimal import Decimal

from psycopg.types.json import Jsonb

from docparser.ai.ledger import OPENAI_CAP_USD, Ledger
from docparser.ai.providers import GEMINI_CAP_USD, vendor
from docparser.ai.recording import FileRecordings, RecordingStore
from docparser.ai.types import BudgetExceeded
from docparser.service.settings import Settings

LEDGER_LOCK = 640_602
SPENT = (
    "select coalesce(sum(usd), 0) as spent from "
    "(select distinct on (reservation) usd from ledger order by reservation, id desc) last"
)


class PgLedger:
    """The file ledger's meaning: a reservation counts until settled, then its settled amount counts."""

    def __init__(self, cap: Decimal = OPENAI_CAP_USD):
        self.cap = cap

    def reserve(self, usd: Decimal, note: str) -> str:
        from docparser.service.db import pool

        with pool().connection() as conn, conn.transaction():
            conn.execute("select pg_advisory_xact_lock(%s)", (LEDGER_LOCK,))
            spent = Decimal(conn.execute(SPENT).fetchone()["spent"])
            if spent + usd > self.cap:
                raise BudgetExceeded(f"spent {spent:.4f}, this call may cost {usd:.4f}, cap {self.cap}")
            reservation = uuid.uuid4().hex
            conn.execute(
                "insert into ledger (kind, reservation, usd, note) values ('reserve', %s, %s, %s)",
                (reservation, usd, note),
            )
            return reservation

    def settle(self, reservation: str, usd: Decimal) -> None:
        from docparser.service.db import pool

        with pool().connection() as conn, conn.transaction():
            conn.execute("select pg_advisory_xact_lock(%s)", (LEDGER_LOCK,))
            if conn.execute("select 1 from ledger where reservation = %s", (reservation,)).fetchone() is None:
                raise KeyError(reservation)
            conn.execute(
                "insert into ledger (kind, reservation, usd) values ('settle', %s, %s)", (reservation, usd)
            )

    def spent(self) -> Decimal:
        from docparser.service.db import pool

        with pool().connection() as conn:
            return Decimal(conn.execute(SPENT).fetchone()["spent"])


class PgRecordings:
    """Recorded answers in a table; reads fall back to the bundled samples' folder."""

    def __init__(self, fallback: RecordingStore | None = None):
        self.fallback = fallback

    def read(self, key: str) -> dict | None:
        from docparser.service.db import pool

        with pool().connection() as conn:
            row = conn.execute("select saved from recordings where key = %s", (key,)).fetchone()
        if row is not None:
            return row["saved"]
        return self.fallback.read(key) if self.fallback else None

    def write(self, key: str, saved: dict) -> None:
        from docparser.service.db import pool

        with pool().connection() as conn:
            conn.execute(
                "insert into recordings (key, saved) values (%s, %s) on conflict (key) do update set saved = excluded.saved",
                (key, Jsonb(saved)),
            )


def make_ledger(s: Settings) -> Ledger | PgLedger:
    """The ceiling is a ledger total, shared by every process that reads the same ledger."""
    gemini = vendor(s.model) == "gemini"
    cap = min(GEMINI_CAP_USD if gemini else OPENAI_CAP_USD, s.ceiling_usd)
    if s.stores == "postgres":
        return PgLedger(cap)
    return Ledger(s.home / ("ledger-gemini.jsonl" if gemini else "ledger.jsonl"), cap=cap)


def make_recordings(s: Settings) -> RecordingStore:
    bundled = s.samples / "recordings"
    if s.stores == "postgres":
        return PgRecordings(FileRecordings(bundled))
    return FileRecordings(s.home / "recordings", fallbacks=[bundled])
