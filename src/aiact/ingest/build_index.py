"""Build the Qdrant index from data/raw: `python -m aiact.ingest.build_index [--if-missing]`."""

import argparse
from collections import Counter

from aiact.config import get_settings
from aiact.ingest.parse import load_corpus
from aiact.retrieval.store import Store


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--if-missing", action="store_true",
                    help="skip when the collection already holds the full corpus")
    args = ap.parse_args()

    s = get_settings()
    chunks = load_corpus(s.raw_dir)
    print("chunks:", dict(Counter(f"{c.source}/{c.doc_type}" for c in chunks)))
    store = Store(s)
    if args.if_missing and store.client.collection_exists(s.collection):
        n = store.client.count(s.collection).count
        if n == len(chunks):
            print(f"collection '{s.collection}' already has {n} chunks, skipping")
            return
    store.build(chunks)


if __name__ == "__main__":
    main()
