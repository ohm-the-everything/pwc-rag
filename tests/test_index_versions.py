"""Index versioning: rebuilds never delete the live collection before the alias switch,
and only the superseded version is removed. Uses a temporary embedded Qdrant and the
cached ONNX models (skipped when they are not downloaded)."""

from pathlib import Path

import pytest

from aiact.config import base_settings
from aiact.ingest.parse import load_corpus
from aiact.retrieval.store import Store

MODELS = Path(base_settings().fastembed_cache)
pytestmark = pytest.mark.skipif(not any(MODELS.glob("*")), reason="ONNX models not cached")


def test_rebuild_keeps_serving_and_cleans_up(tmp_path):
    s = base_settings().model_copy(update={"qdrant_url": None, "qdrant_path": str(tmp_path / "q")})
    chunks = load_corpus(s.raw_dir)[:5]
    store = Store(s)
    first = store.build(chunks)
    fp = store.fingerprint(chunks)
    assert store.is_current(fp) and store.count() == 5

    second = store.build(chunks)  # same content: a new version, the first is retired
    names = {c.name for c in store.client.get_collections().collections}
    assert second != first and store.live_collection() == second and names == {second}

    other = store.client.create_collection  # another builder's staging collection survives
    other(f"{s.collection}_{fp}_other", vectors_config={})
    store.build(chunks[:4])
    names = {c.name for c in store.client.get_collections().collections}
    assert f"{s.collection}_{fp}_other" in names and second not in names
    assert not store.is_current(fp) and store.count() == 4
