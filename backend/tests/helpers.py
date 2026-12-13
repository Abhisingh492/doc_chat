from __future__ import annotations

import json


def parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.split("\n\n"):
        name, data = None, None
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = json.loads(line[6:])
        if name:
            events.append((name, data))
    return events


def register(client, blob, filename: str, data: bytes, *, uploaded_at=None):
    url = blob.add(f"uploads/{filename}", data, uploaded_at=uploaded_at)
    return client.post(
        "/api/documents",
        json={"blob_url": url, "filename": filename, "size_bytes": len(data), "content_type": None},
    )


def ingest_all(client, doc_id: str, token: str, max_calls: int = 10) -> list[tuple[str, dict]]:
    """Drive ingestion through any `continue` events, like the frontend does."""
    all_events: list[tuple[str, dict]] = []
    cursor = None
    for _ in range(max_calls):
        r = client.post(
            f"/api/documents/{doc_id}/ingest",
            json={"cursor": cursor},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert r.status_code == 200, r.text
        events = parse_sse(r.text)
        all_events.extend(events)
        last = events[-1]
        if last[0] == "continue":
            cursor = last[1]["cursor"]
            continue
        return all_events
    raise AssertionError("ingestion did not finish")
