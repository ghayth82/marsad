// منطق الغلاف الذي لا يحتاج Tauri (يُختبر وحده: cargo test --lib لا يلزم، انظر اختبارات أسفل الملف):
// - مراحل البدء (logs/startup.json): الانتظار ما دام الخادم يتقدّم، لا قتله بعد 120 ثانية أثناء نسخة الأمان أو الترحيل.
// - منفذ ثابت للمتصفح وإضافة «أرسل إلى المرصد» (8080–8099، يُحفظ أول مرة).
// - الأسرار: كتابة ذرية مع نسخة ‎.bak، ولا توليد جديد فوق ملف تلف، وورقة الاسترداد لمجلد بيانات موجود.
// - التحديث من ملف: الإصدار النشط في updates/active.json، والرجوع.
// - «جهاز متواضع»: Meilisearch وPostgreSQL أخف.
// - عدّاد توقف الخادم الداخلي (logs/crashes.json).

use std::fs;
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant, SystemTime};

use serde_json::{json, Value};

pub fn read_json(p: &Path) -> Option<Value> {
    fs::read_to_string(p).ok().and_then(|s| serde_json::from_str(s.trim_start_matches('\u{feff}')).ok())
}

/// كتابة لا تترك ملفًا نصف مكتوب إن انقطعت الكهرباء: ملف مؤقت ثم إعادة تسمية.
pub fn write_atomic(p: &Path, bytes: &[u8]) -> std::io::Result<()> {
    let tmp = p.with_extension("tmp");
    fs::write(&tmp, bytes)?;
    fs::rename(&tmp, p)
}

// ---------- مراحل البدء ----------

pub struct Progress {
    pub phase: String,
    pub text: String,
    pub age: Duration,
}

pub fn startup_progress(logs: &Path) -> Option<Progress> {
    let p = logs.join("startup.json");
    let v = read_json(&p)?;
    let age = fs::metadata(&p).ok()?.modified().ok().and_then(|m| SystemTime::now().duration_since(m).ok()).unwrap_or_default();
    Some(Progress {
        phase: v["phase"].as_str().unwrap_or_default().to_string(),
        text: v["text"].as_str().unwrap_or_default().to_string(),
        age,
    })
}

pub const STALL: Duration = Duration::from_secs(180);
pub const MAX_START: Duration = Duration::from_secs(2 * 3600);

pub enum Wait {
    Ready,
    Exited,
    Stalled,
}

/// ينتظر جاهزية الخادم ما دامت عمليته حية ومراحل بدئه تتقدّم (آخر كتابة في startup.json قبل أقل من 3 دقائق).
/// دون أي تقدّم 3 دقائق متتالية: «توقف». الحد الأعلى ساعتان (نسخة أمان لقاعدة كبيرة على قرص HDD).
pub fn wait_ready(logs: &Path, healthy: &dyn Fn() -> bool, alive: &mut dyn FnMut() -> bool, report: &dyn Fn(&str)) -> Wait {
    let start = Instant::now();
    let mut last_text = String::new();
    let mut last_progress = Instant::now();
    loop {
        if healthy() {
            return Wait::Ready;
        }
        if !alive() {
            return Wait::Exited;
        }
        if let Some(p) = startup_progress(logs) {
            if p.age < STALL {
                last_progress = Instant::now();
                if !p.text.is_empty() && p.text != last_text && p.phase != "ready" {
                    report(&p.text);
                    last_text = p.text.clone();
                }
            }
        }
        if last_progress.elapsed() > STALL || start.elapsed() > MAX_START {
            return Wait::Stalled;
        }
        std::thread::sleep(Duration::from_millis(700));
    }
}

// ---------- المنفذ الثابت ----------

pub const PORT_FIRST: u16 = 8080;
pub const PORT_LAST: u16 = 8099;

/// المنفذ المحفوظ إن كان حرًا، وإلا أول منفذ حر في 8080–8099 (ويُحفظ)، وإلا None.
pub fn stable_port(config: &Path, is_free: &dyn Fn(u16) -> bool) -> Option<u16> {
    let f = config.join("port.json");
    let saved = read_json(&f).and_then(|v| v["port"].as_u64()).map(|p| p as u16);
    if let Some(p) = saved {
        if is_free(p) {
            return Some(p);
        }
    }
    let p = (PORT_FIRST..=PORT_LAST).find(|p| is_free(*p))?;
    let _ = write_atomic(&f, json!({ "port": p, "previous": saved }).to_string().as_bytes());
    Some(p)
}

// ---------- الأسرار ----------

pub const SHEET: &str = "استرداد-المرصد.txt";

pub enum Secrets {
    Found(Value),
    /// لا ملف أسرار ولا مجلد بيانات سابق: تثبيت جديد
    New,
    /// ملف الأسرار تالف (ونسخته الاحتياطية): لا نولّد غيره فوقه
    Corrupt(String),
    /// مجلد بيانات موجود دون أسراره (أُعيد تثبيت ويندوز): تلزم ورقة الاسترداد
    NeedSheet(PathBuf),
}

fn valid(v: &Value) -> bool {
    ["pg_password", "secret_key"].iter().all(|k| v[*k].as_str().map(|s| !s.is_empty()).unwrap_or(false))
}

/// «secret_key=…» سطرًا سطرًا (ورقة الاسترداد من «صحة النظام»).
pub fn parse_sheet(text: &str) -> Option<Value> {
    let mut v = json!({});
    for line in text.lines() {
        if let Some((k, val)) = line.trim().split_once('=') {
            let k = k.trim();
            if ["secret_key", "pg_password", "meili_key"].contains(&k) && !val.trim().is_empty() {
                v[k] = Value::String(val.trim().to_string());
            }
        }
    }
    if valid(&v) {
        Some(v)
    } else {
        None
    }
}

pub fn load_secrets(config: &Path, data_root: &Path) -> Secrets {
    let main = config.join("secrets.json");
    let bak = config.join("secrets.json.bak");
    for p in [&main, &bak] {
        if let Some(v) = read_json(p) {
            if valid(&v) {
                if p == &bak {
                    let _ = write_atomic(&main, serde_json::to_string_pretty(&v).unwrap().as_bytes());
                }
                return Secrets::Found(v);
            }
        }
    }
    if main.exists() {
        return Secrets::Corrupt(format!(
            "ملف مفاتيح هذا الجهاز تالف ({}). لم نولّد مفاتيح جديدة فوقه حتى لا تضيع بياناتك المشفّرة. \
             ضع ورقة الاسترداد باسم «{SHEET}» في مجلد البيانات ({}) ثم شغّل البرنامج.",
            main.display(),
            data_root.display()
        ));
    }
    if data_root.join("db").join("PG_VERSION").exists() {
        for d in [data_root, config] {
            let f = d.join(SHEET);
            if let Some(v) = fs::read_to_string(&f).ok().and_then(|t| parse_sheet(&t)) {
                let mut v = v;
                if v["meili_key"].as_str().unwrap_or_default().is_empty() {
                    v["meili_key"] = Value::String(String::new());
                }
                let _ = fs::rename(&f, f.with_file_name("استرداد-المرصد (استُعمل - انقله أو احذفه).txt"));
                return Secrets::Found(v);
            }
        }
        return Secrets::NeedSheet(data_root.to_path_buf());
    }
    Secrets::New
}

pub fn save_secrets(config: &Path, v: &Value) -> std::io::Result<()> {
    let body = serde_json::to_string_pretty(v).unwrap();
    write_atomic(&config.join("secrets.json"), body.as_bytes())?;
    write_atomic(&config.join("secrets.json.bak"), body.as_bytes())
}

// ---------- التحديث من ملف ----------

#[derive(Debug, Clone, PartialEq)]
pub struct Active {
    pub state: String,
    pub version: String,
    pub dir: String,
    pub previous_dir: String,
    pub previous_version: String,
    pub reason: String,
}

pub fn active(data_root: &Path) -> Option<Active> {
    let v = read_json(&data_root.join("updates").join("active.json"))?;
    let s = |k: &str| v[k].as_str().unwrap_or_default().to_string();
    Some(Active { state: s("state"), version: s("version"), dir: s("dir"), previous_dir: s("previous_dir"),
                  previous_version: s("previous_version"), reason: s("reason") })
}

pub fn set_state(data_root: &Path, state: &str, reason: &str) {
    let p = data_root.join("updates").join("active.json");
    if let Some(mut v) = read_json(&p) {
        v["state"] = Value::String(state.into());
        if !reason.is_empty() {
            v["reason"] = Value::String(reason.into());
        }
        let _ = write_atomic(&p, serde_json::to_string_pretty(&v).unwrap().as_bytes());
    }
}

/// مجلد الموارد الذي يعمل منه الخادم الداخلي والواجهة: المضمَّن مع المثبِّت، أو إصدار طُبّق من ملف.
pub fn resources_for(bundled: &Path, data_root: &Path, dir: &str) -> PathBuf {
    if dir.is_empty() {
        return bundled.to_path_buf();
    }
    let d = data_root.join("updates").join(dir);
    if d.join("marsad-server").is_dir() && d.join("web").is_dir() {
        d
    } else {
        bundled.to_path_buf()
    }
}

/// المجلد الذي يعمل منه الإصدار حسب حالة التحديث: الجديد (pending/active) أو السابق (rollback وما بعده)،
/// أو المضمَّن مع المثبِّت إن ثُبّت إصدار أحدث فوق التحديث من ملف (superseded).
pub fn chosen_dir(a: &Option<Active>) -> String {
    match a {
        Some(a) if a.state == "superseded" => String::new(),
        Some(a) if a.state == "pending" || a.state == "active" => a.dir.clone(),
        Some(a) => a.previous_dir.clone(),
        None => String::new(),
    }
}

/// أجزاء الإصدار الرقمية: «1.4.0» ← [1,4,0]، «v2026.12.27-abc» ← [2026,12,27] (الحروف بعد الأرقام لا تُحسب).
pub fn version_parts(v: &str) -> Vec<u64> {
    let v = v.trim().trim_start_matches(['v', 'V']);
    let mut out = Vec::new();
    for part in v.split(['.', '-', '+', '_']) {
        match part.parse::<u64>() {
            Ok(n) => out.push(n),
            Err(_) => break,
        }
    }
    out
}

/// a أحدث من b؟ (إصدار غير مفهوم لا يُعدّ أحدث)
pub fn version_newer(a: &str, b: &str) -> bool {
    let (x, y) = (version_parts(a), version_parts(b));
    !x.is_empty() && !y.is_empty() && x > y
}

/// ثُبّت المثبِّت (أو النسخة المحمولة) بإصدار أحدث من التحديث المطبَّق من ملف: يعمل المضمَّن، ويبقى مجلد التحديث للسجل.
/// لا يُمس رجوع طُلب ولم يكتمل بعد (rollback).
pub fn superseded(bundled: &str, a: &Option<Active>) -> bool {
    match a {
        Some(a) if a.state != "superseded" && a.state != "rollback" => version_newer(bundled, &a.version),
        _ => false,
    }
}

/// هل تتسع نسخة القاعدة قبل التحديث؟ (بحجم القاعدة تقريبًا، وهامش العُشر و512 ميغابايت)
pub fn snapshot_fits(db_bytes: u64, free_bytes: u64) -> bool {
    free_bytes >= db_bytes + db_bytes / 10 + 512 * 1024 * 1024
}

/// إصدار Meilisearch من «meilisearch --version» («meilisearch 1.12.8») أو من ملف VERSION في data.ms («1.12.8»).
pub fn meili_version(text: &str) -> Option<String> {
    let t = text.split_whitespace().find(|w| w.chars().next().map(|c| c.is_ascii_digit()).unwrap_or(false))?;
    Some(t.trim().to_string())
}

/// فهرس Meilisearch من إصدار آخر (رئيسي أو فرعي مختلف) لا يفتحه البرنامج المضمَّن فيتوقف محرك البحث.
/// يُعاد بناؤه من القاعدة بدل ذلك (يُنقل الفهرس القديم جانبًا ولا يُحذف).
pub fn meili_mismatch(index_version: Option<&str>, bundled: Option<&str>) -> bool {
    match (index_version.map(version_parts), bundled.map(version_parts)) {
        (Some(a), Some(b)) if a.len() >= 2 && b.len() >= 2 => a[..2] != b[..2],
        _ => false,
    }
}

/// المراقب: أي عملية توقفت؟ محرك البحث وحده يُعاد تشغيله (حتى MEILI_RESTARTS مرات)، ثم يعمل البحث من القاعدة؛
/// أما الخادم الداخلي فيُعاد تشغيل البرنامج كله كما كان.
pub const MEILI_RESTARTS: u64 = 3;

#[derive(Debug, PartialEq)]
pub enum Dead {
    None,
    Search,
    Server,
}

pub fn which_dead(server_alive: bool, search_alive: Option<bool>) -> Dead {
    if !server_alive {
        Dead::Server
    } else if search_alive == Some(false) {
        Dead::Search
    } else {
        Dead::None
    }
}

pub fn db_snapshot_name(version: &str) -> String {
    let clean: String = version.chars().map(|c| if c.is_ascii_alphanumeric() { c } else { '_' }).collect();
    format!("marsad_pre_{clean}")
}

/// نسخ القاعدة قبل التحديث (marsad_pre_…) والمحفوظة بعد الرجوع (marsad_after_…): تبقى آخر KEEP_SNAPSHOTS من كل نوع
/// (قرار غيث، 26 ديسمبر). names مرتبة من الأحدث إلى الأقدم؛ يُعاد ما يُحذف. لا تُمس «marsad» ولا نسخة الإصدار الحالي.
pub const KEEP_SNAPSHOTS: usize = 3;

pub fn snapshots_to_drop(names_newest_first: &[String], keep_current: &str) -> Vec<String> {
    let mut out = Vec::new();
    for prefix in ["marsad_pre_", "marsad_after_"] {
        let mut kept = 0;
        for n in names_newest_first.iter().filter(|n| n.starts_with(prefix)) {
            if n == keep_current {
                continue;
            }
            kept += 1;
            if kept > KEEP_SNAPSHOTS - usize::from(prefix == "marsad_pre_" && names_newest_first.iter().any(|x| x == keep_current)) {
                out.push(n.clone());
            }
        }
    }
    out
}

// ---------- «جهاز متواضع» ----------

pub fn meili_args(low: bool) -> Vec<String> {
    // Meilisearch يأخذ افتراضيًا حتى ثلثي الذاكرة أثناء الفهرسة: حد دائم، وأصغر على الجهاز المتواضع
    if low {
        vec!["--max-indexing-memory".into(), "512Mb".into(), "--max-indexing-threads".into(), "1".into()]
    } else {
        vec!["--max-indexing-memory".into(), "1Gb".into(), "--max-indexing-threads".into(), "2".into()]
    }
}

pub fn pg_options(port: u16, low: bool) -> String {
    let base = format!("-p {port} -h 127.0.0.1");
    if low {
        format!("{base} -c shared_buffers=64MB -c max_connections=20 -c work_mem=4MB")
    } else {
        base
    }
}

// ---------- توقف الخادم الداخلي ----------

pub fn record_crash(logs: &Path, what: &str) -> u64 {
    let p = logs.join("crashes.json");
    let mut v = read_json(&p).unwrap_or_else(|| json!({"count": 0}));
    let n = v["count"].as_u64().unwrap_or(0) + 1;
    v["count"] = json!(n);
    v["last_what"] = Value::String(what.into());
    v["last_unix"] = json!(SystemTime::now().duration_since(SystemTime::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0));
    let _ = write_atomic(&p, v.to_string().as_bytes());
    n
}

pub fn log_tail(path: &Path, n: usize) -> String {
    let t = fs::read_to_string(path).unwrap_or_default();
    let lines: Vec<&str> = t.lines().rev().take(n).collect();
    lines.into_iter().rev().collect::<Vec<_>>().join("\n")
}

// ---------- القرص الثابت (ويندوز) ----------

#[cfg(windows)]
pub fn is_fixed_drive(root: &str) -> bool {
    #[link(name = "kernel32")]
    extern "system" {
        fn GetDriveTypeW(root: *const u16) -> u32;
    }
    let w: Vec<u16> = root.encode_utf16().chain(std::iter::once(0)).collect();
    unsafe { GetDriveTypeW(w.as_ptr()) == 3 } // DRIVE_FIXED
}

#[cfg(not(windows))]
pub fn is_fixed_drive(_root: &str) -> bool {
    true
}

// ---------- Job Object (ويندوز): العمليات الفرعية تموت مع البرنامج ----------
// TerminateProcess على الخادم الداخلي لا يقتل ما شغّله هو (llama-server)، ولا يعمل atexit في بايثون بعده؛ فيبقى نموذج
// بخمسة غيغابايت في الذاكرة، وتُحمَّل نسخة ثانية بعد إعادة التشغيل. كل عملية نشغّلها (البحث والخادم) تُضاف إلى Job
// بخاصية KILL_ON_JOB_CLOSE، وما تشغّله يرثه: حين يُغلق البرنامج (أو يتوقف فجأة) يُغلق ويندوز الـJob فيُوقفها كلها.
// PostgreSQL ليس فيها: يُوقف بـ pg_ctl stop إيقافًا سليمًا.

#[cfg(windows)]
pub mod job {
    use std::ffi::c_void;
    use std::os::windows::io::AsRawHandle;
    use std::sync::OnceLock;

    type Handle = *mut c_void;

    #[repr(C)]
    #[derive(Default)]
    struct BasicLimit {
        per_process_user_time_limit: i64,
        per_job_user_time_limit: i64,
        limit_flags: u32,
        minimum_working_set_size: usize,
        maximum_working_set_size: usize,
        active_process_limit: u32,
        affinity: usize,
        priority_class: u32,
        scheduling_class: u32,
    }

    #[repr(C)]
    #[derive(Default)]
    struct IoCounters {
        read_ops: u64,
        write_ops: u64,
        other_ops: u64,
        read_bytes: u64,
        write_bytes: u64,
        other_bytes: u64,
    }

    #[repr(C)]
    #[derive(Default)]
    struct ExtendedLimit {
        basic: BasicLimit,
        io: IoCounters,
        process_memory_limit: usize,
        job_memory_limit: usize,
        peak_process_memory_used: usize,
        peak_job_memory_used: usize,
    }

    const KILL_ON_JOB_CLOSE: u32 = 0x2000;
    const EXTENDED_LIMIT_INFORMATION: i32 = 9;

    #[link(name = "kernel32")]
    extern "system" {
        fn CreateJobObjectW(attrs: *mut c_void, name: *const u16) -> Handle;
        fn SetInformationJobObject(job: Handle, class: i32, info: *mut c_void, len: u32) -> i32;
        fn AssignProcessToJobObject(job: Handle, process: Handle) -> i32;
        fn TerminateJobObject(job: Handle, code: u32) -> i32;
    }

    static JOB: OnceLock<Option<usize>> = OnceLock::new();

    fn handle() -> Option<Handle> {
        JOB.get_or_init(|| unsafe {
            let h = CreateJobObjectW(std::ptr::null_mut(), std::ptr::null());
            if h.is_null() {
                return None;
            }
            let mut info = ExtendedLimit::default();
            info.basic.limit_flags = KILL_ON_JOB_CLOSE;
            let ok = SetInformationJobObject(h, EXTENDED_LIMIT_INFORMATION, &mut info as *mut ExtendedLimit as *mut c_void,
                                             std::mem::size_of::<ExtendedLimit>() as u32);
            if ok == 0 { None } else { Some(h as usize) }
        })
        .map(|h| h as Handle)
    }

    /// يضيف العملية (وما ستشغّله) إلى الـJob. الفشل لا يوقف البدء (يبقى ملف llama.pid ضمانًا ثانيًا).
    pub fn adopt(child: &std::process::Child) -> bool {
        match handle() {
            Some(h) => unsafe { AssignProcessToJobObject(h, child.as_raw_handle() as Handle) != 0 },
            None => false,
        }
    }

    /// يوقف كل ما في الـJob الآن (إعادة التشغيل، الإيقاف): الخادم ومحرك البحث وllama-server معًا.
    pub fn terminate_all() {
        if let Some(h) = handle() {
            unsafe {
                TerminateJobObject(h, 1);
            }
        }
    }
}

#[cfg(not(windows))]
pub mod job {
    pub fn adopt(_child: &std::process::Child) -> bool {
        false
    }
    pub fn terminate_all() {}
}

// ---------- المساحة الحرة (ويندوز) ----------

#[cfg(windows)]
pub fn free_bytes(dir: &Path) -> Option<u64> {
    use std::os::windows::ffi::OsStrExt;
    #[link(name = "kernel32")]
    extern "system" {
        fn GetDiskFreeSpaceExW(dir: *const u16, free: *mut u64, total: *mut u64, total_free: *mut u64) -> i32;
    }
    let w: Vec<u16> = dir.as_os_str().encode_wide().chain(std::iter::once(0)).collect();
    let (mut free, mut total, mut tf) = (0u64, 0u64, 0u64);
    let ok = unsafe { GetDiskFreeSpaceExW(w.as_ptr(), &mut free, &mut total, &mut tf) };
    (ok != 0).then_some(free)
}

#[cfg(not(windows))]
pub fn free_bytes(_dir: &Path) -> Option<u64> {
    None
}

/// نص تقدّم نقل مجلد البيانات (config/move-progress.json يكتبه الخادم الداخلي أثناء prepare).
pub fn move_progress(config: &Path) -> Option<String> {
    read_json(&config.join("move-progress.json")).and_then(|v| v["text"].as_str().map(str::to_string))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn tmp(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("marsad-ops-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn port_is_saved_and_reused() {
        let d = tmp("port");
        assert_eq!(stable_port(&d, &|p| p != 8080), Some(8081));
        assert_eq!(stable_port(&d, &|_| true), Some(8081)); // المحفوظ ما دام حرًا
        assert_eq!(stable_port(&d, &|p| p != 8081), Some(8080));
        assert_eq!(stable_port(&d, &|_| false), None);
    }

    #[test]
    fn secrets_never_regenerated_over_corrupt_file_and_sheet_recovers() {
        let c = tmp("cfg");
        let data = tmp("data");
        assert!(matches!(load_secrets(&c, &data), Secrets::New));
        let v = json!({"pg_password": "p", "secret_key": "s", "meili_key": "m"});
        save_secrets(&c, &v).unwrap();
        assert!(matches!(load_secrets(&c, &data), Secrets::Found(_)));
        fs::write(c.join("secrets.json"), "{نصف").unwrap();
        assert!(matches!(load_secrets(&c, &data), Secrets::Found(_))); // من النسخة ‎.bak
        fs::write(c.join("secrets.json"), "{نصف").unwrap();
        fs::write(c.join("secrets.json.bak"), "{نصف").unwrap();
        assert!(matches!(load_secrets(&c, &data), Secrets::Corrupt(_)));
        // ويندوز أُعيد تثبيته: لا إعدادات، والبيانات موجودة
        let c2 = tmp("cfg2");
        fs::create_dir_all(data.join("db")).unwrap();
        fs::write(data.join("db").join("PG_VERSION"), "17").unwrap();
        assert!(matches!(load_secrets(&c2, &data), Secrets::NeedSheet(_)));
        fs::write(data.join(SHEET), "مرصد التحقق — ورقة الاسترداد\nsecret_key=s\npg_password=p\nmeili_key=m\n").unwrap();
        match load_secrets(&c2, &data) {
            Secrets::Found(v) => assert_eq!(v["secret_key"], "s"),
            _ => panic!("الورقة لم تُقرأ"),
        }
        assert!(!data.join(SHEET).exists());
    }

    #[test]
    fn update_resources_fall_back_to_bundled() {
        let data = tmp("upd");
        let bundled = PathBuf::from("/opt/res");
        assert_eq!(resources_for(&bundled, &data, ""), bundled);
        assert_eq!(resources_for(&bundled, &data, "versions/9.0.0"), bundled); // ناقص
        let v = data.join("updates").join("versions").join("9.0.0");
        fs::create_dir_all(v.join("marsad-server")).unwrap();
        fs::create_dir_all(v.join("web")).unwrap();
        assert_eq!(resources_for(&bundled, &data, "versions/9.0.0"), v);
        fs::write(data.join("updates").join("active.json"), r#"{"state":"pending","version":"9.0.0","dir":"versions/9.0.0"}"#).unwrap();
        set_state(&data, "active", "");
        assert_eq!(active(&data).unwrap().state, "active");
        assert_eq!(db_snapshot_name("9.0.0-rc1"), "marsad_pre_9_0_0_rc1");
    }

    #[test]
    fn keeps_last_three_snapshots_of_each_kind_and_the_current_one() {
        let v = |xs: &[&str]| xs.iter().map(|x| x.to_string()).collect::<Vec<_>>();
        let names = v(&["marsad_pre_5", "marsad_pre_4", "marsad_after_4_x", "marsad_pre_3", "marsad_pre_2", "marsad_after_3_y",
                        "marsad_pre_1", "marsad_after_2_z", "marsad_after_1_w"]);
        assert_eq!(snapshots_to_drop(&names, "marsad_pre_5"), v(&["marsad_pre_2", "marsad_pre_1", "marsad_after_1_w"]));
        // نسخة الإصدار الحالي تبقى ولو كانت أقدم من غيرها
        let names = v(&["marsad_pre_9", "marsad_pre_8", "marsad_pre_7", "marsad_pre_6", "marsad_pre_1"]);
        assert_eq!(snapshots_to_drop(&names, "marsad_pre_1"), v(&["marsad_pre_7", "marsad_pre_6"]));
        assert!(snapshots_to_drop(&v(&["marsad", "marsad_pre_1"]), "marsad_pre_1").is_empty());
    }

    #[test]
    fn wait_keeps_waiting_while_progress_advances() {
        let logs = tmp("logs");
        fs::write(logs.join("startup.json"), r#"{"phase":"backup","text":"نسخة أمان…"}"#).unwrap();
        let seen = std::cell::RefCell::new(Vec::<String>::new());
        let n = std::cell::Cell::new(0);
        let r = wait_ready(&logs, &|| { n.set(n.get() + 1); n.get() > 3 }, &mut || true, &|t| seen.borrow_mut().push(t.into()));
        assert!(matches!(r, Wait::Ready));
        assert_eq!(seen.borrow().as_slice(), ["نسخة أمان…"]);
        let r = wait_ready(&logs, &|| false, &mut || false, &|_| {});
        assert!(matches!(r, Wait::Exited));
    }

    #[test]
    fn newer_installer_supersedes_file_update() {
        assert!(version_newer("1.5.0", "1.4.9"));
        assert!(version_newer("v2026.12.28-abc", "2026.12.27"));
        assert!(!version_newer("1.4.0", "1.4.0"));
        assert!(!version_newer("1.4", "1.4.0") || version_parts("1.4") > version_parts("1.4.0"));
        assert!(!version_newer("dev", "1.0.0"));
        let a = |state: &str, v: &str| Some(Active { state: state.into(), version: v.into(), dir: format!("versions/{v}"),
                                                       previous_dir: String::new(), previous_version: "1.3.0".into(), reason: String::new() });
        assert!(superseded("1.5.0", &a("active", "1.4.0")));
        assert!(!superseded("1.4.0", &a("active", "1.4.0")));
        assert!(!superseded("1.3.0", &a("active", "1.4.0")));
        assert!(!superseded("1.5.0", &a("rollback", "1.4.0"))); // رجوع لم يكتمل: يكتمل أولًا
        assert!(!superseded("1.5.0", &None));
        assert_eq!(chosen_dir(&a("superseded", "1.4.0")), "");
        assert_eq!(chosen_dir(&a("active", "1.4.0")), "versions/1.4.0");
    }

    #[test]
    fn snapshot_space_and_meili_version() {
        let gb = 1024 * 1024 * 1024u64;
        assert!(snapshot_fits(2 * gb, 3 * gb));
        assert!(!snapshot_fits(2 * gb, 2 * gb));
        assert_eq!(meili_version("meilisearch 1.12.8\n").as_deref(), Some("1.12.8"));
        assert_eq!(meili_version("1.11.3").as_deref(), Some("1.11.3"));
        assert!(meili_mismatch(Some("1.11.3"), Some("1.12.8")));
        assert!(!meili_mismatch(Some("1.12.1"), Some("1.12.8"))); // إصدار تصحيحي: الفهرس نفسه
        assert!(!meili_mismatch(None, Some("1.12.8")));
        assert_eq!(which_dead(true, Some(false)), Dead::Search);
        assert_eq!(which_dead(false, Some(false)), Dead::Server);
        assert_eq!(which_dead(true, None), Dead::None);
        let d = tmp("move");
        assert_eq!(move_progress(&d), None);
        fs::write(d.join("move-progress.json"), r#"{"text":"نقل مجلد البيانات: نُسخ 1.0 من 4.0 غيغابايت (25%)."}"#).unwrap();
        assert!(move_progress(&d).unwrap().contains("25%"));
    }

    #[test]
    fn low_spec_caps() {
        assert!(meili_args(true).contains(&"512Mb".to_string()));
        assert!(pg_options(5432, true).contains("shared_buffers=64MB"));
        assert_eq!(pg_options(5432, false), "-p 5432 -h 127.0.0.1");
    }
}
