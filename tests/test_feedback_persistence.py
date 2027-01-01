"""Exercise feedback commits with real SQLite locks, failures and concurrent requests."""

import asyncio

import httpx

from tests.discovery_support import isolated_library as isolated_library

PATH = "/api/paper/p/user-state"


async def test_feedback_lock_does_not_freeze_other_requests(library):
    db, _, client = library
    db.add_paper({"id": "p", "title": "Contended paper"})
    transport = httpx.ASGITransport(app=client.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        with db._connect() as lock:
            lock.execute("BEGIN IMMEDIATE")
            pending = asyncio.create_task(http.patch(PATH, json={"notes": "committed"}))
            await asyncio.sleep(0.08)
            # WAL allows reads before the other connection releases its write lock.
            other = await http.get(PATH)
            assert other.status_code == 200 and other.json()["notes"] is None
            was_waiting = not pending.done()
        result = await pending
        assert was_waiting, "the write blocked the event loop through the busy timeout"
        assert result.status_code == 200
        assert (await http.get(PATH)).json()["notes"] == "committed"


def test_feedback_does_not_report_an_incomplete_commit(library):
    db, _, client = library
    db.add_paper({"id": "p", "title": "Transaction"})
    assert client.patch(PATH, json={"notes": "before"}).is_success
    with db._connect() as conn:
        conn.execute("""CREATE TRIGGER reject_note BEFORE INSERT ON paper_interactions
                        WHEN NEW.interaction_type = 'note'
                        BEGIN SELECT RAISE(ABORT, 'event rejected'); END""")
    response = client.patch(PATH, json={"user_rating": 9, "notes": "after"})
    assert response.status_code == 500
    stored = client.get(PATH).json()
    assert stored["notes"] == "before" and stored["user_rating"] is None
    with db._connect() as conn:
        assert conn.execute("SELECT interaction_type,value FROM paper_interactions").fetchall() == [
            ("note", "before")
        ]


async def test_concurrent_partial_feedback_retries_preserve_other_fields(library):
    db, _, client = library
    db.add_paper({"id": "p", "title": "Replay"})
    db.update_paper_user_state("p", {"reading_status": "reading", "is_favorited": 1})
    transport = httpx.ASGITransport(app=client.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        requests = [{"notes": "a"}, {"user_rating": 8}] * 16
        results = await asyncio.gather(*(http.patch(PATH, json=body) for body in requests))
        assert all(r.is_success for r in results)
        stored = (await http.get(PATH)).json()
        assert stored["notes"] == "a" and stored["user_rating"] == 8 and stored["is_favorited"]
        assert (await http.patch(PATH, json={"notes": "", "user_rating": 0})).is_success
        assert (await http.patch("/api/paper/missing/user-state", json={"notes": "x"})).status_code == 404
    with db._connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM paper_interactions").fetchone()[0] == 2
        assert conn.execute("SELECT notes,user_rating,reading_status FROM paper_user_state").fetchall() == [
            ("", 0.0, "reading")
        ]
