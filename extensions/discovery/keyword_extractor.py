"""Manual keyword extraction for discovery review flow."""
from __future__ import annotations

import re
from collections import Counter


_CJK_TOKEN_RE = re.compile(r"[\u4e00-\u9fff]{2,12}")
_ASCII_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9+#._-]{1,31}")

_STOP_WORDS = {
    "支持",
    "提供",
    "赠送",
    "自动",
    "发货",
    "网盘",
    "链接",
    "教程",
    "使用",
    "可以",
    "需要",
    "安装",
    "版本",
    "合集",
    "资源",
    "软件",
    "资料",
    "商品",
    "卖家",
    "title",
    "description",
    "summary",
    "seller",
    "detail",
}


class DiscoveryKeywordExtractor:
    def extract(self, *, title: str | None, description: str | None, limit: int) -> list[str]:
        text = "\n".join(part.strip() for part in [title or "", description or ""] if str(part or "").strip())
        return self.extract_from_text(text=text, limit=limit)

    def extract_from_text(self, *, text: str, limit: int) -> list[str]:
        normalized = " ".join(str(text or "").split())
        if not normalized:
            return []

        counter: Counter[str] = Counter()
        for token in _CJK_TOKEN_RE.findall(normalized):
            keyword = token.strip()
            if keyword and keyword not in _STOP_WORDS:
                counter[keyword] += 3 if keyword in normalized[:80] else 1

        for token in _ASCII_TOKEN_RE.findall(normalized):
            keyword = token.strip()
            lowered = keyword.lower()
            if len(lowered) >= 2 and lowered not in _STOP_WORDS:
                counter[keyword] += 5 if keyword in normalized[:80] else 2

        ordered = [
            keyword
            for keyword, _ in counter.most_common()
            if keyword not in _STOP_WORDS and len(keyword.strip()) >= 2
        ]
        unique: list[str] = []
        seen: set[str] = set()
        for keyword in ordered:
            normalized_keyword = keyword.lower()
            if normalized_keyword in seen:
                continue
            seen.add(normalized_keyword)
            unique.append(keyword)
            if len(unique) >= limit:
                break
        return unique
