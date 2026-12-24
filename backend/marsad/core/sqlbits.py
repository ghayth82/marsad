"""أدوات SQL صغيرة مشتركة.

in_chunks: قائمة أرقام طويلة في شرط IN تُقسم قطعًا، فلا يُتجاوز حد المتغيرات في الاستعلام الواحد
(32766 في SQLite و65535 في PostgreSQL). والأفضل حين يمكن: استعلام فرعي بدل القائمة (select(...).where(...)).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

CHUNK = 5000


def in_chunks(values: Iterable, size: int = CHUNK) -> Iterator[list]:
    seq = sorted(values, key=repr) if isinstance(values, set) else list(values)
    for i in range(0, len(seq), size):
        yield seq[i:i + size]
