"""Documents to encrypt: a sample of PG-19 books, downloaded once and saved locally.

Run once from the repo root:  uv run python -m mas_project.dataset
The simulation only calls load_documents(), which works offline.
"""
import json
from dataclasses import dataclass
from pathlib import Path

DATASET = "emozilla/pg19"  # Parquet copy; deepmind/pg19 needs a loading script that datasets >= 4 can't run
SPLIT = "test"             # 100 books, more than enough
DEFAULT_PATH = Path(__file__).parents[2] / "data" / "documents.jsonl"  # repo/data, wherever you run from


@dataclass
class Document:
    id: int
    title: str
    part: int   # a long book is cut into several parts
    text: str

    @property
    def size_kb(self) -> float:
        return len(self.text.encode("utf-8")) / 1024

def split_into_chunks(text: str, max_kb: int) -> list[str]:
    """Cut text into pieces of at most max_kb (UTF-8 bytes), preferring line breaks. Joining them gives back text."""
    data, limit = text.encode("utf-8"), max_kb * 1024
    chunks, start = [], 0
    while start < len(data):
        end = start + limit
        if end < len(data):
            end = data.rfind(b"\n", start, end) + 1 or end  # cut after the last line break; none -> hard cut
            while (data[end] & 0xC0) == 0x80:  # never cut inside a multi-byte character
                end -= 1
        chunks.append(data[start:end].decode("utf-8"))
        start = end
    return chunks

def prepare(out_path: Path = DEFAULT_PATH, max_books: int = 50, max_chunk_kb: int = 800) -> int:
    """Download max_books books, cut them into chunks, save one JSON line per chunk. Returns the chunk count."""
    from datasets import load_dataset  # only here: the simulation itself never needs `datasets`

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(".tmp")  # a failed download must not replace the good file with half a file
    count = 0
    with tmp_path.open("w", encoding="utf-8") as f:
        for book in load_dataset(DATASET, split=SPLIT, streaming=True).take(max_books):
            for part, chunk in enumerate(split_into_chunks(book["text"], max_chunk_kb), start=1):
                row = {"id": count, "title": book["short_book_title"], "part": part, "text": chunk}
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                count += 1
    tmp_path.replace(out_path)
    return count

def load_documents(path: Path = DEFAULT_PATH) -> list[Document]:
    """Read the saved chunks. Fails with a clear message if prepare() was never run."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"{path} not found. Create it once with: uv run python -m mas_project.dataset")
    with path.open(encoding="utf-8") as f:
        return [Document(**json.loads(line)) for line in f if line.strip()]


if __name__ == "__main__":
    n = prepare()
    sizes = [d.size_kb for d in load_documents()]
    print(f"Saved {n} chunks to {DEFAULT_PATH} ({DEFAULT_PATH.stat().st_size / 1e6:.1f} MB), "
          f"chunk sizes {min(sizes):.0f}-{max(sizes):.0f} KB")