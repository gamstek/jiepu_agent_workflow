from pathlib import Path
import json

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer


BASE_DIR = Path(__file__).resolve().parent
VECTOR_DB_DIR = BASE_DIR / "vector_db"

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


class Retriever:

    def __init__(self):

        self.model = SentenceTransformer(MODEL_NAME)

        self.index = faiss.read_index(
            str(VECTOR_DB_DIR / "index.faiss")
        )

        with open(
            VECTOR_DB_DIR / "metadata.json",
            "r",
            encoding="utf-8"
        ) as f:
            self.metadata = json.load(f)

    def search(self, query, top_k=5):

        query_embedding = self.model.encode(
            [query],
            normalize_embeddings=True
        )

        query_embedding = np.array(
            query_embedding,
            dtype="float32"
        )

        scores, indices = self.index.search(
            query_embedding,
            top_k
        )

        results = []

        for score, idx in zip(scores[0], indices[0]):

            if idx == -1:
                continue

            item = self.metadata[idx].copy()

            item["score"] = float(score)

            results.append(item)

        return results


if __name__ == "__main__":

    retriever = Retriever()

    while True:

        query = input("\nQuestion: ")

        if query.lower() in ["exit", "quit"]:
            break

        results = retriever.search(
            query,
            top_k=5
        )

        for i, result in enumerate(results, 1):

            print("\n" + "=" * 80)

            print(f"Result {i}")
            print(f"Score: {result['score']:.4f}")
            print(f"Source: {result['source']}")
            print(f"Page: {result['page']}")

            print("-" * 80)

            print(result["text"])