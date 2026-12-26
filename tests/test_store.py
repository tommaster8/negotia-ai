"""The API answers several requests at once, and all of them share one Store."""
from concurrent.futures import ThreadPoolExecutor

from negotia.models import Offer
from negotia.store import Store


def test_parallel_requests_get_their_own_rows(tmp_path):
    store = Store(tmp_path / "t.db")
    ids = [store.create_negotiation(f"SKU-{i}", "S1", "a@b.example", {})["id"] for i in range(8)]
    for nid in ids:
        store.add_message(nid, "out", "s", "b", offer=Offer(1.0, 10))

    def request(worker: int) -> None:
        nid = ids[worker % len(ids)]
        for i in range(300):
            assert store.sent_today() == len(ids)
            assert store.negotiation(nid)["sku"] == f"SKU-{worker % len(ids)}"
            assert len(store.negotiations()) == len(ids)
            assert store.paused is False
            if i % 30 == 0:
                store.update_negotiation(nid, note=f"note {i}")

    with ThreadPoolExecutor(max_workers=16) as pool:
        for done in [pool.submit(request, w) for w in range(16)]:
            done.result()


def test_parallel_inserts_return_their_own_id(tmp_path):
    store = Store(tmp_path / "t.db")

    def create(i: int) -> tuple:
        n = store.create_negotiation(f"SKU-{i}", "S1", "a@b.example", {})
        return n["sku"], n["tag"], n["id"]

    with ThreadPoolExecutor(max_workers=16) as pool:
        made = list(pool.map(create, range(200)))
    assert [m[0] for m in made] == [f"SKU-{i}" for i in range(200)]
    assert all(tag == f"NEG-{nid:04d}" for _, tag, nid in made)
    assert len({nid for _, _, nid in made}) == 200
