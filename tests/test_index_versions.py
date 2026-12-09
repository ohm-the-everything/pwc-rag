"""Exercise the actual alias switch with an embedded Qdrant and fixed test vectors."""

from types import SimpleNamespace

import numpy as np

from aiact.config import base_settings
from aiact.ingest.parse import Chunk
from aiact.retrieval.store import Store


def test_rebuild_keeps_serving_and_cleans_up(tmp_path):
    s = base_settings().model_copy(update={"qdrant_url": None, "qdrant_path": str(tmp_path / "q")})
    chunks = [Chunk(f"ai_act:article-{i}:0", "ai_act", "article", f"Article {i}", "", f"Rule {i}")
              for i in range(1, 6)]
    store = Store(s)
    store.dense = SimpleNamespace(embed=lambda texts, batch_size: [np.ones(2)] * len(texts))
    sparse = SimpleNamespace(indices=np.array([0]), values=np.array([1.0]))
    store.sparse = SimpleNamespace(embed=lambda texts, batch_size: [sparse] * len(texts))
    first = store.build(chunks)
    fp = store.fingerprint(chunks)
    assert store.is_current(fp, len(chunks)) and store.count() == 5

    assert store.article_text(chunks[-1].citation)
    store.client.delete(first, points_selector=[4], wait=True)
    assert not store.is_current(fp, len(chunks))

    second = store.build(chunks)  # same content: a new version, the first is retired
    names = {c.name for c in store.client.get_collections().collections}
    assert second != first and store.live_collection() == second and names == {second}

    store.client.create_collection(f"{s.collection}_{fp}_other", vectors_config={})
    store.build(chunks[:4])
    names = {c.name for c in store.client.get_collections().collections}
    assert f"{s.collection}_{fp}_other" in names and second not in names
    assert not store.is_current(fp, len(chunks)) and store.count() == 4
    assert store.article_text(chunks[-1].citation) is None
