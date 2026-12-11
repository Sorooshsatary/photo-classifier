"""مسابقه خرید و فروش عکس — مرجع داده: SQLite (بدون گوگل‌شیت).

همه‌چیز از صفر داخل سایت ساخته و خوانده می‌شود:
- گروه‌ها: همان حساب‌های boy-1..20 و girl-1..20 (از passwords.xlsx) + گروه‌های
  سفارشی که ادمین می‌سازد. هر گروه موجودی نقد، دارایی و دفتر خرید/فروش دارد.
- عکس‌ها: پوشه all-photo/ اسکن می‌شود؛ شماره عکس از اسم فایل خوانده می‌شود
  (اولین عدد داخل اسم، مثلا 12.jpg یا photo-12.jpg -> 12).
- تست: پوشه test/ اسکن می‌شود؛ اگر عکس تست داخل زیرپوشه‌ای به اسم یکی از
  دسته‌ها باشد، دقت هم حساب می‌شود، وگرنه فقط برچسب + اطمینان برمی‌گردد.
- خرید: در یک تراکنش انجام می‌شود؛ هر عکس را چند گروه (و حتی یک گروه چندبار)
  می‌توانند بخرند، پول گروه کم می‌شود، یک کپی یکتا به دیتاست آموزشی آن گروه
  (در دسته واقعی شماره عکس، و برای شماره‌های خارج از بازه در دسته انتخاب‌شده)
  و به دیتاست سراسری اضافه می‌شود و ردیف دفتر ثبت می‌شود.
- فروش: برگشت به بانک با نرخ sellback_rate ضربدر قیمت خرید، و حذف همان نسخه
  از دیتاست گروه و دیتاست سراسری.
"""
from __future__ import annotations

import atexit
import contextlib
import json
import math
import os
import random
import re
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from model_engine import SUPPORTED_EXTS, list_images
from photo_pools import POOLS, fake_photo_file, get_pool_spec, photo_pool_tag

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
ALL_PHOTO = ROOT / "all-photo"
TEST_DIR = ROOT / "test"
TEST_HARD_DIR = ROOT / "test-hard"
GROUP_DATASET = ROOT / "dataset_groups"
GLOBAL_DATASET = ROOT / "dataset"
DB_PATH = DATA_DIR / "competition.db"
GROUP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
# تیم‌های حذف‌شده در جدول deleted_groups در همین SQLite ثبت می‌شوند تا با
# ری‌استارت سرور دوباره ساخته نشوند.

DEFAULT_SETTINGS = {
    "starting_capital": "1000",
    "default_photo_price": "60",
    "custom_photo_price": "60",
    "pool1_price": "30",
    "pool2_price": "40",
    "test_photo_price": "100",
    "sellback_rate": "0.8",
    "question_price": "10",
    "max_active_questions": "3",
    "show_per_class_correct": "0",
    "show_per_class_photos": "0",
    "test_reward_per_photo": "10",
}

_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def parse_photo_number(filename: str) -> int | None:
    match = re.search(r"(\d+)", Path(filename).stem)
    return int(match.group(1)) if match else None


def parse_numbers(text: str) -> list[int]:
    """«5, 12-15, 20» -> [5, 12, 13, 14, 15, 20] (مرتب، بدون تکرار)."""
    out: list[int] = []
    for part in str(text or "").replace("،", ",").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, _, b = part.partition("-")
            try:
                lo, hi = int(a), int(b)
            except ValueError:
                raise ValueError(f"شماره نامعتبر: {part}")
            if lo > hi or lo < 0:
                raise ValueError(f"بازه نامعتبر: {part}")
            out.extend(range(lo, hi + 1))
        else:
            try:
                out.append(int(part))
            except ValueError:
                raise ValueError(f"شماره نامعتبر: {part}")
    return sorted(set(out))


@contextlib.contextmanager
def _connect():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db() -> None:
    with _lock, _connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS groups (
                id TEXT PRIMARY KEY, name TEXT NOT NULL,
                cash REAL NOT NULL, starting_capital REAL NOT NULL,
                created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS photos (
                number INTEGER PRIMARY KEY, filename TEXT NOT NULL,
                rel_path TEXT NOT NULL, price REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'available',
                owner TEXT, bought_price REAL, bought_at TEXT,
                class_index INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT NOT NULL, photo_number INTEGER NOT NULL,
                type TEXT NOT NULL, price REAL NOT NULL,
                balance_after REAL NOT NULL, note TEXT DEFAULT '',
                created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS test_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT, model TEXT NOT NULL, total INTEGER NOT NULL,
                avg_confidence REAL, counts TEXT NOT NULL DEFAULT '{}',
                accuracy REAL, correct INTEGER NOT NULL DEFAULT 0,
                scored INTEGER NOT NULL DEFAULT 0,
                epochs INTEGER,
                created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS test_run_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id INTEGER NOT NULL,
                photo_number INTEGER,
                file TEXT NOT NULL,
                label TEXT NOT NULL,
                predicted_index INTEGER,
                truth INTEGER,
                confidence REAL);
            CREATE INDEX IF NOT EXISTS idx_test_run_items_run_id ON test_run_items(run_id);
            CREATE TABLE IF NOT EXISTS holdings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT NOT NULL,
                photo_number INTEGER NOT NULL,
                bought_price REAL NOT NULL,
                class_index INTEGER NOT NULL,
                bought_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS bought_test_photos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT NOT NULL,
                file TEXT NOT NULL,
                bought_price REAL NOT NULL,
                bought_at TEXT NOT NULL,
                UNIQUE(group_id, file));
            CREATE TABLE IF NOT EXISTS pool_draws (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT NOT NULL,
                pool_id TEXT NOT NULL,
                slot INTEGER NOT NULL,
                is_fake INTEGER NOT NULL DEFAULT 0,
                photo_number INTEGER,
                fake_file TEXT,
                bought_price REAL NOT NULL,
                drawn_at TEXT NOT NULL,
                UNIQUE(group_id, pool_id, slot));
            CREATE TABLE IF NOT EXISTS deleted_groups (
                id TEXT PRIMARY KEY, deleted_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT NOT NULL,
                question_number INTEGER NOT NULL,
                bought_price REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                score REAL,
                bought_at TEXT NOT NULL,
                submitted_at TEXT,
                graded_at TEXT);
            """
        )
        # مهاجرت دیتابیس‌های قدیمی: ستون‌های درست/دارای برچسب و دور آموزش را اضافه کن
        existing = [r[1] for r in conn.execute("PRAGMA table_info(test_runs)").fetchall()]
        for col in ("correct", "scored"):
            if col not in existing:
                conn.execute(f"ALTER TABLE test_runs ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
        if "epochs" not in existing:
            conn.execute("ALTER TABLE test_runs ADD COLUMN epochs INTEGER")
        if "test_set" not in existing:
            conn.execute("ALTER TABLE test_runs ADD COLUMN test_set TEXT NOT NULL DEFAULT 'test'")
        if "awarded_score" not in existing:
            conn.execute("ALTER TABLE test_runs ADD COLUMN awarded_score REAL")
        if "awarded_at" not in existing:
            conn.execute("ALTER TABLE test_runs ADD COLUMN awarded_at TEXT")
        if "awarded_reward_per_photo" not in existing:
            conn.execute("ALTER TABLE test_runs ADD COLUMN awarded_reward_per_photo REAL")
        existing_items = [r[1] for r in conn.execute("PRAGMA table_info(test_run_items)").fetchall()]
        if "test_set" not in existing_items:
            conn.execute("ALTER TABLE test_run_items ADD COLUMN test_set TEXT NOT NULL DEFAULT 'test'")
        existing_q = [r[1] for r in conn.execute("PRAGMA table_info(questions)").fetchall()]
        if "submitted_at" not in existing_q:
            conn.execute("ALTER TABLE questions ADD COLUMN submitted_at TEXT")
        # مهاجرت به خرید چندباره: هر عکس فروخته‌شده قدیمی یک ردیف دارایی می‌شود،
        # بعد ستون‌های مالک/وضعیت روی photos خالی می‌شوند و دیگر منبع حقیقت نیستند.
        migrated = conn.execute(
            "SELECT number, owner, bought_price, class_index, bought_at FROM photos "
            "WHERE status='sold' AND owner IS NOT NULL"
        ).fetchall()
        for m in migrated:
            conn.execute(
                "INSERT INTO holdings(group_id, photo_number, bought_price, "
                "class_index, bought_at) VALUES(?, ?, ?, ?, ?)",
                (m["owner"], m["number"], m["bought_price"] or 0,
                 m["class_index"], m["bought_at"] or _now()),
            )
        if migrated:
            conn.execute(
                "UPDATE photos SET status='available', owner=NULL, "
                "bought_price=NULL, bought_at=NULL")
        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (key, value)
            )


def _parse_bool_setting(value) -> bool:
    if isinstance(value, bool):
        return value
    s = str(value).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off", ""):
        return False
    raise ValueError("مقدار بولی نامعتبر است.")


def get_settings() -> dict:
    init_db()
    with _connect() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    out = dict(DEFAULT_SETTINGS)
    out.update({r["key"]: r["value"] for r in rows})
    return {
        "starting_capital": float(out["starting_capital"]),
        "default_photo_price": float(out["default_photo_price"]),
        "custom_photo_price": float(out["custom_photo_price"]),
        "pool1_price": float(out["pool1_price"]),
        "pool2_price": float(out["pool2_price"]),
        "test_photo_price": float(out["test_photo_price"]),
        "sellback_rate": float(out["sellback_rate"]),
        "question_price": float(out["question_price"]),
        "max_active_questions": int(float(out["max_active_questions"])),
        "show_per_class_correct": _parse_bool_setting(out.get("show_per_class_correct", "0")),
        "show_per_class_photos": _parse_bool_setting(out.get("show_per_class_photos", "0")),
        "test_reward_per_photo": float(out["test_reward_per_photo"]),
    }


def set_settings(**kwargs) -> dict:
    init_db()
    allowed = {
        "starting_capital",
        "default_photo_price",
        "custom_photo_price",
        "pool1_price",
        "pool2_price",
        "test_photo_price",
        "sellback_rate",
        "question_price",
        "max_active_questions",
        "show_per_class_correct",
        "show_per_class_photos",
        "test_reward_per_photo",
    }
    parsed: dict[str, str] = {}
    for key, value in kwargs.items():
        if key not in allowed or value is None:
            continue
        if key in ("show_per_class_correct", "show_per_class_photos"):
            parsed[key] = "1" if _parse_bool_setting(value) else "0"
            continue
        num = float(value)
        if not math.isfinite(num):
            raise ValueError("مقدار نامعتبر است.")
        if key != "sellback_rate" and num < 0:
            raise ValueError("مقدار نمی‌تواند منفی باشد.")
        if key == "sellback_rate" and not (0.0 <= num <= 1.0):
            raise ValueError("نرخ فروش برگشتی باید بین ۰ تا ۱ باشد.")
        if key == "max_active_questions":
            if num != int(num):
                raise ValueError("حداکثر تعداد سوال همزمان باید عدد صحیح باشد.")
            parsed[key] = str(int(num))
            continue
        parsed[key] = str(num)
    with _lock, _connect() as conn:
        for key, value in parsed.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
    schedule_excel_backup()
    return get_settings()


def _migrate_deleted_groups_file() -> None:
    """مهاجرت یک‌باره از فایل قدیمی data/deleted_groups.json به جدول SQLite."""
    old_file = DATA_DIR / "deleted_groups.json"
    if not old_file.exists():
        return
    try:
        data = json.loads(old_file.read_text(encoding="utf-8"))
    except ValueError:
        data = None
    if isinstance(data, dict):
        data = data.get("deleted_groups", [])
    ids = {str(g).strip() for g in (data or []) if str(g).strip()}
    if ids:
        with _lock, _connect() as conn:
            for gid in ids:
                conn.execute(
                    "INSERT OR IGNORE INTO deleted_groups(id, deleted_at) "
                    "VALUES(?, ?)", (gid, _now()))
    old_file.unlink(missing_ok=True)


def _load_deleted_groups() -> set:
    init_db()
    _migrate_deleted_groups_file()
    with _connect() as conn:
        rows = conn.execute("SELECT id FROM deleted_groups").fetchall()
    return {r["id"] for r in rows}


def _save_deleted_groups(deleted: set) -> None:
    init_db()
    with _lock, _connect() as conn:
        conn.execute("DELETE FROM deleted_groups")
        for gid in sorted(deleted):
            conn.execute(
                "INSERT INTO deleted_groups(id, deleted_at) VALUES(?, ?)",
                (gid, _now()))


def validate_group_id(group_id: str) -> str:
    """اعتبارسنجی شناسه گروه برای جلوگیری از کاراکترهای خطرناک و خروج از مسیر مجاز."""
    gid = str(group_id or "").strip()
    if not gid:
        raise ValueError("شناسه گروه خالی است.")
    if not GROUP_ID_RE.match(gid):
        raise ValueError(
            "شناسه گروه نامعتبر است؛ فقط حروف انگلیسی، عدد، خط تیره (-) و زیرخط (_) "
            "مجاز است و باید با حرف یا عدد شروع شود."
        )
    return gid


def safe_child_dir(base: Path, child_name: str) -> Path:
    """مسیر زیرپوشه را درون پوشهٔ پایه اعتبارسنجی می‌کند."""
    base_resolved = base.resolve()
    target = (base_resolved / child_name).resolve()
    if target == base_resolved or not target.is_relative_to(base_resolved):
        raise ValueError("مسیر گروه نامعتبر است.")
    return target


def group_dataset_dir(group_id: str) -> Path:
    gid = validate_group_id(group_id)
    return safe_child_dir(GROUP_DATASET, gid)


def ensure_group(group_id: str, name: str | None = None) -> dict:
    init_db()
    gid = validate_group_id(group_id)
    settings = get_settings()
    created = False
    with _lock, _connect() as conn:
        # ساخت دوبارهٔ یک تیم حذف‌شده یعنی برگرداندنش: از لیست حذف‌شده‌ها درمی‌آید.
        conn.execute("DELETE FROM deleted_groups WHERE id=?", (gid,))
        row = conn.execute("SELECT * FROM groups WHERE id=?", (gid,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO groups(id, name, cash, starting_capital, created_at) "
                "VALUES(?, ?, ?, ?, ?)",
                (gid, (name or "").strip() or gid, settings["starting_capital"],
                 settings["starting_capital"], _now()),
            )
            row = conn.execute("SELECT * FROM groups WHERE id=?", (gid,)).fetchone()
            created = True
    if created:
        schedule_excel_backup()
    return dict(row)


def ensure_groups(group_ids) -> None:
    # تیم‌های حذف‌شده با ری‌استارت سرور دوباره ساخته نمی‌شوند.
    deleted = _load_deleted_groups()
    for gid in group_ids:
        if str(gid).strip() in deleted:
            continue
        ensure_group(gid)


def create_group(group_id: str, name: str | None = None,
                 capital: float | None = None) -> dict:
    """ساخت یک تیم جدید؛ اگر تیم از قبل فعال باشد خطا می‌دهد."""
    init_db()
    gid = validate_group_id(group_id)
    if capital is not None and float(capital) < 0:
        raise ValueError("سرمایه شروع نمی‌تواند منفی باشد.")
    settings = get_settings()
    start_cap = float(capital) if capital is not None else settings["starting_capital"]
    with _lock, _connect() as conn:
        if conn.execute("SELECT 1 FROM groups WHERE id=?", (gid,)).fetchone() is not None:
            raise ValueError(f"تیم «{gid}» از قبل وجود دارد.")
        conn.execute("DELETE FROM deleted_groups WHERE id=?", (gid,))
        conn.execute(
            "INSERT INTO groups(id, name, cash, starting_capital, created_at) "
            "VALUES(?, ?, ?, ?, ?)",
            (gid, (name or "").strip() or gid, start_cap, start_cap, _now()),
        )
    schedule_excel_backup()
    return group_portfolio(gid)


def delete_group(group_id: str) -> dict:
    """حذف یک تیم. فقط وقتی ممکن است که تیم هیچ عکسی نداشته باشد؛
    در غیر این صورت اول باید عکس‌هایش را به بانک پس بدهد."""
    init_db()
    gid = validate_group_id(group_id)
    dataset_dir = group_dataset_dir(gid)
    with _lock, _connect() as conn:
        _group_row(conn, gid)
        owned = conn.execute(
            "SELECT COUNT(*) FROM holdings WHERE group_id=?", (gid,)
        ).fetchone()[0]
        if owned:
            raise ValueError(
                f"این تیم هنوز {owned} عکس دارد؛ اول عکس‌هایش را به بانک پس بده.")
        conn.execute("DELETE FROM holdings WHERE group_id=?", (gid,))
        conn.execute("DELETE FROM bought_test_photos WHERE group_id=?", (gid,))
        conn.execute("DELETE FROM pool_draws WHERE group_id=?", (gid,))
        conn.execute("DELETE FROM questions WHERE group_id=?", (gid,))
        conn.execute(
            "DELETE FROM test_run_items WHERE run_id IN "
            "(SELECT id FROM test_runs WHERE group_id=?)", (gid,))
        conn.execute("DELETE FROM test_runs WHERE group_id=?", (gid,))
        conn.execute("DELETE FROM groups WHERE id=?", (gid,))
        # ثبت در جدول حذف‌شده‌ها تا با ری‌استارت سرور دوباره ساخته نشود.
        conn.execute(
            "INSERT OR IGNORE INTO deleted_groups(id, deleted_at) VALUES(?, ?)",
            (gid, _now()),
        )
    shutil.rmtree(dataset_dir, ignore_errors=True)
    schedule_excel_backup()
    return {"deleted": gid}


def _group_row(conn, group_id: str):
    row = conn.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone()
    if row is None:
        raise ValueError(f"گروه پیدا نشد: {group_id}")
    return row


def list_test_catalog() -> list[dict]:
    """فهرست شماره‌دار عکس‌های پوشه test/ (۱ تا N)."""
    items: list[dict] = []
    for idx, path in enumerate(list_images(TEST_DIR), start=1):
        parent = path.parent.name
        cls = None
        if parent.startswith("class_"):
            try:
                cls = int(parent.split("_", 1)[1])
            except ValueError:
                cls = None
        items.append({
            "number": idx,
            "class_index": cls,
            "file": path.relative_to(TEST_DIR).as_posix(),
            "name": path.name,
        })
    return items


def buy_test_photos(group_id: str, numbers_text: str,
                    price_override: float | None = None) -> dict:
    """خرید عکس تست فقط برای مشاهده (وارد دیتاست آموزش نمی‌شود)."""
    numbers = parse_numbers(numbers_text)
    if not numbers:
        raise ValueError("هیچ شماره عکس تستی ندادی.")
    catalog = {item["number"]: item for item in list_test_catalog()}
    if not catalog:
        raise ValueError("پوشه test خالی است.")
    settings = get_settings()
    unit_price = float(price_override) if price_override is not None else settings["test_photo_price"]
    if unit_price < 0:
        raise ValueError("قیمت نمی‌تواند منفی باشد.")
    init_db()
    gid = validate_group_id(group_id)
    with _lock, _connect() as conn:
        group = _group_row(conn, gid)
        cash = float(group["cash"])
        plan = []
        for number in numbers:
            item = catalog.get(number)
            if item is None:
                raise ValueError(f"عکس تست شماره {number} پیدا نشد.")
            exists = conn.execute(
                "SELECT 1 FROM bought_test_photos WHERE group_id=? AND file=?",
                (gid, item["file"]),
            ).fetchone()
            if exists is not None:
                raise ValueError(f"عکس تست شماره {number} قبلاً برای این گروه خریداری شده است.")
            plan.append(item)
        total = unit_price * len(plan)
        if cash < total:
            raise ValueError(f"موجودی گروه {cash:.0f} است ولی مجموع خرید {total:.0f} است.")
        bought = []
        for item in plan:
            cash -= unit_price
            conn.execute(
                "INSERT INTO bought_test_photos(group_id, file, bought_price, bought_at) "
                "VALUES(?, ?, ?, ?)",
                (gid, item["file"], unit_price, _now()),
            )
            conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash, gid))
            conn.execute(
                "INSERT INTO transactions(group_id, photo_number, type, price, "
                "balance_after, note, created_at) VALUES(?, ?, 'buy_test', ?, ?, ?, ?)",
                (gid, item["number"], unit_price, cash, item["file"], _now()),
            )
            bought.append({**item, "price_paid": unit_price})
    schedule_excel_backup()
    return {"group": gid, "bought": bought, "total": total, "cash_after": cash}


def list_bought_test_photos(group_id: str) -> list[dict]:
    init_db()
    gid = validate_group_id(group_id)
    catalog_by_file = {item["file"]: item for item in list_test_catalog()}
    with _connect() as conn:
        _group_row(conn, gid)
        rows = conn.execute(
            "SELECT * FROM bought_test_photos WHERE group_id=? ORDER BY id",
            (gid,),
        ).fetchall()
    out = []
    for r in rows:
        meta = catalog_by_file.get(r["file"], {})
        out.append({
            "number": meta.get("number"),
            "file": r["file"],
            "name": meta.get("name") or Path(r["file"]).name,
            "class_index": meta.get("class_index"),
            "bought_price": float(r["bought_price"]),
            "bought_at": r["bought_at"],
        })
    return out


def class_for_number(number: int) -> int | None:
    """دسته واقعی عکس از روی شماره‌اش (پیمانه ۳): باقی‌مانده ۱ روباه (۰)، باقی‌مانده ۲ راکون (۱)، مضرب ۳ پاندای قرمز (۲)."""
    if 1 <= number <= 120:
        return (number - 1) % 3
    return None


def _dataset_class_dirs(group_id: str, class_index: int) -> tuple[Path, Path]:
    return (
        group_dataset_dir(group_id) / f"class_{class_index}",
        GLOBAL_DATASET / f"class_{class_index}",
    )


def _holding_stem(group_id: str, number: int, holding_id: int) -> str:
    return f"{group_id}_{number}_h{holding_id}"


def _legacy_stem(group_id: str, number: int) -> str:
    return f"{group_id}_{number}"


def _matching_stem_files(directory: Path, stem: str) -> list[Path]:
    if not directory.is_dir():
        return []
    return [p for p in directory.iterdir() if p.is_file() and p.stem == stem]


def _copy_holding_to_datasets(
    group_id: str,
    number: int,
    holding_id: int,
    source: Path,
    class_index: int,
    copied_paths: list[Path],
) -> None:
    stem = _holding_stem(group_id, number, holding_id)
    ext = source.suffix.lower()
    for dest_root in _dataset_class_dirs(group_id, class_index):
        dest_root.mkdir(parents=True, exist_ok=True)
        dest = dest_root / f"{stem}{ext}"
        shutil.copyfile(source, dest)
        copied_paths.append(dest)


def _unlink_paths(paths: list[Path]) -> None:
    for path in paths:
        path.unlink(missing_ok=True)


def _files_to_remove_for_sold_holding(
    conn,
    group_id: str,
    number: int,
    holding_id: int,
    class_index: int,
) -> list[Path]:
    dirs = _dataset_class_dirs(group_id, class_index)
    per_holding: list[Path] = []
    for dest_root in dirs:
        per_holding.extend(_matching_stem_files(dest_root, _holding_stem(group_id, number, holding_id)))
    if per_holding:
        return per_holding

    # سازگاری با فایل‌های قدیمی که بدون پسوند _h{id} ذخیره شده‌اند
    remaining_rows = conn.execute(
        "SELECT id FROM holdings WHERE group_id=? AND photo_number=? AND class_index=?",
        (group_id, number, class_index),
    ).fetchall()
    legacy_still_needed = any(
        not any(
            _matching_stem_files(dest_root, _holding_stem(group_id, number, int(r["id"])))
            for dest_root in dirs
        )
        for r in remaining_rows
    )
    if legacy_still_needed:
        return []

    legacy_files: list[Path] = []
    for dest_root in dirs:
        legacy_files.extend(_matching_stem_files(dest_root, _legacy_stem(group_id, number)))
    return legacy_files


def rescan_photos() -> dict:
    """all-photo/ را اسکن کن؛ عکس جدید را با قیمت پیش‌فرض اضافه کن.

    دسته هر عکس از روی شماره‌اش حساب می‌شود، پس عکس‌های قدیمی یا دارایی‌هایی
    که با دسته نادرست ثبت شده‌اند هم اینجا اصلاح می‌شوند و کپی‌هایشان در
    پوشه‌های دیتاست به دسته درست منتقل می‌شوند.
    """
    init_db()
    settings = get_settings()
    ALL_PHOTO.mkdir(parents=True, exist_ok=True)
    TEST_DIR.mkdir(parents=True, exist_ok=True)
    added, updated, skipped = 0, 0, 0
    copied_paths: list[Path] = []
    old_files_to_remove: list[Path] = []
    with _lock:
        try:
            with _connect() as conn:
                for path in list_images(ALL_PHOTO):
                    number = parse_photo_number(path.name)
                    if number is None:
                        skipped += 1
                        continue
                    rel = path.relative_to(ALL_PHOTO).as_posix()
                    cls = class_for_number(number)
                    row = conn.execute("SELECT * FROM photos WHERE number=?", (number,)).fetchone()
                    if row is None:
                        conn.execute(
                            "INSERT INTO photos(number, filename, rel_path, price, class_index) "
                            "VALUES(?, ?, ?, ?, ?)",
                            (number, path.name, rel, settings["default_photo_price"],
                             cls if cls is not None else 0),
                        )
                        added += 1
                    else:
                        touched = False
                        if row["filename"] != path.name or row["rel_path"] != rel:
                            conn.execute(
                                "UPDATE photos SET filename=?, rel_path=? WHERE number=?",
                                (path.name, rel, number),
                            )
                            touched = True
                        if cls is not None:
                            mismatched = conn.execute(
                                "SELECT id, group_id, class_index FROM holdings "
                                "WHERE photo_number=? AND class_index!=?",
                                (number, cls),
                            ).fetchall()
                            if mismatched and path.is_file():
                                for h in mismatched:
                                    old_cls = int(h["class_index"])
                                    gid = h["group_id"]
                                    hid = int(h["id"])
                                    _copy_holding_to_datasets(gid, number, hid, path, cls, copied_paths)
                                    for dest_root in _dataset_class_dirs(gid, old_cls):
                                        old_files_to_remove.extend(
                                            _matching_stem_files(dest_root, _holding_stem(gid, number, hid))
                                        )
                                        old_files_to_remove.extend(
                                            _matching_stem_files(dest_root, _legacy_stem(gid, number))
                                        )
                            if mismatched:
                                conn.execute(
                                    "UPDATE holdings SET class_index=? WHERE photo_number=? AND class_index!=?",
                                    (cls, number, cls),
                                )
                                touched = True
                            if int(row["class_index"]) != cls:
                                conn.execute(
                                    "UPDATE photos SET class_index=? WHERE number=?", (cls, number)
                                )
                                touched = True
                        if touched:
                            updated += 1
        except Exception:
            _unlink_paths(copied_paths)
            raise
        _unlink_paths(old_files_to_remove)
    total = len(list_images(ALL_PHOTO))
    return {"added": added, "updated": updated, "skipped_no_number": skipped,
            "files_in_folder": total}


def list_photos(status: str | None = None) -> list[dict]:
    """همه عکس‌ها با تعداد خریدشان (چند نسخه الان دست تیم‌هاست)."""
    init_db()
    settings = get_settings()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT p.*, COALESCE((SELECT COUNT(*) FROM holdings h "
            "WHERE h.photo_number = p.number), 0) AS purchase_count "
            "FROM photos p ORDER BY p.number"
        ).fetchall()
    out = []
    for r in rows:
        item = dict(r)
        item["custom_price"] = settings["custom_photo_price"]
        item["pool_tag"] = photo_pool_tag(int(item["number"]))
        out.append(item)
    return out


def list_all_holdings() -> list[dict]:
    """دارایی همه تیم‌ها، تجمیع‌شده برای هر (تیم، عکس، دسته)."""
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT h.group_id, h.photo_number, COUNT(*) AS quantity, "
            "SUM(h.bought_price) AS total_paid, h.class_index AS class_index, "
            "p.filename, p.price FROM holdings h "
            "JOIN photos p ON p.number = h.photo_number "
            "GROUP BY h.group_id, h.photo_number, h.class_index "
            "ORDER BY h.photo_number, h.group_id, h.class_index"
        ).fetchall()
    return [dict(r) for r in rows]


def get_photo(number: int) -> dict | None:
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT * FROM photos WHERE number=?", (int(number),)).fetchone()
    return dict(row) if row else None


def photo_file(number: int) -> Path | None:
    photo = get_photo(number)
    if not photo:
        return None
    path = ALL_PHOTO / photo["rel_path"]
    return path if path.is_file() else None


def set_photo_price(number: int, price: float) -> dict:
    if float(price) < 0:
        raise ValueError("قیمت نمی‌تواند منفی باشد.")
    init_db()
    with _lock, _connect() as conn:
        if conn.execute("SELECT 1 FROM photos WHERE number=?", (int(number),)).fetchone() is None:
            raise ValueError(f"عکس شماره {number} در all-photo پیدا نشد.")
        conn.execute("UPDATE photos SET price=? WHERE number=?", (float(price), int(number)))
    schedule_excel_backup()
    return get_photo(number)


def buy_photos(group_id: str, numbers_text: str, class_index: int = 0,
               price_override: float | None = None) -> dict:
    """خرید سفارشی چند عکس واقعی (۱ تا ۱۲۰) در یک تراکنش اتمی (دیتابیس + فایل).

    هر عکس را هر تیم می‌تواند بخرد، حتی اگر تیم دیگری هم خریده باشد؛
    هر خرید یک ردیف دارایی و یک فایل جداگانه با شناسه خرید می‌سازد.
    قیمت پیش‌فرض خرید سفارشی برابر custom_photo_price (۶۰) است.
    """
    gid = validate_group_id(group_id)
    if class_index not in (0, 1, 2):
        raise ValueError("دسته باید ۰، ۱ یا ۲ باشد.")
    numbers = parse_numbers(numbers_text)
    if not numbers:
        raise ValueError("هیچ شماره عکسی ندادی.")
    init_db()
    settings = get_settings()
    copied_paths: list[Path] = []
    with _lock:
        try:
            with _connect() as conn:
                group = _group_row(conn, gid)
                cash = float(group["cash"])
                plan = []
                total = 0.0
                for number in numbers:
                    row = conn.execute("SELECT * FROM photos WHERE number=?", (number,)).fetchone()
                    if row is None:
                        raise ValueError(f"عکس شماره {number} در all-photo نیست.")
                    source = ALL_PHOTO / row["rel_path"]
                    if not source.is_file():
                        raise ValueError(f"فایل عکس شماره {number} پیدا نشد.")
                    price = float(price_override) if price_override is not None else settings["custom_photo_price"]
                    if price < 0:
                        raise ValueError("قیمت نمی‌تواند منفی باشد.")
                    canonical_cls = class_for_number(number)
                    effective_cls = canonical_cls if canonical_cls is not None else class_index
                    total += price
                    plan.append((dict(row), price, source, effective_cls))
                if cash < total:
                    raise ValueError(
                        f"موجودی گروه {cash:.0f} است ولی مجموع خرید {total:.0f} است.")
                bought = []
                for photo, price, source, effective_cls in plan:
                    cash -= price
                    cur = conn.execute(
                        "INSERT INTO holdings(group_id, photo_number, bought_price, "
                        "class_index, bought_at) VALUES(?, ?, ?, ?, ?)",
                        (group["id"], photo["number"], price, effective_cls, _now()),
                    )
                    holding_id = int(cur.lastrowid)
                    conn.execute(
                        "UPDATE groups SET cash=? WHERE id=?", (cash, group["id"])
                    )
                    conn.execute(
                        "INSERT INTO transactions(group_id, photo_number, type, price, "
                        "balance_after, note, created_at) VALUES(?, ?, 'buy', ?, ?, ?, ?)",
                        (group["id"], photo["number"], price, cash, "خرید سفارشی", _now()),
                    )
                    _copy_holding_to_datasets(
                        group["id"], photo["number"], holding_id, source, effective_cls, copied_paths
                    )
                    bought.append({**photo, "price_paid": price, "class_index": effective_cls})
            schedule_excel_backup()
            return {"group": group["id"], "bought": bought, "total": total,
                    "cash_after": cash}
        except Exception:
            _unlink_paths(copied_paths)
            raise


def group_pool_status(group_id: str | None = None) -> dict:
    """وضعیت دسته‌های خرید تصادفی (دسته ۱ و دسته ۲) و آمار قرعه‌کشی تیم."""
    init_db()
    settings = get_settings()
    gid = validate_group_id(group_id) if group_id else None
    draws_by_pool: dict[str, list[dict]] = {pid: [] for pid in POOLS}
    if gid:
        with _connect() as conn:
            _group_row(conn, gid)
            rows = conn.execute(
                "SELECT * FROM pool_draws WHERE group_id=? ORDER BY id DESC",
                (gid,),
            ).fetchall()
        for r in rows:
            draws_by_pool.setdefault(r["pool_id"], []).append(dict(r))

    pools_out = {}
    for pid, spec in POOLS.items():
        draws = draws_by_pool.get(pid, [])
        fake_drawn = sum(1 for d in draws if int(d["is_fake"]))
        real_drawn = len(draws) - fake_drawn
        pools_out[pid] = {
            "pool_id": pid,
            "label": spec.label,
            "price": settings[spec.price_key],
            "total_slots": spec.total_slots,
            "fake_count": spec.fake_count,
            "fake_percent": spec.fake_percent,
            "drawn_count": len(draws),
            "remaining": spec.total_slots - len(draws),
            "real_drawn": real_drawn,
            "fake_drawn": fake_drawn,
        }
    return {
        "group": gid,
        "custom_price": settings["custom_photo_price"],
        "pools": pools_out,
    }


def buy_random_from_pool(
    group_id: str,
    pool_id: str,
    count: int = 1,
    price_override: float | None = None,
    rng: random.Random | None = None,
) -> dict:
    """خرید تصادفی از دسته ۱ (۴۰٪ کفتار، قیمت ۳۰) یا دسته ۲ (۲۰٪ کفتار، قیمت ۴۰).

    اگر عکس واقعی باشد وارد دارایی و دیتاست آموزشی گروه می‌شود؛
    اگر کفتار (فیک) دربیاید، پول کم می‌شود و در دفتر ثبت می‌شود ولی وارد آموزش نمی‌شود.
    """
    gid = validate_group_id(group_id)
    spec = get_pool_spec(pool_id)
    count = int(count)
    if count < 1:
        raise ValueError("تعداد عکس باید حداقل ۱ باشد.")
    init_db()
    settings = get_settings()
    unit_price = float(price_override) if price_override is not None else settings[spec.price_key]
    if unit_price < 0:
        raise ValueError("قیمت نمی‌تواند منفی باشد.")

    copied_paths: list[Path] = []
    with _lock:
        try:
            with _connect() as conn:
                group = _group_row(conn, gid)
                drawn_slots = {
                    int(r["slot"])
                    for r in conn.execute(
                        "SELECT slot FROM pool_draws WHERE group_id=? AND pool_id=?",
                        (gid, spec.pool_id),
                    ).fetchall()
                }
                available = [s for s in spec.slots if s.slot not in drawn_slots]
                if len(available) < count:
                    raise ValueError(
                        f"در {spec.label} برای این گروه فقط {len(available)} عکس باقی مانده است."
                    )
                total = unit_price * count
                cash = float(group["cash"])
                if cash < total:
                    raise ValueError(
                        f"موجودی گروه {cash:.0f} است ولی مجموع خرید {total:.0f} است."
                    )

                chosen = (rng or random).sample(available, count)
                plan = []
                for slot_item in chosen:
                    if slot_item.is_fake:
                        fake_path = fake_photo_file(slot_item.fake_file or "")
                        if fake_path is None:
                            raise ValueError(f"فایل کفتار ({slot_item.fake_file}) پیدا نشد.")
                        plan.append((slot_item, fake_path, None))
                    else:
                        row = conn.execute(
                            "SELECT * FROM photos WHERE number=?",
                            (slot_item.photo_number,),
                        ).fetchone()
                        if row is None:
                            raise ValueError(f"عکس شماره {slot_item.photo_number} در all-photo نیست.")
                        source = ALL_PHOTO / row["rel_path"]
                        if not source.is_file():
                            raise ValueError(f"فایل عکس شماره {slot_item.photo_number} پیدا نشد.")
                        plan.append((slot_item, source, dict(row)))

                drawn_results: list[dict] = []
                real_count = 0
                fake_count = 0
                now = _now()
                for slot_item, source, photo_row in plan:
                    cash -= unit_price
                    conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash, group["id"]))
                    conn.execute(
                        "INSERT INTO pool_draws(group_id, pool_id, slot, is_fake, "
                        "photo_number, fake_file, bought_price, drawn_at) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            group["id"],
                            spec.pool_id,
                            slot_item.slot,
                            1 if slot_item.is_fake else 0,
                            slot_item.photo_number,
                            slot_item.fake_file,
                            unit_price,
                            now,
                        ),
                    )
                    if slot_item.is_fake:
                        fake_count += 1
                        tx_type = f"buy_{spec.pool_id}_fake"
                        note = f"{spec.label} · جایگاه {slot_item.slot} · کفتار (فیک - بدون آموزش)"
                        conn.execute(
                            "INSERT INTO transactions(group_id, photo_number, type, price, "
                            "balance_after, note, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                            (group["id"], slot_item.slot, tx_type, unit_price, cash, note, now),
                        )
                        drawn_results.append({
                            "slot": slot_item.slot,
                            "is_fake": True,
                            "entered_training": False,
                            "fake_file": slot_item.fake_file,
                            "photo_number": None,
                            "class_index": None,
                            "price_paid": unit_price,
                            "image_url": f"/api/competition/fake-photos/{slot_item.fake_file}",
                        })
                    else:
                        real_count += 1
                        num = int(slot_item.photo_number)
                        effective_cls = class_for_number(num)
                        if effective_cls is None:
                            effective_cls = int((photo_row or {}).get("class_index") or 0)
                        cur = conn.execute(
                            "INSERT INTO holdings(group_id, photo_number, bought_price, "
                            "class_index, bought_at) VALUES(?, ?, ?, ?, ?)",
                            (group["id"], num, unit_price, effective_cls, now),
                        )
                        holding_id = int(cur.lastrowid)
                        tx_type = f"buy_{spec.pool_id}"
                        note = f"{spec.label} · جایگاه {slot_item.slot} · واقعی"
                        conn.execute(
                            "INSERT INTO transactions(group_id, photo_number, type, price, "
                            "balance_after, note, created_at) VALUES(?, ?, ?, ?, ?, ?, ?)",
                            (group["id"], num, tx_type, unit_price, cash, note, now),
                        )
                        _copy_holding_to_datasets(
                            group["id"], num, holding_id, source, effective_cls, copied_paths
                        )
                        drawn_results.append({
                            "slot": slot_item.slot,
                            "is_fake": False,
                            "entered_training": True,
                            "fake_file": None,
                            "photo_number": num,
                            "class_index": effective_cls,
                            "price_paid": unit_price,
                            "image_url": f"/api/competition/photos/{num}/image",
                        })

            schedule_excel_backup()
            return {
                "group": group["id"],
                "pool_id": spec.pool_id,
                "pool_label": spec.label,
                "unit_price": unit_price,
                "total": total,
                "cash_after": cash,
                "real_count": real_count,
                "fake_count": fake_count,
                "remaining_in_pool": len(available) - count,
                "drawn": drawn_results,
            }
        except Exception:
            _unlink_paths(copied_paths)
            raise


def sell_photos(group_id: str, numbers_text: str) -> dict:
    """فروش برگشتی به بانک با نرخ sellback_rate؛ هر شماره یک نسخه پس می‌دهد."""
    gid = validate_group_id(group_id)
    numbers = parse_numbers(numbers_text)
    if not numbers:
        raise ValueError("هیچ شماره عکسی ندادی.")
    settings = get_settings()
    rate = settings["sellback_rate"]
    init_db()
    files_to_remove: list[Path] = []
    with _lock:
        with _connect() as conn:
            group = _group_row(conn, gid)
            cash = float(group["cash"])
            plan = []
            for number in numbers:
                row = conn.execute(
                    "SELECT * FROM holdings WHERE group_id=? AND photo_number=? "
                    "ORDER BY id LIMIT 1", (group["id"], number)
                ).fetchone()
                if row is None:
                    raise ValueError(f"عکس شماره {number} مال این گروه نیست.")
                plan.append((number, dict(row)))
            sold = []
            total = 0.0
            for number, row in plan:
                price = float(row["bought_price"] or 0) * rate
                total += price
                cash += price
                holding_id = int(row["id"])
                cls = int(row["class_index"])
                conn.execute("DELETE FROM holdings WHERE id=?", (holding_id,))
                conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash, group["id"]))
                conn.execute(
                    "INSERT INTO transactions(group_id, photo_number, type, price, "
                    "balance_after, created_at) VALUES(?, ?, 'sell', ?, ?, ?)",
                    (group["id"], number, price, cash, _now()),
                )
                files_to_remove.extend(
                    _files_to_remove_for_sold_holding(conn, group["id"], number, holding_id, cls)
                )
                sold.append({"number": number, "price": price})
        # حذف فایل‌ها فقط پس از ثبت نهایی تراکنش دیتابیس انجام می‌شود
        _unlink_paths(files_to_remove)
    schedule_excel_backup()
    return {"group": group["id"], "sold": sold, "total": total,
            "cash_after": cash, "sellback_rate": rate}


def list_group_questions(group_id: str) -> dict:
    """فهرست سوال‌های فعال، تحویل‌داده‌شده و نمره‌داده‌شده یک تیم."""
    init_db()
    gid = validate_group_id(group_id)
    settings = get_settings()
    with _connect() as conn:
        group = _group_row(conn, gid)
        rows = conn.execute(
            "SELECT * FROM questions WHERE group_id=? ORDER BY id DESC",
            (gid,),
        ).fetchall()
    active = []
    submitted = []
    graded = []
    for r in rows:
        item = {
            "id": int(r["id"]),
            "group_id": r["group_id"],
            "question_number": int(r["question_number"]),
            "bought_price": float(r["bought_price"]),
            "status": r["status"],
            "score": float(r["score"]) if r["score"] is not None else None,
            "bought_at": r["bought_at"],
            "submitted_at": r["submitted_at"] if "submitted_at" in r.keys() else None,
            "graded_at": r["graded_at"],
        }
        if item["status"] == "active":
            active.append(item)
        elif item["status"] == "submitted":
            submitted.append(item)
        else:
            graded.append(item)
    pending = sorted(active + submitted, key=lambda q: q["id"], reverse=True)
    return {
        "group": gid,
        "cash": float(group["cash"]),
        "question_price": settings["question_price"],
        "sellback_rate": settings["sellback_rate"],
        "max_active_questions": int(settings["max_active_questions"]),
        "active_count": len(active),
        "submitted_count": len(submitted),
        "graded_count": len(graded),
        "total_score": sum(float(q["score"] or 0) for q in graded),
        "active": active,
        "submitted": submitted,
        "pending": pending,
        "graded": graded,
    }


def buy_questions(
    group_id: str,
    numbers_text: str = "",
    price_override: float | None = None,
) -> dict:
    """خرید سوال برای یک تیم با رعایت سقف سوال‌های فعال همزمان (سوال‌های تحویل‌داده‌شده جزو فعال حساب نمی‌شوند)."""
    gid = validate_group_id(group_id)
    init_db()
    settings = get_settings()
    unit_price = (
        float(price_override)
        if price_override is not None
        else settings["question_price"]
    )
    if not math.isfinite(unit_price) or unit_price < 0:
        raise ValueError("قیمت سوال نمی‌تواند منفی یا نامعتبر باشد.")
    max_active = int(settings["max_active_questions"])
    raw_text = str(numbers_text or "").strip()

    with _lock, _connect() as conn:
        group = _group_row(conn, gid)
        active_rows = conn.execute(
            "SELECT question_number FROM questions WHERE group_id=? AND status='active'",
            (gid,),
        ).fetchall()
        pending_rows = conn.execute(
            "SELECT question_number FROM questions WHERE group_id=? AND status IN ('active', 'submitted')",
            (gid,),
        ).fetchall()
        pending_numbers = {int(r["question_number"]) for r in pending_rows}
        active_count = len(active_rows)

        if raw_text:
            numbers = parse_numbers(raw_text)
            if not numbers:
                raise ValueError("شماره سوال نامعتبر است.")
            for num in numbers:
                if num in pending_numbers:
                    raise ValueError(
                        f"سوال شماره {num} هم‌اکنون در سوال‌های فعال یا تحویل‌داده‌شده این تیم است."
                    )
        else:
            max_num = conn.execute(
                "SELECT COALESCE(MAX(question_number), 0) FROM questions WHERE group_id=?",
                (gid,),
            ).fetchone()[0]
            numbers = [int(max_num) + 1]

        if active_count + len(numbers) > max_active:
            raise ValueError(
                f"هر تیم همزمان حداکثر {max_active} سوال فعال می‌تواند داشته باشد "
                f"(تعداد فعال فعلی: {active_count})."
            )

        total = unit_price * len(numbers)
        cash = float(group["cash"])
        if cash < total:
            raise ValueError(
                f"موجودی گروه {cash:.0f} است ولی مجموع خرید {total:.0f} است."
            )

        now = _now()
        bought = []
        for num in numbers:
            cash -= unit_price
            cur = conn.execute(
                "INSERT INTO questions(group_id, question_number, bought_price, "
                "status, bought_at) VALUES(?, ?, ?, 'active', ?)",
                (gid, num, unit_price, now),
            )
            qid = int(cur.lastrowid)
            conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash, gid))
            conn.execute(
                "INSERT INTO transactions(group_id, photo_number, type, price, "
                "balance_after, note, created_at) VALUES(?, ?, 'buy_question', ?, ?, ?, ?)",
                (gid, num, unit_price, cash, f"خرید سوال #{num}", now),
            )
            bought.append({
                "id": qid,
                "group_id": gid,
                "question_number": num,
                "bought_price": unit_price,
                "status": "active",
                "bought_at": now,
            })

    schedule_excel_backup()
    return {
        "group": gid,
        "bought": bought,
        "total": total,
        "cash_after": cash,
        "active_count": active_count + len(bought),
        "max_active_questions": max_active,
    }


def set_question_submitted(question_id: int, submitted: bool = True) -> dict:
    """علامت‌گذاری سوال به‌عنوان تحویل‌داده‌شده (یا برگرداندن به فعال) تا جزو سقف سوال‌های فعال حساب نشود."""
    init_db()
    settings = get_settings()
    max_active = int(settings["max_active_questions"])
    is_sub = bool(submitted)
    with _lock, _connect() as conn:
        row = conn.execute(
            "SELECT * FROM questions WHERE id=?", (int(question_id),)
        ).fetchone()
        if row is None:
            raise ValueError("سوال پیدا نشد.")
        if row["status"] == "graded":
            raise ValueError("این سوال قبلاً نمره‌دهی شده است.")
        gid = row["group_id"]
        qnum = int(row["question_number"])
        if is_sub:
            sub_at = (row["submitted_at"] if "submitted_at" in row.keys() else None) or _now()
            new_status = "submitted"
            conn.execute(
                "UPDATE questions SET status='submitted', submitted_at=? WHERE id=?",
                (sub_at, int(question_id)),
            )
        else:
            if row["status"] == "submitted":
                active_cnt_cur = conn.execute(
                    "SELECT COUNT(*) FROM questions WHERE group_id=? AND status='active'",
                    (gid,),
                ).fetchone()[0]
                if int(active_cnt_cur) >= max_active:
                    raise ValueError(
                        f"سقف سوال‌های فعال همزمان ({max_active}) پر است؛ نمی‌توان به حالت فعال برگرداند."
                    )
            sub_at = None
            new_status = "active"
            conn.execute(
                "UPDATE questions SET status='active', submitted_at=NULL WHERE id=?",
                (int(question_id),),
            )
        counts_row = conn.execute(
            "SELECT "
            "SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) AS active_cnt, "
            "SUM(CASE WHEN status='submitted' THEN 1 ELSE 0 END) AS submitted_cnt "
            "FROM questions WHERE group_id=?",
            (gid,),
        ).fetchone()
    schedule_excel_backup()
    return {
        "id": int(question_id),
        "group": gid,
        "question_number": qnum,
        "status": new_status,
        "submitted": is_sub,
        "submitted_at": sub_at,
        "active_count": int(counts_row["active_cnt"] or 0),
        "submitted_count": int(counts_row["submitted_cnt"] or 0),
    }


def grade_question(question_id: int, score: float) -> dict:
    """ثبت نمره مصحح برای یک سوال فعال یا تحویل‌داده‌شده؛ نمره به موجودی تیم اضافه می‌شود."""
    score_val = float(score)
    if not math.isfinite(score_val) or score_val < 0:
        raise ValueError("نمره نمی‌تواند منفی یا نامعتبر باشد.")
    init_db()
    with _lock, _connect() as conn:
        row = conn.execute(
            "SELECT * FROM questions WHERE id=?", (int(question_id),)
        ).fetchone()
        if row is None:
            raise ValueError("سوال پیدا نشد.")
        if row["status"] not in ("active", "submitted"):
            raise ValueError("این سوال قبلاً نمره‌دهی شده است.")
        gid = row["group_id"]
        group = _group_row(conn, gid)
        cash = float(group["cash"]) + score_val
        qnum = int(row["question_number"])
        now = _now()
        conn.execute(
            "UPDATE questions SET status='graded', score=?, graded_at=? WHERE id=?",
            (score_val, now, int(question_id)),
        )
        conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash, gid))
        conn.execute(
            "INSERT INTO transactions(group_id, photo_number, type, price, "
            "balance_after, note, created_at) VALUES(?, ?, 'grade_question', ?, ?, ?, ?)",
            (gid, qnum, score_val, cash, f"نمره مصحح به سوال #{qnum}: {score_val:g}", now),
        )
    schedule_excel_backup()
    return {
        "id": int(question_id),
        "group": gid,
        "question_number": qnum,
        "score": score_val,
        "cash_after": cash,
    }


def sell_question(question_id: int) -> dict:
    """فروش سوال فعال به بانک با نرخ sellback_rate و حذف کامل آن سوال."""
    init_db()
    settings = get_settings()
    rate = settings["sellback_rate"]
    with _lock, _connect() as conn:
        row = conn.execute(
            "SELECT * FROM questions WHERE id=?", (int(question_id),)
        ).fetchone()
        if row is None:
            raise ValueError("سوال پیدا نشد.")
        if row["status"] == "submitted":
            raise ValueError("این سوال تحویل داده شده است؛ برای فروش ابتدا تیک تحویل را بردارید.")
        if row["status"] != "active":
            raise ValueError("فقط سوال‌های فعال قابل فروش و حذف هستند.")
        gid = row["group_id"]
        group = _group_row(conn, gid)
        refund = float(row["bought_price"] or 0) * rate
        cash = float(group["cash"]) + refund
        qnum = int(row["question_number"])
        conn.execute("DELETE FROM questions WHERE id=?", (int(question_id),))
        conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash, gid))
        conn.execute(
            "INSERT INTO transactions(group_id, photo_number, type, price, "
            "balance_after, note, created_at) VALUES(?, ?, 'sell_question', ?, ?, ?, ?)",
            (gid, qnum, refund, cash, f"فروش و حذف سوال #{qnum}", _now()),
        )
    schedule_excel_backup()
    return {
        "deleted": int(question_id),
        "group": gid,
        "question_number": qnum,
        "refund": refund,
        "cash_after": cash,
        "sellback_rate": rate,
    }


def adjust_manual_score(group_id: str, delta: float, note: str = "") -> dict:
    """افزایش یا کاهش دستی امتیاز (موجودی نقد) یک تیم و ثبت در دفتر تراکنش‌ها."""
    gid = validate_group_id(group_id)
    delta_val = float(delta)
    if not math.isfinite(delta_val) or delta_val == 0:
        raise ValueError("مقدار امتیاز دستی باید عددی غیرصفر و معتبر باشد.")
    clean_note = str(note or "").strip()
    init_db()
    with _lock, _connect() as conn:
        group = _group_row(conn, gid)
        cash_before = float(group["cash"])
        cash_after = cash_before + delta_val
        tx_type = "manual_add" if delta_val > 0 else "manual_sub"
        amount = abs(delta_val)
        tx_note = clean_note or ("افزایش امتیاز دستی" if delta_val > 0 else "کاهش امتیاز دستی")
        now = _now()
        conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash_after, gid))
        cur = conn.execute(
            "INSERT INTO transactions(group_id, photo_number, type, price, "
            "balance_after, note, created_at) VALUES(?, 0, ?, ?, ?, ?, ?)",
            (gid, tx_type, amount, cash_after, tx_note, now),
        )
    schedule_excel_backup()
    return {
        "id": int(cur.lastrowid),
        "group": gid,
        "type": tx_type,
        "delta": delta_val,
        "amount": amount,
        "note": tx_note,
        "cash_before": cash_before,
        "cash_after": cash_after,
        "created_at": now,
    }


def list_manual_scores(group_id: str | None = None, limit: int = 100) -> list[dict]:
    """فهرست تاریخچه تغییرات امتیاز دستی تیم‌ها."""
    init_db()
    gid = validate_group_id(group_id) if group_id else None
    with _connect() as conn:
        if gid:
            rows = conn.execute(
                "SELECT * FROM transactions WHERE group_id=? AND type IN ('manual_add', 'manual_sub') "
                "ORDER BY id DESC LIMIT ?",
                (gid, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM transactions WHERE type IN ('manual_add', 'manual_sub') "
                "ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    out = []
    for r in rows:
        amount = float(r["price"] or 0)
        is_add = r["type"] == "manual_add"
        out.append({
            "id": int(r["id"]),
            "group_id": r["group_id"],
            "type": r["type"],
            "amount": amount,
            "delta": amount if is_add else -amount,
            "balance_after": float(r["balance_after"] or 0),
            "note": r["note"] or "",
            "created_at": r["created_at"],
        })
    return out


def award_test_scores(items: list[dict], reward_per_photo: float) -> dict:
    """محاسبه و ثبت امتیاز تست تیم‌ها طبق شیوه‌نامه:
    امتیاز تست = (تعداد تصاویر درست تیم - کمترین تعداد درست بین تیم‌ها) × پاداش هر عکس بیشتر.
    """
    reward_val = float(reward_per_photo)
    if not math.isfinite(reward_val) or reward_val < 0:
        raise ValueError("مقدار پاداش به ازای هر عکس بیشتر باید عددی نامنفی و معتبر باشد.")
    if not items:
        raise ValueError("هیچ تیمی برای ثبت امتیاز ارسال نشده است.")

    init_db()
    with _lock, _connect() as conn:
        parsed_items: list[dict] = []
        seen_groups: set[str] = set()
        for raw in items:
            gid = validate_group_id(str(raw.get("group_id") or ""))
            if gid in seen_groups:
                raise ValueError(f"تیم تکراری در لیست ثبت امتیاز: {gid}")
            seen_groups.add(gid)
            run_id_raw = raw.get("run_id")
            run_id = int(run_id_raw) if run_id_raw is not None and str(run_id_raw).strip() != "" else None
            include = bool(raw.get("include", True))
            if run_id is not None:
                run_row = conn.execute(
                    "SELECT id, group_id, correct, scored, awarded_score FROM test_runs "
                    "WHERE id=? AND group_id=?",
                    (run_id, gid),
                ).fetchone()
                if run_row is None:
                    raise ValueError(f"سابقه تست #{run_id} برای تیم {gid} پیدا نشد.")
                correct = int(run_row["correct"] or 0)
                scored = int(run_row["scored"] or 0)
                already_awarded = run_row["awarded_score"] is not None
            else:
                correct = int(raw.get("correct") or 0)
                scored = int(raw.get("scored") or 0)
                already_awarded = False
            if scored <= 0:
                continue
            parsed_items.append({
                "group_id": gid,
                "run_id": run_id,
                "correct": correct,
                "scored": scored,
                "include": include,
                "already_awarded": already_awarded,
            })

        if not parsed_items:
            raise ValueError("هیچ تیمی با نتیجه تست دارای برچسب معتبر برای ثبت امتیاز وجود ندارد.")

        selected_items = [it for it in parsed_items if it["include"]]
        if not selected_items:
            raise ValueError("حداقل یک تیم باید برای ثبت امتیاز انتخاب شود.")

        for it in selected_items:
            if it["already_awarded"]:
                raise ValueError(f"امتیاز این دور تست برای تیم {it['group_id']} قبلاً ثبت شده است.")

        min_correct = min(it["correct"] for it in parsed_items)
        now = _now()
        awarded_rows: list[dict] = []
        total_awarded = 0.0

        for it in selected_items:
            gid = it["group_id"]
            group = _group_row(conn, gid)
            extra = max(0, it["correct"] - min_correct)
            award = round(extra * reward_val, 6)
            cash_before = float(group["cash"])
            cash_after = cash_before + award
            if award > 0:
                note = (
                    f"امتیاز تست مدل: {it['correct']} درست "
                    f"(کف {min_correct}، +{extra} × {reward_val:g} بلوط)"
                )
                conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash_after, gid))
                conn.execute(
                    "INSERT INTO transactions(group_id, photo_number, type, price, "
                    "balance_after, note, created_at) VALUES(?, ?, 'test_score', ?, ?, ?, ?)",
                    (gid, extra, award, cash_after, note, now),
                )
            if it["run_id"] is not None:
                conn.execute(
                    "UPDATE test_runs SET awarded_score=?, awarded_at=?, awarded_reward_per_photo=? "
                    "WHERE id=? AND group_id=?",
                    (award, now, reward_val, it["run_id"], gid),
                )
            total_awarded += award
            awarded_rows.append({
                "group_id": gid,
                "run_id": it["run_id"],
                "correct": it["correct"],
                "min_correct": min_correct,
                "extra_correct": extra,
                "awarded_score": award,
                "cash_before": cash_before,
                "cash_after": cash_after,
            })

        conn.execute(
            "INSERT INTO settings(key, value) VALUES('test_reward_per_photo', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (str(reward_val),),
        )

    schedule_excel_backup()
    return {
        "reward_per_photo": reward_val,
        "min_correct": min_correct,
        "total_awarded": total_awarded,
        "awarded": awarded_rows,
        "created_at": now,
    }


def group_portfolio(group_id: str) -> dict:
    init_db()
    gid = validate_group_id(group_id)
    with _connect() as conn:
        group = _group_row(conn, gid)
        holdings = conn.execute(
            "SELECT h.photo_number AS number, COUNT(*) AS quantity, "
            "SUM(h.bought_price) AS bought_price, h.class_index AS class_index, "
            "p.filename FROM holdings h JOIN photos p ON p.number = h.photo_number "
            "WHERE h.group_id=? GROUP BY h.photo_number, h.class_index "
            "ORDER BY h.photo_number, h.class_index",
            (group["id"],),
        ).fetchall()
        ledger = conn.execute(
            "SELECT * FROM transactions WHERE group_id=? ORDER BY id DESC LIMIT 200",
            (group["id"],),
        ).fetchall()
        spent = conn.execute(
            "SELECT COALESCE(SUM(price),0) FROM transactions "
            "WHERE group_id=? AND type='buy'", (group["id"],)
        ).fetchone()[0]
        earned = conn.execute(
            "SELECT COALESCE(SUM(price),0) FROM transactions "
            "WHERE group_id=? AND type='sell'", (group["id"],)
        ).fetchone()[0]
        run = conn.execute(
            "SELECT id, accuracy, correct, scored, awarded_score, awarded_at FROM test_runs "
            "WHERE group_id=? AND accuracy IS NOT NULL "
            "ORDER BY id DESC LIMIT 1", (group["id"],)
        ).fetchone()
        best_correct_per_class = None
        best_scored_per_class = None
        if run:
            rows_cls = conn.execute(
                "SELECT truth, COUNT(*) AS s, "
                "SUM(CASE WHEN predicted_index = truth THEN 1 ELSE 0 END) AS c "
                "FROM test_run_items "
                "WHERE run_id=? AND truth IN (0, 1, 2) AND predicted_index >= 0 "
                "GROUP BY truth",
                (run["id"],),
            ).fetchall()
            if rows_cls:
                cpc = [0, 0, 0]
                spc = [0, 0, 0]
                for rc in rows_cls:
                    idx = int(rc["truth"])
                    spc[idx] = int(rc["s"] or 0)
                    cpc[idx] = int(rc["c"] or 0)
                best_correct_per_class = cpc
                best_scored_per_class = spc
        q_row = conn.execute(
            "SELECT "
            "SUM(CASE WHEN status='active' THEN 1 ELSE 0 END) AS active_cnt, "
            "SUM(CASE WHEN status='submitted' THEN 1 ELSE 0 END) AS submitted_cnt, "
            "SUM(CASE WHEN status='graded' THEN 1 ELSE 0 END) AS graded_cnt, "
            "COALESCE(SUM(CASE WHEN status='graded' THEN score ELSE 0 END), 0) AS score_sum "
            "FROM questions WHERE group_id=?",
            (group["id"],),
        ).fetchone()
    holdings = [dict(h) for h in holdings]
    holdings_count = sum(int(h["quantity"]) for h in holdings)
    holdings_value = sum(float(h["bought_price"] or 0) for h in holdings)
    return {
        "id": group["id"], "name": group["name"],
        "cash": float(group["cash"]),
        "starting_capital": float(group["starting_capital"]),
        "holdings": holdings, "holdings_count": holdings_count,
        "holdings_value": holdings_value,
        "net_worth": float(group["cash"]) + holdings_value,
        "total_spent": float(spent), "total_earned_sell": float(earned),
        "best_accuracy": float(run["accuracy"]) if run else None,
        "best_correct": int(run["correct"] or 0) if run else None,
        "best_scored": int(run["scored"] or 0) if run else None,
        "best_run_id": int(run["id"]) if run else None,
        "best_awarded_score": (
            float(run["awarded_score"])
            if (run and run["awarded_score"] is not None)
            else None
        ),
        "best_awarded_at": run["awarded_at"] if run else None,
        "best_correct_per_class": best_correct_per_class,
        "best_scored_per_class": best_scored_per_class,
        "active_questions_count": int(q_row["active_cnt"] or 0),
        "submitted_questions_count": int(q_row["submitted_cnt"] or 0),
        "graded_questions_count": int(q_row["graded_cnt"] or 0),
        "question_score_total": float(q_row["score_sum"] or 0),
        "ledger": [dict(r) for r in ledger],
    }


def leaderboard() -> list[dict]:
    init_db()
    with _connect() as conn:
        groups = conn.execute("SELECT id FROM groups ORDER BY id").fetchall()
    boards = [group_portfolio(g["id"]) for g in groups]
    for rank, item in enumerate(
            sorted(boards, key=lambda x: x["net_worth"], reverse=True), start=1):
        item["rank"] = rank
    return sorted(boards, key=lambda x: x["rank"])


def ledger(group_id: str | None = None, limit: int = 200) -> list[dict]:
    init_db()
    gid = validate_group_id(group_id) if group_id else None
    with _connect() as conn:
        if gid:
            rows = conn.execute(
                "SELECT * FROM transactions WHERE group_id=? ORDER BY id DESC LIMIT ?",
                (gid, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM transactions ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
    return [dict(r) for r in rows]


_EVENT_SPECS: dict[str, tuple[str, str, int]] = {
    "buy": ("photo_buy", "خرید سفارشی", -1),
    "buy_pool1": ("photo_buy", "دسته ۱ (تصادفی · واقعی)", -1),
    "buy_pool1_fake": ("photo_buy", "دسته ۱ (تصادفی · کفتار/فیک)", -1),
    "buy_pool2": ("photo_buy", "دسته ۲ (تصادفی · واقعی)", -1),
    "buy_pool2_fake": ("photo_buy", "دسته ۲ (تصادفی · کفتار/فیک)", -1),
    "buy_test": ("photo_buy", "خرید عکس تست", -1),
    "sell": ("photo_sell", "فروش عکس به بانک", 1),
    "buy_question": ("question", "خرید سوال", -1),
    "grade_question": ("question", "نمره سوال", 1),
    "sell_question": ("question", "فروش سوال", 1),
    "manual_add": ("manual_score", "افزایش امتیاز دستی", 1),
    "manual_sub": ("manual_score", "کاهش امتیاز دستی", -1),
    "test_score": ("test_score", "امتیاز تست مدل", 1),
}


def list_all_events(group_id: str | None = None, limit: int | None = None) -> list[dict]:
    """همه رویدادها و تراکنش‌های مسابقه (خرید عکس سفارشی/تصادفی/تست، فروش، سوال و نمره)."""
    init_db()
    gid = validate_group_id(group_id) if group_id else None
    with _connect() as conn:
        sql = "SELECT * FROM transactions"
        params: list = []
        if gid:
            sql += " WHERE group_id=?"
            params.append(gid)
        sql += " ORDER BY id DESC"
        if limit is not None and int(limit) > 0:
            sql += " LIMIT ?"
            params.append(int(limit))
        tx_rows = conn.execute(sql, params).fetchall()
        photo_rows = conn.execute("SELECT number, class_index, filename FROM photos").fetchall()
        fake_rows = conn.execute(
            "SELECT group_id, pool_id, slot, fake_file FROM pool_draws WHERE is_fake=1"
        ).fetchall()

    photos_map = {int(r["number"]): dict(r) for r in photo_rows}
    fake_map = {
        (r["group_id"], r["pool_id"], int(r["slot"])): r["fake_file"]
        for r in fake_rows
        if r["fake_file"]
    }
    test_catalog = list_test_catalog()
    test_by_file = {item["file"]: item for item in test_catalog}
    test_by_num = {int(item["number"]): item for item in test_catalog}

    out: list[dict] = []
    for r in tx_rows:
        tx_type = r["type"]
        category, type_label, sign = _EVENT_SPECS.get(tx_type, ("other", tx_type, 0))
        num = int(r["photo_number"])
        price = float(r["price"] or 0)
        note = r["note"] or ""
        tx_gid = r["group_id"]

        class_index: int | None = None
        image_url: str | None = None
        is_fake = False
        item_label = f"#{num}"

        if tx_type in ("buy", "buy_pool1", "buy_pool2", "sell"):
            class_index = class_for_number(num)
            if class_index is None and num in photos_map:
                class_index = int(photos_map[num]["class_index"])
            if num in photos_map:
                image_url = f"/api/competition/photos/{num}/image"
            item_label = f"عکس #{num}"
        elif tx_type in ("buy_pool1_fake", "buy_pool2_fake"):
            pool_id = "pool1" if tx_type == "buy_pool1_fake" else "pool2"
            fake_file = fake_map.get((tx_gid, pool_id, num))
            if not fake_file and pool_id in POOLS:
                slots = POOLS[pool_id].slots
                if 1 <= num <= len(slots) and slots[num - 1].is_fake:
                    fake_file = slots[num - 1].fake_file
            if fake_file:
                image_url = f"/api/competition/fake-photos/{quote(fake_file)}"
            is_fake = True
            item_label = f"جایگاه #{num}"
        elif tx_type == "buy_test":
            meta = test_by_file.get(note) or test_by_num.get(num) or {}
            file_rel = meta.get("file") or note
            if file_rel:
                image_url = f"/api/competition/test-photos/image?file={quote(file_rel)}&test_set=test"
            class_index = meta.get("class_index")
            item_label = f"تست #{num}"
        elif tx_type in ("buy_question", "grade_question", "sell_question"):
            item_label = f"سوال #{num}"
        elif tx_type in ("manual_add", "manual_sub"):
            item_label = "امتیاز دستی"
        elif tx_type == "test_score":
            item_label = f"+{num} درست" if num > 0 else "امتیاز تست"

        out.append({
            "id": int(r["id"]),
            "group_id": tx_gid,
            "type": tx_type,
            "category": category,
            "type_label": type_label,
            "item_number": num,
            "photo_number": num,
            "item_label": item_label,
            "class_index": class_index,
            "is_fake": is_fake,
            "image_url": image_url,
            "price": price,
            "cash_delta": price * sign,
            "balance_after": float(r["balance_after"] or 0),
            "note": note,
            "created_at": r["created_at"],
        })
    return out


def record_test_run(group_id: str | None, model: str, results: list[dict],
                    accuracy: float | None, correct: int | None = None,
                    scored: int | None = None, epochs: int | None = None,
                    test_set: str = "test") -> dict:
    init_db()
    if correct is None or scored is None:
        scored_calc = sum(1 for r in results if r.get("truth") is not None)
        correct_calc = sum(1 for r in results
                           if r.get("truth") is not None and r.get("index") == r["truth"])
        scored = scored_calc if scored is None else scored
        correct = correct_calc if correct is None else correct
    counts: dict[str, int] = {}
    confs = [r["confidence"] for r in results if r.get("confidence")]
    for r in results:
        counts[r.get("label", "?")] = counts.get(r.get("label", "?"), 0) + 1
    with _lock, _connect() as conn:
        cur = conn.execute(
            "INSERT INTO test_runs(group_id, model, total, avg_confidence, counts, "
            "accuracy, correct, scored, epochs, test_set, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (group_id, model, len(results),
             sum(confs) / len(confs) if confs else None,
             json.dumps(counts, ensure_ascii=False),
             accuracy, correct, scored, epochs, test_set, _now()),
        )
        run_id = cur.lastrowid
        for r in results:
            conn.execute(
                "INSERT INTO test_run_items(run_id, photo_number, file, label, "
                "predicted_index, truth, confidence, test_set) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, r.get("number"), r.get("file") or "",
                 r.get("label", "?"), r.get("index"), r.get("truth"),
                 r.get("confidence"), r.get("test_set") or "test"),
            )
    schedule_excel_backup()
    return {"id": run_id, "group_id": group_id, "model": model,
            "total": len(results), "counts": counts, "accuracy": accuracy,
            "correct": correct, "scored": scored, "epochs": epochs,
            "test_set": test_set}


def get_test_run(run_id: int) -> dict | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM test_runs WHERE id=?", (int(run_id),)
        ).fetchone()
    if not row:
        return None
    d = dict(row)
    d["counts"] = json.loads(d["counts"] or "{}")
    return d


def list_test_run_items(run_id: int) -> list[dict]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM test_run_items WHERE run_id=? ORDER BY id", (int(run_id),)
        ).fetchall()
    return [dict(r) for r in rows]


def list_test_runs(limit: int = 20) -> list[dict]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM test_runs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["counts"] = json.loads(d["counts"] or "{}")
        out.append(d)
    return out


_backup_lock = threading.Lock()
_backup_cv = threading.Condition()
_backup_dirty = False
_backup_target: tuple[Path, Path] | None = None
_backup_worker_started = False


def _collect_backup_sheets() -> dict[str, tuple[list[str], list[list]]]:
    boards = leaderboard()
    events = list_all_events(limit=None)
    with _connect() as conn:
        questions_rows = conn.execute(
            "SELECT id, group_id, question_number, bought_price, status, score, "
            "bought_at, submitted_at, graded_at FROM questions ORDER BY id DESC"
        ).fetchall()
        runs_rows = conn.execute(
            "SELECT id, group_id, model, test_set, epochs, correct, scored, total, "
            "accuracy, avg_confidence, awarded_score, awarded_reward_per_photo, "
            "awarded_at, created_at FROM test_runs ORDER BY id DESC"
        ).fetchall()
        draws_rows = conn.execute(
            "SELECT id, group_id, pool_id, slot, is_fake, photo_number, fake_file, "
            "bought_price, drawn_at FROM pool_draws ORDER BY id DESC"
        ).fetchall()
        bought_test_rows = conn.execute(
            "SELECT id, group_id, file, bought_price, bought_at "
            "FROM bought_test_photos ORDER BY id DESC"
        ).fetchall()
        settings_rows = conn.execute(
            "SELECT key, value FROM settings ORDER BY key"
        ).fetchall()

    teams_rows = []
    holdings_rows = []
    for b in boards:
        per_cls = [0, 0, 0]
        for h in b["holdings"]:
            idx = int(h.get("class_index") or 0)
            if 0 <= idx < 3:
                per_cls[idx] += int(h.get("quantity") or 0)
            holdings_rows.append([
                h["number"],
                b["id"],
                h["quantity"],
                h["bought_price"],
                idx,
                h["filename"],
            ])
        teams_rows.append([
            b.get("rank"),
            b["id"],
            b["name"],
            b["cash"],
            b["holdings_count"],
            per_cls[0],
            per_cls[1],
            per_cls[2],
            b["holdings_value"],
            b["net_worth"],
            b["total_spent"],
            b["total_earned_sell"],
            b["best_accuracy"],
            b.get("best_correct"),
            b.get("best_scored"),
            b.get("best_awarded_score"),
            b.get("active_questions_count"),
            b.get("graded_questions_count"),
            b.get("question_score_total"),
        ])

    events_rows = [
        [
            ev["id"],
            ev["group_id"],
            ev["type_label"],
            ev["type"],
            ev["item_label"],
            ev["item_number"],
            ev["class_index"],
            1 if ev["is_fake"] else 0,
            ev["price"],
            ev["cash_delta"],
            ev["balance_after"],
            ev["note"],
            ev["created_at"],
        ]
        for ev in events
    ]

    return {
        "گروه‌ها": (
            [
                "رتبه", "گروه", "نام", "موجودی نقد", "تعداد عکس",
                "عکس دسته ۰", "عکس دسته ۱", "عکس دسته ۲", "ارزش دارایی",
                "ارزش خالص", "کل خرید", "کل فروش", "بهترین دقت تست",
                "درست تست", "کل تست", "امتیاز ثبت‌شده تست",
                "سوال فعال", "سوال نمره‌داده‌شده", "مجموع نمره سوال",
            ],
            teams_rows,
        ),
        "دارایی‌ها": (
            ["شماره عکس", "مالک", "تعداد", "قیمت خرید", "دسته", "فایل"],
            holdings_rows,
        ),
        "اتفاق‌ها و تراکنش‌ها": (
            [
                "شناسه", "گروه", "نوع اتفاق", "کد نوع", "مورد", "شماره",
                "دسته", "فیک", "مبلغ / امتیاز", "تغییر موجودی",
                "موجودی بعد", "توضیحات", "تاریخ",
            ],
            events_rows,
        ),
        "سوال‌ها": (
            [
                "شناسه", "گروه", "شماره سوال", "قیمت خرید", "وضعیت",
                "نمره", "زمان خرید", "زمان تحویل", "زمان نمره‌دهی",
            ],
            [list(r) for r in questions_rows],
        ),
        "نتایج تست‌ها": (
            [
                "شناسه", "گروه", "مدل", "مجموعه تست", "دور آموزش", "درست",
                "دارای برچسب", "کل", "دقت", "میانگین اطمینان",
                "امتیاز ثبت‌شده", "پاداش هر عکس", "زمان ثبت امتیاز", "تاریخ",
            ],
            [list(r) for r in runs_rows],
        ),
        "قرعه‌کشی‌های تصادفی": (
            [
                "شناسه", "گروه", "دسته تصادفی", "جایگاه", "فیک",
                "شماره عکس", "فایل فیک", "قیمت", "تاریخ",
            ],
            [list(r) for r in draws_rows],
        ),
        "عکس‌های تست": (
            ["شناسه", "گروه", "فایل", "قیمت خرید", "تاریخ"],
            [list(r) for r in bought_test_rows],
        ),
        "تنظیمات": (
            ["کلید", "مقدار"],
            [list(r) for r in settings_rows],
        ),
    }


def _write_workbook_atomic(path: Path, sheets: dict[str, tuple[list[str], list[list]]]) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="E8C07A")
    header_font = Font(bold=True)

    for idx, (title, (headers, rows)) in enumerate(sheets.items()):
        ws = wb.active if idx == 0 else wb.create_sheet(title)
        ws.title = title
        ws.views.sheetView[0].rightToLeft = True
        ws.append(headers)
        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill
        for row in rows:
            ws.append(row)
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = max(14, min(42, max_len + 4))

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.stem}_{threading.get_ident()}.tmp.xlsx")
    try:
        wb.save(tmp_path)
        wb.close()
        os.replace(tmp_path, path)
    finally:
        try:
            wb.close()
        except Exception:
            pass
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def _write_backup_files(data_dir: Path, db_path: Path) -> list[Path]:
    if not db_path.exists() or db_path != DB_PATH or data_dir != DATA_DIR:
        return []
    sheets = _collect_backup_sheets()
    backup_dir = data_dir / "backups"
    targets: list[tuple[Path, dict[str, tuple[list[str], list[list]]]]] = [
        (backup_dir / "competition_backup.xlsx", sheets),
        (backup_dir / "teams.xlsx", {"گروه‌ها": sheets["گروه‌ها"]}),
        (backup_dir / "holdings.xlsx", {"دارایی‌ها": sheets["دارایی‌ها"]}),
        (backup_dir / "events.xlsx", {"اتفاق‌ها و تراکنش‌ها": sheets["اتفاق‌ها و تراکنش‌ها"]}),
        (backup_dir / "questions.xlsx", {"سوال‌ها": sheets["سوال‌ها"]}),
        (backup_dir / "test_runs.xlsx", {"نتایج تست‌ها": sheets["نتایج تست‌ها"]}),
        (backup_dir / "pool_draws.xlsx", {"قرعه‌کشی‌های تصادفی": sheets["قرعه‌کشی‌های تصادفی"]}),
    ]
    written: list[Path] = []
    for target_path, subset in targets:
        try:
            _write_workbook_atomic(target_path, subset)
            written.append(target_path)
        except OSError:
            # اگر فایل اکسل در ویندوز توسط کاربر باز و قفل باشد، بقیه فایل‌ها همچنان آپدیت شوند
            continue
    return written


def sync_excel_backups() -> list[Path]:
    """همگام‌سازی فوری تمام فایل‌های اکسل بکاپ در data/backups/ از روی دیتابیس."""
    init_db()
    with _backup_lock:
        return _write_backup_files(DATA_DIR, DB_PATH)


def flush_excel_backups() -> None:
    global _backup_dirty
    with _backup_cv:
        _backup_dirty = False
        target = _backup_target or (DATA_DIR, DB_PATH)
    if target[1].exists() and target[1] == DB_PATH:
        with _backup_lock:
            try:
                _write_backup_files(target[0], target[1])
            except (OSError, sqlite3.Error):
                pass


def _excel_backup_worker() -> None:
    global _backup_dirty
    while True:
        with _backup_cv:
            while not _backup_dirty:
                _backup_cv.wait()
            _backup_cv.wait(timeout=0.2)
            _backup_dirty = False
            target = _backup_target or (DATA_DIR, DB_PATH)
        data_dir, db_path = target
        if not db_path.exists() or db_path != DB_PATH or data_dir != DATA_DIR:
            continue
        with _backup_lock:
            try:
                _write_backup_files(data_dir, db_path)
            except (OSError, sqlite3.Error):
                pass


def schedule_excel_backup() -> None:
    """زمان‌بندی بکاپ غیرمسدودکننده در اکسل‌های data/backups/ پس از تغییر دیتابیس."""
    global _backup_dirty, _backup_target, _backup_worker_started
    with _backup_cv:
        _backup_dirty = True
        _backup_target = (DATA_DIR, DB_PATH)
        if not _backup_worker_started:
            _backup_worker_started = True
            threading.Thread(
                target=_excel_backup_worker,
                name="excel-backup-worker",
                daemon=True,
            ).start()
        _backup_cv.notify_all()


# openpyxl را قبل از ثبت atexit وارد می‌کنیم تا هنگام خروج برنامه،
# flush_excel_backups پیش از پاک‌سازی داخلی openpyxl اجرا شود.
import openpyxl as _openpyxl  # noqa: F401,E402

atexit.register(flush_excel_backups)


def export_xlsx(path: Path) -> Path:
    init_db()
    sheets = _collect_backup_sheets()
    with _backup_lock:
        _write_workbook_atomic(path, sheets)
    return path
