from __future__ import annotations

import base64
import os
import random
import re
import shutil
import threading
import uuid
from io import BytesIO
from pathlib import Path

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from starlette.middleware.sessions import SessionMiddleware

import competition
from accounts import USER_RE, load_users
from architectures import get_registry
from model_engine import SEED, SUPPORTED_EXTS, ImageClassifier, list_images
from competition import ALL_PHOTO, GROUP_DATASET, TEST_DIR, TEST_HARD_DIR, parse_numbers, parse_photo_number
from photo_pools import fake_photo_file

ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "dataset"
MODELS = ROOT / "models"
STATIC = ROOT / "static"
USERDATA = ROOT / "userdata"
USERS = load_users()

DATASET.mkdir(parents=True, exist_ok=True)
MODELS.mkdir(parents=True, exist_ok=True)
USERDATA.mkdir(parents=True, exist_ok=True)
ALL_PHOTO.mkdir(parents=True, exist_ok=True)
TEST_DIR.mkdir(parents=True, exist_ok=True)
GROUP_DATASET.mkdir(parents=True, exist_ok=True)
for i in range(3):
    (DATASET / f"class_{i}").mkdir(parents=True, exist_ok=True)

SEED_RANGES = {
    "1": (1, 20),
    "2": (21, 80),
    "3": (81, 100),
}

classifier = ImageClassifier(MODELS)
train_lock = threading.Lock()
train_exec_lock = threading.Lock()
train_state = {
    "running": False,
    "epoch": 0,
    "total": 0,
    "message": "هنوز آموزشی شروع نشده.",
    "error": None,
    "done": False,
    "metrics": None,
}
group_train_states: dict[str, dict] = {}
run_all_state: dict = {
    "running": False,
    "done": False,
    "cancel": False,
    "cancelled": False,
    "error": None,
    "arch": "resnet18_weak",
    "epochs": 12,
    "total": 0,
    "completed": 0,
    "current_group": None,
    "message": "هنوز اجرایی شروع نشده.",
    "results": [],
    "skipped": [],
}


def _nat_key(group_id: str) -> tuple[str, int, str]:
    m = re.match(r"^([^\d]*?)(\d+)$", group_id)
    if m:
        return (m.group(1), int(m.group(2)), group_id)
    return (group_id, 0, group_id)

app = FastAPI(title="دسته‌بند گروهی عکس — مسابقه خرید و فروش عکس")
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SESSION_SECRET", "batch-photo-classifier-local"),
    same_site="lax",
    https_only=False,
)

# مرجع داده مسابقه: SQLite — بدون گوگل‌شیت. تیم‌ها به‌صورت دستی ساخته می‌شوند (بدون تیم پیش‌فرض).
competition.init_db()
try:
    competition.rescan_photos()
except Exception:
    pass
competition.schedule_excel_backup()


def current_user(request: Request) -> str | None:
    username = request.session.get("user")
    if username and username in USERS and USER_RE.match(username):
        return username
    return None


def require_user(request: Request) -> str:
    username = current_user(request)
    if not username:
        raise HTTPException(401, "برای ذخیره عکس اول وارد شو.")
    return username


def user_photos_dir(username: str) -> Path:
    path = USERDATA / username / "photos"
    path.mkdir(parents=True, exist_ok=True)
    return path


def class_dir(index: int) -> Path:
    if index not in (0, 1, 2):
        raise HTTPException(400, "فقط سه دسته وجود دارد.")
    path = DATASET / f"class_{index}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_upload(dest: Path, raw: bytes, filename: str) -> Path:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTS:
        raise HTTPException(400, f"فرمت پشتیبانی نمی‌شود: {filename}")
    dest.mkdir(parents=True, exist_ok=True)
    name = f"{Path(filename).stem}_{uuid.uuid4().hex[:8]}{suffix}"
    path = dest / name
    path.write_bytes(raw)
    return path


def snapshot() -> dict:
    counts = [len(list_images(class_dir(i))) for i in range(3)]
    previews = []
    for i in range(3):
        files = list_images(class_dir(i))[:10]
        previews.append([f"/api/image/{i}/{p.name}" for p in files])
    return {
        "classes": classifier.class_names,
        "counts": counts,
        "previews": previews,
        "ready": classifier.is_ready(),
        "train": train_state,
    }


def album_payload(username: str) -> dict:
    files = list_images(user_photos_dir(username))
    return {
        "username": username,
        "count": len(files),
        "photos": [{"name": p.name, "url": f"/api/my/photos/{p.name}"} for p in files],
    }


def _thumb_data_url(image: Image.Image) -> str:
    preview = image.copy()
    preview.thumbnail((160, 160))
    buf = BytesIO()
    preview.save(buf, format="JPEG", quality=82)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


@app.post("/api/login")
def login(request: Request, username: str = Form(...), password: str = Form(...)) -> dict:
    record = USERS.get(username.strip())
    if not record or record["password"] != str(password).strip():
        raise HTTPException(401, "نام کاربری یا رمز اشتباه است.")
    request.session["user"] = username.strip()
    return {"ok": True, "username": username.strip()}


@app.post("/api/logout")
def logout(request: Request) -> dict:
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def me(request: Request) -> dict:
    username = current_user(request)
    if not username:
        return {"username": None}
    return {"username": username}


@app.get("/api/my/photos")
def list_my_photos(username: str = Depends(require_user)) -> dict:
    return album_payload(username)


@app.post("/api/my/photos")
async def upload_my_photos(
    files: list[UploadFile] = File(...),
    username: str = Depends(require_user),
) -> dict:
    folder = user_photos_dir(username)
    saved = 0
    for item in files:
        data = await item.read()
        if not data:
            continue
        name = item.filename or "image.jpg"
        suffix = Path(name).suffix.lower()
        if suffix not in SUPPORTED_EXTS:
            continue
        save_upload(folder, data, name)
        saved += 1
    if saved == 0:
        raise HTTPException(400, "هیچ عکس معتبری آپلود نشد.")
    payload = album_payload(username)
    payload["saved"] = saved
    return payload


@app.post("/api/my/photos/clear")
def clear_my_photos(username: str = Depends(require_user)) -> dict:
    folder = user_photos_dir(username)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    return album_payload(username)


@app.post("/api/my/photos/delete/{name}")
def delete_my_photo(name: str, username: str = Depends(require_user)) -> dict:
    path = user_photos_dir(username) / Path(name).name
    if path.exists():
        path.unlink()
    return album_payload(username)


@app.get("/api/my/photos/{name}")
def my_photo_file(name: str, username: str = Depends(require_user)):
    path = user_photos_dir(username) / Path(name).name
    if not path.exists() or not path.is_file():
        raise HTTPException(404, "عکس پیدا نشد.")
    return FileResponse(path)


@app.post("/api/seed")
def roll_seed(option: str = Form(...)) -> dict:
    key = option.strip()
    bounds = SEED_RANGES.get(key)
    if not bounds:
        raise HTTPException(400, "فقط گزینه ۱، ۲ یا ۳ مجاز است.")
    low, high = bounds
    return {
        "option": key,
        "low": low,
        "high": high,
        "number": random.randint(low, high),
    }


# ---------------- مسابقه: خرید و فروش عکس (SQLite) ----------------

def _require_arch(arch: str):
    reg = get_registry()
    if not reg.has(arch):
        raise HTTPException(400, f"مدل نامعتبر: {arch}")
    return reg.get(arch)


@app.get("/api/archs")
def list_archs() -> dict:
    return {"archs": get_registry().list_metadata()}


@app.get("/api/competition/state")
def competition_state() -> dict:
    photos = competition.list_photos()
    return {
        "settings": competition.get_settings(),
        "photos_total": len(photos),
        "photos_purchases": sum(int(p.get("purchase_count") or 0) for p in photos),
        "test_total": len(list_images(TEST_DIR)),
        "test_hard_total": len(list_images(TEST_HARD_DIR)),
        "groups_count": len(competition.leaderboard()),
        "classes": classifier.class_names,
        "archs": get_registry().list_metadata(),
    }


@app.get("/api/competition/holdings")
def competition_holdings() -> dict:
    return {"holdings": competition.list_all_holdings()}


@app.post("/api/competition/rescan")
def competition_rescan() -> dict:
    return competition.rescan_photos() | competition_state()


@app.get("/api/competition/photos")
def competition_photos(status: str | None = None) -> dict:
    return {"photos": competition.list_photos(status)}


@app.get("/api/competition/photos/{number}/image")
def competition_photo_image(number: int):
    path = competition.photo_file(number)
    if not path:
        raise HTTPException(404, "عکس پیدا نشد.")
    return FileResponse(path, headers={"Cache-Control": "no-store, max-age=0"})


@app.get("/api/competition/groups")
def competition_groups() -> dict:
    return {"groups": competition.leaderboard()}


def _require_valid_group_id(group_id: str) -> str:
    try:
        return competition.validate_group_id(group_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


def _group_dataset_dir(group_id: str) -> Path:
    try:
        return competition.group_dataset_dir(group_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


def _group_model_dir(group_id: str) -> Path:
    gid = _require_valid_group_id(group_id)
    try:
        return competition.safe_child_dir(MODELS, f"group_{gid}")
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/competition/groups/{group_id}")
def competition_group(group_id: str) -> dict:
    gid = _require_valid_group_id(group_id)
    try:
        return competition.group_portfolio(gid)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/competition/groups")
def competition_create_group(group_id: str = Form(...), name: str = Form(""),
                             capital: float | None = Form(None)) -> dict:
    try:
        return competition.create_group(group_id, name or None, capital)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.delete("/api/competition/groups/{group_id}")
def competition_delete_group(group_id: str) -> dict:
    gid = _require_valid_group_id(group_id)
    model_dir = _group_model_dir(gid)
    try:
        out = competition.delete_group(gid)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    shutil.rmtree(model_dir, ignore_errors=True)
    return out


@app.post("/api/competition/settings")
def competition_settings(starting_capital: float | None = Form(None),
                         default_photo_price: float | None = Form(None),
                         custom_photo_price: float | None = Form(None),
                         pool1_price: float | None = Form(None),
                         pool2_price: float | None = Form(None),
                         test_photo_price: float | None = Form(None),
                         sellback_rate: float | None = Form(None),
                         question_price: float | None = Form(None),
                         max_active_questions: int | None = Form(None),
                         show_per_class_correct: bool | None = Form(None),
                         show_per_class_photos: bool | None = Form(None),
                         test_reward_per_photo: float | None = Form(None)) -> dict:
    try:
        return competition.set_settings(starting_capital=starting_capital,
                                        default_photo_price=default_photo_price,
                                        custom_photo_price=custom_photo_price,
                                        pool1_price=pool1_price,
                                        pool2_price=pool2_price,
                                        test_photo_price=test_photo_price,
                                        sellback_rate=sellback_rate,
                                        question_price=question_price,
                                        max_active_questions=max_active_questions,
                                        show_per_class_correct=show_per_class_correct,
                                        show_per_class_photos=show_per_class_photos,
                                        test_reward_per_photo=test_reward_per_photo)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/competition/photos/{number}/price")
def competition_set_price(number: int, price: float = Form(...)) -> dict:
    try:
        return competition.set_photo_price(number, price)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/competition/pools")
def competition_pools(group_id: str | None = None) -> dict:
    try:
        return competition.group_pool_status(group_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/competition/fake-photos/{filename}")
def competition_fake_photo_image(filename: str):
    path = fake_photo_file(filename)
    if not path:
        raise HTTPException(404, "عکس پیدا نشد.")
    return FileResponse(path)


@app.post("/api/competition/buy-random")
def competition_buy_random(group_id: str = Form(...), pool_id: str = Form(...),
                           count: int = Form(1),
                           price: float | None = Form(None)) -> dict:
    try:
        return competition.buy_random_from_pool(group_id, pool_id, count=count, price_override=price)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/competition/buy")
def competition_buy(group_id: str = Form(...), numbers: str = Form(...),
                    class_index: int = Form(0),
                    price: float | None = Form(None)) -> dict:
    try:
        return competition.buy_photos(group_id, numbers, class_index, price)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/competition/sell")
def competition_sell(group_id: str = Form(...), numbers: str = Form(...)) -> dict:
    try:
        return competition.sell_photos(group_id, numbers)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/competition/groups/{group_id}/questions")
def competition_group_questions(group_id: str) -> dict:
    gid = _require_valid_group_id(group_id)
    try:
        return competition.list_group_questions(gid)
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.post("/api/competition/questions/buy")
def competition_buy_questions(group_id: str = Form(...),
                              numbers: str = Form(""),
                              price: float | None = Form(None)) -> dict:
    try:
        return competition.buy_questions(group_id, numbers, price)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/competition/questions/{question_id}/submitted")
def competition_set_question_submitted(
    question_id: int,
    submitted: bool = Form(True),
) -> dict:
    try:
        return competition.set_question_submitted(question_id, submitted)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/competition/questions/{question_id}/grade")
def competition_grade_question(question_id: int, score: float = Form(...)) -> dict:
    try:
        return competition.grade_question(question_id, score)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/competition/questions/{question_id}/sell")
def competition_sell_question(question_id: int) -> dict:
    try:
        return competition.sell_question(question_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/competition/manual-scores")
def competition_manual_scores(group_id: str | None = None, limit: int = 100) -> dict:
    gid = _require_valid_group_id(group_id) if group_id else None
    return {"items": competition.list_manual_scores(gid, limit)}


@app.post("/api/competition/manual-score")
def competition_manual_score(
    group_id: str = Form(...),
    delta: float = Form(...),
    note: str = Form(""),
) -> dict:
    try:
        return competition.adjust_manual_score(group_id, delta, note)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/competition/ledger")
def competition_ledger(group_id: str | None = None, limit: int = 200) -> dict:
    gid = _require_valid_group_id(group_id) if group_id else None
    return {"items": competition.ledger(gid, limit)}


@app.get("/api/competition/events")
def competition_events(group_id: str | None = None, limit: int | None = None) -> dict:
    gid = _require_valid_group_id(group_id) if group_id else None
    return {"items": competition.list_all_events(gid, limit)}


@app.get("/api/competition/leaderboard")
def competition_leaderboard() -> dict:
    return {"items": competition.leaderboard()}


@app.get("/api/competition/export.xlsx")
def competition_export():
    path = competition.DATA_DIR / "export.xlsx"
    competition.export_xlsx(path)
    return FileResponse(path, filename="competition.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.post("/api/competition/train/{group_id}")
def competition_train_group(group_id: str, epochs: int = Form(12),
                            batch_size: int = Form(8),
                            arch: str = Form("resnet18_weak"),
                            seed: int = Form(SEED)) -> dict:
    gid = _require_valid_group_id(group_id)
    arch_spec = _require_arch(arch)
    epochs = max(3, min(40, int(epochs)))
    batch_size = max(2, min(16, int(batch_size)))
    dataset_root = _group_dataset_dir(gid)
    model_dir = _group_model_dir(gid)
    if not dataset_root.exists():
        raise HTTPException(400, "این گروه هنوز عکسی نخریده است.")
    state = group_train_states.setdefault(gid, {
        "running": False, "epoch": 0, "total": 0,
        "message": "هنوز آموزشی شروع نشده.", "error": None, "done": False,
        "cancel": False, "cancelled": False, "metrics": None,
    })
    with train_lock:
        if state["running"]:
            raise HTTPException(409, "آموزش این گروه در حال اجراست.")
        state.update({"running": True, "epoch": 0, "total": epochs,
                      "message": f"شروع آموزش ({arch_spec.label})...",
                      "error": None, "done": False, "cancel": False,
                      "cancelled": False, "metrics": None})
    group_classifier = ImageClassifier(model_dir)
    group_classifier.class_names = classifier.class_names

    def work() -> None:
        try:
            if train_exec_lock.locked():
                state["message"] = "در صف انتظار آموزش..."
            with train_exec_lock:
                if state.get("cancel"):
                    raise RuntimeError("آموزش توسط کاربر لغو شد.")
                state["message"] = f"شروع آموزش ({arch_spec.label})..."
                metrics = group_classifier.train(
                    dataset_root, epochs=epochs, batch_size=batch_size,
                    progress=lambda e, total, msg: (
                        not state.get("cancel")
                        and state.update({"epoch": e, "total": total, "message": msg})
                    ),
                    should_stop=lambda: bool(state.get("cancel")),
                    arch=arch,
                    seed=seed,
                )
            state.update({"metrics": metrics, "done": True, "message": "آموزش مدل گروه تمام شد."})
        except Exception as exc:
            if state.get("cancel"):
                state["cancelled"] = True
                state["error"] = None
                state["message"] = "آموزش توسط کاربر لغو شد."
            else:
                state["error"] = str(exc)
                state["message"] = str(exc)
        finally:
            state["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return {"group": gid, "train": state}


@app.post("/api/competition/train/{group_id}/cancel")
def competition_train_cancel(group_id: str) -> dict:
    gid = _require_valid_group_id(group_id)
    with train_lock:
        state = group_train_states.get(gid)
        if not state or not state.get("running"):
            return {"group": gid, "running": False, "message": "آموزشی در حال اجرا نیست."}
        state["cancel"] = True
        state["message"] = "در حال لغو آموزش..."
        return {"group": gid, **state}


@app.get("/api/competition/train/{group_id}/status")
def competition_train_status(group_id: str) -> dict:
    gid = _require_valid_group_id(group_id)
    state = group_train_states.get(gid)
    if not state:
        return {"group": gid, "running": False, "epoch": 0, "total": 0,
                "message": "هنوز آموزشی شروع نشده.", "error": None,
                "done": False, "metrics": None}
    return {"group": gid, **state}


@app.get("/api/competition/groups/{group_id}/dataset")
def competition_group_dataset(group_id: str) -> dict:
    gid = _require_valid_group_id(group_id)
    root = _group_dataset_dir(gid)
    classes = classifier.class_names
    per_class = []
    for i, name in enumerate(classes):
        files = list_images(root / f"class_{i}") if root.exists() else []
        per_class.append({"index": i, "name": name, "count": len(files)})
    total = sum(c["count"] for c in per_class)
    ready = all(c["count"] >= 1 for c in per_class)
    return {"group": gid, "classes": per_class, "total": total,
            "ready": ready,
            "message": "آماده آموزش است." if ready else
            "برای آموزش، هر دسته حداقل ۱ عکس خریده‌شده لازم دارد."}


def _test_dir(test_set: str) -> Path:
    name = (test_set or "test").strip().lower()
    if name == "hard":
        return TEST_HARD_DIR
    if name == "test":
        return TEST_DIR
    raise HTTPException(400, "مجموعه تست نامعتبر است.")


def _resolve_test_files(test_set: str) -> tuple[list[Path], str]:
    """فایل‌های تست را برمی‌گرداند + برچسب مجموعه‌ای که اجرا می‌شود.
    سه حالت: معمولی (۷۵ عکس)، سخت (۱۵ عکس)، هر دو (۹۰ عکس)."""
    name = (test_set or "test").strip().lower()
    if name == "hard":
        return list_images(TEST_HARD_DIR), "hard"
    if name == "both":
        return list_images(TEST_DIR) + list_images(TEST_HARD_DIR), "both"
    if name == "test":
        return list_images(TEST_DIR), "test"
    raise HTTPException(400, "مجموعه تست نامعتبر است.")


def _evaluate_test_files(
    model: ImageClassifier,
    gid: str | None,
    model_label: str,
    files: list[Path],
    epochs: int | None,
    with_thumbs: bool = True,
    run_test_set: str = "test",
    should_stop=None,
) -> dict:
    results = model.predict_paths(files, should_stop=should_stop)
    correct = 0
    scored = 0
    correct_per_class = [0] * len(model.class_names)
    scored_per_class = [0] * len(model.class_names)
    for path, row in zip(files, results):
        # برچسب واقعی فقط وقتی هست که عکس تست داخل زیرپوشه دسته باشد
        parent = path.parent.name
        truth = None
        if parent in model.class_names:
            truth = model.class_names.index(parent)
        elif parent.startswith("class_"):
            try:
                truth = int(parent.split("_", 1)[1])
            except ValueError:
                truth = None
        row["number"] = parse_photo_number(path.name)
        # هر فایل نسبت به پوشه خودش (test یا test-hard) آدرس‌دهی می‌شود
        if path.is_relative_to(TEST_HARD_DIR):
            row["file"] = path.relative_to(TEST_HARD_DIR).as_posix()
            row["test_set"] = "hard"
        else:
            row["file"] = path.relative_to(TEST_DIR).as_posix()
            row["test_set"] = "test"
        row["truth"] = truth
        if truth is not None and row.get("index", -1) >= 0:
            scored += 1
            if 0 <= truth < len(scored_per_class):
                scored_per_class[truth] += 1
            if row["index"] == truth:
                correct += 1
                if 0 <= truth < len(correct_per_class):
                    correct_per_class[truth] += 1
        if with_thumbs:
            try:
                row["thumb"] = _thumb_data_url(Image.open(path).convert("RGB"))
            except Exception:
                row["thumb"] = ""
    accuracy = (correct / scored) if scored else None
    run = competition.record_test_run(gid, model_label, results, accuracy,
                                      correct=correct, scored=scored, epochs=epochs,
                                      test_set=run_test_set)
    counts: dict[str, int] = {name: 0 for name in model.class_names}
    for row in results:
        if row.get("index", -1) >= 0:
            counts[row["label"]] = counts.get(row["label"], 0) + 1
    return {"results": results, "counts": counts, "classes": model.class_names,
            "model": model_label, "accuracy": accuracy,
            "scored": scored, "correct": correct,
            "correct_per_class": correct_per_class,
            "scored_per_class": scored_per_class,
            "run": run}


@app.post("/api/competition/test-folder")
def competition_test_folder(group_id: str | None = Form(None),
                           epochs: int | None = Form(None),
                           test_set: str = Form("test")) -> dict:
    files, run_test_set = _resolve_test_files(test_set)
    if not files:
        raise HTTPException(400, "پوشه تست خالی است؛ عکس تست داخل آن بگذار.")
    gid: str | None = None
    if group_id:
        gid = _require_valid_group_id(group_id)
        model = ImageClassifier(_group_model_dir(gid))
        reg = get_registry()
        if reg.has(model.arch):
            model_label = f"مدل گروه {gid} ({reg.get(model.arch).label})"
        else:
            model_label = f"مدل گروه {gid}"
        if not model.is_ready():
            raise HTTPException(400, f"مدل گروه {gid} هنوز آموزش ندیده است.")
    else:
        model = classifier
        model_label = "مدل سراسری"
        if not model.is_ready():
            raise HTTPException(400, "اول مدل سراسری را آموزش بده.")
    return _evaluate_test_files(model, gid, model_label, files, epochs,
                                with_thumbs=True, run_test_set=run_test_set)


@app.post("/api/competition/run-all")
def competition_run_all(
    arch: str = Form("resnet18_weak"),
    epochs: int = Form(12),
    batch_size: int = Form(8),
    seed: int = Form(SEED),
    prefix: str = Form(""),
    test_set: str = Form("test"),
) -> dict:
    arch_spec = _require_arch(arch)
    files, run_test_set = _resolve_test_files(test_set)
    if not files:
        raise HTTPException(400, "پوشه test خالی است؛ عکس تست داخل آن بگذار.")
    epochs = max(3, min(40, int(epochs)))
    batch_size = max(2, min(16, int(batch_size)))
    pfx = prefix.strip()

    groups = sorted(
        [g["id"] for g in competition.leaderboard() if not pfx or g["id"].startswith(pfx)],
        key=_nat_key,
    )
    ready_items: list[tuple[str, list[int]]] = []
    skipped: list[dict] = []
    for gid in groups:
        root = _group_dataset_dir(gid)
        counts = [len(list_images(root / f"class_{i}")) if root.exists() else 0 for i in range(3)]
        if all(c >= 1 for c in counts):
            ready_items.append((gid, counts))
        else:
            skipped.append({"group_id": gid, "photos_total": sum(counts), "per_class": counts})
    if not ready_items:
        raise HTTPException(400, "هیچ تیم آماده‌ای (با حداقل ۱ عکس در هر ۳ دسته) پیدا نشد.")

    with train_lock:
        if run_all_state["running"]:
            raise HTTPException(409, "اجرای تست همه تیم‌ها در حال انجام است.")
        run_all_state.update({
            "running": True,
            "done": False,
            "cancel": False,
            "cancelled": False,
            "error": None,
            "arch": arch,
            "epochs": epochs,
            "test_set": run_test_set,
            "total": len(ready_items),
            "completed": 0,
            "current_group": ready_items[0][0],
            "message": f"شروع تست {len(ready_items)} تیم با {arch_spec.label}...",
            "results": [],
            "skipped": skipped,
        })

    def work() -> None:
        try:
            arch_label = arch_spec.label
            for idx, (gid, counts) in enumerate(ready_items, start=1):
                if run_all_state.get("cancel"):
                    break
                run_all_state["current_group"] = gid
                if not run_all_state.get("cancel"):
                    run_all_state["message"] = f"در حال آموزش و تست تیم {idx} از {len(ready_items)}: {gid}"
                dataset_root = _group_dataset_dir(gid)
                group_classifier = ImageClassifier(_group_model_dir(gid))
                group_classifier.class_names = classifier.class_names
                with train_exec_lock:
                    if run_all_state.get("cancel"):
                        break
                    metrics = group_classifier.train(
                        dataset_root,
                        epochs=epochs,
                        batch_size=batch_size,
                        progress=lambda e, total, _m, _i=idx, _g=gid: (
                            not run_all_state.get("cancel")
                            and run_all_state.update({
                                "message": f"تیم {_i} از {len(ready_items)}: {_g} · دور {e}/{total}"
                            })
                        ),
                        should_stop=lambda: bool(run_all_state.get("cancel")),
                        arch=arch,
                        seed=seed,
                    )
                if run_all_state.get("cancel"):
                    break
                model_label = f"مدل گروه {gid} ({arch_label})"
                ev = _evaluate_test_files(group_classifier, gid, model_label, files, epochs,
                                          with_thumbs=False, run_test_set=run_test_set,
                                          should_stop=lambda: bool(run_all_state.get("cancel")))
                run_all_state["results"].append({
                    "run_id": ev["run"]["id"],
                    "group_id": gid,
                    "photos_total": sum(counts),
                    "per_class": counts,
                    "arch": arch,
                    "arch_label": arch_label,
                    "epochs": epochs,
                    "test_set": run_test_set,
                    "train_acc": float(metrics.get("accuracy") or 0.0),
                    "train_loss": float(metrics.get("loss") or 0.0),
                    "correct": ev["correct"],
                    "scored": ev["scored"],
                    "correct_per_class": ev["correct_per_class"],
                    "scored_per_class": ev["scored_per_class"],
                    "accuracy": ev["accuracy"],
                    "awarded_score": None,
                })
                run_all_state["completed"] = idx
            run_all_state["current_group"] = None
            if run_all_state.get("cancel"):
                run_all_state["cancelled"] = True
                run_all_state["message"] = f"اجرا توسط کاربر لغو شد ({run_all_state['completed']} از {len(ready_items)} تیم انجام شد)."
            else:
                run_all_state["done"] = True
                run_all_state["message"] = f"تست همهٔ {len(ready_items)} تیم تمام شد."
        except Exception as exc:
            if run_all_state.get("cancel"):
                run_all_state["current_group"] = None
                run_all_state["cancelled"] = True
                run_all_state["error"] = None
                run_all_state["message"] = f"اجرا توسط کاربر لغو شد ({run_all_state['completed']} از {len(ready_items)} تیم انجام شد)."
            else:
                run_all_state["error"] = str(exc)
                run_all_state["message"] = str(exc)
        finally:
            run_all_state["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return run_all_state


@app.post("/api/competition/run-all/cancel")
def competition_run_all_cancel() -> dict:
    with train_lock:
        if not run_all_state.get("running"):
            return {**run_all_state, "message": "اجرایی در حال انجام نیست."}
        run_all_state["cancel"] = True
        run_all_state["message"] = "در حال لغو اجرای همه تیم‌ها..."
        return dict(run_all_state)


@app.get("/api/competition/run-all/status")
def competition_run_all_status() -> dict:
    return run_all_state


@app.post("/api/competition/award-test-scores")
def competition_award_test_scores(payload: dict = Body(...)) -> dict:
    if run_all_state.get("running"):
        raise HTTPException(409, "تست همه تیم‌ها هنوز در حال اجراست؛ پس از پایان امتیاز را ثبت کن.")
    items = payload.get("items") or []
    reward_per_photo = payload.get("reward_per_photo")
    if reward_per_photo is None:
        raise HTTPException(400, "مقدار پاداش به ازای هر عکس بیشتر را وارد کن.")
    try:
        res = competition.award_test_scores(items, float(reward_per_photo))
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))
    awarded_by_run = {
        int(a["run_id"]): a["awarded_score"]
        for a in res.get("awarded", [])
        if a.get("run_id") is not None
    }
    awarded_by_group = {
        a["group_id"]: a["awarded_score"]
        for a in res.get("awarded", [])
    }
    for row in run_all_state.get("results") or []:
        rid = row.get("run_id")
        if rid is not None and int(rid) in awarded_by_run:
            row["awarded_score"] = awarded_by_run[int(rid)]
        elif rid is None and row.get("group_id") in awarded_by_group:
            row["awarded_score"] = awarded_by_group[row["group_id"]]
    return res


@app.get("/api/competition/test-runs")
def competition_test_runs() -> dict:
    return {"items": competition.list_test_runs()}


@app.get("/api/competition/test-runs/{run_id}/items")
def competition_test_run_items(run_id: int) -> dict:
    run = competition.get_test_run(run_id)
    items = competition.list_test_run_items(run_id)
    test_set = (run or {}).get("test_set") or "test"
    for it in items:
        # هر عکس مجموعه خودش را دارد؛ برای اجراهای قدیمی از مجموعه کل اجرا استفاده کن
        it["test_set"] = it.get("test_set") or test_set
    return {"items": items, "classes": classifier.class_names,
            "test_set": test_set}


@app.get("/api/competition/test-photos")
def competition_test_photos(test_set: str = "test") -> dict:
    base = _test_dir(test_set)
    items = []
    for idx, path in enumerate(list_images(base), start=1):
        parent = path.parent.name
        cls = None
        if parent.startswith("class_"):
            try:
                cls = int(parent.split("_", 1)[1])
            except ValueError:
                cls = None
        items.append({"number": idx,
                      "class_index": cls,
                      "file": path.relative_to(base).as_posix(),
                      "name": path.name,
                      "test_set": (test_set or "test").strip().lower()})
    return {"photos": items}


@app.post("/api/competition/test-photos/buy")
def competition_buy_test_photos(
    group_id: str = Form(...),
    numbers: str = Form(...),
    price: float | None = Form(None),
) -> dict:
    try:
        return competition.buy_test_photos(group_id, numbers, price)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/competition/groups/{group_id}/test-photos")
def competition_group_test_photos(group_id: str) -> dict:
    gid = _require_valid_group_id(group_id)
    try:
        return {"group": gid, "photos": competition.list_bought_test_photos(gid)}
    except ValueError as exc:
        raise HTTPException(404, str(exc))


@app.get("/api/competition/test-photos/image")
def competition_test_photo_image(file: str, test_set: str = "test"):
    base = _test_dir(test_set)
    path = (base / file).resolve()
    if not path.is_relative_to(base.resolve()) or not path.is_file():
        raise HTTPException(404, "عکس پیدا نشد.")
    return FileResponse(path)


@app.get("/api/state")
def get_state() -> dict:
    return snapshot()


@app.post("/api/classes")
def set_classes(names: list[str] = Body(...)) -> dict:
    if len(names) != 3:
        raise HTTPException(400, "باید دقیقاً سه اسم بفرستی.")
    classifier.set_class_names(names)
    return snapshot()


@app.post("/api/upload/{index}")
async def upload_class(
    index: int,
    files: list[UploadFile] = File(...),
) -> dict:
    folder = class_dir(index)
    saved = 0
    for item in files:
        data = await item.read()
        if not data:
            continue
        name = item.filename or "image.jpg"
        suffix = Path(name).suffix.lower()
        if suffix not in SUPPORTED_EXTS:
            continue
        save_upload(folder, data, name)
        saved += 1
    if saved == 0:
        raise HTTPException(400, "هیچ عکس معتبری آپلود نشد.")
    return snapshot() | {"saved": saved}


@app.post("/api/clear/{index}")
def clear_class(index: int) -> dict:
    folder = class_dir(index)
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True, exist_ok=True)
    return snapshot()


@app.get("/api/image/{index}/{name}")
def class_image(index: int, name: str):
    path = class_dir(index) / name
    if not path.exists() or not path.is_file():
        raise HTTPException(404, "عکس پیدا نشد.")
    return FileResponse(path)


@app.post("/api/train")
def start_train(
    epochs: int = Form(12),
    batch_size: int = Form(8),
    arch: str = Form("small_cnn"),
    seed: int = Form(SEED),
) -> dict:
    arch_spec = _require_arch(arch)
    epochs = max(3, min(40, int(epochs)))
    batch_size = max(2, min(16, int(batch_size)))
    with train_lock:
        if train_state["running"]:
            raise HTTPException(409, "آموزش در حال اجراست.")
        train_state.update(
            {
                "running": True,
                "epoch": 0,
                "total": epochs,
                "message": f"شروع آموزش ({arch_spec.label})...",
                "error": None,
                "done": False,
                "metrics": None,
            }
        )

    def work() -> None:
        try:
            if train_exec_lock.locked():
                train_state["message"] = "در صف انتظار آموزش..."
            with train_exec_lock:
                train_state["message"] = f"شروع آموزش ({arch_spec.label})..."
                metrics = classifier.train(
                    DATASET,
                    epochs=epochs,
                    batch_size=batch_size,
                    progress=lambda e, total, msg: train_state.update(
                        {"epoch": e, "total": total, "message": msg}
                    ),
                    arch=arch,
                    seed=seed,
                )
            train_state.update({"metrics": metrics, "done": True, "message": "آموزش تمام شد."})
        except Exception as exc:
            train_state["error"] = str(exc)
            train_state["message"] = str(exc)
        finally:
            train_state["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return snapshot()


@app.post("/api/predict")
async def predict(files: list[UploadFile] = File(...)) -> dict:
    if not classifier.is_ready():
        raise HTTPException(400, "اول مدل را آموزش بده.")
    items: list[tuple[str, Image.Image]] = []
    thumbs: list[str] = []
    for item in files:
        data = await item.read()
        name = item.filename or "image.jpg"
        try:
            image = Image.open(BytesIO(data))
            image = image.convert("RGB")
            items.append((name, image))
            preview = image.copy()
            preview.thumbnail((160, 160))
            buf = BytesIO()
            preview.save(buf, format="JPEG", quality=82)
            thumbs.append("data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode())
        except Exception:
            continue
    if not items:
        raise HTTPException(400, "عکس معتبری برای تست پیدا نشد.")
    results = classifier.predict_images(items)
    for row, thumb in zip(results, thumbs):
        row["thumb"] = thumb
    counts: dict[str, int] = {name: 0 for name in classifier.class_names}
    for row in results:
        if row.get("index", -1) >= 0:
            counts[row["label"]] = counts.get(row["label"], 0) + 1
    return {"results": results, "counts": counts, "classes": classifier.class_names}


app.mount("/", StaticFiles(directory=str(STATIC), html=True), name="static")
