"""Hybrid retrieval over Qdrant: dense (bge-small) + sparse (BM25), fused with RRF,
then reranked by a cross-encoder. All models are ONNX via fastembed (no PyTorch)."""

from __future__ import annotations

import hashlib
import json
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, field
from functools import cached_property, lru_cache

from fastembed import SparseTextEmbedding, TextEmbedding
from fastembed.rerank.cross_encoder import TextCrossEncoder
from qdrant_client import QdrantClient, models

from aiact.config import Settings, get_settings
from aiact.ingest.parse import Chunk
from aiact.retrieval.query import Reference, heading_words

DENSE, SPARSE = "dense", "bm25"


@dataclass
class Passage:
    id: str
    citation: str
    ref: str
    source: str
    doc_type: str
    title: str
    text: str
    amends: list[str]
    point: str = ""
    references: list[str] = field(default_factory=list)  # provisions the chunk holds
    section: str = ""  # annex section ("A" in Annex I Section A)
    score: float = 0.0
    rerank_score: float | None = None
    relevant: bool | None = None

    @classmethod
    def from_point(cls, point) -> Passage:
        p = point.payload
        return cls(id=p["id"], citation=p["citation"], ref=p["ref"], source=p["source"],
                   point=p.get("point", ""), references=p.get("references", []),
                   section=p.get("section", ""),
                   doc_type=p["doc_type"], title=p.get("title", ""), text=p["text"],
                   amends=p.get("amends", []), score=float(getattr(point, "score", 0.0) or 0.0))

    def to_dict(self) -> dict:
        return self.__dict__.copy()


class Store:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self._lock = threading.Lock()  # embedded Qdrant is not thread-safe
        self._heading_version = None
        self._headings = []

    # -- models (lazy: the API process loads them once) --------------------------------
    @cached_property
    def client(self) -> QdrantClient:
        if self.s.qdrant_url:
            return QdrantClient(url=self.s.qdrant_url, timeout=30)
        return QdrantClient(path=self.s.qdrant_path)

    @cached_property
    def dense(self) -> TextEmbedding:
        return TextEmbedding(self.s.dense_model, cache_dir=self.s.fastembed_cache)

    @cached_property
    def sparse(self) -> SparseTextEmbedding:
        return SparseTextEmbedding(self.s.sparse_model, cache_dir=self.s.fastembed_cache)

    @cached_property
    def reranker(self) -> TextCrossEncoder:
        return TextCrossEncoder(self.s.rerank_model, cache_dir=self.s.fastembed_cache)

    def count(self) -> int:
        with self._lock:
            return self.client.count(self.s.collection).count

    def warmup(self) -> None:
        self.search("warm up", k=1)
        if self.s.use_reranker:
            list(self.reranker.rerank("warm up", ["text"]))

    # -- indexing ----------------------------------------------------------------------
    def fingerprint(self, chunks: list[Chunk]) -> str:
        """Identity of an index: corpus content, chunk payloads and embedding models."""
        h = hashlib.sha256(f"{self.s.dense_model}|{self.s.sparse_model}".encode())
        for c in chunks:
            h.update(json.dumps([c.to_payload(), c.embed_text(), c.bm25_text()],
                                sort_keys=True).encode())
        return h.hexdigest()[:12]

    def is_current(self, fp: str, expected_count: int) -> bool:
        """The alias serves a complete build of this fingerprint."""
        live = self.live_collection()
        if not live or not (live == f"{self.s.collection}_{fp}"
                            or live.startswith(f"{self.s.collection}_{fp}_")):
            return False
        return self.client.count(live).count == expected_count

    def live_collection(self) -> str | None:
        """The physical collection the alias points to (None if there is no alias)."""
        for a in self.client.get_aliases().aliases:
            if a.alias_name == self.s.collection:
                return a.collection_name
        return None

    def build(self, chunks: list[Chunk], batch: int = 64) -> str:
        """Index into a new collection '<name>_<fingerprint>_<build id>', then switch the
        alias '<name>' to it in one step: readers never see a half-built index, and a
        failed build leaves the previous one serving (its own partial collection is
        removed). The build never touches the collection the alias serves until the
        switch; afterwards only that superseded collection is deleted."""
        fp = self.fingerprint(chunks)
        target = f"{self.s.collection}_{fp}_{uuid.uuid4().hex[:6]}"
        try:
            return self._build_into(target, chunks, batch)
        except BaseException:
            if target != self.live_collection() and self.client.collection_exists(target):
                self.client.delete_collection(target)
            raise

    def _build_into(self, target: str, chunks: list[Chunk], batch: int) -> str:
        t0 = time.perf_counter()
        dense = list(self.dense.embed([c.embed_text() for c in chunks], batch_size=batch))
        sparse = list(self.sparse.embed([c.bm25_text() for c in chunks], batch_size=batch))
        dim = len(dense[0])
        self.client.create_collection(
            target,
            vectors_config={DENSE: models.VectorParams(size=dim, distance=models.Distance.COSINE)},
            sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )
        for name in ("source", "doc_type", "ref", "amends", "references"):
            self.client.create_payload_index(target, name, "keyword")
        points = [
            models.PointStruct(
                id=i,
                vector={DENSE: d.tolist(),
                        SPARSE: models.SparseVector(indices=sp.indices.tolist(),
                                                    values=sp.values.tolist())},
                payload=c.to_payload(),
            )
            for i, (c, d, sp) in enumerate(zip(chunks, dense, sparse, strict=True))
        ]
        self.client.upload_points(target, points, batch_size=256, wait=True)
        if self.client.count(target).count != len(points):
            raise RuntimeError(f"index build incomplete: {target}")
        old = self.live_collection()
        ops: list = []
        if old:
            ops.append(models.DeleteAliasOperation(
                delete_alias=models.DeleteAlias(alias_name=self.s.collection)))
        elif self.client.collection_exists(self.s.collection):
            # pre-alias layout: a real collection holds the name; it must go first
            self.client.delete_collection(self.s.collection)
        ops.append(models.CreateAliasOperation(create_alias=models.CreateAlias(
            collection_name=target, alias_name=self.s.collection)))
        self.client.update_collection_aliases(change_aliases_operations=ops)
        if old and old != target:  # only the version this build superseded
            self.client.delete_collection(old)
        print(f"indexed {len(points)} chunks (dim={dim}) into {target} "
              f"in {time.perf_counter() - t0:.1f}s")
        return target

    # -- search ------------------------------------------------------------------------
    def search(self, query: str, k: int | None = None, mode: str = "hybrid",
               flt: models.Filter | None = None) -> list[Passage]:
        """mode: 'hybrid' (RRF of dense+bm25), 'dense' or 'sparse'."""
        k = k or self.s.retrieve_k
        if mode != "sparse":
            qd = next(iter(self.dense.query_embed(query))).tolist()
        if mode != "dense":
            qs = next(iter(self.sparse.query_embed(query)))
            sv = models.SparseVector(indices=qs.indices.tolist(), values=qs.values.tolist())
        with self._lock:
            if mode == "dense":
                res = self.client.query_points(self.s.collection, query=qd, using=DENSE,
                                               limit=k, query_filter=flt)
            elif mode == "sparse":
                res = self.client.query_points(self.s.collection, query=sv, using=SPARSE,
                                               limit=k, query_filter=flt)
            else:
                res = self.client.query_points(
                    self.s.collection,
                    prefetch=[
                        models.Prefetch(query=qd, using=DENSE, limit=k * 2, filter=flt),
                        models.Prefetch(query=sv, using=SPARSE, limit=k * 2, filter=flt),
                    ],
                    query=models.FusionQuery(fusion=models.Fusion.RRF),
                    limit=k,
                )
        return [Passage.from_point(p) for p in res.points]

    def rerank(self, query: str, passages: list[Passage], k: int | None = None) -> list[Passage]:
        k = k or self.s.rerank_k
        if not passages:
            return []
        docs = [f"{p.citation} {p.title}\n{p.text}" for p in passages]  # header helps
        scores = list(self.reranker.rerank(query, docs))
        for p, s in zip(passages, scores, strict=True):
            p.rerank_score = float(s)
        return sorted(passages, key=lambda p: p.rerank_score, reverse=True)[:k]

    def amendments_for(self, refs: list[str]) -> list[Passage]:
        """Omnibus amendment chunks that change any of the given AI Act provisions."""
        if not refs:
            return []
        flt = models.Filter(must=[
            models.FieldCondition(key="doc_type", match=models.MatchValue(value="amendment")),
            models.FieldCondition(key="amends", match=models.MatchAny(any=list(refs))),
        ])
        with self._lock:
            points, _ = self.client.scroll(self.s.collection, scroll_filter=flt, limit=200)
        return [Passage.from_point(p) for p in points]

    def by_refs(self, refs: list[str], limit: int = 6) -> list[Passage]:
        """Exact lookup of AI Act provisions named in a query ("Article 6", "Annex III")."""
        if not refs:
            return []
        flt = models.Filter(must=[
            models.FieldCondition(key="source", match=models.MatchValue(value="ai_act")),
            models.FieldCondition(key="ref", match=models.MatchAny(any=list(refs))),
        ])
        with self._lock:
            points, _ = self.client.scroll(self.s.collection, scroll_filter=flt, limit=limit)
        return [Passage.from_point(p) for p in points]

    def provision_chunks(self, source: str, provision: str, limit: int = 24) -> list[Passage]:
        """Every chunk holding a provision ("Article 5(1)", "Annex III", "Article 1(40)"),
        in document order. A sub-division the chunks do not resolve falls back to its
        parent ("Article 113(c)(i)" -> "Article 113(c)")."""
        key = provision
        while True:
            flt = models.Filter(must=[
                models.FieldCondition(key="source", match=models.MatchValue(value=source)),
                models.FieldCondition(key="references", match=models.MatchValue(value=key)),
            ])
            points, offset = [], None
            with self._lock:
                while True:  # every chunk: a caller may filter (annex section) afterwards
                    page, offset = self.client.scroll(self.s.collection, scroll_filter=flt,
                                                      limit=limit, offset=offset)
                    points += page
                    if offset is None:
                        break
            if points or "(" not in key:
                break
            key = key[:key.rindex("(")].strip()
        found = [Passage.from_point(p) for p in points]
        return sorted(found, key=_document_order)

    def lookup_reference(self, ref: Reference, question: str, limit: int) -> list[Passage]:
        """Use exact provision keys; rank within the source for regulation-only references."""
        source = models.FieldCondition(key="source", match=models.MatchValue(value=ref.source))
        if not ref.provision:
            return self.search(question, k=limit, flt=models.Filter(must=[source]))
        match = models.MatchValue(value=ref.provision)
        flt = models.Filter(must=[source], should=[
            models.FieldCondition(key="references", match=match),
            models.FieldCondition(key="ref", match=match),
        ])
        with self._lock:
            points, _ = self.client.scroll(self.s.collection, scroll_filter=flt, limit=limit)
        return [Passage.from_point(p) for p in points]

    def _heading_catalog(self, collection: str) -> list:
        """Cache heading words and point IDs for the physical index behind the alias."""
        if self._heading_version != collection:
            flt = models.Filter(must=[
                models.FieldCondition(key="doc_type", match=models.MatchAny(any=["article", "annex"])),
                models.FieldCondition(key="part", match=models.MatchValue(value=0)),
            ])
            headings, offset = [], None
            while True:
                points, offset = self.client.scroll(
                    collection, scroll_filter=flt, offset=offset, limit=256,
                    with_payload=["title", "chapter", "ref", "source"],
                )
                for p in points:
                    section = p.payload.get("chapter", "").rpartition(" / ")[2]
                    section = section if section.startswith("Section ") else ""
                    headings.append((p.id, p.payload["source"], p.payload["ref"],
                                     heading_words(p.payload["title"]), heading_words(section)))
                if offset is None:
                    break
            self._headings, self._heading_version = headings, collection
        return self._headings

    def match_headings(self, question: str, limit: int = 3) -> list[Passage]:
        """Rank lexical title/section matches without requiring another embedding."""
        words = heading_words(question)
        if not words:
            return []
        with self._lock:
            collection = self.live_collection() or self.s.collection
            headings = self._heading_catalog(collection)
            frequency = Counter(word for _, _, _, title, _ in headings for word in title)
            scores = {}
            for id_, source, ref, title, section in headings:
                title_hits, section_hits = words & title, words & section
                title_match = len(title_hits) >= 2 or bool(title_hits and title <= words)
                section_match = len(section_hits) >= 2
                if not (title_match or section_match):
                    continue
                score = sum(1 / frequency[word] ** 0.5 for word in sorted(title_hits))
                score += 0.25 * len(section_hits)
                key = (source, ref)
                if key not in scores or score > scores[key][0]:
                    scores[key] = (score, id_)
            ids = [id_ for _, id_ in sorted(scores.values(), reverse=True)[:limit]]
            if not ids:
                return []
            points = self.client.retrieve(collection, ids=ids)
        found = {p.id: Passage.from_point(p) for p in points}
        return [found[id_] for id_ in ids if id_ in found]

    def article_text(self, citation: str) -> str | None:
        """The whole provision ('AI Act Article 5'), its chunks joined in order. A quote's
        meaning can depend on a lead-in that sits in the previous chunk (Art. 5(1)(h):
        '...unless ... the following objectives:' then '(iii) ...')."""
        with self._lock:
            collection = self.live_collection() or self.s.collection
            flt = models.Filter(must=[models.FieldCondition(
                key="citation", match=models.MatchValue(value=citation))])
            points, _ = self.client.scroll(collection, scroll_filter=flt, limit=200)
        return "\n".join(p.payload["text"] for p in sorted(points, key=lambda p: p.payload["part"])) or None


def _document_order(p: Passage) -> tuple:
    """Annex points by section and number, then chunk part ("ai_act:article-5:3" -> 3)."""
    part = p.id.rpartition(":")[2]
    point = int(p.point) if p.point.isdecimal() else 0
    return (p.source, p.ref, p.section, point, int(part) if part.isdecimal() else 0)


@lru_cache
def get_store() -> Store:
    return Store()
