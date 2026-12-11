"""Public mode's guard on AI runs: a few per client address in a short window, and a cap for everyone per UTC day.
Only a request that creates a run counts; the caller gives the slot back when it did not. Addresses are stored only as
an HMAC with a secret salt; IPv6 clients are grouped by their /64, since one host usually holds a whole /64."""

import hashlib
import hmac
import ipaddress
from typing import Literal

from fastapi import Request

from docparser.service.db import pool
from docparser.service.settings import get_settings

LIMIT_LOCK = 640_603


class Limited(Exception):
    def __init__(self, reason: Literal["ip", "day"], retry_after: int):
        super().__init__(reason)
        self.reason = reason
        self.retry_after = max(1, retry_after)


def client_key(request: Request, salt: str) -> str:
    """The right-most X-Forwarded-For entry is the one Cloud Run's front end added; anything to its left came from
    the client and can be forged. Without the header (a local run), the socket address."""
    forwarded = request.headers.get("x-forwarded-for", "")
    address = (
        forwarded.split(",")[-1].strip()
        if forwarded.strip()
        else (request.client.host if request.client else "")
    )
    try:
        ip = ipaddress.ip_address(address)
        if ip.version == 6:
            address = str(ipaddress.ip_network(f"{ip}/64", strict=False).network_address)
    except ValueError:
        pass
    return hmac.new(salt.encode(), address.encode(), hashlib.sha256).hexdigest()[:32]


def take(key: str) -> int:
    """A slot for one AI run, or Limited. Serialised by an advisory lock, so two requests cannot both take the last
    slot."""
    s = get_settings()
    with pool().connection() as conn, conn.transaction():
        conn.execute("select pg_advisory_xact_lock(%s)", (LIMIT_LOCK,))
        conn.execute("delete from ai_starts where at < now() - interval '2 days'")
        mine = conn.execute(
            "select count(*) as n, min(at) as oldest, "
            "extract(epoch from (min(at) + make_interval(secs => %s) - now()))::int as wait "
            "from ai_starts where ip_key = %s and at > now() - make_interval(secs => %s)",
            (s.ai_window_seconds, key, s.ai_window_seconds),
        ).fetchone()
        if mine["n"] >= s.ai_per_ip:
            raise Limited("ip", (mine["wait"] or 0) + 1)
        today = conn.execute(
            "select count(*) as n, extract(epoch from (date_trunc('day', now() at time zone 'utc') "
            "+ interval '1 day' - (now() at time zone 'utc')))::int as wait "
            "from ai_starts where at >= date_trunc('day', now() at time zone 'utc') at time zone 'utc'"
        ).fetchone()
        if today["n"] >= s.ai_per_day:
            raise Limited("day", today["wait"])
        return conn.execute("insert into ai_starts (ip_key) values (%s) returning id", (key,)).fetchone()[
            "id"
        ]


def give_back(slot: int) -> None:
    with pool().connection() as conn:
        conn.execute("delete from ai_starts where id = %s", (slot,))


def left_today() -> int:
    s = get_settings()
    with pool().connection() as conn:
        used = conn.execute(
            "select count(*) as n from ai_starts "
            "where at >= date_trunc('day', now() at time zone 'utc') at time zone 'utc'"
        ).fetchone()["n"]
    return max(0, s.ai_per_day - used)
