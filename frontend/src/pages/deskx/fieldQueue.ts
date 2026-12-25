// طابور «التقط من الميدان»: اللقطة تُحفظ على الهاتف (IndexedDB) قبل الرفع، وتُرفع حين يعود الاتصال.
// رقم اللقطة (client_id) يمنع رفعها مرتين إن انقطع الاتصال بعد أن وصلت.

export type FieldItem = {
  id: string; name: string; type: string; blob: Blob; sha: string; captured_at: string;
  target: { claim_id?: number; case_id?: number; label: string };
  loc: { lat: number; lon: number; accuracy: number } | null; note: string; tries: number; error?: string;
  upload_id?: string; sent?: number;  // الرفع على قطع: رقمه وما وصل منه (يُستأنف بعد انقطاع أو إعادة فتح الهاتف)
};

export interface Store {
  all(): Promise<FieldItem[]>;
  put(x: FieldItem): Promise<void>;
  remove(id: string): Promise<void>;
}

/** بصمة SHA-256 بالأرقام الست عشرية، محسوبة على الجهاز. */
export async function sha256Hex(buf: ArrayBuffer): Promise<string> {
  const h = await crypto.subtle.digest("SHA-256", buf);
  return Array.from(new Uint8Array(h)).map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function newId(): string {
  return (crypto as Crypto & { randomUUID?: () => string }).randomUUID?.() ?? `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

export function memoryStore(): Store {
  const m = new Map<string, FieldItem>();
  return {
    all: async () => [...m.values()],
    put: async (x) => { m.set(x.id, x); },
    remove: async (id) => { m.delete(id); },
  };
}

const DB = "marsad-field", OS = "queue";

export function idbStore(): Store {
  if (typeof indexedDB === "undefined") return memoryStore();
  const open = () => new Promise<IDBDatabase>((res, rej) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(OS, { keyPath: "id" });
    r.onsuccess = () => res(r.result);
    r.onerror = () => rej(r.error);
  });
  const tx = async <T,>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>) => {
    const db = await open();
    return new Promise<T>((res, rej) => {
      const t = db.transaction(OS, mode);
      const q = fn(t.objectStore(OS));
      q.onsuccess = () => res(q.result);
      q.onerror = () => rej(q.error);
    }).finally(() => db.close());
  };
  return {
    all: () => tx("readonly", (s) => s.getAll() as IDBRequest<FieldItem[]>),
    put: async (x) => { await tx("readwrite", (s) => s.put(x)); },
    remove: async (id) => { await tx("readwrite", (s) => s.delete(id)); },
  };
}

export type Uploader = (x: FieldItem) => Promise<{ sealed: boolean; duplicate: boolean }>;

/** يرفع ما في الطابور بالترتيب. ما يفشل لانقطاع الاتصال يبقى؛ ما يرفضه الخادم يبقى بسببه ليقرر الصحفي. */
export async function flush(store: Store, upload: Uploader): Promise<{ sent: number; left: number; sealed: number }> {
  let sent = 0, sealed = 0;
  for (const x of (await store.all()).sort((a, b) => a.captured_at.localeCompare(b.captured_at))) {
    try {
      const r = await upload(x);
      await store.remove(x.id);
      sent++;
      if (r.sealed) sealed++;
    } catch (e) {
      const status = (e as { status?: number }).status ?? 0;
      await store.put({ ...x, tries: x.tries + 1, error: status === 0 ? "" : (e as Error).message });
      if (status === 0) break;  // لا اتصال: لا فائدة من محاولة البقية الآن
    }
  }
  return { sent, left: (await store.all()).length, sealed };
}

export function formOf(x: FieldItem): FormData {
  const f = new FormData();
  f.append("file", x.blob, x.name);
  if (x.target.claim_id) f.append("claim_id", String(x.target.claim_id));
  if (x.target.case_id) f.append("case_id", String(x.target.case_id));
  f.append("device_sha", x.sha);
  f.append("captured_at", x.captured_at);
  f.append("client_id", x.id);
  if (x.note) f.append("note", x.note);
  if (x.loc) { f.append("lat", String(x.loc.lat)); f.append("lon", String(x.loc.lon)); f.append("accuracy", String(x.loc.accuracy)); }
  return f;
}


/** الملف الأكبر من هذا يُرفع على قطع من ميغابايت واحد (يُستأنف إن انقطع)؛ الأصغر دفعة واحدة. */
export const CHUNKED_ABOVE = 4 * 1024 * 1024;
export const CHUNK = 1024 * 1024;

type Http = {
  json: <T>(path: string, method: string, body?: unknown) => Promise<T>;
  put: (path: string, offset: number, chunk: Blob) => Promise<{ received: number }>;
  form: <T>(path: string, f: FormData) => Promise<T>;
};

/** رفع يُستأنف: يسأل الخادم «كم وصل؟» ثم يكمل من هناك. save يحفظ التقدّم في الطابور (فيستأنف بعد إعادة فتح الهاتف). */
export async function chunkedUpload(x: FieldItem, http: Http, save: (x: FieldItem) => Promise<void>, onProgress?: (sent: number, total: number) => void):
  Promise<{ sealed: boolean; duplicate: boolean }> {
  let id = x.upload_id;
  let at = 0;
  if (id) {
    try { at = (await http.json<{ received: number }>(`/api/field/upload/${id}`, "GET")).received; }
    catch (e) { if ((e as { status?: number }).status === 0) throw e; id = undefined; }  // انتهى رفع قديم: يبدأ من جديد
  }
  if (!id) {
    id = (await http.json<{ id: string }>("/api/field/upload", "POST", { size: x.blob.size, name: x.name })).id;
    at = 0;
    await save({ ...x, upload_id: id, sent: 0 });
  }
  while (at < x.blob.size) {
    const r = await http.put(`/api/field/upload/${id}`, at, x.blob.slice(at, at + CHUNK));
    at = r.received;
    onProgress?.(at, x.blob.size);
    await save({ ...x, upload_id: id, sent: at });
  }
  const f = formOf(x);
  f.delete("file");
  return http.form(`/api/field/upload/${id}/finish`, f);
}
