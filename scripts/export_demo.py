"""Export the service's sample runs as static files for the demo page (web/public/demo/).

Each sample is started through the service (an existing run is served without counting against the public limit),
then its run, its document view and its page images (WebP) are saved. The demo page reads only these files.

The script never spends: it stops if a run failed, if any AI answer was missing ("not recorded") or failed, or if the
service's AI ledger moved while it ran.

    uv run python scripts/export_demo.py [--api URL] [--out web/public/demo]
"""

from __future__ import annotations

import io
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import typer
from PIL import Image

LIVE = "https://docparser-api-958182037132.us-east1.run.app/api"
ROOT = Path(__file__).resolve().parent.parent
MAX_WIDTH = 1200
WEBP_QUALITY = 80
LIMIT_WAIT_S = 15 * 60
INTERNAL = {"idempotency_key", "lease_until", "next_attempt_at", "reuse_document_of"}
BAD_NOTES = ("not recorded", "AI call failed", "spending cap", "budget reached", "AI stopped")


def _ledger(client: httpx.Client) -> str | None:
    return client.get("/health").json().get("ledger_usd")


def _start(client: httpx.Client, name: str) -> dict:
    """Start (or find) the sample's run, waiting out the public limit when it answers 429."""
    deadline = time.monotonic() + LIMIT_WAIT_S
    while True:
        response = client.post(f"/samples/{name}/run", json={})
        if response.status_code != 429:
            response.raise_for_status()
            return response.json()
        if time.monotonic() > deadline:
            raise SystemExit(f"{name}: still limited after {LIMIT_WAIT_S // 60} minutes")
        wait = int(response.headers.get("Retry-After", "100"))
        print(f"{name}: limited, waiting {wait} s")
        time.sleep(wait)


def _finish(client: httpx.Client, run: dict) -> dict:
    while run["state"] in ("queued", "running"):
        time.sleep(5)
        run = client.get(f"/runs/{run['id']}").json()
    return run


def _check(name: str, run: dict) -> None:
    if run["state"] != "done" or not run.get("result"):
        raise SystemExit(f"{name}: run {run['state']} ({run.get('error_code')})")
    if run["result"].get("error"):
        raise SystemExit(f"{name}: the run reports an error")
    text = json.dumps(run["result"])
    for note in BAD_NOTES:
        if note in text:
            raise SystemExit(f"{name}: the run carries '{note}'; nothing is exported")


def _page_image(client: httpx.Client, file_id: str, page: int) -> bytes:
    """The page as WebP, at most MAX_WIDTH wide: a fraction of the PNG's size, sharp enough to read."""
    data = client.get(f"/files/{file_id}/pages/{page}.png").raise_for_status().content
    image = Image.open(io.BytesIO(data)).convert("RGB")
    if image.width > MAX_WIDTH:
        image = image.resize((MAX_WIDTH, round(image.height * MAX_WIDTH / image.width)), Image.LANCZOS)
    out = io.BytesIO()
    image.save(out, "WEBP", quality=WEBP_QUALITY, method=6)
    return out.getvalue()


def _json(data: object) -> str:
    return json.dumps(data, separators=(",", ":"))


def main(api: str = LIVE, out: Path = ROOT / "web" / "public" / "demo") -> None:
    engine = json.loads((ROOT / "config" / "rates.json").read_text(encoding="utf-8"))["fingerprint"]["code"]
    with httpx.Client(base_url=api.rstrip("/"), timeout=180) as client:
        before = _ledger(client)
        print(f"AI ledger before: ${before}")
        index: list[dict] = []
        for sample in client.get("/samples").raise_for_status().json():
            name = sample["name"]
            run = _finish(client, _start(client, name))
            _check(name, run)
            document = client.get(f"/runs/{run['id']}/document").raise_for_status().json()
            folder = out / name
            (folder / "pages").mkdir(parents=True, exist_ok=True)
            # the page needs none of the queue's bookkeeping (the idempotency key, leases, retry times)
            saved = {k: v for k, v in run.items() if k not in INTERNAL}
            (folder / "run.json").write_text(_json(saved), encoding="utf-8", newline="\n")
            (folder / "document.json").write_text(_json(document), encoding="utf-8", newline="\n")
            media = document["media_type"]
            pages = document["pages"] if media == "application/pdf" or media.startswith("image/") else 0
            for page in range(1, pages + 1):
                (folder / "pages" / f"{page}.webp").write_bytes(_page_image(client, run["file_id"], page))
            colours: dict[str, int] = {}
            for field in run["result"]["fields"].values():
                colours[field["color"] or "unread"] = colours.get(field["color"] or "unread", 0) + 1
            print(f"{name}: {len(run['result']['fields'])} values {colours}, {pages} page image(s)")
            index.append(
                {
                    "name": name,
                    "title": sample["title"],
                    "note": sample["note"],
                    "media_type": media,
                    "pages": pages,
                }
            )
        after = _ledger(client)
        print(f"AI ledger after: ${after}")
        if after != before:
            raise SystemExit(
                "the AI ledger moved during the export; check the service before using these files"
            )
    (out / "index.json").write_text(
        json.dumps(
            {
                "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "engine": engine,
                "api": api,
                "samples": index,
            },
            indent=1,
        ),
        encoding="utf-8",
        newline="\n",
    )
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"wrote {out} ({size / 1e6:.2f} MB)")


if __name__ == "__main__":
    typer.run(main)
