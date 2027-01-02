"""把中文文本切成词元：汉字取单字和相邻二元组，英文单词整体算一个词。

为什么不引入 jieba：最小 RAG 只需要「稳定」的切词，词典分词省下的精度
在这里不值得一个 60MB 的依赖。真实系统里这一步交给 bge/m3e 的 tokenizer。
"""

import re

ASCII = re.compile(r"[A-Za-z0-9_]+")          # 英文单词 / 数字串
CJK = re.compile(r"[\u4e00-\u9fff]+")         # 连续汉字段


def tokenize(text: str, bigrams: bool = True) -> list[str]:
    """返回词元列表。

    bigrams=False 时只取单字（后面做「关键词检索」一路时用）；
    汉字二元组相当于弱化版的 n-gram，让相邻字的组合也能参与匹配。
    """
    tokens: list[str] = []
    for piece in re.split(r"[^\w\u4e00-\u9fff]+", text):
        if not piece:
            continue
        if ASCII.fullmatch(piece):
            tokens.append(piece.lower())
        elif CJK.fullmatch(piece):
            tokens.extend(list(piece))
            if bigrams:
                tokens.extend(piece[i:i + 2] for i in range(len(piece) - 1))
        else:
            # 中英混合（如 "GraphRAG系统"）：拆成英文段和汉字段各自处理
            for sub in re.findall(r"[A-Za-z0-9_]+|[\u4e00-\u9fff]+", piece):
                tokens.extend(tokenize(sub, bigrams))
    return tokens
