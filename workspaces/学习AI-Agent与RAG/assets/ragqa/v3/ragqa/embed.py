"""词袋向量 + 确定性特征哈希：不联网、零依赖的「假嵌入」。

真实系统用 bge-m3 / text-embedding-3 把文本映射成高维语义向量；
这里用「词出现次数散列到 256 维」模拟同一条流水线：文本 -> 向量 -> 余弦相似度。
两个写死的原因：
1. Python 内置 hash() 带随机盐，同一串两次启动哈希值不同，必须用 hashlib；
2. 哈希有碰撞（不同词落到同一维），维数越大越少撞——真实 embedding 同理，
   维度是内存和精度的折中。
"""

import hashlib

DIM = 256


def _h(token: str) -> int:
    """token -> 稳定整数：取 md5 前 8 字节，跨进程、跨机器一致。"""
    return int.from_bytes(hashlib.md5(token.encode("utf-8")).digest()[:8], "big")


def embed(tokens: list[str]) -> list[float]:
    """词袋计数后散列到 DIM 维，再做 L2 归一化。

    归一化之后，余弦相似度 = 两个向量的点积，检索时能少一次除法。
    """
    vec = [0.0] * DIM
    for tok in tokens:
        vec[_h(tok) % DIM] += 1.0
    norm = sum(v * v for v in vec) ** 0.5
    return [v / norm for v in vec] if norm else vec


def cosine(a: list[float], b: list[float]) -> float:
    """归一化向量的余弦相似度（即点积）。空向量安全，返回 0。"""
    return sum(x * y for x, y in zip(a, b))
