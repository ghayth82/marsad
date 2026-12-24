// إصدار PostgreSQL المضمَّن وإصدار مجلد القاعدة على الجهاز (مكتبة المعايير وحدها، فتُفحص دون Tauri).
//
// المُثبِّت يضم إصدارًا رئيسيًا واحدًا مثبّتًا (resources/pgsql/PG_MAJOR، يكتبه desktop.yml). مجلد القاعدة يحمل
// إصداره في PG_VERSION. إن اختلفا (تحديث البرنامج رفع الإصدار الرئيسي):
// - إن كانت ملفات الإصدار القديم مرفقة (resources/pgsql-<القديم>)، يُرقّى المجلد بـ pg_upgrade بعد نسخة أمان:
//   المجلد القديم يُعاد تسميته (لا يُحذف)، وتُنشأ قاعدة جديدة، وتُنقل إليها البيانات. إن فشل أي شيء يعود المجلد كما كان.
// - وإلا لا يُمس شيء، ويظهر للمستخدم ما حدث وماذا يفعل.

use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, PartialEq)]
pub enum Plan {
    /// مجلد جديد أو الإصدار نفسه
    Ready,
    /// يُرقّى من الإصدار القديم بملفاته المرفقة
    Upgrade { from: String, to: String, old_bin: PathBuf },
    /// لا يمكن الترقية هنا: رسالة للمستخدم
    Blocked(String),
}

pub fn major_of(s: &str) -> String {
    s.trim().split(|c: char| c == '.' || c.is_whitespace()).next().unwrap_or("").to_string()
}

/// الإصدار الرئيسي المضمَّن: من PG_MAJOR بجانب الملفات، وإلا من share/postgres.bki ليس متاحًا فنعيد ""
pub fn bundled_major(pgsql: &Path) -> String {
    fs::read_to_string(pgsql.join("PG_MAJOR")).map(|s| major_of(&s)).unwrap_or_default()
}

pub fn data_major(pg_data: &Path) -> Option<String> {
    fs::read_to_string(pg_data.join("PG_VERSION")).ok().map(|s| major_of(&s))
}

pub fn plan(resources: &Path, pg_data: &Path) -> Plan {
    let to = bundled_major(&resources.join("pgsql"));
    let from = match data_major(pg_data) {
        None => return Plan::Ready,
        Some(v) => v,
    };
    if to.is_empty() || from == to {
        return Plan::Ready; // بناء قديم بلا PG_MAJOR: لا نحكم
    }
    let old_bin = resources.join(format!("pgsql-{from}")).join("bin");
    if from.parse::<u32>().unwrap_or(0) > to.parse::<u32>().unwrap_or(0) {
        return Plan::Blocked(format!(
            "قاعدة البيانات على هذا الجهاز من إصدار أحدث (PostgreSQL {from}) من المضمَّن في هذا البرنامج ({to}).\n\
             لم يُغيَّر شيء. ثبّت الإصدار الأحدث من «مرصد التحقق» ثم شغّله."
        ));
    }
    if old_bin.join(exe("pg_ctl")).exists() {
        return Plan::Upgrade { from, to, old_bin };
    }
    Plan::Blocked(format!(
        "قاعدة البيانات على هذا الجهاز من PostgreSQL {from}، وهذا الإصدار من البرنامج يضم {to} دون أداة الترقية من {from}.\n\
         لم يُغيَّر شيء في بياناتك. ثبّت الإصدار السابق من البرنامج وأنشئ «ملف النقل» من «الإدارة ← النظام»، \
         ثم ثبّت هذا الإصدار واستورد الملف. أو راسل من يدير البرنامج."
    ))
}

pub fn exe(name: &str) -> String {
    if cfg!(windows) { format!("{name}.exe") } else { name.to_string() }
}

/// اسم مجلد نسخة الأمان بجانب مجلد القاعدة، لا يستبدل مجلدًا موجودًا
pub fn backup_dir(pg_data: &Path, from: &str, stamp: &str) -> PathBuf {
    let parent = pg_data.parent().unwrap_or(Path::new("."));
    let mut n = 1;
    loop {
        let name = if n == 1 { format!("db - PostgreSQL {from} - قبل الترقية {stamp}") } else { format!("db - PostgreSQL {from} - قبل الترقية {stamp} ({n})") };
        let p = parent.join(name);
        if !p.exists() {
            return p;
        }
        n += 1;
    }
}

/// «2026-12-24 1030» بتوقيت UTC (دون مكتبة تواريخ)
pub fn stamp_now() -> String {
    let secs = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0) as i64;
    stamp(secs)
}

pub fn stamp(secs: i64) -> String {
    let days = secs.div_euclid(86400);
    let rem = secs.rem_euclid(86400);
    // من الأيام منذ 1970 إلى التاريخ المدني (Howard Hinnant)
    let z = days + 719468;
    let era = z.div_euclid(146097);
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = if m <= 2 { y + 1 } else { y };
    format!("{y:04}-{m:02}-{d:02} {:02}{:02}", rem / 3600, (rem % 3600) / 60)
}

#[cfg(test)]
mod tests {
    #[test]
    fn stamps() {
        assert_eq!(super::stamp(0), "1970-01-01 0000");
        assert_eq!(super::stamp(1798108200), "2026-12-24 1030");
    }

    use super::*;

    fn tmp(name: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("marsad-pgv-{name}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn majors() {
        assert_eq!(major_of("17\n"), "17");
        assert_eq!(major_of("16.4"), "16");
        assert_eq!(major_of("postgres (PostgreSQL) 17.2"), "postgres");
    }

    #[test]
    fn same_or_new_is_ready() {
        let r = tmp("ready");
        fs::create_dir_all(r.join("pgsql")).unwrap();
        fs::write(r.join("pgsql/PG_MAJOR"), "17").unwrap();
        let d = r.join("db");
        assert_eq!(plan(&r, &d), Plan::Ready);
        fs::create_dir_all(&d).unwrap();
        fs::write(d.join("PG_VERSION"), "17\n").unwrap();
        assert_eq!(plan(&r, &d), Plan::Ready);
    }

    #[test]
    fn older_without_binaries_is_blocked_and_with_them_upgrades() {
        let r = tmp("old");
        fs::create_dir_all(r.join("pgsql")).unwrap();
        fs::write(r.join("pgsql/PG_MAJOR"), "18").unwrap();
        let d = r.join("db");
        fs::create_dir_all(&d).unwrap();
        fs::write(d.join("PG_VERSION"), "17\n").unwrap();
        assert!(matches!(plan(&r, &d), Plan::Blocked(m) if m.contains("PostgreSQL 17")));
        fs::create_dir_all(r.join("pgsql-17/bin")).unwrap();
        fs::write(r.join("pgsql-17/bin").join(exe("pg_ctl")), "").unwrap();
        assert!(matches!(plan(&r, &d), Plan::Upgrade { ref from, ref to, .. } if from == "17" && to == "18"));
    }

    #[test]
    fn newer_data_is_blocked() {
        let r = tmp("new");
        fs::create_dir_all(r.join("pgsql")).unwrap();
        fs::write(r.join("pgsql/PG_MAJOR"), "17").unwrap();
        let d = r.join("db");
        fs::create_dir_all(&d).unwrap();
        fs::write(d.join("PG_VERSION"), "18").unwrap();
        assert!(matches!(plan(&r, &d), Plan::Blocked(m) if m.contains("أحدث")));
    }

    #[test]
    fn backup_dir_never_reuses() {
        let r = tmp("bk");
        let d = r.join("db");
        let a = backup_dir(&d, "17", "2026-12-24");
        fs::create_dir_all(&a).unwrap();
        let b = backup_dir(&d, "17", "2026-12-24");
        assert_ne!(a, b);
    }
}
