"""ملفات الواجهة الثابتة (/assets): مضغوطة مسبقًا ومحفوظة في المتصفح سنة.

أسماء ملفات البناء فيها بصمتها (Stats-3f2a9c.js)، فلا يتغيّر ملف باسمه أبدًا: Cache-Control «immutable» يمنع حتى سؤال
الخادم عنه. والبناء يكتب بجانب كل ملف نسخة ‎.gz (vite.config.ts)، تُرسل لمن يقبل gzip دون ضغط عند كل طلب: نسخة
الجهاز والشبكة المحلية ليس أمامها Caddy يضغط، وهاتف على 3G يوفّر ثلثي الحجم.
"""

from __future__ import annotations

import os

from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles

IMMUTABLE = "public, max-age=31536000, immutable"


class Assets(StaticFiles):
    async def get_response(self, path: str, scope):
        accept = dict(scope.get("headers") or []).get(b"accept-encoding", b"")
        if b"gzip" in accept and not path.endswith(".gz"):
            full, st = self.lookup_path(path + ".gz")
            orig, ost = self.lookup_path(path)
            if st is not None and ost is not None and full and os.path.isfile(full):
                import mimetypes

                media = mimetypes.guess_type(path)[0] or "application/octet-stream"
                r = FileResponse(full, media_type=media, stat_result=st,
                                 headers={"content-encoding": "gzip", "vary": "Accept-Encoding", "cache-control": IMMUTABLE})
                return r
        r = await super().get_response(path, scope)
        if r.status_code == 200:
            r.headers["cache-control"] = IMMUTABLE
            r.headers["vary"] = "Accept-Encoding"
        return r
