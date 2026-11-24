from pathlib import Path
import json

import fitz
import faiss
import numpy as np
from sentence_transformers import SentenceTransformer


BASE_DIR = Path(__file__).resolve().parent
DOCUMENTS_DIR = BASE_DIR / "documents"
VECTOR_DB_DIR = BASE_DIR / "vector_db"

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

CHUNK_SIZE = 1200
CHUNK_OVERLAP = 200


def read_pdf(pdf_path):
    doc = fitz.open(pdf_path)

    pages = []

    for page_num, page in enumerate(doc):
        text = page.get_text("text")

        if text.strip():
            pages.append(
                {
                    "page": page_num + 1,
                    "text": text
                }
            )

    return pages


def split_text(text, chunk_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    chunks = []

    start = 0

    while start < len(text):
        end = start + chunk_size

        chunk = text[start:end]

        chunks.append(chunk)

        start += chunk_size - overlap

    return chunks


def build_chunks():
    all_chunks = []

    pdf_files = list(DOCUMENTS_DIR.rglob("*.pdf"))

    print(f"Found {len(pdf_files)} PDF files.")

    for pdf_path in pdf_files:
        print(f"Processing: {pdf_path}")

        pages = read_pdf(pdf_path)

        for page_data in pages:
            chunks = split_text(page_data["text"])

            for i, chunk in enumerate(chunks):

                all_chunks.append(
                    {
                        "text": chunk,
                        "source": pdf_path.name,
                        "page": page_data["page"],
                        "chunk_id": i
                    }
                )

    return all_chunks


def main():

    VECTOR_DB_DIR.mkdir(parents=True, exist_ok=True)

    chunks = build_chunks()

    if not chunks:
        print("No chunks found.")
        return

    print(f"Total chunks: {len(chunks)}")

    model = SentenceTransformer(MODEL_NAME)

    texts = [item["text"] for item in chunks]

    embeddings = model.encode(
        texts,
        show_progress_bar=True,
        normalize_embeddings=True
    )

    embeddings = np.array(embeddings, dtype="float32")

    dimension = embeddings.shape[1]

    index = faiss.IndexFlatIP(dimension)

    index.add(embeddings)

    faiss.write_index(
        index,
        str(VECTOR_DB_DIR / "index.faiss")
    )

    with open(
        VECTOR_DB_DIR / "metadata.json",
        "w",
        encoding="utf-8"
    ) as f:

        json.dump(
            chunks,
            f,
            ensure_ascii=False,
            indent=2
        )

    print("Vector database created successfully.")


if __name__ == "__main__":
    main()