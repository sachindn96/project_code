from abc import ABC, abstractmethod
from collections import Counter
import math
from pathlib import Path
import re
from pydantic import BaseModel

from app.agents.scanner import IGNORED_DIRS
from app.context.chunker import CodeChunk, chunk_file


class RetrievedContext(BaseModel):
    chunk: CodeChunk
    score: float
    sources: list[str]  # e.g. ["bm25", "vector"]
    untrusted: bool = True


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9_]+", text.lower())


class VectorStore(ABC):
    """Replaceable vector store abstraction (ChromaDB, Qdrant, FAISS, LanceDB)."""

    @abstractmethod
    def add_chunks(self, chunks: list[CodeChunk]) -> None: ...

    @abstractmethod
    def search(self, query: str, top_k: int = 10) -> list[tuple[str, float]]: ...


class InMemoryVectorStore(VectorStore):
    """Zero-dependency TF-cosine vector store for local/testing use."""

    def __init__(self) -> None:
        self._vectors: dict[str, Counter[str]] = {}

    def add_chunks(self, chunks: list[CodeChunk]) -> None:
        for chunk in chunks:
            self._vectors[chunk.chunk_id] = Counter(_tokenize(chunk.content))

    def search(self, query: str, top_k: int = 10) -> list[tuple[str, float]]:
        q_vec = Counter(_tokenize(query))
        if not q_vec:
            return []
        q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
        scored: list[tuple[str, float]] = []
        for cid, d_vec in self._vectors.items():
            dot = sum(q_vec[t] * d_vec[t] for t in q_vec if t in d_vec)
            if dot == 0:
                continue
            d_norm = math.sqrt(sum(v * v for v in d_vec.values()))
            scored.append((cid, dot / (q_norm * d_norm)))
        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]


class BM25Index:
    """Lightweight BM25 keyword index."""

    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self._docs: dict[str, list[str]] = {}
        self._df: Counter[str] = Counter()
        self._avg_len: float = 0.0

    def add_chunks(self, chunks: list[CodeChunk]) -> None:
        for chunk in chunks:
            tokens = _tokenize(chunk.content)
            self._docs[chunk.chunk_id] = tokens
            for t in set(tokens):
                self._df[t] += 1
        total_len = sum(len(t) for t in self._docs.values())
        self._avg_len = total_len / max(len(self._docs), 1)

    def search(self, query: str, top_k: int = 10) -> list[tuple[str, float]]:
        q_tokens = _tokenize(query)
        n = len(self._docs)
        if not q_tokens or n == 0:
            return []
        scores: list[tuple[str, float]] = []
        for cid, doc_tokens in self._docs.items():
            tf_map = Counter(doc_tokens)
            dl = len(doc_tokens)
            score = 0.0
            for t in q_tokens:
                if t not in tf_map:
                    continue
                df = self._df[t]
                idf = math.log((n - df + 0.5) / (df + 0.5) + 1.0)
                tf = tf_map[t]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / self._avg_len))
                score += idf * (tf * (self.k1 + 1.0)) / denom
            if score > 0:
                scores.append((cid, score))
        scores.sort(key=lambda x: x[1], reverse=True)
        return scores[:top_k]


class HybridRetriever:
    """Combines BM25 + VectorStore with Reciprocal Rank Fusion (RRF)."""

    def __init__(self, vector_store: VectorStore | None = None) -> None:
        self.vector_store = vector_store or InMemoryVectorStore()
        self.bm25 = BM25Index()
        self._chunks: dict[str, CodeChunk] = {}

    def index_directory(self, root: Path) -> int:
        all_chunks: list[CodeChunk] = []
        for path in root.rglob("*"):
            if any(part in IGNORED_DIRS for part in path.parts):
                continue
            if path.is_file():
                all_chunks.extend(chunk_file(root, path))
        for c in all_chunks:
            self._chunks[c.chunk_id] = c
        self.bm25.add_chunks(all_chunks)
        self.vector_store.add_chunks(all_chunks)
        return len(all_chunks)

    def retrieve(self, query: str, top_k: int = 8) -> list[RetrievedContext]:
        bm25_hits = self.bm25.search(query, top_k=top_k * 2)
        vec_hits = self.vector_store.search(query, top_k=top_k * 2)

        rrf_scores: dict[str, float] = {}
        hit_sources: dict[str, set[str]] = {}
        k = 60.0

        for rank, (cid, _) in enumerate(bm25_hits, start=1):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k + rank)
            hit_sources.setdefault(cid, set()).add("bm25")

        for rank, (cid, _) in enumerate(vec_hits, start=1):
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + 1.0 / (k + rank)
            hit_sources.setdefault(cid, set()).add("vector")

        ranked = sorted(rrf_scores.items(), key=lambda x: x[1], reverse=True)[:top_k]
        return [
            RetrievedContext(
                chunk=self._chunks[cid],
                score=round(score, 6),
                sources=sorted(hit_sources[cid]),
            )
            for cid, score in ranked
            if cid in self._chunks
        ]


retrievers: dict[int, HybridRetriever] = {}
