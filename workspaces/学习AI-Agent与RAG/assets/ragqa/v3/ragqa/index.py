"""把语料切成块、向量化，按余弦相似度检索。"""

from pathlib import Path

from ragqa.tokenize import tokenize
from ragqa.embed import embed, cosine

MAX_CHARS = 200   # 块长上限：太大答案被稀释，太小上下文被截断
OVERLAP = 40      # 重叠：防止一句话被拦腰截断，典型值 10%~20%


def split_chunks(text: str, max_chars: int = MAX_CHARS, overlap: int = OVERLAP) -> list[str]:
    """先按段落切；段落超过 max_chars 再硬切，相邻块重叠 overlap 字。"""
    paras = [p.strip() for p in text.split("\n") if p.strip()]
    chunks: list[str] = []
    for para in paras:
        if len(para) <= max_chars:
            chunks.append(para)
            continue
        start = 0
        while start < len(para):
            end = min(start + max_chars, len(para))
            chunks.append(para[start:end])
            if end >= len(para):
                break
            start = end - overlap
    return chunks


class Index:
    """内存索引：chunks 与 vecs 按下标对齐。"""

    def __init__(self, docs_dir: str):
        self.docs_dir = Path(docs_dir)
        self.chunks: list[dict] = []
        self.vecs: list[list[float]] = []

    def build(self) -> int:
        """读目录下全部 .md，切块、向量化。返回块数。"""
        self.chunks, self.vecs = [], []
        for path in sorted(self.docs_dir.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            title = text.split("\n", 1)[0].lstrip("# ").strip()
            body = text.split("\n", 1)[1] if "\n" in text else ""
            for i, chunk in enumerate(split_chunks(body)):
                self.chunks.append(
                    {"id": f"{path.stem}#{i:03d}", "doc": title, "text": chunk}
                )
                self.vecs.append(embed(tokenize(chunk)))
        return len(self.chunks)

    def search(self, query: str, k: int = 5) -> list[dict]:
        """余弦相似度 top-k。返回 [{score, id, doc, text}]，score 已四舍五入。"""
        q = embed(tokenize(query))
        scored = sorted(
            ((cosine(q, v), i) for i, v in enumerate(self.vecs)),
            key=lambda t: t[0],
            reverse=True,
        )
        return [{"score": round(s, 4), **self.chunks[i]} for s, i in scored[:k]]
