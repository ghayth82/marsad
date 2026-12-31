// مرصد التحقق — غلاف سطح المكتب.
// يشغّل المكوّنات المضمَّنة (PostgreSQL، Meilisearch، الخادم الداخلي)، ثم يفتح الواجهة في نافذة البرنامج.
// يبقى في الخلفية بأيقونة بجانب الساعة حين تُغلق النافذة، فيستمر الرصد.
//
// marsad.exe              تشغيل عادي
// marsad.exe --minimized  تشغيل مع ويندوز، دون إظهار النافذة
// marsad.exe --selftest   فحص آلي: تشغيل كل المكوّنات، التحقق من الخادم، ثم الإيقاف (للفحص في CI)

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{self, OpenOptions};
use std::net::TcpListener;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use rand::RngCore;
use serde_json::{json, Value};
use tauri::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem};
use tauri::tray::TrayIconBuilder;
use tauri::{AppHandle, Manager, RunEvent, WindowEvent};
use tauri_plugin_autostart::ManagerExt;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

mod ops;
mod pgversion;

const EXE: &str = if cfg!(windows) { ".exe" } else { "" };

// ---------- أماكن الملفات ----------

struct Layout {
    exe_dir: PathBuf,
    resources: PathBuf,
    home: PathBuf,
    config: PathBuf,
    portable: bool,
}

fn user_home() -> PathBuf {
    std::env::var_os("USERPROFILE")
        .or_else(|| std::env::var_os("HOME"))
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."))
}

fn layout() -> Layout {
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(Path::to_path_buf))
        .unwrap_or_else(|| PathBuf::from("."));
    let resources = exe_dir.join("resources");
    // النسخة المحمولة: ملف portable.txt بجانب البرنامج، وكل شيء داخل مجلدها
    let portable = exe_dir.join("portable.txt").exists();
    let home = if portable {
        exe_dir.clone()
    } else {
        std::env::var_os("APPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|| user_home().join(".config"))
            .join("Marsad")
    };
    let config = home.join("config");
    Layout { exe_dir, resources, home, config, portable }
}

fn writable(dir: &Path) -> bool {
    if fs::create_dir_all(dir).is_err() {
        return false;
    }
    let probe = dir.join(".write-test");
    let ok = fs::write(&probe, b"x").is_ok();
    let _ = fs::remove_file(probe);
    ok
}

/// المكان الافتراضي لمجلد البيانات في أول تشغيل (يُغيَّر لاحقًا من الإدارة ← التخزين).
fn default_data_dir(l: &Layout) -> String {
    if l.portable {
        return "./data".into();
    }
    #[cfg(windows)]
    {
        let d = Path::new("D:\\Marsad");
        // D: وحده إن كان قرصًا ثابتًا: كثير من الحواسيب D: فيها ذاكرة USB أو بطاقة SD موصولة لحظة أول تشغيل
        if Path::new("D:\\").exists() && ops::is_fixed_drive("D:\\") && writable(d) {
            return d.to_string_lossy().into_owned();
        }
    }
    user_home().join("Documents").join("Marsad").to_string_lossy().into_owned()
}

fn random_hex() -> String {
    let mut b = [0u8; 24];
    rand::thread_rng().fill_bytes(&mut b);
    b.iter().map(|x| format!("{x:02x}")).collect()
}

fn read_json(p: &Path) -> Option<Value> {
    fs::read_to_string(p).ok().and_then(|s| serde_json::from_str(s.trim_start_matches('\u{feff}')).ok())
}

/// أسرار هذا الجهاز: كلمة مرور القاعدة ومفاتيح البحث والتشفير. تُولَّد مرة واحدة، وتُكتب كتابة ذرية مع نسخة ‎.bak.
/// لا تُولَّد أبدًا فوق ملف تالف، ومجلد بيانات موجود بلا أسراره (أُعيد تثبيت ويندوز) يُفتح بورقة الاسترداد (ops.rs).
fn secrets(l: &Layout, data_root: &Path) -> Result<Value, String> {
    let fresh = |v: &Value| ops::save_secrets(&l.config, v).map_err(|e| format!("تعذّر حفظ الإعدادات: {e}"));
    match ops::load_secrets(&l.config, data_root) {
        ops::Secrets::Found(mut v) => {
            if v["meili_key"].as_str().unwrap_or_default().is_empty() {
                v["meili_key"] = Value::String(random_hex()); // فهرس البحث يُبنى من جديد
            }
            if ops::read_json(&l.config.join("secrets.json")).map(|x| x != v).unwrap_or(true) {
                fresh(&v)?;
            }
            Ok(v)
        }
        ops::Secrets::New => {
            let v = json!({"pg_password": random_hex(), "meili_key": random_hex(), "secret_key": random_hex()});
            fresh(&v)?;
            Ok(v)
        }
        ops::Secrets::Corrupt(msg) => Err(msg),
        ops::Secrets::NeedSheet(dir) => Err(format!(
            "وجدنا بياناتك السابقة في:\n{}\nلكن مفاتيحها ليست على هذا الجهاز (أُعيد تثبيت ويندوز أو حُذف مجلد الإعدادات).\n\
             افتح «ورقة الاسترداد» التي طبعتها، وانسخ أسطرها في ملف نصي باسم «{}» داخل ذلك المجلد، ثم شغّل البرنامج من جديد.\n\
             بياناتك لم تُمس.",
            dir.display(), ops::SHEET
        )),
    }
}

fn first_run_files(l: &Layout) -> Result<bool, String> {
    fs::create_dir_all(&l.config).map_err(|e| format!("تعذّر إنشاء مجلد الإعدادات {}: {e}", l.config.display()))?;
    let storage = l.config.join("storage.json");
    if storage.exists() {
        return Ok(false);
    }
    let v = json!({"data_dir": default_data_dir(l), "backup_dir": "", "pending": null, "last_error": null, "history": []});
    fs::write(&storage, serde_json::to_string_pretty(&v).unwrap()).map_err(|e| e.to_string())?;
    Ok(true)
}

// ---------- تشغيل المكوّنات ----------

struct Running {
    children: Vec<Child>,
    pg_ctl: PathBuf,
    pg_data: PathBuf,
    url: String,
    logs: PathBuf,
    /// محرك البحث (أول عنصر في children إن وُجد): يُعاد تشغيله وحده إن توقف
    meili: Option<MeiliSpec>,
    meili_restarts: u64,
}

/// ما يلزم لتشغيل Meilisearch من جديد بالمنفذ والمفتاح نفسيهما.
struct MeiliSpec {
    exe: PathBuf,
    dir: PathBuf,
    port: u16,
    key: String,
    low: bool,
    logs: PathBuf,
}

fn spawn_meili(m: &MeiliSpec) -> std::io::Result<Child> {
    let child = hidden(
        Command::new(&m.exe)
            .arg("--db-path").arg(m.dir.join("data.ms"))
            .arg("--dump-dir").arg(m.dir.join("dumps"))
            .arg("--http-addr").arg(format!("127.0.0.1:{}", m.port))
            .arg("--master-key").arg(&m.key)
            .args(["--no-analytics", "--env", "production"])
            .args(ops::meili_args(m.low)) // حد لذاكرة الفهرسة (الافتراضي حتى ثلثي ذاكرة الجهاز)
            .current_dir(&m.dir)
            .stdout(log_file(&m.logs, "meilisearch.log"))
            .stderr(log_file(&m.logs, "meilisearch.log")),
    )
    .spawn()?;
    ops::job::adopt(&child); // يموت مع البرنامج (Job Object)
    Ok(child)
}

/// فهرس البحث من إصدار Meilisearch آخر لا يفتحه المضمَّن فيتوقف محرك البحث عند كل بدء: يُنقل جانبًا (لا يُحذف)
/// ويُعلَّم «أعد البناء»، فيبنيه الخادم الداخلي من القاعدة في الخلفية.
fn meili_check_index(exe: &Path, dir: &Path, report: &dyn Fn(&str)) {
    let db = dir.join("data.ms");
    let Ok(index) = fs::read_to_string(db.join("VERSION")) else { return };
    let bundled = hidden(Command::new(exe).arg("--version")).output().ok()
        .map(|o| String::from_utf8_lossy(&o.stdout).to_string());
    let (iv, bv) = (ops::meili_version(&index), bundled.as_deref().and_then(ops::meili_version));
    if ops::meili_mismatch(iv.as_deref(), bv.as_deref()) {
        report("فهرس البحث من إصدار سابق: يُبنى من جديد في الخلفية، والبحث يعمل من القاعدة حتى يكتمل…");
        let kept = dir.join(format!("data.ms - إصدار {} {}", iv.unwrap_or_default(),
                                    pgversion::stamp_now().replace(|c: char| !c.is_ascii_alphanumeric(), "")));
        if fs::rename(&db, &kept).is_ok() {
            let _ = fs::write(dir.join("reindex-needed"), b"1");
        }
    }
}

/// نقل مجلد البيانات (طلب من «التخزين والإعدادات») ينسخ المجلد كله: قاعدة بيانات بقيت تعمل من تشغيل سابق
/// (أُغلق البرنامج من «مدير المهام» أو توقف فجأة) تُنسخ نصف مكتوبة. تُوقف إيقافًا سليمًا قبل النقل.
fn stop_pg_before_move(l: &Layout, report: &dyn Fn(&str)) {
    let Some(cfg) = read_json(&l.config.join("storage.json")) else { return };
    if cfg["pending"].is_null() {
        return;
    }
    let raw = cfg["data_dir"].as_str().unwrap_or_default();
    if raw.is_empty() {
        return;
    }
    let p = Path::new(raw);
    let root = if p.is_absolute() { p.to_path_buf() } else { l.home.join(p) };
    let pg_data = pg_path(&root).join("db");
    let pg_ctl = pg_path(&l.resources.join("pgsql")).join("bin").join(format!("pg_ctl{EXE}"));
    if pg_data.join("PG_VERSION").exists() && quiet_status(Command::new(&pg_ctl).arg("status").arg("-D").arg(&pg_data)) {
        report("إغلاق قاعدة البيانات قبل نقل مجلد البيانات…");
        quiet_status(Command::new(&pg_ctl).arg("stop").arg("-D").arg(&pg_data).args(["-m", "fast", "-w", "-t", "1800"]));
    }
}

/// بداية رسالة خطأ تعني «أعد التشغيل مرة» (الرجوع التلقائي إلى الإصدار السابق).
const RETRY: &str = "\u{1}retry:";

/// مسار تفهمه أدوات PostgreSQL على ويندوز. PostgreSQL يقرأ مساراته بترميز النظام القديم (ANSI)، فمجلد باسم
/// عربي (اسم مستخدم عربي، أو نسخة محمولة في مجلد عربي) يُفشل initdb وpg_ctl. المسار الإنجليزي يُعاد كما هو؛
/// وإلا فالاسم القصير (8.3) من ويندوز، وإن لم يوجد فرابط مجلد (junction) باسم إنجليزي في ProgramData\Marsad\paths
/// يشير إليه. لا يُنقل شيء ولا يُحذف: الملفات في مكانها، والرابط طريق إليها فقط.
fn pg_path(p: &Path) -> PathBuf {
    if p.to_string_lossy().is_ascii() {
        return p.to_path_buf();
    }
    #[cfg(windows)]
    {
        if let Some(short) = short_path(p) {
            if short.to_string_lossy().is_ascii() {
                return short;
            }
        }
        if let Some(j) = ascii_junction(p) {
            return j;
        }
    }
    p.to_path_buf()
}

#[cfg(windows)]
fn short_path(p: &Path) -> Option<PathBuf> {
    use std::ffi::OsString;
    use std::os::windows::ffi::{OsStrExt, OsStringExt};
    #[link(name = "kernel32")]
    extern "system" {
        fn GetShortPathNameW(long: *const u16, short: *mut u16, len: u32) -> u32;
    }
    let wide: Vec<u16> = p.as_os_str().encode_wide().chain(std::iter::once(0)).collect();
    let mut buf = vec![0u16; 1024];
    let n = unsafe { GetShortPathNameW(wide.as_ptr(), buf.as_mut_ptr(), buf.len() as u32) } as usize;
    if n == 0 || n >= buf.len() {
        return None;
    }
    Some(PathBuf::from(OsString::from_wide(&buf[..n])))
}

#[cfg(windows)]
fn ascii_junction(p: &Path) -> Option<PathBuf> {
    let base = PathBuf::from(std::env::var_os("ProgramData")?).join("Marsad").join("paths");
    if !base.to_string_lossy().is_ascii() || fs::create_dir_all(&base).is_err() {
        return None;
    }
    // اسم ثابت لكل مسار (FNV-1a)، فيُعاد استعمال الرابط نفسه في كل تشغيل
    let mut h: u64 = 0xcbf29ce484222325;
    for b in p.to_string_lossy().as_bytes() {
        h = (h ^ u64::from(*b)).wrapping_mul(0x100000001b3);
    }
    let link = base.join(format!("{h:016x}"));
    let same = |a: &Path| match (fs::canonicalize(a), fs::canonicalize(p)) {
        (Ok(x), Ok(y)) => x == y,
        _ => false,
    };
    if link.exists() && same(&link) {
        return Some(link);
    }
    if fs::symlink_metadata(&link).is_ok() {
        let _ = fs::remove_dir(&link); // رابط قديم يشير إلى مكان آخر: يُزال الرابط وحده، لا ما يشير إليه
    }
    let ok = hidden(Command::new("cmd").arg("/C").arg("mklink").arg("/J").arg(&link).arg(p))
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false);
    (ok && same(&link)).then_some(link)
}

fn hidden(cmd: &mut Command) -> &mut Command {
    #[cfg(windows)]
    cmd.creation_flags(0x0800_0000); // CREATE_NO_WINDOW: لا نوافذ سوداء
    cmd
}

/// تشغيل أمر دون التقاط مخرجاته (لا يعلق إن ورثها عملية أخرى)، ويعيد هل نجح.
fn quiet_status(cmd: &mut Command) -> bool {
    hidden(cmd.stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null()))
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

fn free_port(preferred: u16) -> u16 {
    if TcpListener::bind(("127.0.0.1", preferred)).is_ok() {
        return preferred;
    }
    TcpListener::bind(("127.0.0.1", 0)).and_then(|l| l.local_addr()).map(|a| a.port()).unwrap_or(preferred)
}

/// سجل أكبر من 10 ميغابايت يُدوَّر عند البدء: name → name.1 → … → name.5 (الأقدم يُحذف)، فلا يكبر بلا حد.
/// سجل البرنامج نفسه (marsad.log) يدوّره الخادم أثناء العمل، ويحذف منه أرقام الهواتف والبريد.
const LOG_MAX: u64 = 10 * 1024 * 1024;
const LOG_KEEP: u32 = 5;

fn rotate_log(dir: &Path, name: &str) {
    let path = dir.join(name);
    match fs::metadata(&path) {
        Ok(m) if m.len() > LOG_MAX => {}
        _ => return,
    }
    let _ = fs::remove_file(dir.join(format!("{name}.{LOG_KEEP}")));
    for i in (1..LOG_KEEP).rev() {
        let _ = fs::rename(dir.join(format!("{name}.{i}")), dir.join(format!("{name}.{}", i + 1)));
    }
    let _ = fs::rename(&path, dir.join(format!("{name}.1")));
}

fn log_file(dir: &Path, name: &str) -> Stdio {
    rotate_log(dir, name);
    match OpenOptions::new().create(true).append(true).open(dir.join(name)) {
        Ok(f) => Stdio::from(f),
        Err(_) => Stdio::null(),
    }
}

fn run_quiet(cmd: &mut Command, what: &str) -> Result<String, String> {
    let out = hidden(cmd).output().map_err(|e| format!("تعذّر تشغيل {what}: {e}"))?;
    let text = format!("{}{}", String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr));
    if out.status.success() {
        Ok(text)
    } else {
        Err(format!("{what} فشل:\n{}", text.trim()))
    }
}

fn wait_health(url: &str, timeout: Duration) -> bool {
    let start = Instant::now();
    while start.elapsed() < timeout {
        if let Ok(r) = ureq::get(&format!("{url}api/health")).timeout(Duration::from_secs(3)).call() {
            if r.status() == 200 {
                return true;
            }
        }
        std::thread::sleep(Duration::from_millis(500));
    }
    false
}

fn start(l: &Layout, report: &dyn Fn(&str)) -> Result<Running, String> {
    let mode = if l.portable { "portable" } else { "desktop" };
    let bundled_server = l.resources.join("marsad-server").join(format!("marsad-server{EXE}"));
    // الأدوات المضمَّنة (ffmpeg وTesseract والمحرك المحلي llama.cpp) تسبق PATH الجهاز
    let tools = l.resources.join("tools");
    let mut paths = vec![tools.join("ffmpeg"), tools.join("tesseract"), tools.join("llama")];
    paths.extend(std::env::split_paths(&std::env::var_os("PATH").unwrap_or_default()));
    let path_var = std::env::join_paths(paths).unwrap_or_default();
    let tessdata = tools.join("tesseract").join("tessdata");
    let base_env = |cmd: &mut Command| {
        cmd.env("MARSAD_HOME", &l.home).env("MARSAD_CONFIG_DIR", &l.config).env("MARSAD_MODE", mode).env("PATH", &path_var);
        if tessdata.exists() {
            cmd.env("TESSDATA_PREFIX", &tessdata);
        }
    };

    // 1) طلب تغيير المكان (إن وُجد) وإنشاء المجلدات الناقصة
    report("تجهيز مجلدات البيانات…");
    stop_pg_before_move(l, report);
    let mut prep = Command::new(&bundled_server);
    prep.arg("prepare");
    prep.env("PYTHONUTF8", "1").env("PYTHONIOENCODING", "utf-8");
    base_env(&mut prep);
    // نقل مجلد كبير قد يطول دقائق: يُعرض تقدّمه (config/move-progress.json) بدل «تجهيز…» ثابتة يظنها الصحفي توقفًا
    let child = hidden(prep.stdout(Stdio::piped()).stderr(Stdio::piped()))
        .spawn()
        .map_err(|e| format!("تعذّر تشغيل الخادم الداخلي: {e}"))?;
    let out = {
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let _ = tx.send(child.wait_with_output());
        });
        let mut last = String::new();
        loop {
            match rx.recv_timeout(Duration::from_millis(700)) {
                Ok(r) => break r.map_err(|e| format!("تعذّر تشغيل الخادم الداخلي: {e}"))?,
                Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {
                    if let Some(t) = ops::move_progress(&l.config) {
                        if t != last {
                            report(&t);
                            last = t;
                        }
                    }
                }
                Err(_) => return Err("تعذّر تشغيل الخادم الداخلي".into()),
            }
        }
    };
    let stdout = String::from_utf8_lossy(&out.stdout).to_string();
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    let data_root = stdout
        .lines()
        .find_map(|x| x.strip_prefix("MARSAD_DATA_ROOT=").map(|v| PathBuf::from(v.trim())))
        .ok_or("لم يُحدَّد مجلد البيانات")?;
    let logs = data_root.join("logs");
    let _ = fs::create_dir_all(&logs);
    // «جهاز متواضع» (ذاكرة أقل من 12 غيغابايت أو قرص HDD): يقوله الخادم الداخلي في prepare
    let low = stdout.lines().any(|x| x.trim() == "MARSAD_LOW_SPEC=1");
    let sec = secrets(l, &data_root)?;
    let s = |k: &str| sec[k].as_str().unwrap_or_default().to_string();
    // التحديث من ملف: الإصدار الجديد من مجلد البيانات، أو السابق عند الرجوع (updates/active.json)
    let mut act = ops::active(&data_root);
    // ثُبّت مثبِّت أحدث فوق تحديث طُبّق من ملف: يعمل المضمَّن الأحدث، ويبقى مجلد التحديث للسجل
    if ops::superseded(env!("CARGO_PKG_VERSION"), &act) {
        let old = act.as_ref().map(|a| a.version.clone()).unwrap_or_default();
        ops::set_state(&data_root, "superseded",
                       &format!("ثُبّت الإصدار {} فوق التحديث {old} المطبَّق من ملف", env!("CARGO_PKG_VERSION")));
        act = ops::active(&data_root);
    }
    let res = ops::resources_for(&l.resources, &data_root, &ops::chosen_dir(&act));
    let server = res.join("marsad-server").join(format!("marsad-server{EXE}"));

    // 2) قاعدة البيانات المضمَّنة
    report("تشغيل قاعدة البيانات…");
    let pgbin = pg_path(&l.resources.join("pgsql")).join("bin");
    let pg_ctl = pgbin.join(format!("pg_ctl{EXE}"));
    let pg_root = pg_path(&data_root);
    let pg_data = pg_root.join("db");
    let pg_logs = pg_root.join("logs");
    // الإصدار الرئيسي المضمَّن مثبّت (PG_MAJOR)؛ مجلد قاعدة من إصدار آخر يُرقّى بنسخة أمان، أو يتوقف البرنامج دون أن يمسه
    match pgversion::plan(&l.resources, &pg_data) {
        pgversion::Plan::Ready => {}
        pgversion::Plan::Blocked(msg) => return Err(msg),
        pgversion::Plan::Upgrade { from, to, old_bin } => {
            report(&format!("ترقية قاعدة البيانات من PostgreSQL {from} إلى {to}… تُحفظ نسخة كاملة قبلها، وقد يستغرق ذلك دقائق."));
            upgrade_pg(&pg_path(&old_bin), &pgbin, &pg_data, &from, &s("pg_password"), &pg_path(&l.config), &pg_logs)?;
        }
    }
    if !pg_data.join("PG_VERSION").exists() {
        report("إنشاء قاعدة البيانات أول مرة…");
        let pwfile = pg_path(&l.config).join(".pw-init");
        fs::write(&pwfile, s("pg_password")).map_err(|e| e.to_string())?;
        let r = run_quiet(
            Command::new(pgbin.join(format!("initdb{EXE}")))
                .arg("-D").arg(&pg_data)
                .args(["-U", "marsad", "-A", "scram-sha-256", "-E", "UTF8", "--locale=C"])
                .arg(format!("--pwfile={}", pwfile.display())),
            "initdb",
        );
        let _ = fs::remove_file(&pwfile);
        r?;
    }
    // نسخة سابقة لم تُغلق بشكل صحيح؟ أوقفها أولًا (وننتظرها إن كانت تستعيد نفسها بعد انقطاع الكهرباء، لا نقطعها)
    if quiet_status(Command::new(&pg_ctl).arg("status").arg("-D").arg(&pg_data)) {
        report("إغلاق قاعدة بيانات بقيت تعمل من تشغيل سابق… قد يأخذ دقائق إن كانت تستعيد نفسها بعد انقطاع الكهرباء.");
        quiet_status(Command::new(&pg_ctl).arg("stop").arg("-D").arg(&pg_data).args(["-m", "fast", "-w", "-t", "1800"]));
    } else if pg_data.join("postmaster.pid").exists() {
        report("يستعيد قاعدة البيانات بعد انقطاع الكهرباء أو إطفاء غير سليم… قد يأخذ دقائق على قرص بطيء. لا تطفئ الجهاز.");
    }
    let pg_port = free_port(54329);
    rotate_log(&logs, "postgres.log");
    // لا نلتقط مخرجات pg_ctl: خادم القاعدة يرث الأنبوب ويبقيه مفتوحًا فيعلق الانتظار.
    // سجله في postgres.log.
    let started = hidden(
        Command::new(&pg_ctl)
            .arg("start").arg("-D").arg(&pg_data)
            .arg("-o").arg(ops::pg_options(pg_port, low))
            .arg("-l").arg(pg_logs.join("postgres.log"))
            .args(["-w", "-t", "1800"]) // الاستعادة بعد انقطاع الكهرباء على قرص HDD قد تتجاوز 90 ثانية
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null()),
    )
    .status()
    .map_err(|e| format!("تعذّر تشغيل PostgreSQL: {e}"))?;
    if !started.success() {
        let tail = fs::read_to_string(logs.join("postgres.log")).unwrap_or_default();
        let last: Vec<&str> = tail.lines().rev().take(15).collect();
        return Err(format!("تعذّر تشغيل قاعدة البيانات:\n{}", last.into_iter().rev().collect::<Vec<_>>().join("\n")));
    }
    let created = hidden(
        Command::new(pgbin.join(format!("createdb{EXE}")))
            .args(["-h", "127.0.0.1", "-p", &pg_port.to_string(), "-U", "marsad", "marsad"])
            .env("PGPASSWORD", s("pg_password")),
    )
    .output();
    if let Ok(o) = &created {
        let err = String::from_utf8_lossy(&o.stderr);
        if !o.status.success() && !err.contains("already exists") {
            return Err(format!("تعذّر إنشاء القاعدة: {err}"));
        }
    }

    // التحديث من ملف: نسخة من القاعدة كما هي قبل أول تشغيل للإصدار الجديد (نسخ ملفات داخل PostgreSQL، ثوانٍ)،
    // والرجوع يعيد تسميتها «marsad» ويحفظ الحالية باسم آخر (لا يُحذف شيء)
    if let Some(a) = &act {
        let psql = |sql: &str| run_quiet(
            Command::new(pgbin.join(format!("psql{EXE}")))
                .args(["-h", "127.0.0.1", "-p", &pg_port.to_string(), "-U", "marsad", "-d", "postgres", "-v", "ON_ERROR_STOP=1", "-c", sql])
                .env("PGPASSWORD", s("pg_password")),
            "psql",
        );
        let snap = ops::db_snapshot_name(&a.version);
        if a.state == "pending" {
            report(&format!("تجهيز الإصدار {}: نسخة من قاعدة البيانات قبله…", a.version));
            // النسخة بحجم القاعدة كلها على قرص البيانات: لا تُؤخذ إن لم تتسع (يعمل الإصدار السابق كما هو)
            let size = run_quiet(
                Command::new(pgbin.join(format!("psql{EXE}")))
                    .args(["-h", "127.0.0.1", "-p", &pg_port.to_string(), "-U", "marsad", "-d", "postgres", "-At", "-c",
                           "SELECT pg_database_size('marsad')"])
                    .env("PGPASSWORD", s("pg_password")),
                "psql",
            ).ok().and_then(|t| t.trim().parse::<u64>().ok());
            if let (Some(db), Some(free)) = (size, ops::free_bytes(&pg_data)) {
                if !ops::snapshot_fits(db, free) {
                    let gb = |b: u64| format!("{:.1}", b as f64 / 1073741824.0);
                    let why = format!("نسخة القاعدة قبل التحديث تحتاج نحو {} غيغابايت، وفي قرص البيانات {} غيغابايت حرة. \
                                       أفرغ مساحة («صحة النظام» ← «أفرغ المساحة» يحذف نسخ التحديثات القديمة) ثم طبّق التحديث من جديد.",
                                      gb(db + db / 10), gb(free));
                    ops::set_state(&data_root, "failed", &why);
                    return Err(format!("{RETRY}لم يُطبَّق التحديث: {why} يعمل الإصدار السابق."));
                }
            }
            // FILE_COPY: نسخ ملفات القاعدة مباشرة (ثوانٍ إلى دقائق)؛ الافتراضي في PostgreSQL 15+ (WAL_LOG) يكتب القاعدة كلها
            // في سجل المعاملات، وهو أبطأ كثيرًا على قرص HDD
            if let Err(e) = psql(&format!("CREATE DATABASE \"{snap}\" TEMPLATE marsad STRATEGY = FILE_COPY")) {
                if !e.contains("already exists") {
                    ops::set_state(&data_root, "failed", &format!("تعذّرت نسخة القاعدة قبل التحديث: {e}"));
                    return Err(format!("{RETRY}لم يُطبَّق التحديث: تعذّرت نسخة القاعدة قبله. يعمل الإصدار السابق.\n{e}"));
                }
            }
        } else if a.state == "rollback" {
            report(&format!("الرجوع إلى الإصدار {}… القاعدة الحالية تُحفظ باسم آخر ولا تُحذف.", a.previous_version));
            let kept = format!("marsad_after_{}_{}", snap.trim_start_matches("marsad_pre_"), pgversion::stamp_now().replace(|c: char| !c.is_ascii_alphanumeric(), ""));
            psql(&format!("ALTER DATABASE marsad RENAME TO \"{kept}\""))
                .and_then(|_| psql(&format!("ALTER DATABASE \"{snap}\" RENAME TO marsad")))
                .map_err(|e| format!("تعذّر الرجوع إلى الإصدار السابق: {e}"))?;
            ops::set_state(&data_root, if a.reason.is_empty() { "rolled_back" } else { "failed" }, "");
        }
        // تبقى آخر ثلاث نسخ من كل نوع ونسخة الإصدار الحالي (للرجوع)، ويُحذف الأقدم. خطأ هنا لا يوقف البدء.
        let listed = run_quiet(
            Command::new(pgbin.join(format!("psql{EXE}")))
                .args(["-h", "127.0.0.1", "-p", &pg_port.to_string(), "-U", "marsad", "-d", "postgres", "-At", "-c",
                       "SELECT datname FROM pg_database WHERE datname LIKE 'marsad\\_pre\\_%' OR datname LIKE 'marsad\\_after\\_%' ORDER BY oid DESC"])
                .env("PGPASSWORD", s("pg_password")),
            "psql",
        );
        if let Ok(out) = listed {
            let names: Vec<String> = out.lines().map(|x| x.trim().to_string()).filter(|x| !x.is_empty()).collect();
            for old in ops::snapshots_to_drop(&names, &snap) {
                let _ = psql(&format!("DROP DATABASE IF EXISTS \"{old}\""));
            }
        }
    }

    let mut children = Vec::new();

    // 3) محرك البحث
    report("تشغيل محرك البحث…");
    let meili_port = free_port(7701);
    let meili_url = format!("http://127.0.0.1:{meili_port}");
    let search_dir = data_root.join("search");
    let _ = fs::create_dir_all(&search_dir);
    let meili = l.resources.join(format!("meilisearch{EXE}"));
    let mut meili_spec = None;
    if meili.exists() {
        meili_check_index(&meili, &search_dir, report);
        let spec = MeiliSpec { exe: meili.clone(), dir: search_dir.clone(), port: meili_port, key: s("meili_key"), low, logs: logs.clone() };
        children.push(spawn_meili(&spec).map_err(|e| format!("تعذّر تشغيل محرك البحث: {e}"))?);
        meili_spec = Some(spec);
    }

    // 4) الخادم الداخلي (الواجهة والعامل في عملية واحدة)
    report("تشغيل الخادم…");
    // منفذ ثابت (يُحفظ أول مرة): الإضافة والإشارات المرجعية وطابور الميدان مرتبطة بالعنوان ومنفذه
    let port = ops::stable_port(&l.config, &|p| TcpListener::bind(("127.0.0.1", p)).is_ok()).unwrap_or_else(|| free_port(8080));
    let url = format!("http://127.0.0.1:{port}/");
    let mut cmd = Command::new(&server);
    cmd.args(["serve", "--port", &port.to_string()]);
    base_env(&mut cmd);
    cmd.env(
        "MARSAD_DATABASE_URL",
        format!("postgresql+psycopg://marsad:{}@127.0.0.1:{pg_port}/marsad", s("pg_password")),
    )
    .env("MARSAD_STATIC_DIR", res.join("web"))
    .env("PYTHONUTF8", "1")
    .env("PYTHONIOENCODING", "utf-8")
    .env("MARSAD_MEILI_URL", &meili_url)
    .env("MARSAD_MEILI_KEY", s("meili_key"))
    .env("MARSAD_SECRET_KEY", s("secret_key"))
    .stdout(log_file(&logs, "server.log"))
    .stderr(log_file(&logs, "server.log"));
    if low {
        // MARSAD_LOW_SPEC: سياق النموذج المحلي 8192 بدل 16384 (ذاكرة أقل)
        cmd.env("MARSAD_DB_POOL", "3").env("MARSAD_WORKER_MONITOR", "2").env("MARSAD_LOW_SPEC", "1");
    }
    let _ = fs::remove_file(logs.join("startup.json")); // مراحل هذا التشغيل وحده
    let server_child = hidden(&mut cmd).spawn().map_err(|e| format!("تعذّر تشغيل الخادم: {e}"))?;
    ops::job::adopt(&server_child); // هو وما يشغّله (llama-server) يموتون مع البرنامج (Job Object)
    children.push(server_child);

    let mut running = Running { children, pg_ctl, pg_data, url: url.clone(), logs: logs.clone(), meili: meili_spec, meili_restarts: 0 };
    report("انتظار جاهزية البرنامج…");
    // لا مهلة ثابتة: ما دام الخادم حيًا ونسخة الأمان أو الترحيل يتقدّمان ننتظر ونعرض المرحلة (ops.rs)
    let health_url = url.clone();
    let waited = ops::wait_ready(
        &logs,
        &|| wait_health(&health_url, Duration::from_millis(1)),
        &mut || running.children.last_mut().map(|c| matches!(c.try_wait(), Ok(None))).unwrap_or(false),
        report,
    );
    if let Some(a) = &act {
        if a.state == "pending" {
            if matches!(waited, ops::Wait::Ready) {
                ops::set_state(&data_root, "active", "");
            } else {
                stop(running);
                let why = ops::log_tail(&logs.join("server.log"), 8);
                ops::set_state(&data_root, "rollback", &format!("لم يبدأ الإصدار {}: {}", a.version, why.lines().last().unwrap_or("")));
                return Err(format!("{RETRY}لم يبدأ الإصدار الجديد {}. يرجع البرنامج وحده إلى الإصدار السابق…", a.version));
            }
        }
    }
    if !matches!(waited, ops::Wait::Ready) {
        stop(running);
        // فحص ما قبل التحديث (مساحة القرص والذاكرة لنسخة الأمان) يكتب سببه هنا بلغة مفهومة
        if let Ok(why) = fs::read_to_string(logs.join("update-blocked.txt")) {
            if !why.trim().is_empty() {
                return Err(why.trim().to_string());
            }
        }
        return Err(format!("لم يستجب الخادم. السجلات في:\n{}", logs.display()));
    }
    Ok(running)
}

/// pg_upgrade من الإصدار القديم إلى المضمَّن. المجلد القديم يُعاد تسميته ويبقى (نسخة الأمان، ولا يُحذف)،
/// وإن فشلت الترقية يعود باسمه الأصلي ويُترك ما أُنشئ جانبًا باسم «فشلت الترقية».
fn upgrade_pg(old_bin: &Path, new_bin: &Path, pg_data: &Path, from: &str, password: &str, config: &Path, logs: &Path) -> Result<(), String> {
    let old_ctl = old_bin.join(format!("pg_ctl{EXE}"));
    if quiet_status(Command::new(&old_ctl).arg("status").arg("-D").arg(pg_data)) {
        quiet_status(Command::new(&old_ctl).arg("stop").arg("-D").arg(pg_data).args(["-m", "fast", "-w"]));
    }
    let stamp = pgversion::stamp_now();
    let kept = pgversion::backup_dir(pg_data, from, &stamp);
    fs::rename(pg_data, &kept).map_err(|e| format!("تعذّر حفظ نسخة من قاعدة البيانات قبل الترقية ({e}). لم يُغيَّر شيء."))?;
    let restore = |why: String| -> String {
        if pg_data.exists() {
            let failed = pg_data.with_file_name(format!("db - فشلت الترقية {stamp}"));
            let _ = fs::rename(pg_data, failed);
        }
        match fs::rename(&kept, pg_data) {
            Ok(_) => format!("تعذّرت ترقية قاعدة البيانات، فأُعيدت كما كانت دون تغيير.\n{why}\nالسجل في: {}", logs.display()),
            Err(e) => format!("تعذّرت ترقية قاعدة البيانات ({why}). بياناتك محفوظة كاملة في:\n{}\n(أعد تسميته «db» ليعود: {e})", kept.display()),
        }
    };
    let pwfile = config.join(".pw-init");
    fs::write(&pwfile, password).map_err(|e| restore(e.to_string()))?;
    let init = run_quiet(
        Command::new(new_bin.join(format!("initdb{EXE}")))
            .arg("-D").arg(pg_data)
            .args(["-U", "marsad", "-A", "scram-sha-256", "-E", "UTF8", "--locale=C"])
            .arg(format!("--pwfile={}", pwfile.display())),
        "initdb",
    );
    let _ = fs::remove_file(&pwfile);
    init.map_err(|e| restore(e))?;
    let (p_old, p_new) = (free_port(50432), free_port(50433));
    let out = hidden(
        Command::new(new_bin.join(format!("pg_upgrade{EXE}")))
            .arg("-b").arg(old_bin).arg("-B").arg(new_bin)
            .arg("-d").arg(pg_path(&kept)).arg("-D").arg(pg_data)
            .args(["-U", "marsad", "-p", &p_old.to_string(), "-P", &p_new.to_string()])
            .env("PGPASSWORD", password)
            .current_dir(logs),
    )
    .output()
    .map_err(|e| restore(format!("تعذّر تشغيل pg_upgrade: {e}")))?;
    let _ = fs::write(logs.join("pg_upgrade.log"), [&out.stdout[..], &out.stderr[..]].concat());
    if !out.status.success() {
        return Err(restore(String::from_utf8_lossy(&out.stdout).lines().rev().take(8).collect::<Vec<_>>().join("\n")));
    }
    Ok(())
}

fn stop(mut r: Running) {
    ops::job::terminate_all(); // الخادم ومحرك البحث وما شغّله الخادم (llama-server) معًا
    for c in r.children.iter_mut() {
        let _ = c.kill();
        let _ = c.wait();
    }
    quiet_status(Command::new(&r.pg_ctl).arg("stop").arg("-D").arg(&r.pg_data).args(["-m", "fast", "-w"]));
}

// ---------- حالة البرنامج والنافذة ----------

struct AppState {
    running: Mutex<Option<Running>>,
    gen: AtomicU64,
    fails: AtomicU64,
}

fn show_main(app: &AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.show();
        let _ = w.unminimize();
        let _ = w.set_focus();
    }
}

fn splash(app: &AppHandle, func: &str, text: &str) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.eval(&format!("window.{func} && window.{func}({})", serde_json::to_string(text).unwrap()));
    }
}

fn boot(app: AppHandle) {
    let l = layout();
    let report = |t: &str| splash(&app, "marsadStatus", t);
    let gen = app.state::<AppState>().gen.fetch_add(1, Ordering::SeqCst) + 1;
    let mut result = start(&l, &report);
    if let Err(e) = &result {
        if let Some(msg) = e.strip_prefix(RETRY) {
            report(msg);
            result = start(&l, &report); // الإصدار السابق (والقاعدة التي سبقت التحديث)
        }
    }
    match result {
        Ok(r) => {
            let url = r.url.clone();
            if let Err(e) = grant_server(&app, &url) {
                splash(&app, "marsadError", &format!("تعذّر منح صلاحيات الواجهة: {e}"));
                return;
            }
            *app.state::<AppState>().running.lock().unwrap() = Some(r);
            if let Some(w) = app.get_webview_window("main") {
                if let Ok(u) = url.parse() {
                    let _ = w.navigate(u);
                }
            }
            let a = app.clone();
            std::thread::spawn(move || watchdog(a, gen));
        }
        Err(e) => splash(&app, "marsadError", e.trim_start_matches(RETRY)),
    }
}

/// المراقب: كل خمس ثوانٍ يسأل هل ما زال الخادم الداخلي ومحرك البحث يعملان. من توقف (نفدت الذاكرة، عطل) يُعاد تشغيل
/// البرنامج كله (حتى 3 مرات بمهلة تطول)، ثم تظهر «توقف الخادم الداخلي» مع آخر سطور سجله، بدل صفحة ميتة دون رسالة.
fn watchdog(app: AppHandle, gen: u64) {
    let mut ticks = 0u64;
    loop {
        std::thread::sleep(Duration::from_secs(5));
        if app.state::<AppState>().gen.load(Ordering::SeqCst) != gen {
            return; // أُعيد التشغيل من مكان آخر: لهذا التشغيل مراقبه
        }
        ticks += 1;
        if ticks == 120 {
            app.state::<AppState>().fails.store(0, Ordering::SeqCst); // عشر دقائق دون توقف: يبدأ العدّ من جديد
        }
        let dead = {
            let st = app.state::<AppState>();
            let mut g = st.running.lock().unwrap();
            match g.as_mut() {
                None => return,
                Some(r) => {
                    let server_alive = r.children.last_mut().map(|c| matches!(c.try_wait(), Ok(None))).unwrap_or(false);
                    let search_alive = if r.meili.is_some() && r.children.len() > 1 {
                        r.children.first_mut().map(|c| matches!(c.try_wait(), Ok(None)))
                    } else {
                        None
                    };
                    match ops::which_dead(server_alive, search_alive) {
                        ops::Dead::None => None,
                        ops::Dead::Server => Some(r.logs.clone()),
                        ops::Dead::Search => {
                            // محرك البحث وحده: يُعاد تشغيله (حتى 3 مرات)، ثم يعمل البحث من القاعدة (أبطأ) دون إيقاف البرنامج.
                            // «صحة النظام» تقول «محرك البحث لا يجيب؛ البحث يعمل من القاعدة».
                            ops::record_crash(&r.logs, "search");
                            r.meili_restarts += 1;
                            let again = if r.meili_restarts <= ops::MEILI_RESTARTS { r.meili.as_ref().and_then(|m| spawn_meili(m).ok()) } else { None };
                            match again {
                                Some(c) => r.children[0] = c,
                                None => {
                                    let mut c = r.children.remove(0);
                                    let _ = c.wait();
                                    r.meili = None;
                                }
                            }
                            None
                        }
                    }
                }
            }
        };
        let Some(logs) = dead else { continue };
        let fails = app.state::<AppState>().fails.fetch_add(1, Ordering::SeqCst) + 1;
        let n = ops::record_crash(&logs, "server");
        if fails > 3 {
            shutdown(&app);
            let tail = ops::log_tail(&logs.join("server.log"), 15);
            splash(&app, "marsadError", &format!(
                "توقف الخادم الداخلي ({n} مرة). أعد التشغيل من الأيقونة بجانب الساعة، وإن تكرر فأرسل ملفات السجل للمسؤول:\n{}\n\nآخر السجل:\n{tail}",
                logs.display()));
            return;
        }
        std::thread::sleep(Duration::from_secs(5 * fails));
        let a = app.clone();
        restart(a); // يبدأ مراقبًا جديدًا ويعيد العدّ من جديد
        return;
    }
}

/// صلاحيات البرنامج (اختيار مجلد، نافذة مستقلة، إعادة التشغيل) لصفحات الخادم الداخلي على منفذه هذا بالضبط،
/// لا لأي برنامج آخر يعمل على 127.0.0.1 بمنفذ غيره.
fn grant_server(app: &AppHandle, url: &str) -> Result<(), String> {
    use tauri::ipc::CapabilityBuilder;

    let origin = url.trim_end_matches('/');
    let port = origin.rsplit(':').next().unwrap_or("0");
    app.add_capability(
        CapabilityBuilder::new(format!("server-{port}"))
            .window("main")
            .remote(format!("{origin}/*"))
            .permission("core:default")
            .permission("dialog:default")
            .permission("core:webview:allow-create-webview-window"),
    )
    .map_err(|e| e.to_string())
}

fn shutdown(app: &AppHandle) {
    if let Some(r) = app.state::<AppState>().running.lock().unwrap().take() {
        stop(r);
    }
}

fn current_url(app: &AppHandle) -> Option<String> {
    app.state::<AppState>().running.lock().unwrap().as_ref().map(|r| r.url.clone())
}

fn open_browser(url: &str) {
    #[cfg(windows)]
    let _ = hidden(Command::new("cmd").args(["/C", "start", "", url])).spawn();
    #[cfg(not(windows))]
    let _ = Command::new("xdg-open").arg(url).spawn();
}

fn restart(app: AppHandle) {
    if let Some(w) = app.get_webview_window("main") {
        let _ = w.navigate("tauri://localhost/index.html".parse().unwrap());
    }
    shutdown(&app);
    boot(app);
}

// ---------- أوامر تستدعيها الواجهة ----------

#[tauri::command]
async fn pick_folder(app: AppHandle) -> Option<String> {
    use tauri_plugin_dialog::DialogExt;
    app.dialog()
        .file()
        .set_title("اختر مجلد البيانات")
        .blocking_pick_folder()
        .and_then(|p| p.into_path().ok())
        .map(|p| p.to_string_lossy().into_owned())
}

#[tauri::command]
async fn restart_services(app: AppHandle) {
    std::thread::spawn(move || restart(app));
}

/// رابط خارجي (محرك بحث بالصورة، موقع مصدر…) يُفتح في المتصفح الافتراضي: نافذة البرنامج لا تفتح «تبويبًا جديدًا»
/// وحدها، فكان الضغط على «Google Lens» وأمثاله لا يفعل شيئًا. http وhttps فقط، ودون المرور بـ cmd
/// (رمز & في الرابط يقطعه cmd).
#[tauri::command]
fn open_external(url: String) -> Result<(), String> {
    let u = url.trim();
    let ok = (u.starts_with("https://") || u.starts_with("http://")) && u.len() < 8192 && !u.chars().any(|c| c.is_control());
    if !ok {
        return Err("رابط غير مقبول".into());
    }
    #[cfg(windows)]
    let r = hidden(&mut Command::new("rundll32")).args(["url.dll,FileProtocolHandler", u]).spawn();
    #[cfg(not(windows))]
    let r = Command::new("xdg-open").arg(u).spawn();
    r.map(|_| ()).map_err(|e| e.to_string())
}

#[tauri::command]
fn desktop_info() -> Value {
    let l = layout();
    json!({"portable": l.portable, "config": l.config, "exe_dir": l.exe_dir, "version": env!("CARGO_PKG_VERSION")})
}

// ---------- الفحص الآلي ----------

fn selftest() -> i32 {
    let l = layout();
    if let Err(e) = first_run_files(&l) {
        eprintln!("{e}");
        return 1;
    }
    match start(&l, &|t| println!("{t}")) {
        Ok(r) => {
            let body = ureq::get(&format!("{}api/setup", r.url)).call().ok().and_then(|x| x.into_string().ok());
            let page = ureq::get(&r.url).call().ok().and_then(|x| x.into_string().ok()).unwrap_or_default();
            stop(r);
            let ok = body.as_deref().map(|b| b.contains("needs_setup")).unwrap_or(false) && page.contains("مرصد التحقق");
            println!("{}", if ok { "SELFTEST OK" } else { "SELFTEST FAILED" });
            if ok { 0 } else { 1 }
        }
        Err(e) => {
            eprintln!("SELFTEST FAILED: {e}");
            1
        }
    }
}

// ---------- البداية ----------

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.iter().any(|a| a == "--selftest") {
        std::process::exit(selftest());
    }
    let minimized = args.iter().any(|a| a == "--minimized");

    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| show_main(app)))
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_autostart::init(
            tauri_plugin_autostart::MacosLauncher::LaunchAgent,
            Some(vec!["--minimized"]),
        ))
        .manage(AppState { running: Mutex::new(None), gen: AtomicU64::new(0), fails: AtomicU64::new(0) })
        .invoke_handler(tauri::generate_handler![pick_folder, restart_services, desktop_info, open_external])
        .setup(move |app| {
            let l = layout();
            let first = first_run_files(&l).unwrap_or(false);
            let handle = app.handle().clone();
            let open = MenuItem::with_id(&handle, "open", "فتح مرصد التحقق", true, None::<&str>)?;
            let browser = MenuItem::with_id(&handle, "browser", "فتح في المتصفح", true, None::<&str>)?;
            let auto = CheckMenuItem::with_id(
                &handle, "autostart", "التشغيل مع ويندوز", true,
                app.autolaunch().is_enabled().unwrap_or(false), None::<&str>,
            )?;
            let restart_i = MenuItem::with_id(&handle, "restart", "إعادة التشغيل", true, None::<&str>)?;
            let quit = MenuItem::with_id(&handle, "quit", "إيقاف البرنامج والخروج", true, None::<&str>)?;
            let sep = PredefinedMenuItem::separator(&handle)?;
            let menu = Menu::with_items(&handle, &[&open, &browser, &auto, &sep, &restart_i, &quit])?;
            let auto_item = auto.clone();
            if first && !l.portable {
                // نسأل بدل التفعيل الصامت: على حاسوب متواضع قد لا يريد الصحفي أن يبدأ البرنامج مع كل تشغيل
                let (h, item) = (handle.clone(), auto.clone());
                std::thread::spawn(move || {
                    use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
                    let yes = h.dialog()
                        .message("هل يبدأ مرصد التحقق مع تشغيل ويندوز؟ هكذا يستمر رصد المصادر دون أن تفتحه بنفسك. يمكنك تغيير ذلك لاحقًا من الأيقونة بجانب الساعة ← «التشغيل مع ويندوز».\n\nموافق = نعم، إلغاء = لا")
                        .title("التشغيل مع ويندوز")
                        .kind(MessageDialogKind::Info)
                        .buttons(MessageDialogButtons::OkCancel)
                        .blocking_show();
                    if yes && h.autolaunch().enable().is_ok() {
                        let _ = item.set_checked(true);
                    }
                });
            }
            TrayIconBuilder::with_id("marsad")
                .icon(app.default_window_icon().unwrap().clone())
                .tooltip("مرصد التحقق")
                .menu(&menu)
                .on_menu_event(move |app, ev| match ev.id().as_ref() {
                    "open" => show_main(app),
                    "browser" => {
                        if let Some(u) = current_url(app) {
                            open_browser(&u);
                        }
                    }
                    "autostart" => {
                        let al = app.autolaunch();
                        let on = al.is_enabled().unwrap_or(false);
                        let _ = if on { al.disable() } else { al.enable() };
                        let _ = auto_item.set_checked(!on);
                    }
                    "restart" => {
                        let a = app.clone();
                        std::thread::spawn(move || restart(a));
                    }
                    "quit" => app.exit(0),
                    _ => {}
                })
                .build(app)?;
            if minimized {
                if let Some(w) = app.get_webview_window("main") {
                    let _ = w.hide();
                }
            }
            std::thread::spawn(move || boot(handle));
            Ok(())
        })
        .on_window_event(|w, e| {
            // إغلاق النافذة يخفيها فقط: يبقى الرصد يعمل، والخروج من أيقونة الساعة
            if let WindowEvent::CloseRequested { api, .. } = e {
                api.prevent_close();
                let _ = w.hide();
                // أول مرة فقط: يعرف الصحفي أن البرنامج لم يُغلق (يبقى الرصد يعمل)
                let flag = layout().config.join("hidden-once");
                if !flag.exists() {
                    let _ = fs::write(&flag, b"1");
                    use tauri_plugin_dialog::{DialogExt, MessageDialogKind};
                    w.app_handle().dialog()
                        .message("مرصد التحقق ما زال يعمل في الخلفية ليستمر الرصد. افتحه من أيقونته بجانب الساعة، وللخروج تمامًا: «إيقاف البرنامج والخروج».")
                        .title("يعمل في الخلفية")
                        .kind(MessageDialogKind::Info)
                        .show(|_| {});
                }
            }
        })
        .build(tauri::generate_context!())
        .expect("تعذّر تشغيل مرصد التحقق")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                shutdown(app);
            }
        });
}
