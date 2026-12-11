# Photo Classifier - All Project Code

## Table of Contents

- [accounts.py](#accountspy)
- [app.py](#apppy)
- [competition.py](#competitionpy)
- [model_engine.py](#model-enginepy)
- [photo_pools.py](#photo-poolspy)
- [run_batch_test.py](#run-batch-testpy)
- [server.py](#serverpy)
- [trace_epochs.py](#trace-epochspy)
- [architectures/__init__.py](#architectures--init--py)
- [architectures/_resnet_common.py](#architectures-resnet-commonpy)
- [architectures/base.py](#architecturesbasepy)
- [architectures/knn.py](#architecturesknnpy)
- [architectures/linear.py](#architectureslinearpy)
- [architectures/mlp.py](#architecturesmlppy)
- [architectures/mobilenet_v3.py](#architecturesmobilenet-v3py)
- [architectures/registry.py](#architecturesregistrypy)
- [architectures/resnet18.py](#architecturesresnet18py)
- [architectures/resnet18_l2.py](#architecturesresnet18-l2py)
- [architectures/resnet18_l3.py](#architecturesresnet18-l3py)
- [architectures/resnet18_shallow.py](#architecturesresnet18-shallowpy)
- [architectures/resnet18_weak.py](#architecturesresnet18-weakpy)
- [architectures/small_cnn.py](#architecturessmall-cnnpy)
- [static/app.js](#staticappjs)
- [static/index.html](#staticindexhtml)
- [static/style.css](#staticstylecss)
- [.dockerignore](#dockerignore)
- [.gitignore](#gitignore)
- [Dockerfile](#dockerfile)
- [README.md](#readmemd)
- [docker-compose.yml](#docker-composeyml)
- [requirements.txt](#requirementstxt)
- [run.bat](#runbat)

---

## accounts.py

```python
from __future__ import annotations

import random
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent
PASSWORDS_FILE = ROOT / "passwords.xlsx"
USER_RE = re.compile(r"^(boy|girl)-([1-9]|1[0-9]|20)$")


def random_password() -> str:
    return str(random.randint(1, 9)) + "".join(str(random.randint(0, 9)) for _ in range(7))


def write_passwords_file(path: Path = PASSWORDS_FILE) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "passwords"
    header = ["username", "password", "group"]
    ws.append(header)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="1A0F0A")
        cell.fill = PatternFill("solid", fgColor="E8C07A")
        cell.alignment = Alignment(horizontal="center")

    row = 2
    for group in ("boy", "girl"):
        for n in range(1, 21):
            username = f"{group}-{n}"
            password = random_password()
            ws.append([username, password, group])
            ws.cell(row=row, column=2).number_format = "@"
            ws.cell(row=row, column=2).value = password
            row += 1

    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 12
    wb.save(path)
    return path


def load_users(path: Path = PASSWORDS_FILE) -> dict[str, dict[str, str]]:
    if not path.exists():
        write_passwords_file(path)
    wb = load_workbook(path, data_only=True)
    ws = wb.active
    users: dict[str, dict[str, str]] = {}
    for username, password, group in ws.iter_rows(min_row=2, values_only=True):
        if username is None or password is None:
            continue
        name = str(username).strip()
        if not USER_RE.match(name):
            continue
        secret = str(password).strip()
        if secret.endswith(".0"):
            secret = secret[:-2]
        users[name] = {"password": secret, "group": str(group or "").strip()}
    return users


def check_login(username: str, password: str, users: dict[str, dict[str, str]] | None = None) -> dict[str, str] | None:
    table = users if users is not None else load_users()
    name = username.strip()
    record = table.get(name)
    if not record:
        return None
    if record["password"] != str(password).strip():
        return None
    return {"username": name, "group": record["group"]}


if __name__ == "__main__":
    write_passwords_file()
    print(f"wrote {PASSWORDS_FILE}")
```

## app.py

```python
from __future__ import annotations

import csv
import shutil
import threading
import tkinter as tk
import uuid
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageOps, ImageTk

from model_engine import SUPPORTED_EXTS, ImageClassifier, list_images

ROOT = Path(__file__).resolve().parent
DATASET = ROOT / "dataset"
MODELS = ROOT / "models"
PREVIEWS_PER_CLASS = 8
THUMB = 72


def unique_copy(src: Path, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f"{src.stem}_{uuid.uuid4().hex[:8]}{src.suffix.lower()}"
    dest = dest_dir / name
    shutil.copy2(src, dest)
    return dest


def collect_from_selection(paths: list[str]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            found.extend(list_images(path))
        elif path.is_file() and path.suffix.lower() in SUPPORTED_EXTS:
            found.append(path)
    # keep order, drop duplicates
    seen: set[Path] = set()
    unique: list[Path] = []
    for item in found:
        resolved = item.resolve()
        if resolved not in seen:
            seen.add(resolved)
            unique.append(item)
    return unique


class ClassCard(ctk.CTkFrame):
    def __init__(self, master, index: int, default_name: str, on_change) -> None:
        super().__init__(master, corner_radius=16, fg_color=("#ece7df", "#241f1c"))
        self.index = index
        self.on_change = on_change
        self.folder = DATASET / f"class_{index}"
        self.folder.mkdir(parents=True, exist_ok=True)
        self._thumbs: list[ImageTk.PhotoImage] = []

        pad = {"padx": 14, "pady": 8}
        ctk.CTkLabel(self, text=f"دسته {index + 1}", font=ctk.CTkFont(size=13)).pack(
            anchor="e", **pad
        )
        self.name_var = tk.StringVar(value=default_name)
        self.name_entry = ctk.CTkEntry(
            self,
            textvariable=self.name_var,
            justify="right",
            height=36,
            font=ctk.CTkFont(size=16),
        )
        self.name_entry.pack(fill="x", padx=14)
        self.name_entry.bind("<KeyRelease>", lambda _e: on_change())

        self.count_label = ctk.CTkLabel(self, text="۰ عکس", font=ctk.CTkFont(size=14))
        self.count_label.pack(anchor="e", padx=14, pady=(10, 4))

        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(fill="x", padx=10, pady=6)
        ctk.CTkButton(btns, text="افزودن عکس‌ها", command=self.import_files, height=34).pack(
            fill="x", pady=3
        )
        ctk.CTkButton(
            btns,
            text="افزودن کل پوشه",
            command=self.import_folder,
            height=34,
            fg_color=("#7a5c3a", "#8b5e34"),
            hover_color=("#634a2e", "#6f4a28"),
        ).pack(fill="x", pady=3)
        ctk.CTkButton(
            btns,
            text="خالی کردن این دسته",
            command=self.clear,
            height=32,
            fg_color="transparent",
            border_width=1,
            text_color=("#6b3b32", "#e8b4aa"),
        ).pack(fill="x", pady=3)

        self.preview = ctk.CTkFrame(self, fg_color="transparent")
        self.preview.pack(fill="both", expand=True, padx=10, pady=(4, 12))
        self.refresh()

    def import_files(self) -> None:
        files = filedialog.askopenfilenames(
            title="چند عکس را با هم انتخاب کن",
            filetypes=[
                ("Images", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"),
                ("All files", "*.*"),
            ],
        )
        self._ingest(list(files))

    def import_folder(self) -> None:
        folder = filedialog.askdirectory(title="یک پوشه پر از عکس انتخاب کن")
        if folder:
            self._ingest([folder])

    def _ingest(self, selected: list[str]) -> None:
        images = collect_from_selection(selected)
        if not images:
            messagebox.showwarning("بدون عکس", "در انتخاب‌ها هیچ عکس معتبری پیدا نشد.")
            return
        for src in images:
            unique_copy(src, self.folder)
        self.refresh()
        self.on_change()

    def clear(self) -> None:
        if not list_images(self.folder):
            return
        if not messagebox.askyesno("حذف", "همه عکس‌های این دسته پاک شوند؟"):
            return
        shutil.rmtree(self.folder, ignore_errors=True)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.refresh()
        self.on_change()

    def refresh(self) -> None:
        for child in self.preview.winfo_children():
            child.destroy()
        self._thumbs.clear()
        images = list_images(self.folder)
        self.count_label.configure(text=f"{len(images)} عکس")
        row = ctk.CTkFrame(self.preview, fg_color="transparent")
        row.pack(fill="x")
        for path in images[:PREVIEWS_PER_CLASS]:
            try:
                img = Image.open(path)
                img = ImageOps.exif_transpose(img)
                img.thumbnail((THUMB, THUMB))
                canvas = Image.new("RGB", (THUMB, THUMB), (40, 36, 32))
                x = (THUMB - img.width) // 2
                y = (THUMB - img.height) // 2
                canvas.paste(img.convert("RGB"), (x, y))
                photo = ImageTk.PhotoImage(canvas)
                self._thumbs.append(photo)
                lbl = tk.Label(row, image=photo, bd=0)
                lbl.pack(side="right", padx=3, pady=2)
            except Exception:
                continue
        extra = len(images) - PREVIEWS_PER_CLASS
        if extra > 0:
            ctk.CTkLabel(row, text=f"+{extra}").pack(side="right", padx=6)


class ResultRow(ctk.CTkFrame):
    def __init__(self, master, item: dict, class_names: list[str]) -> None:
        super().__init__(master, corner_radius=12, fg_color=("#efeae3", "#2a241f"))
        self._photo = None
        path = Path(item["path"])
        try:
            img = Image.open(path)
            img = ImageOps.exif_transpose(img)
            img.thumbnail((88, 88))
            self._photo = ImageTk.PhotoImage(img.convert("RGB"))
            tk.Label(self, image=self._photo, bd=0).pack(side="right", padx=10, pady=8)
        except Exception:
            ctk.CTkLabel(self, text="بدون پیش‌نمایش", width=88).pack(side="right", padx=10)

        info = ctk.CTkFrame(self, fg_color="transparent")
        info.pack(side="right", fill="both", expand=True, padx=8, pady=8)
        title = item["label"] if not item.get("error") else f"خطا: {item['error']}"
        conf = item.get("confidence") or 0.0
        ctk.CTkLabel(
            info,
            text=f"{title}   ·   {conf:.0%}",
            font=ctk.CTkFont(size=16, weight="bold"),
            anchor="e",
        ).pack(anchor="e")
        ctk.CTkLabel(info, text=path.name, anchor="e").pack(anchor="e")
        probs = item.get("probs") or []
        if len(probs) == 3:
            bars = ctk.CTkFrame(info, fg_color="transparent")
            bars.pack(fill="x", pady=(6, 0))
            for name, p in zip(class_names, probs):
                line = ctk.CTkFrame(bars, fg_color="transparent")
                line.pack(fill="x", pady=1)
                bar = ctk.CTkProgressBar(line, height=8)
                bar.set(max(0.0, min(1.0, float(p))))
                bar.pack(side="left", fill="x", expand=True, padx=(0, 8))
                ctk.CTkLabel(line, text=f"{name} {p:.0%}", width=120, anchor="e").pack(
                    side="right"
                )


class App(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        DATASET.mkdir(parents=True, exist_ok=True)
        MODELS.mkdir(parents=True, exist_ok=True)
        self.classifier = ImageClassifier(MODELS)
        self.test_paths: list[Path] = []
        self.last_results: list[dict] = []
        self._stop = False
        self._busy = False

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")
        self.title("دسته‌بند گروهی عکس — ۳ کلاس")
        self.geometry("1180x760")
        self.minsize(980, 680)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(16, 8))
        ctk.CTkLabel(
            header,
            text="آموزش روی سه دسته، بعد برچسب‌گذاری گروهی داده‌های تست",
            font=ctk.CTkFont(size=22, weight="bold"),
        ).pack(anchor="e")
        self.status = ctk.CTkLabel(header, text=self._ready_text(), anchor="e")
        self.status.pack(anchor="e")

        self.tabs = ctk.CTkTabview(self, height=560)
        self.tabs.pack(fill="both", expand=True, padx=16, pady=8)
        self.tabs.add("آموزش")
        self.tabs.add("تست و برچسب")

        self._build_train_tab(self.tabs.tab("آموزش"))
        self._build_test_tab(self.tabs.tab("تست و برچسب"))

    def _ready_text(self) -> str:
        if self.classifier.is_ready():
            return "مدل آموزش‌دیده آماده است. می‌توانی عکس تست را گروهی وارد کنی."
        return "هنوز مدلی نیست. اول برای هر دسته عکس وارد کن و آموزش بده."

    def _build_train_tab(self, parent) -> None:
        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack(fill="both", expand=True, pady=(8, 8))
        grid.grid_columnconfigure((0, 1, 2), weight=1)
        grid.grid_rowconfigure(0, weight=1)
        names = self.classifier.class_names
        self.cards: list[ClassCard] = []
        for i in range(3):
            card = ClassCard(grid, i, names[i], self._sync_names)
            card.grid(row=0, column=i, sticky="nsew", padx=8)
            self.cards.append(card)

        bar = ctk.CTkFrame(parent, corner_radius=14)
        bar.pack(fill="x", padx=4, pady=(0, 8))
        controls = ctk.CTkFrame(bar, fg_color="transparent")
        controls.pack(fill="x", padx=12, pady=10)

        self.epochs = ctk.CTkSlider(controls, from_=3, to=30, number_of_steps=27, width=180)
        self.epochs.set(12)
        self.epoch_label = ctk.CTkLabel(controls, text="دورها: ۱۲")
        self.epochs.configure(
            command=lambda v: self.epoch_label.configure(text=f"دورها: {int(round(v))}")
        )

        self.batch = ctk.CTkSlider(controls, from_=2, to=16, number_of_steps=14, width=140)
        self.batch.set(8)
        self.batch_label = ctk.CTkLabel(controls, text="بچ: ۸")
        self.batch.configure(
            command=lambda v: self.batch_label.configure(text=f"بچ: {int(round(v))}")
        )

        self.train_btn = ctk.CTkButton(
            controls, text="شروع آموزش", width=140, height=40, command=self.start_train
        )
        self.stop_btn = ctk.CTkButton(
            controls,
            text="توقف",
            width=80,
            height=40,
            fg_color="#5c3330",
            command=self.stop_train,
            state="disabled",
        )

        for widget in (
            self.epoch_label,
            self.epochs,
            self.batch_label,
            self.batch,
            self.train_btn,
            self.stop_btn,
        ):
            widget.pack(side="right", padx=8)

        self.progress = ctk.CTkProgressBar(bar)
        self.progress.set(0)
        self.progress.pack(fill="x", padx=16, pady=(0, 12))
        self.train_log = ctk.CTkLabel(bar, text="بعد از وارد کردن عکس‌ها، آموزش را بزن.", anchor="e")
        self.train_log.pack(anchor="e", padx=16, pady=(0, 12))

    def _build_test_tab(self, parent) -> None:
        tools = ctk.CTkFrame(parent, fg_color="transparent")
        tools.pack(fill="x", pady=(10, 6))
        ctk.CTkButton(tools, text="ایمپورت گروهی عکس", command=self.import_test_files, height=38).pack(
            side="right", padx=6
        )
        ctk.CTkButton(
            tools,
            text="ایمپورت پوشه تست",
            command=self.import_test_folder,
            height=38,
            fg_color=("#7a5c3a", "#8b5e34"),
        ).pack(side="right", padx=6)
        ctk.CTkButton(tools, text="برچسب بزن", command=self.run_test, height=38).pack(
            side="right", padx=6
        )
        ctk.CTkButton(
            tools,
            text="خروجی CSV",
            command=self.export_csv,
            height=38,
            fg_color="transparent",
            border_width=1,
        ).pack(side="right", padx=6)
        ctk.CTkButton(
            tools,
            text="پاک کردن لیست تست",
            command=self.clear_test,
            height=38,
            fg_color="transparent",
            border_width=1,
        ).pack(side="right", padx=6)

        self.test_count = ctk.CTkLabel(parent, text="۰ فایل تست انتخاب شده", anchor="e")
        self.test_count.pack(anchor="e", padx=8)

        self.results_box = ctk.CTkScrollableFrame(parent, corner_radius=12)
        self.results_box.pack(fill="both", expand=True, padx=4, pady=8)

    def _sync_names(self) -> None:
        names = [card.name_var.get() for card in self.cards]
        self.classifier.set_class_names(names)

    def start_train(self) -> None:
        if self._busy:
            return
        self._sync_names()
        counts = [len(list_images(card.folder)) for card in self.cards]
        if min(counts) < 2:
            messagebox.showerror(
                "داده کم است",
                "هر سه دسته باید حداقل ۲ عکس داشته باشند.\nایمپورت گروهی از فایل یا پوشه را استفاده کن.",
            )
            return
        self._stop = False
        self._busy = True
        self.train_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        epochs = int(round(self.epochs.get()))
        batch = int(round(self.batch.get()))

        def work() -> None:
            try:
                metrics = self.classifier.train(
                    DATASET,
                    epochs=epochs,
                    batch_size=batch,
                    progress=lambda e, total, msg: self.after(
                        0,
                        lambda e=e, total=total, msg=msg: self._on_progress(e, total, msg),
                    ),
                    should_stop=lambda: self._stop,
                )
                self.after(0, lambda m=metrics: self._train_done(m, None))
            except Exception as exc:
                self.after(0, lambda err=exc: self._train_done(None, err))

        threading.Thread(target=work, daemon=True).start()

    def stop_train(self) -> None:
        self._stop = True
        self.train_log.configure(text="در حال توقف...")

    def _on_progress(self, epoch: int, total: int, msg: str) -> None:
        self.progress.set(epoch / max(total, 1))
        self.train_log.configure(text=msg)

    def _train_done(self, metrics: dict | None, error: Exception | None) -> None:
        self._busy = False
        self.train_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        if error:
            self.train_log.configure(text=str(error))
            if str(error) != "آموزش متوقف شد.":
                messagebox.showerror("آموزش ناموفق", str(error))
            return
        acc = metrics["accuracy"] if metrics else 0
        self.train_log.configure(text=f"آموزش تمام شد. دقت روی داده آموزش: {acc:.0%}")
        self.status.configure(text=self._ready_text())
        messagebox.showinfo(
            "تمام",
            "مدل ذخیره شد. برو تب تست و عکس‌ها را گروهی وارد کن تا برچسب بخورند.",
        )

    def import_test_files(self) -> None:
        files = filedialog.askopenfilenames(
            title="عکس‌های تست را گروهی انتخاب کن",
            filetypes=[
                ("Images", "*.jpg *.jpeg *.png *.webp *.bmp *.gif"),
                ("All files", "*.*"),
            ],
        )
        self._add_test(list(files))

    def import_test_folder(self) -> None:
        folder = filedialog.askdirectory(title="پوشه تست")
        if folder:
            self._add_test([folder])

    def _add_test(self, selected: list[str]) -> None:
        incoming = collect_from_selection(selected)
        if not incoming:
            messagebox.showwarning("بدون عکس", "عکسی پیدا نشد.")
            return
        existing = {p.resolve() for p in self.test_paths}
        for path in incoming:
            if path.resolve() not in existing:
                self.test_paths.append(path)
                existing.add(path.resolve())
        self.test_count.configure(text=f"{len(self.test_paths)} فایل تست آماده برچسب‌گذاری")
        self._render_pending()

    def _render_pending(self) -> None:
        for child in self.results_box.winfo_children():
            child.destroy()
        ctk.CTkLabel(
            self.results_box,
            text="برای برچسب‌گذاری دکمه «برچسب بزن» را بزن.",
            anchor="e",
        ).pack(anchor="e", pady=8)
        shown = self.test_paths[:40]
        for path in shown:
            ctk.CTkLabel(self.results_box, text=path.name, anchor="e").pack(anchor="e", padx=8)
        extra = len(self.test_paths) - len(shown)
        if extra > 0:
            ctk.CTkLabel(self.results_box, text=f"... و {extra} فایل دیگر").pack(anchor="e")

    def clear_test(self) -> None:
        self.test_paths.clear()
        self.last_results.clear()
        self.test_count.configure(text="۰ فایل تست انتخاب شده")
        for child in self.results_box.winfo_children():
            child.destroy()

    def run_test(self) -> None:
        if not self.classifier.is_ready():
            messagebox.showerror("مدل نیست", "اول مدل را آموزش بده.")
            return
        if not self.test_paths:
            messagebox.showerror("بدون تست", "اول عکس‌های تست را گروهی وارد کن.")
            return
        try:
            self.last_results = self.classifier.predict_paths(self.test_paths)
        except Exception as exc:
            messagebox.showerror("خطا", str(exc))
            return
        self._show_results()

    def _show_results(self) -> None:
        for child in self.results_box.winfo_children():
            child.destroy()
        counts = {name: 0 for name in self.classifier.class_names}
        for item in self.last_results:
            if item.get("index", -1) >= 0:
                counts[item["label"]] = counts.get(item["label"], 0) + 1
            ResultRow(self.results_box, item, self.classifier.class_names).pack(
                fill="x", pady=5, padx=4
            )
        summary = "  |  ".join(f"{k}: {v}" for k, v in counts.items())
        self.test_count.configure(text=f"{len(self.last_results)} برچسب  ·  {summary}")

    def export_csv(self) -> None:
        if not self.last_results:
            messagebox.showerror("خروجی نیست", "اول تست را اجرا کن.")
            return
        dest = filedialog.asksaveasfilename(
            title="ذخیره نتایج",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
        )
        if not dest:
            return
        names = self.classifier.class_names
        with open(dest, "w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["file", "label", "confidence", *names])
            for item in self.last_results:
                writer.writerow(
                    [
                        item["path"],
                        item["label"],
                        f"{item['confidence']:.4f}",
                        *[f"{p:.4f}" for p in item.get("probs", [])],
                    ]
                )
        messagebox.showinfo("ذخیره شد", dest)


def main() -> None:
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
```

## competition.py

```python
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
```

## model_engine.py

```python
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Callable

from PIL import Image
import torch
from torch import nn
from torchvision import datasets, transforms

from architectures import (
    IMAGE_SIZE,
    MIN_EPOCH_SAMPLES,
    SEED,
    ArchitectureRegistry,
    TrainContext,
    eval_transforms,
    get_registry,
    train_transforms,
)

MODEL_NAME = "image_classifier.pt"
LABELS_NAME = "labels.json"
SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}

# نمای سازگار با کدهای قبلی؛ از روی پلاگین‌های کشف‌شده در architectures/ ساخته می‌شود.
MODEL_ARCHS = get_registry().as_dict()


def _set_seed(seed: int) -> None:
    random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def device() -> torch.device:
    return torch.device("cuda" if torch.cuda.is_available() else "cpu")


def list_images(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    files: list[Path] = []
    for path in folder.rglob("*"):
        if path.is_file() and path.suffix.lower() in SUPPORTED_EXTS:
            files.append(path)
    return sorted(files)


def _build_model(
    arch: str,
    num_classes: int = 3,
    pretrained: bool = False,
    registry: ArchitectureRegistry | None = None,
) -> nn.Module:
    reg = registry or get_registry()
    return reg.get(arch).build_model(num_classes=num_classes, pretrained=pretrained)


class ImageClassifier:
    """Dataset validation, model persistence, training orchestration, and inference."""

    def __init__(self, work_dir: Path, registry: ArchitectureRegistry | None = None) -> None:
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.registry = registry or get_registry()
        self.model_path = work_dir / MODEL_NAME
        self.labels_path = work_dir / LABELS_NAME
        self.class_names: list[str] = ["دسته ۱", "دسته ۲", "دسته ۳"]
        self.arch: str = self.registry.fallback_key()
        self.model: nn.Module | None = None
        self._load_labels()
        self.load()

    def _load_labels(self) -> None:
        if self.labels_path.exists():
            data = json.loads(self.labels_path.read_text(encoding="utf-8"))
            names = data.get("classes") or []
            if len(names) == 3:
                self.class_names = [str(n) for n in names]

    def save_labels(self) -> None:
        self.labels_path.write_text(
            json.dumps({"classes": self.class_names}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set_class_names(self, names: list[str]) -> None:
        if len(names) != 3:
            raise ValueError("Exactly 3 class names are required.")
        self.class_names = [name.strip() or f"دسته {i + 1}" for i, name in enumerate(names)]
        self.save_labels()

    def load(self) -> bool:
        if not self.model_path.exists():
            return False
        try:
            payload = torch.load(self.model_path, map_location=device(), weights_only=False)
            names = payload.get("class_names")
            if names and len(names) == 3:
                self.class_names = list(names)
                self.save_labels()
            arch = str(payload.get("arch") or self.registry.fallback_key())
            if not self.registry.has(arch):
                arch = self.registry.fallback_key()
            self.arch = arch
            self.model = self.registry.get(arch).build_model(num_classes=3, pretrained=False)
            self.model.load_state_dict(payload["state_dict"])
            self.model.to(device())
            self.model.eval()
            return True
        except Exception:
            self.model = None
            return False

    def save(self) -> None:
        if self.model is None:
            return
        torch.save(
            {
                "state_dict": self.model.state_dict(),
                "class_names": self.class_names,
                "arch": self.arch,
            },
            self.model_path,
        )

    def is_ready(self) -> bool:
        return self.model is not None

    def _eval_transform_for_current(self) -> transforms.Compose:
        if self.registry.has(self.arch):
            return self.registry.get(self.arch).build_eval_transform()
        return eval_transforms(IMAGE_SIZE)

    def train(
        self,
        dataset_root: Path,
        epochs: int,
        batch_size: int,
        progress: Callable[[int, int, str], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
        arch: str = "small_cnn",
        seed: int = SEED,
        eval_paths: list[Path] | None = None,
    ) -> dict[str, object]:
        spec = self.registry.get(arch)
        if not dataset_root.exists():
            raise ValueError("پوشه داده پیدا نشد.")

        _set_seed(seed)
        dataset = datasets.ImageFolder(str(dataset_root), transform=spec.build_train_transform())
        if len(dataset.classes) != 3:
            raise ValueError("باید دقیقاً ۳ دسته عکس داشته باشی.")
        if len(dataset) < 3:
            raise ValueError("حداقل ۱ عکس در هر دسته لازم است.")

        counts = [0, 0, 0]
        for _, label in dataset.samples:
            counts[label] += 1
        if min(counts) < 1:
            raise ValueError("حداقل ۱ عکس در هر دسته لازم است.")

        if should_stop and should_stop():
            raise RuntimeError("آموزش متوقف شد.")
        model = spec.build_model(num_classes=3, pretrained=spec.pretrained).to(device())
        if should_stop and should_stop():
            raise RuntimeError("آموزش متوقف شد.")
        ctx = TrainContext(
            epochs=epochs,
            batch_size=batch_size,
            seed=seed,
            device=device(),
            progress=progress,
            should_stop=should_stop,
            eval_paths=eval_paths,
            eval_fn=self._eval_on_paths if eval_paths else None,
        )
        result = spec.fit(model, dataset, ctx)

        model.eval()
        self.arch = arch
        self.model = model
        self.save()
        self.save_labels()
        return result.to_dict(include_trace=bool(eval_paths))

    def _eval_on_paths(
        self,
        model: nn.Module,
        eval_paths: list[Path],
        eval_tfm: transforms.Compose,
    ) -> tuple[int, int]:
        model.eval()
        t_correct = 0
        t_scored = 0
        with torch.no_grad():
            for path in eval_paths:
                parent = path.parent.name
                if not parent.startswith("class_"):
                    continue
                try:
                    truth = int(parent.split("_", 1)[1])
                except ValueError:
                    continue
                image = Image.open(path).convert("RGB")
                tensor = eval_tfm(image).unsqueeze(0).to(device())
                pred = int(model(tensor).argmax(dim=1).item())
                t_scored += 1
                if pred == truth:
                    t_correct += 1
        return t_correct, t_scored

    def predict_paths(
        self,
        paths: list[Path],
        should_stop: Callable[[], bool] | None = None,
    ) -> list[dict]:
        if self.model is None:
            raise ValueError("اول مدل را آموزش بده.")
        tfm = self._eval_transform_for_current()
        self.model.eval()
        results: list[dict] = []
        with torch.no_grad():
            for path in paths:
                if should_stop and should_stop():
                    raise RuntimeError("اجرا متوقف شد.")
                try:
                    image = Image.open(path).convert("RGB")
                    results.append(self._predict_image(str(path), image, tfm))
                except Exception as exc:
                    results.append(self._error_result(str(path), str(exc)))
        return results

    def predict_images(self, items: list[tuple[str, Image.Image]]) -> list[dict]:
        if self.model is None:
            raise ValueError("اول مدل را آموزش بده.")
        tfm = self._eval_transform_for_current()
        self.model.eval()
        results: list[dict] = []
        with torch.no_grad():
            for name, image in items:
                try:
                    results.append(self._predict_image(name, image.convert("RGB"), tfm))
                except Exception as exc:
                    results.append(self._error_result(name, str(exc)))
        return results

    def _predict_image(self, name: str, image: Image.Image, tfm: transforms.Compose) -> dict:
        tensor = tfm(image).unsqueeze(0).to(device())
        logits = self.model(tensor)
        probs = torch.softmax(logits, dim=1)[0]
        conf, idx = torch.max(probs, dim=0)
        return {
            "path": name,
            "label": self.class_names[int(idx)],
            "index": int(idx),
            "confidence": float(conf),
            "probs": [float(p) for p in probs],
            "error": None,
        }

    def _error_result(self, name: str, error: str) -> dict:
        return {
            "path": name,
            "label": "خطا",
            "index": -1,
            "confidence": 0.0,
            "probs": [0.0, 0.0, 0.0],
            "error": error,
        }
```

## photo_pools.py

```python
"""تعریف دسته‌های خرید تصادفی (دسته ۱ و دسته ۲) منطبق بر grouped_120_a4.pdf."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FAKE_PHOTOS_DIR = ROOT / "fake-photos"


@dataclass(frozen=True)
class PoolSlot:
    slot: int
    is_fake: bool
    photo_number: int | None = None
    fake_file: str | None = None


@dataclass(frozen=True)
class PoolSpec:
    pool_id: str
    label: str
    price_key: str
    default_price: float
    fake_percent: int
    slots: tuple[PoolSlot, ...]

    @property
    def total_slots(self) -> int:
        return len(self.slots)

    @property
    def fake_count(self) -> int:
        return sum(1 for s in self.slots if s.is_fake)

    @property
    def real_numbers(self) -> set[int]:
        return {s.photo_number for s in self.slots if not s.is_fake and s.photo_number is not None}


_POOL1_REAL = (
    10, 55, 111, 4, 56, 86, 11, 54, 81, 37, 41, 109,
    26, 73, 94, 25, 53, 120, 31, 68, 90, 12, 49, 100,
)
_POOL1_FAKES = (
    "hyena11.jpg", "hyena31.jpg", "hyena158.jpg", "hyena49.jpg",
    "hyena154.jpg", "hyena65.jpg", "hyena86.jpg", "hyena79.jpg",
    "hyena88.jpg", "hyena42.jpg", "hyena46.jpg", "hyena183.jpg",
    "hyena80.jpg", "hyena1.jpg", "hyena91.jpg", "hyena17.jpg",
)

_POOL2_REAL = (
    5, 66, 97, 33, 71, 113, 22, 72, 116, 29, 51, 92, 24, 78, 112, 19,
    45, 104, 13, 64, 102, 35, 44, 85, 36, 69, 114, 27, 62, 108, 14, 76,
    119, 23, 74, 103, 21, 42, 117, 32, 77, 99, 38, 79, 87, 30, 47, 83,
    20, 59, 89, 17, 52, 93, 40, 60, 118, 34, 61, 106, 3, 67, 82, 1,
)
_POOL2_FAKES = (
    "hyena127.jpg", "hyena99.jpg", "hyena30.jpg", "hyena28.jpg",
    "hyena21.jpg", "hyena51.jpg", "hyena10.jpg", "hyena100.jpg",
    "hyena22.jpg", "hyena18.jpg", "hyena156.jpg", "hyena128.jpg",
    "hyena77.jpg", "hyena14.jpg", "hyena15.jpg", "hyena20.jpg",
)


def _build_slots(real_nums: tuple[int, ...], fake_files: tuple[str, ...]) -> tuple[PoolSlot, ...]:
    items = [PoolSlot(slot=i, is_fake=False, photo_number=num) for i, num in enumerate(real_nums, start=1)]
    offset = len(real_nums)
    items.extend(
        PoolSlot(slot=offset + i, is_fake=True, fake_file=fname)
        for i, fname in enumerate(fake_files, start=1)
    )
    return tuple(items)


POOLS: dict[str, PoolSpec] = {
    "pool1": PoolSpec(
        pool_id="pool1",
        label="دسته ۱ (۴۰٪ فیک — ۴۰ عکس)",
        price_key="pool1_price",
        default_price=30.0,
        fake_percent=40,
        slots=_build_slots(_POOL1_REAL, _POOL1_FAKES),
    ),
    "pool2": PoolSpec(
        pool_id="pool2",
        label="دسته ۲ (۲۰٪ فیک — ۸۰ عکس)",
        price_key="pool2_price",
        default_price=40.0,
        fake_percent=20,
        slots=_build_slots(_POOL2_REAL, _POOL2_FAKES),
    ),
}


def get_pool_spec(pool_id: str) -> PoolSpec:
    spec = POOLS.get(str(pool_id or "").strip())
    if spec is None:
        raise ValueError(f"دسته خرید نامعتبر است: {pool_id}")
    return spec


def photo_pool_tag(number: int) -> str:
    if number in POOLS["pool1"].real_numbers:
        return "pool1"
    if number in POOLS["pool2"].real_numbers:
        return "pool2"
    return "custom_only"


def fake_photo_file(filename: str) -> Path | None:
    safe_name = Path(str(filename or "")).name
    if not safe_name:
        return None
    base = FAKE_PHOTOS_DIR.resolve()
    target = (base / safe_name).resolve()
    if target.parent != base or not target.is_file():
        return None
    return target
```

## run_batch_test.py

```python
"""تستر خودکار از طریق API برای آموزش و ارزیابی گروهی تیم‌ها.

استفاده:
    python run_batch_test.py
    python run_batch_test.py --arch small_cnn --epochs 12 --prefix test_
    python run_batch_test.py --arch mobilenet_v3 resnet18 --out data/batch_test_results.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def _nat_key(group_id: str) -> tuple[str, int, str]:
    m = re.match(r"^([^\d]*?)(\d+)$", group_id)
    if m:
        return (m.group(1), int(m.group(2)), group_id)
    return (group_id, 0, group_id)


def api_json(base_url: str, path: str, form: dict[str, object] | None = None) -> dict:
    url = base_url.rstrip("/") + path
    data = None
    headers = {}
    if form is not None:
        encoded = urllib.parse.urlencode(
            {k: str(v) for k, v in form.items() if v is not None}
        ).encode("utf-8")
        data = encoded
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if form is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("detail", body)
        except ValueError:
            detail = body
        raise RuntimeError(f"HTTP {exc.code} on {path}: {detail}") from exc


def wait_training(base_url: str, group_id: str, poll_sec: float = 1.0, timeout_sec: float = 600.0) -> dict:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        st = api_json(base_url, f"/api/competition/train/{urllib.parse.quote(group_id)}/status")
        if not st.get("running"):
            if st.get("error"):
                raise RuntimeError(f"Training failed for {group_id}: {st['error']}")
            if not st.get("done"):
                raise RuntimeError(f"Training did not finish cleanly for {group_id}: {st}")
            return st
        time.sleep(poll_sec)
    raise TimeoutError(f"Training timed out for {group_id}")


def run_for_team(
    base_url: str,
    group_id: str,
    arch: str,
    epochs: int,
    batch_size: int,
    seed: int = 42,
) -> dict:
    ds = api_json(base_url, f"/api/competition/groups/{urllib.parse.quote(group_id)}/dataset")
    if not ds.get("ready"):
        raise RuntimeError(f"{group_id} is not ready: {ds.get('message')}")

    api_json(
        base_url,
        f"/api/competition/train/{urllib.parse.quote(group_id)}",
        form={"epochs": epochs, "batch_size": batch_size, "arch": arch, "seed": seed},
    )
    train_st = wait_training(base_url, group_id)
    metrics = train_st.get("metrics") or {}

    test_res = api_json(
        base_url,
        "/api/competition/test-folder",
        form={"group_id": group_id, "epochs": epochs},
    )

    per_class = [c["count"] for c in ds.get("classes", [])]
    scored = int(test_res.get("scored") or 0)
    correct = int(test_res.get("correct") or 0)
    accuracy = test_res.get("accuracy")
    pass_rate = (accuracy * 100.0) if accuracy is not None else 0.0

    return {
        "group_id": group_id,
        "arch": arch,
        "seed": seed,
        "photos_total": int(ds.get("total") or 0),
        "per_class": "/".join(str(x) for x in per_class),
        "epochs": epochs,
        "train_acc_pct": round(float(metrics.get("accuracy") or 0.0) * 100.0, 2),
        "train_loss": round(float(metrics.get("loss") or 0.0), 4),
        "correct": correct,
        "scored": scored,
        "pass_rate_pct": round(pass_rate, 2),
    }


def write_reports(rows: list[dict], out_csv: Path) -> Path:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "group_id",
        "arch",
        "seed",
        "photos_total",
        "per_class",
        "epochs",
        "train_acc_pct",
        "train_loss",
        "correct",
        "scored",
        "pass_rate_pct",
    ]
    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    out_md = out_csv.with_suffix(".md")
    lines = [
        "| تیم | مدل | seed | کل عکس | عکس هر دسته | دور | دقت آموزش | خطا | درست / کل تست | ریت پاس شدن |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['group_id']} | {r['arch']} | {r['seed']} | {r['photos_total']} | {r['per_class']} | "
            f"{r['epochs']} | {r['train_acc_pct']}% | {r['train_loss']} | "
            f"{r['correct']} / {r['scored']} | **{r['pass_rate_pct']}%** |"
        )

    seeds = sorted({r["seed"] for r in rows})
    if len(seeds) > 1:
        lines.extend(["", "## خلاصه بر اساس تیم (میانگین، کمینه و بیشینه بین seedها)", ""])
        lines.extend([
            "| تیم | مدل | کل عکس | کمینه | بیشینه | میانگین |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        grouped: dict[tuple[str, str, int], list[float]] = {}
        for r in rows:
            grouped.setdefault((r["group_id"], r["arch"], r["photos_total"]), []).append(r["pass_rate_pct"])
        for (gid, arch, total), vals in grouped.items():
            avg = round(sum(vals) / len(vals), 2)
            lines.append(f"| {gid} | {arch} | {total} | {min(vals)}% | {max(vals)}% | **{avg}%** |")

    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_md


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch API tester for competition teams")
    parser.add_argument("--base-url", default="http://127.0.0.1:7860", help="Server base URL")
    parser.add_argument("--prefix", default="test_", help="Only test groups starting with this prefix")
    parser.add_argument("--groups", nargs="*", default=None, help="Explicit group IDs (overrides --prefix)")
    parser.add_argument(
        "--arch",
        nargs="+",
        default=["resnet18_weak"],
        help="Model arch key(s) discovered from architectures/ (see GET /api/archs)",
    )
    parser.add_argument("--seed", nargs="+", type=int, default=[42], help="Seed(s) to run")
    parser.add_argument("--epochs", type=int, default=12, help="Training epochs")
    parser.add_argument("--batch-size", type=int, default=8, help="Batch size")
    parser.add_argument("--out", default="data/batch_test_results.csv", help="Output CSV path (also writes .md)")
    args = parser.parse_args()

    groups_resp = api_json(args.base_url, "/api/competition/groups")
    all_ids = [g["id"] for g in groups_resp.get("groups", [])]
    if args.groups:
        wanted = set(args.groups)
        group_ids = sorted([gid for gid in all_ids if gid in wanted], key=_nat_key)
    else:
        group_ids = sorted([gid for gid in all_ids if gid.startswith(args.prefix)], key=_nat_key)
    if not group_ids:
        raise SystemExit("هیچ تیم مطابقی پیدا نشد.")

    rows: list[dict] = []
    for arch in args.arch:
        for seed in args.seed:
            for gid in group_ids:
                row = run_for_team(args.base_url, gid, arch, args.epochs, args.batch_size, seed=seed)
                rows.append(row)
                print(
                    f"{row['group_id']:>8} | {row['arch']:<12} | seed={row['seed']:<4} | "
                    f"photos={row['photos_total']:>3} ({row['per_class']}) | "
                    f"pass={row['correct']}/{row['scored']} ({row['pass_rate_pct']}%)",
                    flush=True,
                )

    out_csv = Path(args.out)
    out_md = write_reports(rows, out_csv)
    print(f"\nSaved: {out_csv} and {out_md}")


if __name__ == "__main__":
    main()
```

## server.py

```python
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
```

## trace_epochs.py

```python
"""تریس دقت آموزش و تست پس از پایان هر دور (Epoch).

استفاده:
    python trace_epochs.py --groups test_3 test_4 test_5 --epochs 12 --seed 42
    python trace_epochs.py --groups test_4 --arch small_cnn mobilenet_v3 --epochs 15
"""
from __future__ import annotations

import argparse
import csv
import tempfile
from pathlib import Path

from model_engine import MODEL_ARCHS, ImageClassifier, list_images


def main() -> None:
    parser = argparse.ArgumentParser(description="Trace train & test accuracy after every epoch")
    parser.add_argument("--groups", nargs="+", default=["test_3", "test_4", "test_5"], help="Team IDs in dataset_groups/")
    parser.add_argument(
        "--arch",
        nargs="+",
        default=["small_cnn"],
        help=f"Model arch(s): {' '.join(MODEL_ARCHS.keys())}",
    )
    parser.add_argument("--epochs", type=int, default=12, help="Number of epochs")
    parser.add_argument("--batch-size", type=int, default=8, help="Batch size")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--out", default="data/epoch_trace.csv", help="Output CSV path (also writes .md)")
    args = parser.parse_args()

    test_files = list_images(Path("test"))
    if not test_files:
        raise SystemExit("پوشه test خالی است.")

    rows: list[dict] = []
    for arch in args.arch:
        for gid in args.groups:
            ds = Path("dataset_groups") / gid
            if not ds.exists():
                raise SystemExit(f"دیتاست پیدا نشد: {ds}")
            print(f"\n=== {gid} | {arch} | seed={args.seed} ===", flush=True)
            with tempfile.TemporaryDirectory() as tmp:
                clf = ImageClassifier(Path(tmp))
                clf.class_names = ["روباه", "راکون", "پاندای قرمز"]
                res = clf.train(
                    ds,
                    epochs=args.epochs,
                    batch_size=args.batch_size,
                    arch=arch,
                    seed=args.seed,
                    eval_paths=test_files,
                )
                for row in res.get("trace", []):
                    full = {"group_id": gid, "arch": arch, "seed": args.seed, **row}
                    rows.append(full)
                    print(
                        f"epoch {row['epoch']:>2}/{args.epochs} | train_acc={row['train_acc']:>5.1f}% "
                        f"| loss={row['train_loss']:.4f} | test={row['test_correct']}/{row['test_scored']} ({row['test_acc']}%)",
                        flush=True,
                    )

    out_csv = Path(args.out)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["group_id", "arch", "seed", "epoch", "train_acc", "train_loss", "test_correct", "test_scored", "test_acc"]
    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    out_md = out_csv.with_suffix(".md")
    lines = [
        "| تیم | مدل | seed | دور | دقت آموزش | خطا | درست / کل تست | دقت تست |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['group_id']} | {r['arch']} | {r['seed']} | {r['epoch']} | "
            f"{r['train_acc']}% | {r['train_loss']} | {r['test_correct']} / {r['test_scored']} | **{r['test_acc']}%** |"
        )
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved: {out_csv} and {out_md}")


if __name__ == "__main__":
    main()
```

## architectures/__init__.py

```python
from __future__ import annotations

from architectures.base import (
    IMAGE_SIZE,
    MIN_EPOCH_SAMPLES,
    SEED,
    BaseArchitecture,
    GradientArchitecture,
    TrainContext,
    TrainResult,
    eval_transforms,
    train_transforms,
)
from architectures.registry import (
    ArchitectureRegistry,
    get_registry,
    register_architecture,
)

__all__ = [
    "IMAGE_SIZE",
    "MIN_EPOCH_SAMPLES",
    "SEED",
    "ArchitectureRegistry",
    "BaseArchitecture",
    "GradientArchitecture",
    "TrainContext",
    "TrainResult",
    "eval_transforms",
    "get_registry",
    "register_architecture",
    "train_transforms",
]
```

## architectures/_resnet_common.py

```python
from __future__ import annotations

import torch
from torch import nn
import torch.nn.functional as F
from torchvision import models


class TruncatedResNet(nn.Module):
    """Pretrained ResNet18 truncated at layer2/layer3 with L2-normalized embeddings."""

    def __init__(self, num_classes: int = 3, up_to: str = "layer2", pretrained: bool = False) -> None:
        super().__init__()
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        base = models.resnet18(weights=weights)
        layers: list[nn.Module] = [base.conv1, base.bn1, base.relu, base.maxpool, base.layer1]
        out_ch = 64
        if up_to in ("layer2", "layer3"):
            layers.append(base.layer2)
            out_ch = 128
        if up_to == "layer3":
            layers.append(base.layer3)
            out_ch = 256
        elif up_to not in ("layer1", "layer2"):
            raise ValueError(f"Unsupported up_to block: {up_to}")
        self.features = nn.Sequential(*layers)
        for p in self.features.parameters():
            p.requires_grad = False
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.classifier = nn.Sequential(
            nn.Dropout(0.25),
            nn.Linear(out_ch, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        feat = self.pool(self.features(x)).flatten(1)
        feat = F.normalize(feat, dim=1) * 10.0
        return self.classifier(feat)
```

## architectures/base.py

```python
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import torch
from torch import nn
from torch.utils.data import DataLoader, Subset
from torchvision import datasets, transforms

IMAGE_SIZE = 128
SEED = 42
MIN_EPOCH_SAMPLES = 48


def train_transforms(image_size: int = IMAGE_SIZE) -> transforms.Compose:
    """Standard training augmentation pipeline for image classification."""
    return transforms.Compose(
        [
            transforms.Resize((image_size + 24, image_size + 24)),
            transforms.RandomCrop(image_size),
            transforms.RandomHorizontalFlip(),
            transforms.RandomRotation(12),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ]
    )


def eval_transforms(image_size: int = IMAGE_SIZE) -> transforms.Compose:
    """Deterministic preprocessing pipeline for evaluation and inference."""
    return transforms.Compose(
        [
            transforms.Resize((image_size, image_size)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ]
    )


@dataclass(frozen=True)
class TrainContext:
    """Runtime parameters and callbacks injected into an architecture trainer."""

    epochs: int
    batch_size: int
    seed: int
    device: torch.device
    progress: Callable[[int, int, str], None] | None = None
    should_stop: Callable[[], bool] | None = None
    eval_paths: list[Path] | None = None
    eval_fn: Callable[[nn.Module, list[Path], transforms.Compose], tuple[int, int]] | None = None


@dataclass
class TrainResult:
    """Unified training outcome returned by every architecture implementation."""

    accuracy: float
    loss: float
    trace: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self, include_trace: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {"accuracy": self.accuracy, "loss": self.loss}
        if include_trace or self.trace:
            out["trace"] = self.trace
        return out


class BaseArchitecture(ABC):
    """Abstract contract for pluggable model architectures (OCP / LSP / ISP)."""

    key: str = ""
    label: str = ""
    display_label: str = ""
    image_size: int = IMAGE_SIZE
    pretrained: bool = False
    order: int = 100
    is_default: bool = False

    def extra_metadata(self) -> dict[str, Any]:
        """Optional architecture-specific metadata exposed in MODEL_ARCHS."""
        return {}

    def to_metadata(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "display_label": self.display_label or self.label,
            "image_size": self.image_size,
            "pretrained": self.pretrained,
            "default": self.is_default,
            "order": self.order,
            **self.extra_metadata(),
        }

    def build_train_transform(self) -> transforms.Compose:
        return train_transforms(self.image_size)

    def build_eval_transform(self) -> transforms.Compose:
        return eval_transforms(self.image_size)

    @abstractmethod
    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        """Instantiate the underlying nn.Module for this architecture."""

    @abstractmethod
    def fit(
        self,
        model: nn.Module,
        dataset: datasets.ImageFolder,
        ctx: TrainContext,
    ) -> TrainResult:
        """Train or fit the model on the given dataset and return metrics."""


class GradientArchitecture(BaseArchitecture, ABC):
    """Shared training loop for gradient-based PyTorch architectures."""

    lr: float = 1e-3
    eta_min: float = 3e-4
    weight_decay: float = 1e-4
    drop_last_single_batch: bool = False
    freeze_backbone_in_train: bool = False

    def set_train_mode(self, model: nn.Module) -> None:
        if not self.freeze_backbone_in_train:
            model.train()
            return
        # نگه داشتن لایه‌های فریز‌شده در حالت eval برای ثبات BatchNorm روی دیتای کم
        model.eval()
        for mod in model.modules():
            if mod is model:
                continue
            params = list(mod.parameters())
            if params and all(p.requires_grad for p in params):
                mod.train()

    def _build_balanced_indices(self, dataset: datasets.ImageFolder) -> list[int]:
        num_classes = len(dataset.classes)
        by_class: list[list[int]] = [[] for _ in range(num_classes)]
        for idx, (_, label) in enumerate(dataset.samples):
            by_class[label].append(idx)
        max_count = max(len(c) for c in by_class)
        balanced_indices: list[int] = []
        for cls_indices in by_class:
            # تضمین حضور همهٔ عکس‌های خریده‌شده در هر دور، همراه با متوازن‌سازی دسته‌ها
            repeats, rem = divmod(max_count, len(cls_indices))
            balanced_indices.extend(cls_indices * repeats + cls_indices[:rem])
        epoch_indices = list(balanced_indices)
        while len(epoch_indices) < MIN_EPOCH_SAMPLES:
            epoch_indices.extend(balanced_indices)
        return epoch_indices

    def fit(
        self,
        model: nn.Module,
        dataset: datasets.ImageFolder,
        ctx: TrainContext,
    ) -> TrainResult:
        epoch_indices = self._build_balanced_indices(dataset)
        balanced_dataset = Subset(dataset, epoch_indices)
        loader_gen = torch.Generator().manual_seed(ctx.seed)
        eff_batch = max(1, min(ctx.batch_size, len(balanced_dataset)))
        drop_last = (
            self.drop_last_single_batch
            and len(balanced_dataset) > eff_batch
            and (len(balanced_dataset) % eff_batch == 1)
        )
        loader = DataLoader(
            balanced_dataset,
            batch_size=eff_batch,
            shuffle=True,
            drop_last=drop_last,
            generator=loader_gen,
            num_workers=0,
        )

        criterion = nn.CrossEntropyLoss()
        trainable_params = [p for p in model.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(
            trainable_params, lr=self.lr, weight_decay=self.weight_decay
        )
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer, T_max=max(ctx.epochs, 1), eta_min=self.eta_min
        )

        eval_tfm = self.build_eval_transform() if ctx.eval_paths else None
        trace: list[dict[str, Any]] = []
        last_acc = 0.0
        last_loss = 0.0

        for epoch in range(1, ctx.epochs + 1):
            if ctx.should_stop and ctx.should_stop():
                raise RuntimeError("آموزش متوقف شد.")
            self.set_train_mode(model)
            running_loss = 0.0
            correct = 0
            seen = 0
            for images, labels in loader:
                if ctx.should_stop and ctx.should_stop():
                    raise RuntimeError("آموزش متوقف شد.")
                images = images.to(ctx.device)
                labels = labels.to(ctx.device)
                optimizer.zero_grad()
                logits = model(images)
                loss = criterion(logits, labels)
                loss.backward()
                optimizer.step()
                running_loss += float(loss.item()) * images.size(0)
                preds = logits.argmax(dim=1)
                correct += int((preds == labels).sum().item())
                seen += images.size(0)

            last_loss = running_loss / max(seen, 1)
            last_acc = correct / max(seen, 1)
            scheduler.step()

            if ctx.progress:
                ctx.progress(
                    epoch,
                    ctx.epochs,
                    f"دور {epoch}/{ctx.epochs}  |  دقت آموزش: {last_acc:.0%}  |  خطا: {last_loss:.3f}",
                )
            if ctx.eval_paths and eval_tfm is not None and ctx.eval_fn is not None:
                t_correct, t_scored = ctx.eval_fn(model, ctx.eval_paths, eval_tfm)
                trace.append(
                    {
                        "epoch": epoch,
                        "train_acc": round(last_acc * 100.0, 2),
                        "train_loss": round(last_loss, 4),
                        "test_correct": t_correct,
                        "test_scored": t_scored,
                        "test_acc": round((t_correct / t_scored) * 100.0, 2) if t_scored else None,
                    }
                )

        return TrainResult(accuracy=last_acc, loss=last_loss, trace=trace)
```

## architectures/knn.py

```python
from __future__ import annotations

import torch
from torch import nn
import torch.nn.functional as F
from torch.utils.data import DataLoader
from torchvision import datasets, transforms

from architectures.base import BaseArchitecture, TrainContext, TrainResult
from architectures.registry import register_architecture


class KNNClassifier(nn.Module):
    """Deterministic k-NN classifier over color histogram, spatial color, and Sobel edge features."""

    FEATURE_DIM = 24 + 48 + 48  # 8-bin RGB hist (24) + 4x4 color grid (48) + 4x4 edge grid (48)

    def __init__(self, num_classes: int = 3, k: int = 3) -> None:
        super().__init__()
        self.num_classes = num_classes
        self.k = k
        sobel_x = torch.tensor(
            [[-1.0, 0.0, 1.0], [-2.0, 0.0, 2.0], [-1.0, 0.0, 1.0]],
            dtype=torch.float32,
        ).view(1, 1, 3, 3)
        sobel_y = sobel_x.transpose(2, 3).contiguous()
        self.register_buffer("sobel_x", sobel_x)
        self.register_buffer("sobel_y", sobel_y)
        self.register_buffer("img_mean", torch.tensor([0.485, 0.456, 0.406]).view(1, 3, 1, 1))
        self.register_buffer("img_std", torch.tensor([0.229, 0.224, 0.225]).view(1, 3, 1, 1))
        self.register_buffer("hist_centers", torch.linspace(0.0625, 0.9375, 8).view(1, 1, 8, 1, 1))
        self.register_buffer("bank_features", torch.empty(0, self.FEATURE_DIM))
        self.register_buffer("bank_labels", torch.empty(0, dtype=torch.long))

    def extract_features(self, x: torch.Tensor) -> torch.Tensor:
        rgb = (x * self.img_std + self.img_mean).clamp(0.0, 1.0)
        hist = torch.exp(-40.0 * (rgb.unsqueeze(2) - self.hist_centers).pow(2)).mean(dim=(3, 4)).flatten(1)
        color_grid = F.adaptive_avg_pool2d(x, (4, 4)).flatten(1)
        color_feat = F.normalize(
            torch.cat([F.normalize(hist, p=2, dim=1), F.normalize(color_grid, p=2, dim=1)], dim=1),
            p=2,
            dim=1,
        )

        gray = 0.299 * rgb[:, 0:1] + 0.587 * rgb[:, 1:2] + 0.114 * rgb[:, 2:3]
        gx = F.conv2d(gray, self.sobel_x, padding=1)
        gy = F.conv2d(gray, self.sobel_y, padding=1)
        mag = torch.sqrt(gx * gx + gy * gy + 1e-6)
        edge_grid = F.adaptive_avg_pool2d(torch.cat([gx.abs(), gy.abs(), mag], dim=1), (4, 4)).flatten(1)
        edge_feat = F.normalize(edge_grid, p=2, dim=1)

        return F.normalize(torch.cat([color_feat, edge_feat], dim=1), p=2, dim=1)

    def set_bank(self, features: torch.Tensor, labels: torch.Tensor) -> None:
        self.bank_features = features.detach().clone()
        self.bank_labels = labels.detach().clone()

    def _scores_from_sims(self, sims: torch.Tensor) -> torch.Tensor:
        k = max(1, min(self.k, sims.size(1)))
        top_sims, top_idx = torch.topk(sims, k=k, dim=1)
        top_labels = self.bank_labels[top_idx]
        weights = torch.softmax(top_sims * 20.0, dim=1)
        scores = torch.zeros(sims.size(0), self.num_classes, device=sims.device, dtype=sims.dtype)
        scores.scatter_add_(1, top_labels, weights)
        return torch.log(scores.clamp_min(1e-6))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if self.bank_features.numel() == 0:
            raise ValueError("بانک حافظه k-NN خالی است؛ اول مدل را آموزش بده.")
        feats = self.extract_features(x)
        sims = feats @ self.bank_features.t()
        return self._scores_from_sims(sims)

    def _load_from_state_dict(
        self,
        state_dict: dict[str, torch.Tensor],
        prefix: str,
        local_metadata: dict,
        strict: bool,
        missing_keys: list[str],
        unexpected_keys: list[str],
        error_msgs: list[str],
    ) -> None:
        for key, attr in (("bank_features", "bank_features"), ("bank_labels", "bank_labels")):
            full_key = prefix + key
            if full_key in state_dict:
                setattr(self, attr, torch.empty_like(state_dict[full_key]))
        super()._load_from_state_dict(
            state_dict, prefix, local_metadata, strict, missing_keys, unexpected_keys, error_msgs
        )


@register_architecture
class KNNArch(BaseArchitecture):
    key = "knn"
    label = "k-NN"
    display_label = "k-NN (نزدیک‌ترین همسایه)"
    image_size = 64
    pretrained = False
    order = 100

    def build_train_transform(self) -> transforms.Compose:
        return self.build_eval_transform()

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return KNNClassifier(num_classes=num_classes)

    def fit(
        self,
        model: nn.Module,
        dataset: datasets.ImageFolder,
        ctx: TrainContext,
    ) -> TrainResult:
        assert isinstance(model, KNNClassifier)
        if ctx.should_stop and ctx.should_stop():
            raise RuntimeError("آموزش متوقف شد.")
        bank_loader = DataLoader(
            dataset,
            batch_size=max(1, min(ctx.batch_size, len(dataset))),
            shuffle=False,
            num_workers=0,
        )
        feat_chunks: list[torch.Tensor] = []
        label_chunks: list[torch.Tensor] = []
        model.eval()
        with torch.no_grad():
            for images, labels in bank_loader:
                if ctx.should_stop and ctx.should_stop():
                    raise RuntimeError("آموزش متوقف شد.")
                images = images.to(ctx.device)
                feat_chunks.append(model.extract_features(images))
                label_chunks.append(labels.to(ctx.device))
        bank_feats = torch.cat(feat_chunks, dim=0)
        bank_labels = torch.cat(label_chunks, dim=0)
        model.set_bank(bank_feats, bank_labels)

        if bank_feats.size(0) > 1:
            sims = bank_feats @ bank_feats.t()
            sims.fill_diagonal_(-1e9)
            loo_logits = model._scores_from_sims(sims)
            last_loss = float(nn.CrossEntropyLoss()(loo_logits, bank_labels).item())
            last_acc = float((loo_logits.argmax(dim=1) == bank_labels).float().mean().item())
        else:
            last_loss = 0.0
            last_acc = 1.0

        if ctx.progress:
            ctx.progress(
                ctx.epochs,
                ctx.epochs,
                f"ساخت بانک حافظه k-NN با {bank_feats.size(0)} عکس  |  دقت LOO: {last_acc:.0%}  |  خطا: {last_loss:.3f}",
            )

        trace: list[dict] = []
        if ctx.eval_paths and ctx.eval_fn is not None:
            eval_tfm = self.build_eval_transform()
            t_correct, t_scored = ctx.eval_fn(model, ctx.eval_paths, eval_tfm)
            trace.append(
                {
                    "epoch": ctx.epochs,
                    "train_acc": round(last_acc * 100.0, 2),
                    "train_loss": round(last_loss, 4),
                    "test_correct": t_correct,
                    "test_scored": t_scored,
                    "test_acc": round((t_correct / t_scored) * 100.0, 2) if t_scored else None,
                }
            )
        return TrainResult(accuracy=last_acc, loss=last_loss, trace=trace)
```

## architectures/linear.py

```python
from __future__ import annotations

import torch
from torch import nn

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


class LinearClassifier(nn.Module):
    """Single-layer linear (softmax regression) classifier over flattened pixels."""

    def __init__(self, num_classes: int = 3, image_size: int = 64) -> None:
        super().__init__()
        in_features = 3 * image_size * image_size
        self.net = nn.Sequential(
            nn.Flatten(),
            nn.Linear(in_features, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


@register_architecture
class LinearArch(GradientArchitecture):
    key = "linear"
    label = "Linear (Softmax)"
    display_label = "Linear / Softmax Regression"
    image_size = 64
    pretrained = False
    freeze_backbone_in_train = False
    order = 90

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return LinearClassifier(num_classes=num_classes, image_size=self.image_size)
```

## architectures/mlp.py

```python
from __future__ import annotations

import torch
from torch import nn

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


class MLPClassifier(nn.Module):
    """Multi-layer perceptron over flattened image pixels."""

    def __init__(self, num_classes: int = 3, image_size: int = 64) -> None:
        super().__init__()
        in_features = 3 * image_size * image_size
        self.net = nn.Sequential(
            nn.Flatten(),
            nn.Linear(in_features, 256),
            nn.ReLU(inplace=True),
            nn.Dropout(0.35),
            nn.Linear(256, 128),
            nn.ReLU(inplace=True),
            nn.Dropout(0.25),
            nn.Linear(128, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.net(x)


@register_architecture
class MLPArch(GradientArchitecture):
    key = "mlp"
    label = "MLP"
    display_label = "MLP (شبکه تمام‌متصل)"
    image_size = 64
    pretrained = False
    freeze_backbone_in_train = False
    order = 80

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return MLPClassifier(num_classes=num_classes, image_size=self.image_size)
```

## architectures/mobilenet_v3.py

```python
from __future__ import annotations

from torch import nn
from torchvision import models

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class MobileNetV3Arch(GradientArchitecture):
    key = "mobilenet_v3"
    label = "MobileNetV3"
    display_label = "MobileNetV3 (Transfer Learning)"
    image_size = 224
    pretrained = True
    freeze_backbone_in_train = True
    order = 50

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        net = models.mobilenet_v3_small(weights=weights)
        for p in net.parameters():
            p.requires_grad = False
        in_features = net.classifier[-1].in_features
        net.classifier[-1] = nn.Linear(in_features, num_classes)
        return net
```

## architectures/registry.py

```python
from __future__ import annotations

import importlib
import inspect
import pkgutil
from pathlib import Path
from typing import Any

from architectures.base import BaseArchitecture


class ArchitectureRegistry:
    """Registry that discovers and provides pluggable model architectures."""

    def __init__(self) -> None:
        self._items: dict[str, BaseArchitecture] = {}
        self._discovered = False

    def register(self, arch: BaseArchitecture | type[BaseArchitecture]) -> BaseArchitecture:
        instance = arch() if inspect.isclass(arch) else arch
        if not isinstance(instance, BaseArchitecture):
            raise TypeError(f"Expected BaseArchitecture, got {type(arch)!r}")
        if not instance.key:
            raise ValueError(f"Architecture {type(instance).__name__} must define a non-empty key.")
        existing = self._items.get(instance.key)
        if existing is not None:
            if type(existing) is type(instance):
                return existing
            raise ValueError(
                f"Duplicate architecture key '{instance.key}': "
                f"{type(existing).__name__} vs {type(instance).__name__}"
            )
        self._items[instance.key] = instance
        return instance

    def discover(self, package_name: str = "architectures", package_path: Path | None = None) -> None:
        """Import every non-private module in the package and register its architectures."""
        if package_path is None:
            package_path = Path(__file__).resolve().parent
        for mod_info in sorted(pkgutil.iter_modules([str(package_path)]), key=lambda m: m.name):
            if mod_info.name.startswith("_") or mod_info.name in ("base", "registry"):
                continue
            module = importlib.import_module(f"{package_name}.{mod_info.name}")
            for _, obj in inspect.getmembers(module, inspect.isclass):
                if (
                    obj.__module__ == module.__name__
                    and issubclass(obj, BaseArchitecture)
                    and not inspect.isabstract(obj)
                    and getattr(obj, "key", "")
                ):
                    self.register(obj)
        self._discovered = True

    def ensure_discovered(self) -> None:
        if not self._discovered:
            self.discover()

    def has(self, key: str) -> bool:
        self.ensure_discovered()
        return key in self._items

    def get(self, key: str) -> BaseArchitecture:
        self.ensure_discovered()
        arch = self._items.get(key)
        if arch is None:
            raise ValueError(f"معماری مدل پشتیبانی نمی‌شود: {key}")
        return arch

    def keys(self) -> list[str]:
        return [item.key for item in self.ordered()]

    def ordered(self) -> list[BaseArchitecture]:
        self.ensure_discovered()
        return sorted(self._items.values(), key=lambda item: (item.order, item.label, item.key))

    def default_key(self) -> str:
        items = self.ordered()
        for item in items:
            if item.is_default:
                return item.key
        return items[0].key if items else "small_cnn"

    def fallback_key(self) -> str:
        self.ensure_discovered()
        if "small_cnn" in self._items:
            return "small_cnn"
        return self.default_key()

    def list_metadata(self) -> list[dict[str, Any]]:
        return [item.to_metadata() for item in self.ordered()]

    def as_dict(self) -> dict[str, dict[str, Any]]:
        return {item.key: item.to_metadata() for item in self.ordered()}


_DEFAULT_REGISTRY = ArchitectureRegistry()


def get_registry() -> ArchitectureRegistry:
    _DEFAULT_REGISTRY.ensure_discovered()
    return _DEFAULT_REGISTRY


def register_architecture(cls: type[BaseArchitecture]) -> type[BaseArchitecture]:
    """Decorator to register a BaseArchitecture plugin with the default registry."""
    _DEFAULT_REGISTRY.register(cls)
    return cls
```

## architectures/resnet18.py

```python
from __future__ import annotations

from torch import nn
from torchvision import models

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class ResNet18Arch(GradientArchitecture):
    key = "resnet18"
    label = "ResNet18"
    display_label = "ResNet18 (Transfer Learning)"
    image_size = 224
    pretrained = True
    freeze_backbone_in_train = True
    order = 60

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        net = models.resnet18(weights=weights)
        for p in net.parameters():
            p.requires_grad = False
        net.fc = nn.Linear(net.fc.in_features, num_classes)
        return net
```

## architectures/resnet18_l2.py

```python
from __future__ import annotations

from torch import nn

from architectures._resnet_common import TruncatedResNet
from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class ResNet18L2Arch(GradientArchitecture):
    key = "resnet18_l2"
    label = "ResNet18-L2"
    display_label = "ResNet18-L2 (تا لایه ۲)"
    image_size = 160
    pretrained = True
    freeze_backbone_in_train = True
    order = 20

    def extra_metadata(self) -> dict[str, object]:
        return {"up_to": "layer2"}

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return TruncatedResNet(num_classes=num_classes, up_to="layer2", pretrained=pretrained)
```

## architectures/resnet18_l3.py

```python
from __future__ import annotations

from torch import nn

from architectures._resnet_common import TruncatedResNet
from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class ResNet18L3Arch(GradientArchitecture):
    key = "resnet18_l3"
    label = "ResNet18-L3"
    display_label = "ResNet18-L3 (تا لایه ۳)"
    image_size = 160
    pretrained = True
    freeze_backbone_in_train = True
    order = 30

    def extra_metadata(self) -> dict[str, object]:
        return {"up_to": "layer3"}

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return TruncatedResNet(num_classes=num_classes, up_to="layer3", pretrained=pretrained)
```

## architectures/resnet18_shallow.py

```python
from __future__ import annotations

import torch
from torch import nn
import torch.nn.functional as F
from torchvision import models

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


class ResNet18Shallow(nn.Module):
    """Pretrained ResNet18 truncated at an intermediate block with L2-normalized features."""

    def __init__(
        self,
        num_classes: int = 3,
        pretrained: bool = False,
        up_to: str = "layer2",
    ) -> None:
        super().__init__()
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        base = models.resnet18(weights=weights)
        layers = [base.conv1, base.bn1, base.relu, base.maxpool, base.layer1]
        out_channels = 64
        if up_to == "layer2":
            layers.append(base.layer2)
            out_channels = 128
        elif up_to == "layer3":
            layers.extend([base.layer2, base.layer3])
            out_channels = 256
        elif up_to != "layer1":
            raise ValueError(f"Unsupported up_to block: {up_to}")
        self.features = nn.Sequential(*layers)
        for p in self.features.parameters():
            p.requires_grad = False
        self.avgpool = nn.AdaptiveAvgPool2d((1, 1))
        self.fc = nn.Linear(out_channels, num_classes)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        x = self.features(x)
        x = self.avgpool(x)
        x = torch.flatten(x, 1)
        # نرمال‌سازی L2 روی ویژگی‌های میانی تا یک عکس خاص مرز تصمیم Few-Shot را خراب نکند
        x = F.normalize(x, p=2, dim=1) * 10.0
        return self.fc(x)


@register_architecture
class ResNet18ShallowArch(GradientArchitecture):
    key = "resnet18_shallow"
    label = "ResNet18 Shallow"
    display_label = "ResNet18 Shallow (تا لایه ۲ + L2)"
    image_size = 224
    pretrained = True
    lr = 1e-2
    eta_min = 1e-3
    freeze_backbone_in_train = True
    order = 70

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return ResNet18Shallow(num_classes=num_classes, pretrained=pretrained, up_to="layer2")
```

## architectures/resnet18_weak.py

```python
from __future__ import annotations

import torch
from torch import nn
from torchvision import models

from architectures.base import SEED, GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class ResNet18WeakArch(GradientArchitecture):
    key = "resnet18_weak"
    label = "ResNet18-Weak"
    display_label = "ResNet18-Weak (پیش‌فرض)"
    image_size = 160
    pretrained = True
    freeze_backbone_in_train = True
    is_default = True
    order = 40
    noise_scale = 0.85

    def extra_metadata(self) -> dict[str, object]:
        return {"noise_scale": self.noise_scale}

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        net = models.resnet18(weights=weights)
        if pretrained:
            gen = torch.Generator().manual_seed(SEED)
            with torch.no_grad():
                for name, param in net.named_parameters():
                    if ("layer3" in name or "layer4" in name) and "conv" in name:
                        noise = torch.randn(param.shape, generator=gen, device=param.device)
                        param.add_(noise * self.noise_scale * param.std())
        for p in net.parameters():
            p.requires_grad = False
        net.fc = nn.Linear(net.fc.in_features, num_classes)
        return net
```

## architectures/small_cnn.py

```python
from __future__ import annotations

import torch
from torch import nn

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


class SmallCNN(nn.Module):
    """Lightweight 4-block CNN trained from scratch."""

    def __init__(self, num_classes: int = 3) -> None:
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(3, 32, 3, padding=1),
            nn.BatchNorm2d(32),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(32, 64, 3, padding=1),
            nn.BatchNorm2d(64),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(64, 128, 3, padding=1),
            nn.BatchNorm2d(128),
            nn.ReLU(inplace=True),
            nn.MaxPool2d(2),
            nn.Conv2d(128, 256, 3, padding=1),
            nn.BatchNorm2d(256),
            nn.ReLU(inplace=True),
            nn.AdaptiveAvgPool2d(1),
        )
        self.classifier = nn.Sequential(
            nn.Flatten(),
            nn.Dropout(0.35),
            nn.Linear(256, num_classes),
        )

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.classifier(self.features(x))


@register_architecture
class SmallCNNArch(GradientArchitecture):
    key = "small_cnn"
    label = "SmallCNN"
    display_label = "SmallCNN"
    image_size = 128
    pretrained = False
    drop_last_single_batch = True
    freeze_backbone_in_train = False
    order = 10

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return SmallCNN(num_classes=num_classes)
```

## static/app.js

```javascript
const toFa = (n) => String(n).replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[d]);
const toEn = (s) =>
  String(s || "")
    .replace(/[۰-۹]/g, (d) => "۰۱۲۳۴۵۶۷۸۹".indexOf(d))
    .replace(/[٠-٩]/g, (d) => "٠١٢٣٤٥٦٧٨٩".indexOf(d));
const $ = (sel) => document.querySelector(sel);

const state = {
  comp: null,
  compPhotos: [],
  compGroups: [],
  compHoldings: [],
  compEvents: [],
  photoSearch: "",
  leaderSearch: "",
  boughtSearch: "",
  boughtTypeFilter: "",
  boughtGroupFilter: "",
  boughtSortKey: "id",
  boughtSortDir: "desc",
  boughtLimit: 250,
  testPhotos: [],
  activeSingleRun: null,
  activeRunAllPoll: false,
  allRunRows: [],
  allRunInProgress: false,
};

// ساعت محلی مرورگر از روی زمان UTC ذخیره‌شده (2026-12-07T13:18:11+00:00)
function fmtLocal(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (isNaN(d)) return escapeHtml(String(iso).slice(0, 19));
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

function isImage(file) {
  const name = (file.name || "").toLowerCase();
  return /\.(jpe?g|png|webp|bmp|gif)$/.test(name) || (file.type || "").startsWith("image/");
}

async function api(url, options) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || "خطای سرور");
  return data;
}

function activateTab(tabName) {
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === tabName));
  document.querySelectorAll(".panel").forEach((panel) => {
    panel.classList.toggle("on", panel.id === `panel-${tabName}`);
  });
}

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => activateTab(btn.dataset.tab));
});

function escapeHtml(text) {
  return String(text)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function setSelectOptions(el, html, fallback = "") {
  const prev = el.value;
  el.innerHTML = html;
  if (prev && Array.from(el.options).some((o) => o.value === prev)) {
    el.value = prev;
  } else if (fallback !== undefined && Array.from(el.options).some((o) => o.value === fallback)) {
    el.value = fallback;
  }
}

loadCompetition().catch((err) => { $("#status").textContent = err.message; });

function renderArchSelects(archs) {
  const items = archs || [];
  if (!items.length) return;
  const def = items.find((a) => a.default)?.key || items[0].key;
  const html = items
    .map((a) => `<option value="${escapeHtml(a.key)}">${escapeHtml(a.display_label || a.label)}</option>`)
    .join("");
  if ($("#run-arch")) setSelectOptions($("#run-arch"), html, def);
  if ($("#all-arch")) setSelectOptions($("#all-arch"), html, def);
}

// ---------------- مسابقه ----------------
async function loadCompetition() {
  const data = await api("/api/competition/state");
  state.comp = data;
  renderArchSelects(data.archs);
  $("#set-capital").value = data.settings.starting_capital;
  if ($("#set-pool1-price")) $("#set-pool1-price").value = data.settings.pool1_price ?? 30;
  if ($("#set-pool2-price")) $("#set-pool2-price").value = data.settings.pool2_price ?? 40;
  $("#set-price").value = data.settings.custom_photo_price ?? data.settings.default_photo_price ?? 60;
  if ($("#set-test-price")) $("#set-test-price").value = data.settings.test_photo_price ?? 100;
  $("#set-sellback").value = data.settings.sellback_rate;
  if ($("#set-question-price")) $("#set-question-price").value = data.settings.question_price ?? 10;
  if ($("#set-max-questions")) $("#set-max-questions").value = data.settings.max_active_questions ?? 3;
  if ($("#set-test-reward")) $("#set-test-reward").value = data.settings.test_reward_per_photo ?? 10;
  if ($("#set-show-per-class")) $("#set-show-per-class").checked = Boolean(data.settings.show_per_class_correct);
  if ($("#set-show-per-class-photos")) $("#set-show-per-class-photos").checked = Boolean(data.settings.show_per_class_photos);
  if ($("#all-reward-per-photo") && document.activeElement !== $("#all-reward-per-photo")) {
    $("#all-reward-per-photo").value = data.settings.test_reward_per_photo ?? 10;
  }
  if ($("#q-price-label")) {
    const qp = data.settings.question_price ?? 10;
    $("#q-price-label").firstChild.textContent = `قیمت هر سوال (خالی = ${toFa(Math.round(qp))})\n              `;
  }
  const groups = await api("/api/competition/groups");
  state.compGroups = groups.groups || [];
  // نوار ۶ آماره بالای صفحه — مثل اسپیس
  const totalWorth = state.compGroups.reduce((s, g) => s + (g.net_worth || 0), 0);
  $("#stat-teams").textContent = toFa(data.groups_count);
  $("#stat-photos").textContent = toFa(data.photos_total);
  $("#stat-bought").textContent = toFa(data.photos_purchases);
  $("#stat-test").textContent = toFa(data.test_total);
  $("#stat-worth").textContent = toFa(Math.round(totalWorth));
  const opts = state.compGroups.map((g) => `<option value="${escapeHtml(g.id)}">${escapeHtml(g.id)}</option>`).join("");
  setSelectOptions($("#buy-group"), opts);
  if ($("#q-group")) setSelectOptions($("#q-group"), opts);
  if ($("#ms-group")) setSelectOptions($("#ms-group"), opts);
  if ($("#buy-test-group")) setSelectOptions($("#buy-test-group"), opts);
  if ($("#bought-group-filter")) setSelectOptions($("#bought-group-filter"), `<option value="">همه تیم‌ها</option>` + opts, "");
  setSelectOptions($("#detail-group"), opts);
  setSelectOptions($("#test-group"), `<option value="">مدل سراسری</option>` + opts, "");
  setSelectOptions($("#run-group"), opts);
  if (state.compGroups.length) {
    showRunDataset(false);
    loadBoughtTestPhotos();
    refreshBuyPoolInfo();
    loadGroupQuestions();
    updateManualScoreTeamStatus();
    loadManualScores();
  }
  syncBuyModeUI();
  $("#buy-class").innerHTML = (data.classes || []).map((n, i) => `<option value="${i}">${escapeHtml(n)}</option>`).join("");
  if ($("#photo-class-filter")) {
    const clsOpts = `<option value="">همه دسته‌های حیوان</option>` +
      (data.classes || []).map((n, i) => `<option value="${i}">${escapeHtml(n)}</option>`).join("");
    setSelectOptions($("#photo-class-filter"), clsOpts, "");
  }
  renderLeaderboard();
  loadAllRunChart();
  const [photos, eventsRes] = await Promise.all([
    api("/api/competition/photos"),
    api("/api/competition/events"),
  ]);
  state.compPhotos = photos.photos || [];
  renderPhotos();
  state.compEvents = eventsRes.items || [];
  renderBoughtPhotos();
  await loadTestset();
  const ledger = await api("/api/competition/ledger?limit=100");
  renderLedger(ledger.items || []);
}

function renderLeaderboard() {
  const q = (state.leaderSearch || "").trim();
  const groups = state.compGroups.filter((g) => !q || String(g.id).includes(q));
  $("#leader-table").innerHTML = groups.map((g) => `<div class="leader-row">
      <span class="rank-circle${g.rank <= 3 ? " top" : ""}">${toFa(g.rank)}</span>
      <div class="leader-main"><b>${escapeHtml(g.id)}</b><span>نقد: ${toFa(Math.round(g.cash))} · عکس: ${toFa(g.holdings_count)} · ارزش عکس‌ها: ${toFa(Math.round(g.holdings_value))}${g.active_questions_count ? " · سوال فعال: " + toFa(g.active_questions_count) : ""}${g.best_accuracy == null ? "" : " · دقت: " + toFa(Math.round(g.best_accuracy * 100)) + "٪"}</span></div>
      <div class="leader-worth"><span>ارزش خالص</span><b>${toFa(Math.round(g.net_worth))}</b></div>
      <button class="mini" type="button" data-ms-group="${escapeHtml(g.id)}">امتیاز +/-</button>
      <button class="mini danger leader-del" type="button" data-del-group="${escapeHtml(g.id)}">حذف</button>
    </div>`).join("") || `<div class="leader-row">تیمی پیدا نشد.</div>`;
}

function renderPhotos() {
  const q = (state.photoSearch || "").trim();
  const clsFilter = $("#photo-class-filter")?.value ?? "";
  const viewMode = $("#photo-view-mode")?.value || "grid";
  const classes = state.comp?.classes || ["دسته ۱", "دسته ۲", "دسته ۳"];
  const items = state.compPhotos.filter((p) => {
    if (q && !String(p.number).includes(q)) return false;
    if (clsFilter !== "" && String(p.class_index) !== clsFilter) return false;
    return true;
  });

  if ($("#photos-summary")) {
    $("#photos-summary").textContent =
      `نمایش ${toFa(items.length)} از ${toFa(state.compPhotos.length)} عکس واقعی (همهٔ این ۱۲۰ عکس با خرید سفارشی قابل انتخاب هستند)`;
  }

  const grid = $("#photos-grid");
  const tblWrap = $("#photos-table-wrap");
  if (grid) grid.hidden = viewMode !== "grid";
  if (tblWrap) tblWrap.hidden = viewMode !== "table";

  if (grid && viewMode === "grid") {
    grid.innerHTML = items.map((p) => {
      const clsName = classes[p.class_index] || `دسته ${p.class_index + 1}`;
      const boughtTxt = (p.purchase_count || 0) > 0 ? ` · خرید: ${toFa(p.purchase_count)}` : "";
      return `<div class="album-item">
        <img src="/api/competition/photos/${p.number}/image?v=${p.class_index}" alt="#${p.number}" loading="lazy" />
        <div class="testset-cap"><b>#${toFa(p.number)}</b> · ${escapeHtml(clsName)}${boughtTxt}</div>
      </div>`;
    }).join("") || `<p class="summary">عکسی با این فیلتر پیدا نشد.</p>`;
  }

  if (viewMode === "table" || !grid) {
    $("#photo-table").innerHTML = `
      <thead><tr><th>شماره</th><th>عکس</th><th>نام دسته</th><th>قیمت سفارشی</th><th>تعداد خرید</th></tr></thead>
      <tbody>${items.map((p) => `<tr>
        <td>${toFa(p.number)}</td>
        <td><img src="/api/competition/photos/${p.number}/image?v=${p.class_index}" alt="" loading="lazy" style="width:56px;height:56px;object-fit:cover;border-radius:10px" /></td>
        <td>${escapeHtml(classes[p.class_index] || `دسته ${p.class_index + 1}`)}</td>
        <td>${toFa(Math.round(p.custom_price ?? p.price))}</td>
        <td>${toFa(p.purchase_count || 0)}</td>
      </tr>`).join("") || `<tr><td colspan="5">عکسی در all-photo نیست.</td></tr>`}</tbody>`;
  }
}

function eventTypeBadge(ev) {
  switch (ev.type) {
    case "buy": return `<span class="badge free">خرید سفارشی</span>`;
    case "buy_pool1": return `<span class="badge free">دسته ۱ (واقعی)</span>`;
    case "buy_pool2": return `<span class="badge free">دسته ۲ (واقعی)</span>`;
    case "buy_pool1_fake": return `<span class="badge sold">دسته ۱ (کفتار/فیک)</span>`;
    case "buy_pool2_fake": return `<span class="badge sold">دسته ۲ (کفتار/فیک)</span>`;
    case "buy_test": return `<span class="badge info">خرید عکس تست</span>`;
    case "sell": return `<span class="badge sold">فروش عکس</span>`;
    case "buy_question": return `<span class="badge info">خرید سوال</span>`;
    case "grade_question": return `<span class="badge free">نمره سوال</span>`;
    case "sell_question": return `<span class="badge sold">فروش سوال</span>`;
    case "manual_add": return `<span class="badge free">افزایش امتیاز دستی</span>`;
    case "manual_sub": return `<span class="badge sold">کاهش امتیاز دستی</span>`;
    case "test_score": return `<span class="badge free">امتیاز تست مدل</span>`;
    default: return `<span class="badge">${escapeHtml(ev.type_label || ev.type || "—")}</span>`;
  }
}

function eventDetailText(ev, classes) {
  const clsName = ev.class_index != null ? (classes[ev.class_index] || `دسته ${ev.class_index + 1}`) : "";
  if (ev.is_fake) {
    return ev.note || "کفتار (فیک — بدون آموزش)";
  }
  if (ev.type === "buy_test") {
    const parts = ["عکس تست"];
    if (clsName) parts.push(clsName);
    if (ev.note) parts.push(ev.note);
    return parts.join(" · ");
  }
  if (ev.category === "question") {
    return ev.note || ev.type_label || "سوال";
  }
  if (ev.category === "manual_score") {
    return ev.note || ev.type_label || "امتیاز دستی";
  }
  if (ev.type === "test_score") {
    return ev.note || ev.type_label || "امتیاز تست مدل";
  }
  const parts = [];
  if (clsName) parts.push(clsName);
  if (ev.note && ev.note !== "خرید سفارشی") parts.push(ev.note);
  return parts.join(" · ") || "—";
}

function eventMediaCell(ev) {
  if (ev.image_url) {
    return `<img class="event-thumb" src="${escapeHtml(ev.image_url)}" alt="" loading="lazy" />`;
  }
  if (ev.type === "buy_question") return `<span class="event-icon buy_question">سوال</span>`;
  if (ev.type === "grade_question") return `<span class="event-icon grade_question">نمره</span>`;
  if (ev.type === "sell_question") return `<span class="event-icon sell_question">فروش</span>`;
  if (ev.type === "manual_add") return `<span class="event-icon manual_add">+امتیاز</span>`;
  if (ev.type === "manual_sub") return `<span class="event-icon manual_sub">-امتیاز</span>`;
  if (ev.type === "test_score") return `<span class="event-icon test_score">+تست</span>`;
  return `<span class="event-icon">—</span>`;
}

function renderBoughtPhotos() {
  const classes = state.comp?.classes || ["روباه", "راکون", "پاندای قرمز"];
  const q = toEn((state.boughtSearch || "").trim()).toLowerCase();
  const typeFilter = state.boughtTypeFilter || "";
  const groupFilter = state.boughtGroupFilter || "";
  const allEvents = state.compEvents || [];

  const filtered = allEvents.filter((ev) => {
    if (typeFilter) {
      if (typeFilter === "photo_buy") {
        if (ev.category !== "photo_buy") return false;
      } else if (typeFilter === "question") {
        if (ev.category !== "question") return false;
      } else if (typeFilter === "manual_score") {
        if (ev.category !== "manual_score") return false;
      } else if (ev.type !== typeFilter) {
        return false;
      }
    }
    if (groupFilter && ev.group_id !== groupFilter) return false;
    if (q) {
      const hay = toEn([
        ev.group_id,
        ev.item_number,
        ev.item_label,
        ev.type_label,
        ev.note,
        eventDetailText(ev, classes),
      ].join(" ")).toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const sortKey = state.boughtSortKey || "id";
  const sortDir = state.boughtSortDir === "asc" ? 1 : -1;
  const sorted = [...filtered].sort((a, b) => {
    let cmp = 0;
    if (sortKey === "id" || sortKey === "item_number" || sortKey === "price" || sortKey === "cash_delta" || sortKey === "balance_after") {
      cmp = (Number(a[sortKey] || 0) - Number(b[sortKey] || 0)) * sortDir;
    } else if (sortKey === "group_id") {
      cmp = String(a.group_id || "").localeCompare(String(b.group_id || ""), undefined, { numeric: true, sensitivity: "base" }) * sortDir;
    } else if (sortKey === "type_label") {
      cmp = String(a.type_label || "").localeCompare(String(b.type_label || ""), "fa") * sortDir;
    } else if (sortKey === "detail") {
      cmp = eventDetailText(a, classes).localeCompare(eventDetailText(b, classes), "fa", { numeric: true }) * sortDir;
    }
    return cmp || (Number(b.id || 0) - Number(a.id || 0));
  });

  const limit = state.boughtLimit > 0 ? state.boughtLimit : sorted.length;
  const visible = sorted.slice(0, limit);

  if ($("#bought-summary")) {
    const photoBuys = filtered.filter((e) => e.category === "photo_buy").length;
    const questionEvs = filtered.filter((e) => e.category === "question").length;
    const manualEvs = filtered.filter((e) => e.category === "manual_score").length;
    const sells = filtered.filter((e) => e.type === "sell").length;
    $("#bought-summary").textContent =
      `نمایش ${toFa(visible.length)} از ${toFa(filtered.length)} اتفاق (کل: ${toFa(allEvents.length)}) · ` +
      `خرید عکس: ${toFa(photoBuys)} · سوال و نمره: ${toFa(questionEvs)} · امتیاز دستی: ${toFa(manualEvs)} · فروش عکس: ${toFa(sells)}`;
  }

  const thSort = (key, label) => {
    const isActive = sortKey === key;
    const ind = isActive ? (state.boughtSortDir === "asc" ? "▲" : "▼") : "⇅";
    return `<th class="sort-th${isActive ? " active" : ""}" data-sort-key="${key}">${label}<span class="sort-ind">${ind}</span></th>`;
  };

  $("#bought-table").innerHTML = `
    <thead><tr>
      ${thSort("item_number", "شماره / مورد")}
      <th>تصویر / نماد</th>
      ${thSort("type_label", "نوع اتفاق")}
      ${thSort("detail", "دسته / جزئیات")}
      ${thSort("price", "مبلغ / نمره")}
      ${thSort("balance_after", "موجودی بعد")}
      ${thSort("group_id", "تیم")}
      ${thSort("id", "زمان")}
    </tr></thead>
    <tbody>${visible.map((ev) => {
      const detail = eventDetailText(ev, classes);
      const amount = Math.round(Number(ev.price || 0) * 10) / 10;
      const isPositive = Number(ev.cash_delta || 0) > 0;
      const amountText = amount === 0 ? "۰" : `${isPositive ? "+" : "-"}${toFa(amount)}`;
      const amountClass = amount === 0 ? "" : (isPositive ? "delta-pos" : "delta-neg");
      return `<tr>
        <td><b>${escapeHtml(toFa(ev.item_label || `#${ev.item_number}`))}</b></td>
        <td>${eventMediaCell(ev)}</td>
        <td>${eventTypeBadge(ev)}</td>
        <td>${escapeHtml(detail)}</td>
        <td><span class="${amountClass}">${amountText}</span></td>
        <td>${toFa(Math.round(ev.balance_after || 0))}</td>
        <td><b>${escapeHtml(ev.group_id || "—")}</b></td>
        <td>${fmtLocal(ev.created_at)}</td>
      </tr>`;
    }).join("") || `<tr><td colspan="8">اتفاقی با این فیلتر پیدا نشد.</td></tr>`}</tbody>`;

  if ($("#bought-more-wrap")) {
    const hasMore = sorted.length > visible.length;
    $("#bought-more-wrap").hidden = !hasMore;
  }
}

async function loadTestset() {
  const set = state.testsetSet || "test";
  if (set === "both") {
    const [main, hard] = await Promise.all([
      api("/api/competition/test-photos?test_set=test"),
      api("/api/competition/test-photos?test_set=hard"),
    ]);
    state.testPhotos = [...(main.photos || []), ...(hard.photos || [])];
  } else {
    const testPhotos = await api(`/api/competition/test-photos?test_set=${set}`);
    state.testPhotos = testPhotos.photos || [];
  }
  renderTestset();
}

$("#testset-set").addEventListener("change", () => {
  state.testsetSet = $("#testset-set").value;
  loadTestset();
});

function renderTestset() {
  const el = $("#testset-grid");
  if (!el) return;
  el.innerHTML = (state.testPhotos || []).map((t) => {
    const hardBadge = (state.testsetSet === "both" && t.test_set === "hard") ? " · سخت" : "";
    return `<div class="album-item">
      <img src="/api/competition/test-photos/image?file=${encodeURIComponent(t.file)}&test_set=${t.test_set || state.testsetSet || "test"}" alt="" />
      <div class="testset-cap">${t.number != null ? `#${toFa(t.number)} · ` : ""}${t.class_index == null ? "بدون دسته" : "دسته " + toFa(t.class_index + 1)} · ${escapeHtml(t.name)}${hardBadge}</div>
    </div>`;
  }).join("") || `<p class="summary">عکس تستی نیست.</p>`;
}

async function loadBoughtTestPhotos() {
  const sel = $("#buy-test-group");
  const el = $("#bought-test-grid");
  if (!sel || !el || !sel.value) return;
  try {
    const data = await api(`/api/competition/groups/${encodeURIComponent(sel.value)}/test-photos`);
    const photos = data.photos || [];
    el.innerHTML = photos.map((t) => `<div class="album-item">
      <img src="/api/competition/test-photos/image?file=${encodeURIComponent(t.file)}&test_set=test" alt="" />
      <div class="testset-cap">${t.number != null ? `#${toFa(t.number)} · ` : ""}${t.class_index == null ? "بدون دسته" : "دسته " + toFa(t.class_index + 1)} · ${escapeHtml(t.name)}</div>
    </div>`).join("") || `<p class="summary">این گروه هنوز عکس تستی نخریده است.</p>`;
  } catch (ex) {
    el.innerHTML = `<p class="summary">${escapeHtml(ex.message)}</p>`;
  }
}

if ($("#buy-test-group")) {
  $("#buy-test-group").addEventListener("change", loadBoughtTestPhotos);
}

if ($("#buy-test-btn")) {
  $("#buy-test-btn").addEventListener("click", async () => {
    const err = $("#buy-test-error");
    err.hidden = true;
    $("#buy-test-msg").textContent = "";
    const body = new FormData();
    body.append("group_id", $("#buy-test-group").value);
    body.append("numbers", $("#buy-test-numbers").value);
    if ($("#buy-test-price").value) body.append("price", $("#buy-test-price").value);
    try {
      const data = await api("/api/competition/test-photos/buy", { method: "POST", body });
      $("#buy-test-msg").textContent =
        `${toFa(data.bought.length)} عکس تست خریداری شد · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
      $("#buy-test-numbers").value = "";
      await loadCompetition();
      await loadBoughtTestPhotos();
    } catch (ex) {
      err.hidden = false;
      err.textContent = ex.message;
    }
  });
}

function renderLedger(items) {
  const typeBadge = (t) => {
    if (t.type === "buy") return `<span class="badge free">خرید سفارشی</span>`;
    if (t.type === "buy_pool1") return `<span class="badge free">دسته ۱ (واقعی)</span>`;
    if (t.type === "buy_pool2") return `<span class="badge free">دسته ۲ (واقعی)</span>`;
    if (t.type === "buy_pool1_fake") return `<span class="badge sold">دسته ۱ (کفتار/فیک)</span>`;
    if (t.type === "buy_pool2_fake") return `<span class="badge sold">دسته ۲ (کفتار/فیک)</span>`;
    if (t.type === "buy_test") return `<span class="badge">خرید عکس تست</span>`;
    if (t.type === "buy_question") return `<span class="badge free">خرید سوال</span>`;
    if (t.type === "grade_question") return `<span class="badge free">نمره سوال</span>`;
    if (t.type === "sell_question") return `<span class="badge sold">فروش سوال</span>`;
    if (t.type === "manual_add") return `<span class="badge free">افزایش امتیاز دستی</span>`;
    if (t.type === "manual_sub") return `<span class="badge sold">کاهش امتیاز دستی</span>`;
    return `<span class="badge sold">فروش به بانک</span>`;
  };
  $("#ledger-table").innerHTML = `
    <thead><tr><th>گروه</th><th>شماره / جایگاه</th><th>نوع</th><th>قیمت</th><th>موجودی بعد</th><th>توضیحات</th><th>تاریخ</th></tr></thead>
    <tbody>${items.map((t) => `<tr>
      <td>${escapeHtml(t.group_id)}</td><td>${(t.type === "manual_add" || t.type === "manual_sub") ? "—" : toFa(t.photo_number)}</td>
      <td>${typeBadge(t)}</td><td>${toFa(Math.round(t.price))}</td>
      <td>${toFa(Math.round(t.balance_after))}</td>
      <td>${escapeHtml(t.note || "—")}</td>
      <td>${fmtLocal(t.created_at)}</td>
    </tr>`).join("") || `<tr><td colspan="7">هنوز خریدی ثبت نشده.</td></tr>`}</tbody>`;
}

async function showGroupDetail() {
  const id = $("#detail-group").value;
  if (!id) return;
  const g = await api(`/api/competition/groups/${encodeURIComponent(id)}`);
  $("#detail-summary").textContent =
    `${g.id} · موجودی ${toFa(Math.round(g.cash))} · ${toFa(g.holdings_count)} عکس · ارزش دارایی ${toFa(Math.round(g.holdings_value))} · ارزش خالص ${toFa(Math.round(g.net_worth))} · کل خرید ${toFa(Math.round(g.total_spent))}`;
  $("#detail-table").innerHTML = `
    <thead><tr><th>شماره عکس</th><th>تعداد</th><th>ارزش کل</th><th>دسته</th><th>فایل</th></tr></thead>
    <tbody>${g.holdings.map((h) => `<tr>
      <td>${toFa(h.number)}</td><td>${toFa(h.quantity)}</td><td>${toFa(Math.round(h.bought_price || 0))}</td>
      <td>${toFa(h.class_index + 1)}</td><td>${escapeHtml(h.filename)}</td>
    </tr>`).join("") || `<tr><td colspan="5">این گروه هنوز عکسی ندارد.</td></tr>`}</tbody>`;
}

// دسته عکس‌ها از روی شماره‌شان: ۱–۴۰ دسته ۱، ۴۱–۸۰ دسته ۲، ۸۱–۱۲۰ دسته ۳.
// اگر همه شماره‌های نوشته‌شده یک دسته باشند، همان دسته برمی‌گردد.
function numbersClass(text) {
  const nums = [];
  for (const part of String(text || "").split(",")) {
    const p = part.trim();
    if (!p) continue;
    const m = p.match(/^(\d+)\s*-\s*(\d+)$/);
    if (m) {
      const a = parseInt(m[1], 10), b = parseInt(m[2], 10);
      for (let n = Math.min(a, b); n <= Math.max(a, b); n++) nums.push(n);
    } else if (/^\d+$/.test(p)) {
      nums.push(parseInt(p, 10));
    } else {
      return null;
    }
  }
  if (!nums.length) return null;
  const cls = nums.map((n) => (n >= 1 && n <= 40 ? 0 : n >= 41 && n <= 80 ? 1 : n >= 81 && n <= 120 ? 2 : null));
  if (cls.includes(null)) return null;
  return cls.every((c) => c === cls[0]) ? cls[0] : null;
}

function syncBuyModeUI() {
  const mode = $("#buy-mode")?.value || "pool1";
  const isCustom = mode === "custom";
  if ($("#buy-random-fields")) $("#buy-random-fields").hidden = isCustom;
  if ($("#buy-custom-fields")) $("#buy-custom-fields").hidden = !isCustom;
  updatePoolInfoText();
}

function updatePoolInfoText() {
  const el = $("#buy-pool-info");
  const mode = $("#buy-mode")?.value || "pool1";
  if (!el || mode === "custom") return;
  const pool = state.poolStatus?.pools?.[mode];
  if (!pool) {
    el.textContent = "در حال بارگذاری وضعیت دسته...";
    return;
  }
  const count = Math.max(1, parseInt($("#buy-count")?.value || "1", 10) || 1);
  const override = $("#buy-random-price")?.value;
  const unitPrice = override ? Number(override) : Number(pool.price);
  const total = Math.round(unitPrice * count);
  el.textContent =
    `${pool.label} · باقیمانده برای این گروه: ${toFa(pool.remaining)} از ${toFa(pool.total_slots)} عکس` +
    ` · قیمت هر عکس: ${toFa(Math.round(unitPrice))} · مجموع ${toFa(count)} عکس: ${toFa(total)}`;
}

async function refreshBuyPoolInfo() {
  const gid = $("#buy-group")?.value;
  if (!gid) return;
  try {
    const data = await api(`/api/competition/pools?group_id=${encodeURIComponent(gid)}`);
    state.poolStatus = data;
    if ($("#buy-mode")) {
      const p1 = data.pools?.pool1?.price ?? 30;
      const p2 = data.pools?.pool2?.price ?? 40;
      const pc = data.custom_price ?? 60;
      const opts = $("#buy-mode").options;
      if (opts[0]) opts[0].textContent = `دسته ۱ — خرید تصادفی (۴۰ عکس · ۴۰٪ کفتار/فیک · قیمت ${toFa(Math.round(p1))})`;
      if (opts[1]) opts[1].textContent = `دسته ۲ — خرید تصادفی (۸۰ عکس · ۲۰٪ کفتار/فیک · قیمت ${toFa(Math.round(p2))})`;
      if (opts[2]) opts[2].textContent = `خرید سفارشی از بین ۱۲۰ عکس واقعی (۰٪ فیک · قیمت ${toFa(Math.round(pc))})`;
    }
    updatePoolInfoText();
  } catch (_) {}
}

async function doRandomPoolBuy() {
  const err = $("#buy-error");
  err.hidden = true;
  $("#buy-msg").textContent = "";
  if ($("#buy-draw-results")) $("#buy-draw-results").innerHTML = "";
  const mode = $("#buy-mode")?.value || "pool1";
  const count = Math.max(1, parseInt($("#buy-count")?.value || "1", 10) || 1);
  const body = new FormData();
  body.append("group_id", $("#buy-group").value);
  body.append("pool_id", mode);
  body.append("count", String(count));
  if ($("#buy-random-price")?.value) body.append("price", $("#buy-random-price").value);
  try {
    const data = await api("/api/competition/buy-random", { method: "POST", body });
    const classes = state.comp?.classes || ["روباه", "راکون", "پاندای قرمز"];
    const drawn = data.drawn || [];
    const itemsText = drawn.map((item) =>
      item.is_fake
        ? `کفتار/فیک (جایگاه ${toFa(item.slot)})`
        : `#${toFa(item.photo_number)} (${classes[item.class_index] || "نامشخص"})`
    ).join("، ");
    $("#buy-msg").textContent =
      `${data.pool_label} · عکس‌های آمده: ${itemsText} · ` +
      `(${toFa(data.real_count)} واقعی وارد آموزش، ${toFa(data.fake_count)} کفتار کنار گذاشته شد) · ` +
      `مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
    if ($("#buy-draw-results")) {
      $("#buy-draw-results").innerHTML = drawn.map((item) => {
        const cap = item.is_fake
          ? `جایگاه ${toFa(item.slot)} · کفتار (فیک — بدون آموزش ❌)`
          : `جایگاه ${toFa(item.slot)} · عکس #${toFa(item.photo_number)} (${escapeHtml(classes[item.class_index] || "")}) ✅`;
        return `<div class="album-item">
          <img src="${escapeHtml(item.image_url)}" alt="" />
          <div class="testset-cap">${cap}</div>
        </div>`;
      }).join("");
    }
    await loadCompetition();
    await showGroupDetail();
  } catch (ex) {
    err.hidden = false;
    err.textContent = ex.message;
  }
}

async function doBuyOrSell(kind) {
  const err = $("#buy-error");
  err.hidden = true;
  $("#buy-msg").textContent = "";
  if ($("#buy-draw-results")) $("#buy-draw-results").innerHTML = "";
  const body = new FormData();
  body.append("group_id", $("#buy-group").value);
  body.append("numbers", $("#buy-numbers").value);
  if (kind === "buy") {
    body.append("class_index", $("#buy-class").value);
    if ($("#buy-price").value) body.append("price", $("#buy-price").value);
  }
  try {
    const data = await api(kind === "buy" ? "/api/competition/buy" : "/api/competition/sell", { method: "POST", body });
    const classes = state.comp?.classes || ["روباه", "راکون", "پاندای قرمز"];
    if (kind === "buy") {
      const bought = data.bought || [];
      const itemsText = bought.map((p) => `#${toFa(p.number)} (${classes[p.class_index] || "نامشخص"})`).join("، ");
      $("#buy-msg").textContent =
        `${toFa(bought.length)} عکس سفارشی خریده شد: ${itemsText} · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
      if ($("#buy-draw-results")) {
        $("#buy-draw-results").innerHTML = bought.map((p) => `<div class="album-item">
          <img src="/api/competition/photos/${p.number}/image?v=${p.class_index}" alt="" />
          <div class="testset-cap">عکس #${toFa(p.number)} (${escapeHtml(classes[p.class_index] || "")}) ✅</div>
        </div>`).join("");
      }
    } else {
      const soldText = (data.sold || []).map((s) => `#${toFa(s.number)}`).join("، ");
      $("#buy-msg").textContent =
        `${toFa(data.sold.length)} عکس فروخته شد (${soldText}) · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
    }
    await loadCompetition();
    await showGroupDetail();
  } catch (ex) {
    err.hidden = false;
    err.textContent = ex.message;
  }
}

$("#save-settings").addEventListener("click", async () => {
  const body = new FormData();
  body.append("starting_capital", $("#set-capital").value);
  if ($("#set-pool1-price")) body.append("pool1_price", $("#set-pool1-price").value);
  if ($("#set-pool2-price")) body.append("pool2_price", $("#set-pool2-price").value);
  body.append("custom_photo_price", $("#set-price").value);
  body.append("default_photo_price", $("#set-price").value);
  if ($("#set-test-price")) body.append("test_photo_price", $("#set-test-price").value);
  body.append("sellback_rate", $("#set-sellback").value);
  if ($("#set-question-price")) body.append("question_price", $("#set-question-price").value);
  if ($("#set-max-questions")) body.append("max_active_questions", $("#set-max-questions").value);
  if ($("#set-test-reward")) body.append("test_reward_per_photo", $("#set-test-reward").value);
  if ($("#set-show-per-class")) body.append("show_per_class_correct", $("#set-show-per-class").checked ? "1" : "0");
  if ($("#set-show-per-class-photos")) body.append("show_per_class_photos", $("#set-show-per-class-photos").checked ? "1" : "0");
  try {
    await api("/api/competition/settings", { method: "POST", body });
    await loadCompetition();
    alert("تنظیمات ذخیره شد.");
  } catch (ex) { alert(ex.message); }
});
$("#rescan-btn").addEventListener("click", async () => { await api("/api/competition/rescan", { method: "POST" }); await loadCompetition(); });
if ($("#buy-mode")) $("#buy-mode").addEventListener("change", syncBuyModeUI);
if ($("#buy-group")) $("#buy-group").addEventListener("change", refreshBuyPoolInfo);
if ($("#buy-count")) $("#buy-count").addEventListener("input", updatePoolInfoText);
if ($("#buy-random-price")) $("#buy-random-price").addEventListener("input", updatePoolInfoText);
if ($("#buy-random-btn")) $("#buy-random-btn").addEventListener("click", doRandomPoolBuy);
$("#buy-btn").addEventListener("click", () => doBuyOrSell("buy"));
$("#sell-btn").addEventListener("click", () => doBuyOrSell("sell"));
$("#buy-numbers").addEventListener("input", (e) => {
  const c = numbersClass(e.target.value);
  if (c !== null) $("#buy-class").value = String(c);
});
async function deleteGroup(id) {
  if (!id) return false;
  if (!confirm(`تیم «${id}» حذف شود؟ این کار برگشت‌ناپذیر است. تیمی که عکس دارد اول باید عکس‌هایش را به بانک پس بدهد.`)) return false;
  try {
    await api(`/api/competition/groups/${encodeURIComponent(id)}`, { method: "DELETE" });
    if ($("#detail-group").value === id) {
      $("#detail-summary").textContent = `تیم ${id} حذف شد.`;
      $("#detail-table").innerHTML = "";
    }
    await loadCompetition();
    return true;
  } catch (ex) {
    alert(ex.message);
    return false;
  }
}

$("#detail-btn").addEventListener("click", showGroupDetail);
$("#delete-group-btn").addEventListener("click", () => deleteGroup($("#detail-group").value));
$("#leader-table").addEventListener("click", (e) => {
  const msBtn = e.target.closest("[data-ms-group]");
  if (msBtn) {
    const gid = msBtn.dataset.msGroup;
    activateTab("manual-score");
    if ($("#ms-group")) {
      $("#ms-group").value = gid;
      if ($("#ms-error")) $("#ms-error").hidden = true;
      if ($("#ms-msg")) $("#ms-msg").textContent = "";
      updateManualScoreTeamStatus();
      loadManualScores();
    }
    if ($("#ms-amount")) $("#ms-amount").focus();
    return;
  }
  const btn = e.target.closest("[data-del-group]");
  if (!btn) return;
  deleteGroup(btn.dataset.delGroup);
});
$("#photo-search").addEventListener("input", (e) => { state.photoSearch = e.target.value; renderPhotos(); });
if ($("#photo-class-filter")) $("#photo-class-filter").addEventListener("change", renderPhotos);
if ($("#photo-view-mode")) $("#photo-view-mode").addEventListener("change", renderPhotos);
$("#leader-search").addEventListener("input", (e) => { state.leaderSearch = e.target.value; renderLeaderboard(); });
$("#bought-search").addEventListener("input", (e) => {
  state.boughtSearch = e.target.value;
  state.boughtLimit = 250;
  renderBoughtPhotos();
});
if ($("#bought-type-filter")) {
  $("#bought-type-filter").addEventListener("change", (e) => {
    state.boughtTypeFilter = e.target.value;
    state.boughtLimit = 250;
    renderBoughtPhotos();
  });
}
if ($("#bought-group-filter")) {
  $("#bought-group-filter").addEventListener("change", (e) => {
    state.boughtGroupFilter = e.target.value;
    state.boughtLimit = 250;
    renderBoughtPhotos();
  });
}
if ($("#bought-sort")) {
  $("#bought-sort").addEventListener("change", (e) => {
    const [key, dir] = String(e.target.value || "id:desc").split(":");
    state.boughtSortKey = key || "id";
    state.boughtSortDir = dir === "asc" ? "asc" : "desc";
    renderBoughtPhotos();
  });
}
if ($("#bought-table")) {
  $("#bought-table").addEventListener("click", (e) => {
    const th = e.target.closest("th[data-sort-key]");
    if (!th) return;
    const key = th.dataset.sortKey;
    if (state.boughtSortKey === key) {
      state.boughtSortDir = state.boughtSortDir === "asc" ? "desc" : "asc";
    } else {
      state.boughtSortKey = key;
      state.boughtSortDir = (key === "group_id" || key === "type_label" || key === "detail" || key === "item_number") ? "asc" : "desc";
    }
    const sortSel = $("#bought-sort");
    const val = `${state.boughtSortKey}:${state.boughtSortDir}`;
    if (sortSel && Array.from(sortSel.options).some((o) => o.value === val)) {
      sortSel.value = val;
    }
    renderBoughtPhotos();
  });
}
if ($("#bought-show-more")) {
  $("#bought-show-more").addEventListener("click", () => {
    state.boughtLimit = (state.boughtLimit || 250) + 250;
    renderBoughtPhotos();
  });
}
if ($("#bought-show-all")) {
  $("#bought-show-all").addEventListener("click", () => {
    state.boughtLimit = 0;
    renderBoughtPhotos();
  });
}
$("#create-team-btn").addEventListener("click", async () => {
  const err = $("#new-team-error");
  err.hidden = true;
  $("#new-team-msg").textContent = "";
  const id = $("#new-team-id").value.trim();
  if (!id) { err.hidden = false; err.textContent = "شناسه تیم را بنویس."; return; }
  const body = new FormData();
  body.append("group_id", id);
  const name = $("#new-team-name").value.trim();
  if (name) body.append("name", name);
  const capital = $("#new-team-capital").value;
  if (capital) body.append("capital", capital);
  try {
    await api("/api/competition/groups", { method: "POST", body });
    $("#new-team-msg").textContent = `تیم ${id} ساخته شد.`;
    $("#new-team-id").value = ""; $("#new-team-name").value = ""; $("#new-team-capital").value = "";
    await loadCompetition();
  } catch (ex) { err.hidden = false; err.textContent = ex.message; }
});
$("#train-group-btn").addEventListener("click", async () => {
  const id = $("#test-group").value;
  if (!id) { alert("برای آموزش مدل گروه، اول یک گروه انتخاب کن."); return; }
  const body = new FormData(); body.append("epochs", "12"); body.append("batch_size", "8");
  try { await api(`/api/competition/train/${encodeURIComponent(id)}`, { method: "POST", body }); $("#comp-test-summary").textContent = "آموزش مدل گروه شروع شد؛ چند دقیقه صبر کن و بعد تست را بزن."; }
  catch (ex) { alert(ex.message); }
});
$("#test-folder-btn").addEventListener("click", async () => {
  const body = new FormData();
  if ($("#test-group").value) body.append("group_id", $("#test-group").value);
  body.append("test_set", state.testsetSet || "test");
  try {
    const data = await api("/api/competition/test-folder", { method: "POST", body });
    const acc = data.accuracy == null ? "" : ` · دقت ${toFa(Math.round(data.accuracy * 100))}٪ روی ${toFa(data.scored)} عکس دارای برچسب واقعی`;
    $("#comp-test-summary").textContent = `${data.model} · ${toFa(data.results.length)} عکس تست${acc}`;
    $("#comp-test-results").innerHTML = data.results.map((item) => `<article class="result">
      <img src="${item.thumb || ""}" alt="" />
      <div class="meta"><b>${escapeHtml(item.label)} · ${toFa(Math.round(item.confidence * 100))}٪</b>
      <div>عکس ${item.number == null ? "؟" : toFa(item.number)} · ${escapeHtml(item.file || "")}</div></div>
    </article>`).join("");
    await loadCompetition();
  } catch (ex) { alert(ex.message); }
});

// ---------------- اجرای تست یک تیم ----------------
// clearResults فقط موقع عوض کردن تیم یا شروع اجرای تازه؛
// موقع رفرش کلی صفحه (loadCompetition) نتیجه‌ها پاک نمی‌شوند.
async function showRunDataset(clearResults = true) {
  const id = $("#run-group").value;
  if (!id) return;
  if (clearResults) {
    $("#run-results").innerHTML = "";
    $("#run-photos-summary").textContent = "عکس‌های تست";
  }
  try {
    const d = await api(`/api/competition/groups/${encodeURIComponent(id)}/dataset`);
    $("#run-dataset").textContent =
      `${id} · ${d.classes.map((c) => `${escapeHtml(c.name)}: ${toFa(c.count)} عکس`).join(" · ")} · مجموع ${toFa(d.total)} عکس — ${d.message}`;
  } catch (ex) {
    $("#run-dataset").textContent = ex.message;
  }
  renderRunHistory();
  if (!state.activeSingleRun) {
    try {
      const st = await api(`/api/competition/train/${encodeURIComponent(id)}/status`);
      if (st && st.running) {
        monitorGroupRun(id, { runTestAfter: false });
      } else {
        $("#run-btn").disabled = false;
        $("#run-cancel-btn").disabled = true;
      }
    } catch (_) {}
  }
}

// کارت نتیجه یک عکس تست — هم برای اجرای تازه، هم برای دیدن اجرای قبلی از جدول
function resultCard(item, classes) {
  const predIndex = item.index ?? item.predicted_index;
  const photoNum = item.number ?? item.photo_number;
  const ok = item.truth != null && predIndex === item.truth;
  const truth = item.truth == null ? "؟" : escapeHtml((classes || [])[item.truth] || ("دسته " + (item.truth + 1)));
  const set = item.test_set || "test";
  const thumb = item.thumb || `/api/competition/test-photos/image?file=${encodeURIComponent(item.file || "")}&test_set=${set}`;
  return `<article class="result">
      <img src="${thumb}" alt="" />
      <div class="meta"><b>${escapeHtml(item.label)} · ${toFa(Math.round((item.confidence || 0) * 100))}٪</b>
      <div>عکس ${photoNum == null ? "؟" : toFa(photoNum)} · برچسب واقعی: ${truth} ${item.truth != null ? (ok ? "✅" : "❌") : ""}</div></div>
    </article>`;
}

function parseRunArch(modelLabel) {
  const m = String(modelLabel || "").match(/\(([^)]+)\)\s*$/);
  return m ? m[1] : "SmallCNN";
}

function testSetLabel(s) {
  return s === "hard" ? "تست سخت" : s === "both" ? "معمولی + سخت" : "معمولی";
}

async function renderRunHistory() {
  const id = $("#run-group").value;
  const data = await api("/api/competition/test-runs");
  const items = (data.items || []).filter((r) => !id || r.group_id === id);
  $("#run-history").innerHTML = `
    <thead><tr><th>تاریخ</th><th>مدل</th><th>معماری</th><th>مجموعه</th><th>دقت</th><th>درست / دارای برچسب</th><th>دور آموزش</th><th></th></tr></thead>
    <tbody>${items.map((r) => `<tr>
      <td>${fmtLocal(r.created_at)}</td>
      <td>${escapeHtml(r.model || "")}</td>
      <td>${escapeHtml(parseRunArch(r.model))}</td>
      <td>${testSetLabel(r.test_set)}</td>
      <td>${r.accuracy == null ? "—" : toFa(Math.round(r.accuracy * 100)) + "٪"}</td>
      <td>${toFa(r.correct || 0)} / ${toFa(r.scored || 0)}</td>
      <td>${r.epochs == null ? "—" : toFa(r.epochs)}</td>
      <td><button class="mini" type="button" data-run-id="${r.id}">عکس‌ها</button></td>
    </tr>`).join("") || `<tr><td colspan="8">هنوز تستی برای این تیم ثبت نشده.</td></tr>`}</tbody>`;
}

// دیدن عکس‌های یک اجرای قبلی از جدول
$("#run-history").addEventListener("click", async (e) => {
  const btn = e.target.closest("[data-run-id]");
  if (!btn) return;
  btn.disabled = true;
  try {
    const data = await api(`/api/competition/test-runs/${btn.dataset.runId}/items`);
    const items = data.items || [];
    $("#run-photos-summary").textContent = `عکس‌های تست (${toFa(items.length)} عکس)`;
    $("#run-results").innerHTML = items.map((item) => resultCard(item, data.classes || [])).join("")
      || `<p class="summary">عکسی برای این اجرا ذخیره نشده.</p>`;
    $("#run-photos-details").open = true;
    $("#run-photos-details").scrollIntoView({ behavior: "smooth", block: "nearest" });
  } catch (ex) { alert(ex.message); }
  finally { btn.disabled = false; }
});

$("#run-epochs").addEventListener("input", (e) => { $("#run-epochs-val").textContent = toFa(e.target.value); });
$("#run-group").addEventListener("change", () => showRunDataset(true));

async function monitorGroupRun(id, opts = {}) {
  if (state.activeSingleRun) return;
  const runTestAfter = opts.runTestAfter !== false;
  const btn = $("#run-btn");
  const cancelBtn = $("#run-cancel-btn");
  const runCtx = { groupId: id, cancelledByUser: false, abortController: null };
  state.activeSingleRun = runCtx;
  btn.disabled = true;
  cancelBtn.disabled = false;
  const setProgress = (pct, msg) => {
    $("#run-progress").style.width = `${Math.max(0, Math.min(100, pct))}%`;
    $("#run-log").textContent = msg;
  };
  try {
    let st = await api(`/api/competition/train/${encodeURIComponent(id)}/status`);
    for (let i = 0; i < 600; i++) {
      const pct = st.total ? (st.epoch / st.total) * 90 : 10;
      setProgress(pct, st.cancel ? (st.message || "در حال لغو آموزش...") : `در حال آموزش مدل ${id}... ${st.message}`);
      if (!st.running) break;
      await new Promise((r) => setTimeout(r, 1200));
      st = await api(`/api/competition/train/${encodeURIComponent(id)}/status`);
    }
    if ((st && st.cancelled) || runCtx.cancelledByUser) {
      setProgress(0, st?.message || "آموزش توسط کاربر لغو شد.");
      return;
    }
    if (!st || st.error) throw new Error(st?.error || "آموزش تمام نشد.");
    if (!st.done) throw new Error("آموزش در زمان مورد انتظار تمام نشد؛ دوباره تلاش کن.");
    if (!runTestAfter) {
      setProgress(100, st.message || "آموزش تمام شد.");
      return;
    }
    setProgress(92, "آموزش تمام شد؛ در حال اجرای تست‌ها...");
    const tBody = new FormData();
    tBody.append("group_id", id);
    tBody.append("epochs", opts.epochs || $("#run-epochs").value);
    tBody.append("test_set", opts.testSet || $("#run-testset").value);
    runCtx.abortController = new AbortController();
    const data = await api("/api/competition/test-folder", {
      method: "POST",
      body: tBody,
      signal: runCtx.abortController.signal,
    });
    setProgress(100, "تمام شد.");
    const acc = data.accuracy == null ? "" : ` · دقت ${toFa(Math.round(data.accuracy * 100))}٪ روی ${toFa(data.scored)} عکس دارای برچسب واقعی (${toFa(data.correct)} درست)`;
    $("#run-summary").textContent = `${data.model} · ${toFa(data.results.length)} عکس تست${acc}`;
    $("#run-photos-summary").textContent = `عکس‌های تست (${toFa(data.results.length)} عکس)`;
    $("#run-results").innerHTML = data.results.map((item) => resultCard(item, data.classes)).join("");
    $("#run-photos-details").open = true;
    state.activeSingleRun = null;
    await loadCompetition();
    renderRunHistory();
  } catch (ex) {
    if (ex.name === "AbortError" || runCtx.cancelledByUser) {
      setProgress(0, "اجرا توسط کاربر لغو شد.");
      return;
    }
    setProgress(0, ex.message);
    alert(ex.message);
  } finally {
    state.activeSingleRun = null;
    btn.disabled = false;
    cancelBtn.disabled = true;
  }
}

$("#run-cancel-btn").addEventListener("click", async () => {
  const ctx = state.activeSingleRun;
  const id = ctx?.groupId || $("#run-group").value;
  if (!id) return;
  const cancelBtn = $("#run-cancel-btn");
  cancelBtn.disabled = true;
  if (ctx) {
    ctx.cancelledByUser = true;
    if (ctx.abortController) ctx.abortController.abort();
  }
  try {
    const st = await api(`/api/competition/train/${encodeURIComponent(id)}/cancel`, { method: "POST" });
    $("#run-log").textContent = st.message || "در حال لغو آموزش...";
  } catch (ex) {
    cancelBtn.disabled = false;
    alert(ex.message);
  }
});

$("#run-btn").addEventListener("click", async () => {
  const id = $("#run-group").value;
  if (!id) { alert("اول یک تیم انتخاب کن."); return; }
  if (state.activeSingleRun) return;
  $("#run-results").innerHTML = "";
  $("#run-photos-summary").textContent = "عکس‌های تست";
  $("#run-summary").textContent = "";
  $("#run-progress").style.width = "5%";
  $("#run-log").textContent = `در حال شروع آموزش مدل ${id}...`;
  try {
    const body = new FormData();
    body.append("epochs", $("#run-epochs").value);
    body.append("batch_size", "8");
    body.append("arch", $("#run-arch").value);
    await api(`/api/competition/train/${encodeURIComponent(id)}`, { method: "POST", body });
    await monitorGroupRun(id, {
      runTestAfter: true,
      epochs: $("#run-epochs").value,
      testSet: $("#run-testset").value,
    });
  } catch (ex) {
    $("#run-progress").style.width = "0%";
    $("#run-log").textContent = ex.message;
    alert(ex.message);
  }
});

function fmtScore(val) {
  const num = Math.round(Number(val || 0) * 100) / 100;
  return toFa(num);
}

function getAllRewardPerPhoto() {
  const input = $("#all-reward-per-photo");
  if (!input) return null;
  const raw = toEn(input.value).trim();
  if (raw === "") return null;
  const num = Number(raw);
  if (!Number.isFinite(num) || num < 0) return null;
  return num;
}

function computeAllRunScoring(rows) {
  const list = rows || [];
  const validRows = list.filter((r) => Number(r.scored || 0) > 0 && r.correct != null);
  const minCorrect = validRows.length
    ? Math.min(...validRows.map((r) => Number(r.correct || 0)))
    : null;
  const reward = getAllRewardPerPhoto();
  const groupMap = new Map((state.compGroups || []).map((g) => [g.id, g]));
  let totalPending = 0;
  let pendingCount = 0;

  const computed = list.map((r) => {
    const scored = Number(r.scored || 0);
    const hasScore = scored > 0 && r.correct != null && minCorrect != null;
    const extra = hasScore ? Math.max(0, Number(r.correct) - minCorrect) : null;
    const earned = hasScore && reward != null ? Math.round(extra * reward * 100) / 100 : null;
    const alreadyAwarded = r.awarded_score != null;
    if (hasScore && !alreadyAwarded) {
      pendingCount += 1;
      if (earned != null) totalPending += earned;
    }
    const g = groupMap.get(r.group_id);
    const cashBefore = g ? Number(g.cash || 0) : null;
    const cashAfter = cashBefore != null && earned != null ? cashBefore + earned : null;
    return {
      row: r,
      hasScore,
      extra,
      earned,
      alreadyAwarded,
      cashBefore,
      cashAfter,
    };
  });

  return {
    minCorrect,
    reward,
    validCount: validRows.length,
    pendingCount,
    totalPending: Math.round(totalPending * 100) / 100,
    computed,
  };
}

// ---------------- تست همه تیم‌ها و نمودار ----------------
function renderAllChart(rows, metaText = "") {
  const el = $("#all-chart");
  const meta = $("#all-chart-meta");
  if (!el) return;
  if (meta) meta.textContent = metaText;
  if (!rows || !rows.length) {
    el.innerHTML = `<p class="summary">هنوز نتیجهٔ تستی برای رسم نمودار ثبت نشده است.</p>`;
    return;
  }

  const barW = 46;
  const gap = 16;
  const padL = 44;
  const padR = 20;
  const padT = 28;
  const padB = 64;
  const plotH = 220;
  const width = Math.max(520, padL + padR + rows.length * (barW + gap));
  const height = padT + plotH + padB;

  const grid = [0, 25, 50, 75, 100].map((pct) => {
    const y = padT + plotH - (pct / 100) * plotH;
    return `<line x1="${padL}" y1="${y}" x2="${width - padR}" y2="${y}" stroke="var(--border)" stroke-dasharray="${pct === 0 ? "0" : "4 4"}" />
      <text x="${padL - 8}" y="${y + 4}" text-anchor="end" font-size="11" fill="var(--dim)">${toFa(pct)}٪</text>`;
  }).join("");

  const classes = state.comp?.classes || ["دسته ۱", "دسته ۲", "دسته ۳"];
  const showPerClass = Boolean(state.comp?.settings?.show_per_class_correct);
  const bars = rows.map((r, idx) => {
    const pct = r.accuracy == null ? 0 : Math.round(r.accuracy * 1000) / 10;
    const h = Math.max(2, (pct / 100) * plotH);
    const x = padL + idx * (barW + gap) + gap / 2;
    const y = padT + plotH - h;
    const color = pct >= 75 ? "var(--accent)" : pct >= 50 ? "var(--amber)" : "var(--red)";
    const photosLabel = r.photos_total == null ? "" : `${toFa(r.photos_total)} عکس`;
    const cpcTip = showPerClass && Array.isArray(r.correct_per_class)
      ? " | درست هر دسته: " + r.correct_per_class.map((c, i) => {
          const name = classes[i] || `دسته ${i + 1}`;
          const tot = Array.isArray(r.scored_per_class) && r.scored_per_class[i] != null ? `/${r.scored_per_class[i]}` : "";
          return `${name}: ${c}${tot}`;
        }).join("، ")
      : "";
    const tip = `${r.group_id} | دقت: ${pct}% (${r.correct ?? "?"}/${r.scored ?? "?"}) | عکس‌ها: ${r.photos_total ?? "?"}${cpcTip}`;
    return `<g class="chart-bar">
      <title>${escapeHtml(tip)}</title>
      <rect x="${x}" y="${y}" width="${barW}" height="${h}" rx="6" fill="${color}" />
      <text x="${x + barW / 2}" y="${y - 6}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--text)">${toFa(Math.round(pct))}٪</text>
      <text x="${x + barW / 2}" y="${padT + plotH + 16}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--text)">${escapeHtml(r.group_id)}</text>
      <text x="${x + barW / 2}" y="${padT + plotH + 32}" text-anchor="middle" font-size="10" fill="var(--dim)">${photosLabel}</text>
    </g>`;
  }).join("");

  el.innerHTML = `<svg class="chart-svg" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="نمودار دقت تست تیم‌ها">${grid}${bars}</svg>`;
}

function renderAllScorePreviewTable() {
  const tbl = $("#all-score-table");
  if (!tbl) return;
  const scoring = computeAllRunScoring(state.allRunRows);
  const { minCorrect, reward, computed, pendingCount } = scoring;

  tbl.innerHTML = `
    <thead><tr>
      <th>انتخاب</th>
      <th>تیم</th>
      <th>درست تست</th>
      <th>کف (حداقل)</th>
      <th>درست اضافه</th>
      <th>امتیاز گرفته شده (بلوط)</th>
      <th>موجودی فعلی</th>
      <th>موجودی جدید</th>
      <th>وضعیت</th>
    </tr></thead>
    <tbody>${computed.map((item) => {
      const r = item.row;
      const disabled = !item.hasScore || item.alreadyAwarded || state.allRunInProgress;
      const checked = item.hasScore && !item.alreadyAwarded ? "checked" : "";
      const statusBadge = !item.hasScore
        ? `<span class="badge">بدون تست معتبر</span>`
        : item.alreadyAwarded
          ? `<span class="badge free">ثبت‌شده (+${fmtScore(r.awarded_score)})</span>`
          : `<span class="badge info">آماده ثبت</span>`;
      const earnedText = item.earned == null
        ? "—"
        : item.earned > 0
          ? `<span class="delta-pos">+${fmtScore(item.earned)}</span>`
          : fmtScore(0);
      return `<tr>
        <td><input type="checkbox" class="all-score-chk" data-group="${escapeHtml(r.group_id)}" ${checked} ${disabled ? "disabled" : ""} /></td>
        <td><b>${escapeHtml(r.group_id)}</b></td>
        <td>${item.hasScore ? `${toFa(r.correct)} / ${toFa(r.scored)}` : "—"}</td>
        <td>${minCorrect == null ? "—" : toFa(minCorrect)}</td>
        <td>${item.extra == null ? "—" : (item.extra > 0 ? `+${toFa(item.extra)}` : toFa(0))}</td>
        <td><b>${earnedText}</b></td>
        <td>${item.cashBefore == null ? "—" : fmtScore(item.cashBefore)}</td>
        <td>${item.cashAfter == null ? "—" : `<b>${fmtScore(item.cashAfter)}</b>`}</td>
        <td>${statusBadge}</td>
      </tr>`;
    }).join("") || `<tr><td colspan="9">هنوز نتیجه‌ای برای محاسبه امتیاز وجود ندارد.</td></tr>`}</tbody>`;

  const confirmBtn = $("#all-confirm-award-btn");
  if (confirmBtn) {
    confirmBtn.disabled = state.allRunInProgress || pendingCount === 0 || reward == null;
  }
}

function renderAllTable(rows) {
  state.allRunRows = rows || [];
  const tbl = $("#all-table");
  if (!tbl) return;
  const classes = state.comp?.classes || ["دسته ۱", "دسته ۲", "دسته ۳"];
  const showPerClass = Boolean(state.comp?.settings?.show_per_class_correct);
  const showPerClassPhotos = Boolean(state.comp?.settings?.show_per_class_photos);
  const perClassPhotoHeader = showPerClassPhotos ? `<th>عکس هر دسته</th>` : "";
  const clsHeaders = showPerClass
    ? classes.map((c, i) => `<th>درست ${escapeHtml(c || `دسته ${i + 1}`)}</th>`).join("")
    : "";
  const colSpan = 7 + (showPerClassPhotos ? 1 : 0) + (showPerClass ? classes.length : 0);
  const scoring = computeAllRunScoring(state.allRunRows);

  if ($("#all-floor-info")) {
    if (scoring.minCorrect == null) {
      $("#all-floor-info").textContent = "هنوز نتیجهٔ تستی برای محاسبه امتیاز وجود ندارد.";
    } else {
      const rewardTxt = scoring.reward == null
        ? " · مقدار پاداش را وارد کن"
        : ` · مجموع قابل ثبت: ${fmtScore(scoring.totalPending)} بلوط`;
      $("#all-floor-info").textContent =
        `کف (کمترین درست بین ${toFa(scoring.validCount)} تیم): ${toFa(scoring.minCorrect)} عکس${rewardTxt}`;
    }
  }

  const awardBtn = $("#all-award-btn");
  if (awardBtn) {
    awardBtn.disabled = state.allRunInProgress || scoring.validCount === 0;
  }
  const previewBtn = $("#all-preview-score-btn");
  if (previewBtn) {
    previewBtn.disabled = scoring.validCount === 0;
  }

  tbl.innerHTML = `
    <thead><tr><th>تیم</th><th>تعداد عکس</th>${perClassPhotoHeader}<th>مدل</th><th>دقت آموزش</th>${clsHeaders}<th>درست / کل تست</th><th>دقت تست</th><th>امتیاز گرفته شده</th></tr></thead>
    <tbody>${scoring.computed.map((item) => {
      const r = item.row;
      const pct = r.accuracy == null ? "—" : `${toFa(Math.round(r.accuracy * 1000) / 10)}٪`;
      const perCls = Array.isArray(r.per_class) ? r.per_class.map((c) => toFa(c)).join(" / ") : "—";
      const perClassPhotoCell = showPerClassPhotos ? `<td>${perCls}</td>` : "";
      const trainAcc = r.train_acc == null ? "—" : `${toFa(Math.round(r.train_acc * 100))}٪`;
      const score = r.scored ? `${toFa(r.correct || 0)} / ${toFa(r.scored)}` : "—";
      const cpc = Array.isArray(r.correct_per_class) ? r.correct_per_class : null;
      const spc = Array.isArray(r.scored_per_class) ? r.scored_per_class : null;
      const clsCells = showPerClass
        ? classes.map((_, i) => {
            if (!cpc || cpc[i] == null) return `<td>—</td>`;
            const cVal = toFa(cpc[i]);
            const sVal = spc && spc[i] ? ` / ${toFa(spc[i])}` : "";
            return `<td>${cVal}${sVal}</td>`;
          }).join("")
        : "";
      let earnedCell = "—";
      if (item.earned != null) {
        const extraHint = item.extra > 0 ? ` <span class="summary" style="font-size:12px">(+${toFa(item.extra)})</span>` : "";
        const valHtml = item.earned > 0
          ? `<b class="delta-pos">+${fmtScore(item.earned)}</b>${extraHint}`
          : `<b>${fmtScore(0)}</b>`;
        const awardedBadge = item.alreadyAwarded
          ? ` <span class="badge free">ثبت‌شده (${fmtScore(r.awarded_score)})</span>`
          : "";
        earnedCell = `${valHtml}${awardedBadge}`;
      } else if (item.alreadyAwarded) {
        earnedCell = `<span class="badge free">ثبت‌شده (${fmtScore(r.awarded_score)})</span>`;
      }
      return `<tr>
        <td><b>${escapeHtml(r.group_id)}</b></td>
        <td>${r.photos_total == null ? "—" : toFa(r.photos_total)}</td>
        ${perClassPhotoCell}
        <td>${escapeHtml(r.arch_label || r.arch || "—")}</td>
        <td>${trainAcc}</td>
        ${clsCells}
        <td>${score}</td>
        <td><b>${pct}</b></td>
        <td>${earnedCell}</td>
      </tr>`;
    }).join("") || `<tr><td colspan="${colSpan}">هنوز تستی برای نمایش وجود ندارد.</td></tr>`}</tbody>`;

  renderAllScorePreviewTable();
}

async function loadAllRunChart() {
  try {
    const st = await api("/api/competition/run-all/status");
    if (st && st.running) {
      state.allRunInProgress = true;
      const pct = st.total ? (st.completed / st.total) * 100 : 5;
      $("#all-progress").style.width = `${Math.max(0, Math.min(100, pct))}%`;
      $("#all-log").textContent = st.message || "";
      if ((st.results || []).length) {
        renderAllChart(st.results, `${toFa(st.completed)} از ${toFa(st.total)} تیم`);
        renderAllTable(st.results);
      }
      monitorRunAll();
      return;
    }
    state.allRunInProgress = false;
    if (st && (st.results || []).length) {
      renderAllChart(st.results, `${toFa(st.results.length)} تیم تست‌شده (${escapeHtml(st.arch || "")})`);
      renderAllTable(st.results);
      if (st.message) $("#all-log").textContent = st.message;
      $("#run-all-btn").disabled = false;
      $("#run-all-cancel-btn").disabled = true;
      return;
    }
  } catch (_) {}
  state.allRunInProgress = false;
  const fallback = (state.compGroups || [])
    .filter((g) => g.best_accuracy != null)
    .map((g) => {
      const perClass = [0, 0, 0];
      for (const h of g.holdings || []) {
        if (h.class_index >= 0 && h.class_index < 3) {
          perClass[h.class_index] += Number(h.quantity || 0);
        }
      }
      return {
        run_id: g.best_run_id,
        group_id: g.id,
        photos_total: g.holdings_count,
        per_class: perClass,
        correct: g.best_correct,
        scored: g.best_scored,
        correct_per_class: g.best_correct_per_class,
        scored_per_class: g.best_scored_per_class,
        accuracy: g.best_accuracy,
        awarded_score: g.best_awarded_score,
        arch_label: "آخرین تست ثبت‌شده",
      };
    });
  renderAllChart(fallback, fallback.length ? `${toFa(fallback.length)} تیم دارای سابقهٔ تست` : "");
  renderAllTable(fallback);
}

$("#all-epochs").addEventListener("input", (e) => { $("#all-epochs-val").textContent = toFa(e.target.value); });

async function submitAwardTestScores() {
  const err = $("#all-award-error");
  const msg = $("#all-award-msg");
  if (err) err.hidden = true;
  if (msg) msg.textContent = "";

  if (state.allRunInProgress) {
    if (err) {
      err.hidden = false;
      err.textContent = "تست همه تیم‌ها هنوز در حال اجراست؛ پس از پایان امتیاز را ثبت کن.";
    }
    return;
  }

  const reward = getAllRewardPerPhoto();
  if (reward == null) {
    if (err) {
      err.hidden = false;
      err.textContent = "مقدار پاداش معتبر (۰ یا بیشتر) به ازای هر عکس درست بیشتر وارد کن.";
    }
    $("#all-reward-per-photo")?.focus();
    return;
  }

  const scoring = computeAllRunScoring(state.allRunRows);
  const chkMap = new Map();
  document.querySelectorAll("#all-score-table .all-score-chk").forEach((chk) => {
    chkMap.set(chk.dataset.group, chk.checked);
  });

  const payloadItems = [];
  let selectedCount = 0;
  let selectedTotal = 0;
  for (const item of scoring.computed) {
    if (!item.hasScore) continue;
    const r = item.row;
    const isChecked = chkMap.has(r.group_id) ? chkMap.get(r.group_id) : !item.alreadyAwarded;
    const include = Boolean(isChecked) && !item.alreadyAwarded;
    if (include) {
      selectedCount += 1;
      selectedTotal += Number(item.earned || 0);
    }
    payloadItems.push({
      group_id: r.group_id,
      run_id: r.run_id ?? null,
      correct: Number(r.correct || 0),
      scored: Number(r.scored || 0),
      include,
    });
  }

  if (selectedCount === 0) {
    if (err) {
      err.hidden = false;
      err.textContent = "هیچ تیمی برای ثبت امتیاز انتخاب نشده (یا امتیاز همه تیم‌های این دور قبلاً ثبت شده است).";
    }
    return;
  }

  selectedTotal = Math.round(selectedTotal * 100) / 100;
  const ok = confirm(
    `آیا مطمئن هستید امتیاز تست برای ${toFa(selectedCount)} تیم (کف ${toFa(scoring.minCorrect)} درست · مجموع ${fmtScore(selectedTotal)} بلوط) تایید و به موجودی تیم‌ها اضافه شود؟`
  );
  if (!ok) return;

  const confirmBtn = $("#all-confirm-award-btn");
  const awardBtn = $("#all-award-btn");
  if (confirmBtn) confirmBtn.disabled = true;
  if (awardBtn) awardBtn.disabled = true;

  try {
    const res = await api("/api/competition/award-test-scores", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        reward_per_photo: reward,
        items: payloadItems,
      }),
    });
    if (msg) {
      msg.textContent =
        `امتیاز تست برای ${toFa((res.awarded || []).length)} تیم ثبت شد (کف: ${toFa(res.min_correct)} درست · پاداش هر عکس: ${fmtScore(res.reward_per_photo)} · مجموع اضافه‌شده: ${fmtScore(res.total_awarded)} بلوط).`;
    }
    await loadCompetition();
  } catch (ex) {
    if (err) {
      err.hidden = false;
      err.textContent = ex.message;
    }
  } finally {
    if (confirmBtn) confirmBtn.disabled = false;
    if (awardBtn) awardBtn.disabled = false;
  }
}

if ($("#all-reward-per-photo")) {
  $("#all-reward-per-photo").addEventListener("input", () => {
    renderAllTable(state.allRunRows);
  });
}

if ($("#all-preview-score-btn")) {
  $("#all-preview-score-btn").addEventListener("click", () => {
    const wrap = $("#all-score-preview-wrap");
    if (!wrap) return;
    wrap.hidden = !wrap.hidden;
    if (!wrap.hidden) {
      renderAllScorePreviewTable();
      wrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  });
}

if ($("#all-cancel-preview-btn")) {
  $("#all-cancel-preview-btn").addEventListener("click", () => {
    const wrap = $("#all-score-preview-wrap");
    if (wrap) wrap.hidden = true;
  });
}

if ($("#all-award-btn")) {
  $("#all-award-btn").addEventListener("click", () => {
    const wrap = $("#all-score-preview-wrap");
    if (wrap && wrap.hidden) {
      wrap.hidden = false;
      renderAllScorePreviewTable();
      wrap.scrollIntoView({ behavior: "smooth", block: "nearest" });
      if ($("#all-award-msg")) {
        $("#all-award-msg").textContent = "جدول زیر را بررسی کرده و برای ثبت نهایی روی «تایید و ثبت نهایی امتیازها» کلیک کن.";
      }
      return;
    }
    submitAwardTestScores();
  });
}

if ($("#all-confirm-award-btn")) {
  $("#all-confirm-award-btn").addEventListener("click", submitAwardTestScores);
}

async function monitorRunAll() {
  if (state.activeRunAllPoll) return;
  state.activeRunAllPoll = true;
  state.allRunInProgress = true;
  const btn = $("#run-all-btn");
  const cancelBtn = $("#run-all-cancel-btn");
  btn.disabled = true;
  const setProgress = (pct, msg) => {
    $("#all-progress").style.width = `${Math.max(0, Math.min(100, pct))}%`;
    $("#all-log").textContent = msg;
  };
  try {
    let st = await api("/api/competition/run-all/status");
    cancelBtn.disabled = !st.running || Boolean(st.cancel);
    for (let i = 0; i < 2400; i++) {
      const pct = st.total ? (st.completed / st.total) * 100 : 5;
      setProgress(pct, st.message || "");
      cancelBtn.disabled = !st.running || Boolean(st.cancel);
      if ((st.results || []).length) {
        renderAllChart(st.results, `${toFa(st.completed)} از ${toFa(st.total)} تیم`);
        renderAllTable(st.results);
      }
      if (!st.running) break;
      await new Promise((r) => setTimeout(r, 1200));
      st = await api("/api/competition/run-all/status");
    }
    state.allRunInProgress = false;
    if (!st || st.error) throw new Error(st?.error || "اجرای تست همه تیم‌ها کامل نشد.");
    if (st.cancelled) {
      setProgress(st.total ? (st.completed / st.total) * 100 : 0, st.message || "اجرا لغو شد.");
      $("#all-summary").textContent = st.message || "اجرا لغو شد.";
      state.activeRunAllPoll = false;
      await loadCompetition();
      renderAllChart(st.results || [], `${toFa((st.results || []).length)} تیم انجام‌شده قبل از لغو`);
      renderAllTable(st.results || []);
      return;
    }
    setProgress(100, st.message || "تمام شد.");
    const skippedCount = (st.skipped || []).length;
    const avgAcc = (st.results || []).length
      ? Math.round((st.results.reduce((s, r) => s + (r.accuracy || 0), 0) / st.results.length) * 1000) / 10
      : 0;
    $("#all-summary").textContent =
      `${toFa((st.results || []).length)} تیم با موفقیت تست شد · میانگین دقت: ${toFa(avgAcc)}٪` +
      (skippedCount ? ` · ${toFa(skippedCount)} تیم بدون عکس کافی رد شدند.` : "");
    state.activeRunAllPoll = false;
    await loadCompetition();
    renderAllChart(st.results || [], `${toFa((st.results || []).length)} تیم تست‌شده`);
    renderAllTable(st.results || []);
  } catch (ex) {
    setProgress(0, ex.message);
    alert(ex.message);
  } finally {
    state.allRunInProgress = false;
    state.activeRunAllPoll = false;
    btn.disabled = false;
    cancelBtn.disabled = true;
  }
}

$("#run-all-cancel-btn").addEventListener("click", async () => {
  const cancelBtn = $("#run-all-cancel-btn");
  cancelBtn.disabled = true;
  try {
    const st = await api("/api/competition/run-all/cancel", { method: "POST" });
    $("#all-log").textContent = st.message || "در حال لغو...";
    if (st.running && !state.activeRunAllPoll) {
      monitorRunAll();
    }
  } catch (ex) {
    cancelBtn.disabled = false;
    alert(ex.message);
  }
});

$("#run-all-btn").addEventListener("click", async () => {
  if (state.activeRunAllPoll) return;
  $("#all-summary").textContent = "";
  $("#all-progress").style.width = "5%";
  $("#all-log").textContent = "در حال شروع...";
  try {
    const body = new FormData();
    body.append("arch", $("#all-arch").value);
    body.append("epochs", $("#all-epochs").value);
    body.append("batch_size", "8");
    body.append("test_set", $("#all-testset").value);
    body.append("prefix", $("#all-prefix").value.trim());
    await api("/api/competition/run-all", { method: "POST", body });
    await monitorRunAll();
  } catch (ex) {
    $("#all-progress").style.width = "0%";
    $("#all-log").textContent = ex.message;
    alert(ex.message);
  }
});

// ---------------- خرید سوال و نمره‌دهی مصحح ----------------
async function loadGroupQuestions() {
  const sel = $("#q-group");
  if (!sel || !sel.value) return;
  try {
    const data = await api(`/api/competition/groups/${encodeURIComponent(sel.value)}/questions`);
    const maxQ = data.max_active_questions ?? 3;
    const active = data.active || [];
    const submitted = data.submitted || [];
    const pending = data.pending || [...active, ...submitted];
    const graded = data.graded || [];
    const rate = data.sellback_rate ?? 0.8;

    if ($("#q-team-status")) {
      const fullBadge = active.length >= maxQ ? " (سقف پر شده)" : "";
      const subText = submitted.length ? ` · تحویل‌شده (در انتظار نمره): ${toFa(submitted.length)}` : "";
      $("#q-team-status").textContent =
        `تیم ${data.group} · موجودی: ${toFa(Math.round(data.cash))} · سوال فعال: ${toFa(active.length)} از ${toFa(maxQ)}${subText}${fullBadge} · مجموع نمره سوال‌ها: ${toFa(Math.round(data.total_score * 10) / 10)}`;
    }
    if ($("#q-active-summary")) {
      if (pending.length) {
        const subNote = submitted.length ? ` · ${toFa(submitted.length)} تحویل‌شده در انتظار نمره` : "";
        $("#q-active-summary").textContent =
          `سوال فعال: ${toFa(active.length)} از ${toFa(maxQ)}${subNote}`;
      } else {
        $("#q-active-summary").textContent =
          `این تیم الان سوال فعالی ندارد (ظرفیت: ${toFa(maxQ)} سوال همزمان).`;
      }
    }
    if ($("#q-active-list")) {
      $("#q-active-list").innerHTML = pending.map((q) => {
        const isSub = q.status === "submitted";
        const refund = Math.round(q.bought_price * rate * 10) / 10;
        const badge = isSub
          ? `<span class="badge info">تحویل داده شده · جزو فعال نیست</span>`
          : `<span class="badge free">فعال · قیمت خرید: ${toFa(Math.round(q.bought_price))}</span>`;
        const subMeta = q.submitted_at ? ` · زمان تحویل: ${fmtLocal(q.submitted_at)}` : "";
        const sellBtnHtml = isSub
          ? ""
          : `<button class="ghost-btn danger q-sell-btn" type="button" data-qid="${q.id}">فروش و حذف (+${toFa(refund)})</button>`;
        return `<div class="q-item${isSub ? " is-submitted" : ""}" data-qid="${q.id}">
          <div class="q-item-head">
            <b>سوال #${toFa(q.question_number)}</b>
            ${badge}
          </div>
          <div class="q-item-meta">زمان خرید: ${fmtLocal(q.bought_at)}${subMeta}</div>
          <label class="q-submitted-toggle">
            <input class="q-submitted-chk" type="checkbox" data-qid="${q.id}" ${isSub ? "checked" : ""} />
            <span>تحویل داده شده (جزو فعال حساب نشود)</span>
          </label>
          <div class="q-item-actions">
            <input class="q-score-input" type="number" min="0" step="0.5" placeholder="نمره مصحح" />
            <button class="primary q-grade-btn" type="button" data-qid="${q.id}">ثبت نمره</button>
            ${sellBtnHtml}
          </div>
        </div>`;
      }).join("") || "";
    }
    if ($("#q-history-table")) {
      $("#q-history-table").innerHTML = `
        <thead><tr><th>شماره سوال</th><th>وضعیت</th><th>قیمت خرید</th><th>نمره مصحح</th><th>زمان خرید</th><th>زمان تحویل</th><th>زمان نمره‌دهی</th></tr></thead>
        <tbody>${[...pending, ...graded].map((q) => {
          const badge = q.status === "active"
            ? `<span class="badge free">فعال</span>`
            : q.status === "submitted"
              ? `<span class="badge info">تحویل داده شده</span>`
              : `<span class="badge">نمره‌داده‌شده</span>`;
          return `<tr>
            <td>#${toFa(q.question_number)}</td>
            <td>${badge}</td>
            <td>${toFa(Math.round(q.bought_price))}</td>
            <td>${q.score == null ? "—" : `<b>${toFa(q.score)}</b>`}</td>
            <td>${fmtLocal(q.bought_at)}</td>
            <td>${q.submitted_at ? fmtLocal(q.submitted_at) : "—"}</td>
            <td>${q.graded_at ? fmtLocal(q.graded_at) : "—"}</td>
          </tr>`;
        }).join("") || `<tr><td colspan="7">این تیم هنوز سوالی نخریده است.</td></tr>`}</tbody>`;
    }
  } catch (ex) {
    if ($("#q-active-summary")) $("#q-active-summary").textContent = ex.message;
  }
}

if ($("#q-group")) {
  $("#q-group").addEventListener("change", () => {
    if ($("#q-error")) $("#q-error").hidden = true;
    if ($("#q-msg")) $("#q-msg").textContent = "";
    loadGroupQuestions();
  });
}

if ($("#q-buy-btn")) {
  $("#q-buy-btn").addEventListener("click", async () => {
    const err = $("#q-error");
    err.hidden = true;
    $("#q-msg").textContent = "";
    const body = new FormData();
    body.append("group_id", $("#q-group").value);
    body.append("numbers", $("#q-numbers").value);
    if ($("#q-price").value) body.append("price", $("#q-price").value);
    try {
      const data = await api("/api/competition/questions/buy", { method: "POST", body });
      const numsText = (data.bought || []).map((q) => `#${toFa(q.question_number)}`).join("، ");
      $("#q-msg").textContent =
        `${toFa(data.bought.length)} سوال خریداری شد (${numsText}) · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
      $("#q-numbers").value = "";
      await loadCompetition();
    } catch (ex) {
      err.hidden = false;
      err.textContent = ex.message;
    }
  });
}

if ($("#q-active-list")) {
  $("#q-active-list").addEventListener("change", async (e) => {
    const chk = e.target.closest(".q-submitted-chk");
    if (!chk) return;
    const err = $("#q-error");
    err.hidden = true;
    const submitted = chk.checked;
    chk.disabled = true;
    try {
      const body = new FormData();
      body.append("submitted", submitted ? "true" : "false");
      const data = await api(`/api/competition/questions/${chk.dataset.qid}/submitted`, {
        method: "POST",
        body,
      });
      $("#q-msg").textContent = data.submitted
        ? `سوال #${toFa(data.question_number)} تحویل داده شد و از سقف سوال‌های فعال کم شد (فعال فعلی: ${toFa(data.active_count)}).`
        : `تیک تحویل سوال #${toFa(data.question_number)} برداشته شد و دوباره فعال شد (فعال فعلی: ${toFa(data.active_count)}).`;
      await loadCompetition();
    } catch (ex) {
      chk.checked = !submitted;
      err.hidden = false;
      err.textContent = ex.message;
    } finally {
      chk.disabled = false;
    }
  });

  $("#q-active-list").addEventListener("click", async (e) => {
    const gradeBtn = e.target.closest(".q-grade-btn");
    const sellBtn = e.target.closest(".q-sell-btn");
    const err = $("#q-error");
    err.hidden = true;
    if (gradeBtn) {
      const card = gradeBtn.closest(".q-item");
      const scoreInput = card?.querySelector(".q-score-input");
      const rawScore = toEn(scoreInput?.value ?? "").trim();
      if (rawScore === "" || Number(rawScore) < 0 || Number.isNaN(Number(rawScore))) {
        err.hidden = false;
        err.textContent = "نمره معتبر (۰ یا بیشتر) وارد کن.";
        return;
      }
      gradeBtn.disabled = true;
      try {
        const body = new FormData();
        body.append("score", rawScore);
        const data = await api(`/api/competition/questions/${gradeBtn.dataset.qid}/grade`, { method: "POST", body });
        $("#q-msg").textContent =
          `سوال #${toFa(data.question_number)} با نمره ${toFa(data.score)} ثبت شد · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
        await loadCompetition();
      } catch (ex) {
        err.hidden = false;
        err.textContent = ex.message;
      } finally {
        gradeBtn.disabled = false;
      }
      return;
    }
    if (sellBtn) {
      sellBtn.disabled = true;
      try {
        const data = await api(`/api/competition/questions/${sellBtn.dataset.qid}/sell`, { method: "POST" });
        $("#q-msg").textContent =
          `سوال #${toFa(data.question_number)} فروخته و حذف شد · بازگشت ${toFa(Math.round(data.refund * 10) / 10)} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
        await loadCompetition();
      } catch (ex) {
        err.hidden = false;
        err.textContent = ex.message;
      } finally {
        sellBtn.disabled = false;
      }
    }
  });
}

// ---------------- امتیاز دستی (افزایش / کاهش) ----------------
function updateManualScoreTeamStatus() {
  const sel = $("#ms-group");
  const statusEl = $("#ms-team-status");
  if (!sel || !statusEl) return;
  const gid = sel.value;
  const g = (state.compGroups || []).find((item) => item.id === gid);
  if (!g) {
    statusEl.textContent = "تیمی انتخاب نشده است.";
    return;
  }
  statusEl.textContent =
    `تیم ${g.id} · موجودی نقد فعلی: ${toFa(Math.round(g.cash))} · ارزش عکس‌ها: ${toFa(Math.round(g.holdings_value))} · ارزش خالص: ${toFa(Math.round(g.net_worth))}`;
}

async function loadManualScores() {
  const tbl = $("#ms-history-table");
  if (!tbl) return;
  const filterMode = $("#ms-history-filter")?.value || "all";
  const gid = $("#ms-group")?.value || "";
  const url = filterMode === "selected" && gid
    ? `/api/competition/manual-scores?group_id=${encodeURIComponent(gid)}`
    : "/api/competition/manual-scores";
  try {
    const data = await api(url);
    const items = data.items || [];
    tbl.innerHTML = `
      <thead><tr><th>تیم</th><th>نوع</th><th>تغییر امتیاز</th><th>موجودی بعد</th><th>توضیحات</th><th>زمان</th></tr></thead>
      <tbody>${items.map((item) => {
        const isAdd = item.type === "manual_add";
        const amount = Math.round(Number(item.amount || 0) * 10) / 10;
        const deltaText = `${isAdd ? "+" : "-"}${toFa(amount)}`;
        const badge = isAdd
          ? `<span class="badge free">افزایش امتیاز</span>`
          : `<span class="badge sold">کاهش امتیاز</span>`;
        return `<tr>
          <td><b>${escapeHtml(item.group_id)}</b></td>
          <td>${badge}</td>
          <td><span class="${isAdd ? "delta-pos" : "delta-neg"}">${deltaText}</span></td>
          <td>${toFa(Math.round(item.balance_after || 0))}</td>
          <td>${escapeHtml(item.note || "—")}</td>
          <td>${fmtLocal(item.created_at)}</td>
        </tr>`;
      }).join("") || `<tr><td colspan="6">هنوز امتیاز دستی ثبت نشده است.</td></tr>`}</tbody>`;
  } catch (ex) {
    tbl.innerHTML = `<tbody><tr><td colspan="6">${escapeHtml(ex.message)}</td></tr></tbody>`;
  }
}

async function submitManualScore(sign) {
  const err = $("#ms-error");
  const msg = $("#ms-msg");
  if (!err || !msg) return;
  err.hidden = true;
  msg.textContent = "";
  const gid = $("#ms-group")?.value;
  if (!gid) {
    err.hidden = false;
    err.textContent = "اول یک تیم انتخاب کن.";
    return;
  }
  const raw = toEn($("#ms-amount")?.value ?? "").trim();
  const amount = Number(raw);
  if (!raw || !Number.isFinite(amount) || amount <= 0) {
    err.hidden = false;
    err.textContent = "مقدار امتیاز معتبر (بزرگ‌تر از صفر) وارد کن.";
    return;
  }
  const delta = sign * amount;
  const note = ($("#ms-note")?.value ?? "").trim();
  const addBtn = $("#ms-add-btn");
  const subBtn = $("#ms-sub-btn");
  if (addBtn) addBtn.disabled = true;
  if (subBtn) subBtn.disabled = true;
  try {
    const body = new FormData();
    body.append("group_id", gid);
    body.append("delta", String(delta));
    body.append("note", note);
    const data = await api("/api/competition/manual-score", { method: "POST", body });
    const roundedAmt = Math.round(Number(data.amount || 0) * 10) / 10;
    const actionLabel = data.delta > 0 ? `+${toFa(roundedAmt)} افزایش` : `-${toFa(roundedAmt)} کاهش`;
    msg.textContent =
      `برای تیم ${data.group} مقدار ${actionLabel} ثبت شد (${toFa(Math.round(data.cash_before))} ← ${toFa(Math.round(data.cash_after))}).`;
    if ($("#ms-amount")) $("#ms-amount").value = "";
    if ($("#ms-note")) $("#ms-note").value = "";
    await loadCompetition();
  } catch (ex) {
    err.hidden = false;
    err.textContent = ex.message;
  } finally {
    if (addBtn) addBtn.disabled = false;
    if (subBtn) subBtn.disabled = false;
  }
}

if ($("#ms-group")) {
  $("#ms-group").addEventListener("change", () => {
    if ($("#ms-error")) $("#ms-error").hidden = true;
    if ($("#ms-msg")) $("#ms-msg").textContent = "";
    updateManualScoreTeamStatus();
    if ($("#ms-history-filter")?.value === "selected") {
      loadManualScores();
    }
  });
}

if ($("#ms-history-filter")) {
  $("#ms-history-filter").addEventListener("change", loadManualScores);
}

document.querySelectorAll(".ms-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    if ($("#ms-amount")) {
      $("#ms-amount").value = chip.dataset.amount || "";
      $("#ms-amount").focus();
    }
  });
});

if ($("#ms-add-btn")) {
  $("#ms-add-btn").addEventListener("click", () => submitManualScore(1));
}
if ($("#ms-sub-btn")) {
  $("#ms-sub-btn").addEventListener("click", () => submitManualScore(-1));
}
```

## static/index.html

```html
<!DOCTYPE html>
<html lang="fa" dir="rtl">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>مسابقه خرید و فروش عکس</title>
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=Vazirmatn:wght@400;500;700;800;900&display=swap" rel="stylesheet" />
    <link rel="stylesheet" href="/style.css?v=13" />
  </head>
  <body>
    <header class="top">
      <h1>مسابقه خرید و فروش عکس</h1>
      <p class="subtitle">هر تیم با سرمایه‌اش عکس می‌خرد، دارایی جمع می‌کند و روی مجموعه تست سنجیده می‌شود.</p>
      <p class="status" id="status">آماده است.</p>
    </header>

    <div class="stats" id="stats-bar">
      <div class="stat"><span>تیم‌ها</span><b id="stat-teams">—</b></div>
      <div class="stat"><span>عکس‌ها</span><b id="stat-photos">—</b></div>
      <div class="stat"><span>تعداد خرید</span><b id="stat-bought">—</b></div>
      <div class="stat"><span>عکس تست</span><b id="stat-test">—</b></div>
      <div class="stat"><span>مجموع ارزش خالص</span><b id="stat-worth">—</b></div>
    </div>

    <nav class="tabs" role="tablist">
      <button class="tab on" data-tab="leader" type="button">جدول امتیاز</button>
      <button class="tab" data-tab="bought" type="button">جدول خریدها و اتفاق‌ها</button>
      <button class="tab" data-tab="buy" type="button">ثبت خرید</button>
      <button class="tab" data-tab="questions" type="button">خرید سوال</button>
      <button class="tab" data-tab="manual-score" type="button">امتیاز دستی</button>
      <button class="tab" data-tab="photos" type="button">مجموعه عکس‌ها</button>
      <button class="tab" data-tab="testset" type="button">مجموعه تست</button>
      <button class="tab" data-tab="run" type="button">اجرای تست</button>
      <button class="tab" data-tab="allrun" type="button">تست همه تیم‌ها</button>
      <button class="tab" data-tab="ledger" type="button">دفتر خرید و فروش</button>
      <button class="tab" data-tab="teams" type="button">تیم‌ها و تنظیمات</button>
    </nav>

    <main>
      <section id="panel-leader" class="panel on">
        <div class="sheet-toolbar"><input id="leader-search" type="text" placeholder="جستجوی تیم..." /></div>
        <div class="leader-list" id="leader-table"></div>
      </section>

      <section id="panel-bought" class="panel">
        <div class="sheet-toolbar bought-toolbar">
          <input id="bought-search" type="search" placeholder="جستجو: تیم، شماره عکس/سوال، نوع اتفاق، توضیحات..." />
          <select id="bought-type-filter" aria-label="فیلتر نوع اتفاق">
            <option value="">همه اتفاق‌ها</option>
            <option value="photo_buy">همه خریدهای عکس</option>
            <option value="buy">خرید سفارشی</option>
            <option value="buy_pool1">دسته ۱ — واقعی</option>
            <option value="buy_pool1_fake">دسته ۱ — کفتار/فیک</option>
            <option value="buy_pool2">دسته ۲ — واقعی</option>
            <option value="buy_pool2_fake">دسته ۲ — کفتار/فیک</option>
            <option value="buy_test">خرید عکس تست</option>
            <option value="sell">فروش عکس به بانک</option>
            <option value="question">همه اتفاق‌های سوال</option>
            <option value="buy_question">خرید سوال</option>
            <option value="grade_question">نمره سوال</option>
            <option value="sell_question">فروش سوال</option>
            <option value="manual_score">همه امتیازهای دستی</option>
            <option value="manual_add">افزایش امتیاز دستی</option>
            <option value="manual_sub">کاهش امتیاز دستی</option>
            <option value="test_score">امتیاز تست مدل</option>
          </select>
          <select id="bought-group-filter" aria-label="فیلتر تیم">
            <option value="">همه تیم‌ها</option>
          </select>
          <select id="bought-sort" aria-label="مرتب‌سازی">
            <option value="id:desc">مرتب‌سازی: جدیدترین (زمان ↓)</option>
            <option value="id:asc">مرتب‌سازی: قدیمی‌ترین (زمان ↑)</option>
            <option value="item_number:asc">شماره مورد (صعودی ↑)</option>
            <option value="item_number:desc">شماره مورد (نزولی ↓)</option>
            <option value="price:desc">مبلغ / نمره (بیشترین ↓)</option>
            <option value="price:asc">مبلغ / نمره (کمترین ↑)</option>
            <option value="cash_delta:desc">تغییر موجودی (بیشترین + ↓)</option>
            <option value="balance_after:desc">موجودی بعد (بیشترین ↓)</option>
            <option value="balance_after:asc">موجودی بعد (کمترین ↑)</option>
            <option value="group_id:asc">تیم (الفبا ↑)</option>
            <option value="group_id:desc">تیم (الفبا ↓)</option>
            <option value="type_label:asc">نوع اتفاق (الفبا ↑)</option>
            <option value="type_label:desc">نوع اتفاق (الفبا ↓)</option>
          </select>
        </div>
        <p class="summary" id="bought-summary"></p>
        <div class="sheet-wrap">
          <table class="sheet-table" id="bought-table" dir="rtl"></table>
        </div>
        <div class="row" id="bought-more-wrap" hidden>
          <button id="bought-show-more" class="ghost-btn" type="button">نمایش ردیف‌های بیشتر</button>
          <button id="bought-show-all" class="ghost-btn" type="button">نمایش همه</button>
        </div>
      </section>

      <section id="panel-buy" class="panel">
        <div class="class-card" style="min-height:0;max-width:680px">
          <h2>ثبت خرید / فروش</h2>
          <label class="comp-label">گروه
            <select id="buy-group"></select>
          </label>
          <label class="comp-label">حالت خرید
            <select id="buy-mode">
              <option value="pool1">دسته ۱ — خرید تصادفی (۴۰ عکس · ۴۰٪ کفتار/فیک · قیمت ۳۰)</option>
              <option value="pool2">دسته ۲ — خرید تصادفی (۸۰ عکس · ۲۰٪ کفتار/فیک · قیمت ۴۰)</option>
              <option value="custom">خرید سفارشی از بین ۱۲۰ عکس واقعی (۰٪ فیک · قیمت ۶۰)</option>
            </select>
          </label>

          <div id="buy-random-fields">
            <p class="summary" id="buy-pool-info">در حال بارگذاری وضعیت دسته...</p>
            <label class="comp-label">تعداد عکس برای انتخاب تصادفی
              <input id="buy-count" type="number" min="1" max="80" step="1" value="1" />
            </label>
            <label class="comp-label">قیمت هر عکس (خالی = قیمت پیش‌فرض دسته)
              <input id="buy-random-price" type="number" min="0" step="1" placeholder="" />
            </label>
            <div class="row">
              <button id="buy-random-btn" class="primary" type="button">قرعه‌کشی و خرید تصادفی</button>
            </div>
          </div>

          <div id="buy-custom-fields" hidden>
            <label class="comp-label">شماره عکس‌ها (مثلاً 5, 12-15)
              <input id="buy-numbers" type="text" placeholder="5, 12-15" dir="ltr" style="text-align:left" />
            </label>
            <label class="comp-label">دسته عکس‌های خریده‌شده (برای آموزش مدل گروه)
              <select id="buy-class"></select>
            </label>
            <label class="comp-label">قیمت هر عکس (خالی = ۶۰)
              <input id="buy-price" type="number" min="0" step="1" placeholder="" />
            </label>
            <div class="row">
              <button id="buy-btn" class="primary" type="button">ثبت خرید سفارشی</button>
              <button id="sell-btn" class="ghost-btn" type="button">فروش برگشتی به بانک</button>
            </div>
          </div>

          <p class="error" id="buy-error" hidden></p>
          <p class="summary" id="buy-msg"></p>
        </div>
        <div class="album-grid" id="buy-draw-results" style="margin-top:16px"></div>
      </section>

      <section id="panel-questions" class="panel">
        <div class="comp-grid">
          <div class="class-card" style="min-height:0">
            <h2>خرید سوال</h2>
            <label class="comp-label">تیم
              <select id="q-group"></select>
            </label>
            <p class="summary" id="q-team-status">در حال بارگذاری وضعیت تیم...</p>
            <label class="comp-label">شماره سوال (مثلاً 5 یا 1, 3 — خالی = شماره بعدی)
              <input id="q-numbers" type="text" placeholder="خالی = شماره خودکار بعدی" dir="ltr" style="text-align:left" />
            </label>
            <label class="comp-label" id="q-price-label">قیمت هر سوال (خالی = ۱۰)
              <input id="q-price" type="number" min="0" step="1" placeholder="" />
            </label>
            <p class="error" id="q-error" hidden></p>
            <p class="summary" id="q-msg"></p>
            <div class="row">
              <button id="q-buy-btn" class="primary" type="button">ثبت خرید سوال</button>
            </div>
          </div>

          <div class="class-card" style="min-height:0">
            <h2>سوال‌های فعال و تحویل‌شده تیم (بخش مصحح)</h2>
            <p class="summary" id="q-active-summary">در حال بارگذاری...</p>
            <div class="q-active-list" id="q-active-list"></div>
          </div>
        </div>

        <h2 class="comp-h">سوال‌های خریداری‌شده و نمره‌داده‌شده این تیم</h2>
        <div class="sheet-wrap">
          <table class="sheet-table" id="q-history-table" dir="rtl"></table>
        </div>
      </section>

      <section id="panel-manual-score" class="panel">
        <div class="class-card" style="min-height:0;max-width:680px">
          <h2>امتیاز دستی (افزایش یا کاهش)</h2>
          <p class="summary">امتیاز مستقیم به موجودی نقد (و ارزش خالص) تیم اضافه یا از آن کم می‌شود و در جدول اتفاق‌ها و دفتر ثبت می‌گردد.</p>
          <label class="comp-label">تیم
            <select id="ms-group"></select>
          </label>
          <p class="summary" id="ms-team-status">در حال بارگذاری وضعیت تیم...</p>
          <label class="comp-label">مقدار امتیاز
            <input id="ms-amount" type="number" min="0" step="any" placeholder="مثلاً 50" dir="ltr" style="text-align:left" />
          </label>
          <div class="ms-quick-chips" aria-label="مقادیر سریع">
            <button class="mini ms-chip" type="button" data-amount="10">۱۰</button>
            <button class="mini ms-chip" type="button" data-amount="20">۲۰</button>
            <button class="mini ms-chip" type="button" data-amount="50">۵۰</button>
            <button class="mini ms-chip" type="button" data-amount="100">۱۰۰</button>
          </div>
          <label class="comp-label">توضیحات (اختیاری)
            <input id="ms-note" type="text" placeholder="مثلاً بابت امتیاز ویژه یا جریمه..." />
          </label>
          <p class="error" id="ms-error" hidden></p>
          <p class="summary" id="ms-msg"></p>
          <div class="row" style="justify-content:flex-start">
            <button id="ms-add-btn" class="primary" type="button">افزایش امتیاز (+)</button>
            <button id="ms-sub-btn" class="ghost-btn danger" type="button">کاهش امتیاز (-)</button>
          </div>
        </div>

        <div class="row" style="justify-content:space-between;align-items:center;margin-top:26px">
          <h2 class="comp-h" style="margin:0">تاریخچه امتیازهای دستی</h2>
          <select id="ms-history-filter" aria-label="فیلتر تاریخچه امتیاز دستی">
            <option value="all">همه تیم‌ها</option>
            <option value="selected">فقط تیم انتخاب‌شده</option>
          </select>
        </div>
        <div class="sheet-wrap" style="margin-top:10px">
          <table class="sheet-table" id="ms-history-table" dir="rtl"></table>
        </div>
      </section>

      <section id="panel-photos" class="panel">
        <div class="row" style="justify-content:flex-start;flex-wrap:wrap;margin-bottom:12px">
          <input id="photo-search" type="search" placeholder="جستجو: شماره عکس..." style="max-width:200px" />
          <select id="photo-class-filter">
            <option value="">همه دسته‌های حیوان</option>
          </select>
          <select id="photo-view-mode">
            <option value="grid" selected>نمایش کارتی (با تصویر و شماره)</option>
            <option value="table">نمایش جدولی</option>
          </select>
        </div>
        <p class="summary" id="photos-summary"></p>
        <div class="album-grid" id="photos-grid"></div>
        <div class="sheet-wrap" id="photos-table-wrap" hidden>
          <table class="sheet-table" id="photo-table" dir="rtl"></table>
        </div>
      </section>

      <section id="panel-testset" class="panel">
        <div class="row" style="justify-content:flex-start">
          <label>مجموعه تست
            <select id="testset-set">
              <option value="test">تست معمولی (۷۵ عکس)</option>
              <option value="hard">تست سخت (۱۵ عکس)</option>
              <option value="both">هر دو (۹۰ عکس)</option>
            </select>
          </label>
        </div>
        <div class="album-grid" id="testset-grid"></div>

        <div class="class-card" style="min-height:0;max-width:680px;margin-top:20px">
          <h2>خرید عکس تست (فقط مشاهده)</h2>
          <p class="summary">تیم با خرید عکس تست می‌تواند فقط تصویر را ببیند؛ این عکس وارد دیتاست آموزش نمی‌شود.</p>
          <label class="comp-label">گروه
            <select id="buy-test-group"></select>
          </label>
          <label class="comp-label">شماره عکس‌های تست (مثلاً 1, 5-8)
            <input id="buy-test-numbers" type="text" placeholder="1, 5-8" dir="ltr" style="text-align:left" />
          </label>
          <label class="comp-label">قیمت هر عکس تست (خالی = قیمت پیش‌فرض)
            <input id="buy-test-price" type="number" min="0" step="1" placeholder="" />
          </label>
          <p class="error" id="buy-test-error" hidden></p>
          <p class="summary" id="buy-test-msg"></p>
          <div class="row">
            <button id="buy-test-btn" class="primary" type="button">خرید عکس تست</button>
          </div>
        </div>
        <h2 class="comp-h">عکس‌های تست خریده‌شده این گروه</h2>
        <div class="album-grid" id="bought-test-grid"></div>

        <h2 class="comp-h">تست از پوشه test</h2>
        <div class="row" style="justify-content:flex-start">
          <select id="test-group"><option value="">مدل سراسری</option></select>
          <button id="train-group-btn" class="ghost-btn" type="button">آموزش مدل گروه</button>
          <button id="test-folder-btn" class="primary" type="button">اجرای تست</button>
        </div>
        <p class="summary" id="comp-test-summary">مدل گروه فقط از عکس‌هایی که آن گروه خریده آموزش می‌بیند.</p>
        <div class="results" id="comp-test-results"></div>
      </section>

      <section id="panel-ledger" class="panel">
        <div class="sheet-wrap">
          <table class="sheet-table" id="ledger-table" dir="rtl"></table>
        </div>
      </section>

      <section id="panel-teams" class="panel">
        <div class="comp-grid">
          <div class="class-card" style="min-height:0">
            <h2>تنظیمات مسابقه</h2>
            <label class="comp-label">سرمایه شروع هر گروه
              <input id="set-capital" type="number" min="0" step="1" />
            </label>
            <label class="comp-label">قیمت دسته ۱ (۴۰٪ فیک — تصادفی)
              <input id="set-pool1-price" type="number" min="0" step="1" />
            </label>
            <label class="comp-label">قیمت دسته ۲ (۲۰٪ فیک — تصادفی)
              <input id="set-pool2-price" type="number" min="0" step="1" />
            </label>
            <label class="comp-label">قیمت خرید سفارشی (۱ تا ۱۲۰ واقعی)
              <input id="set-price" type="number" min="0" step="1" />
            </label>
            <label class="comp-label">قیمت پیش‌فرض عکس تست
              <input id="set-test-price" type="number" min="0" step="1" />
            </label>
            <label class="comp-label">نرخ فروش برگشتی (۰ تا ۱)
              <input id="set-sellback" type="number" min="0" max="1" step="0.05" />
            </label>
            <label class="comp-label">قیمت خرید هر سوال
              <input id="set-question-price" type="number" min="0" step="1" />
            </label>
            <label class="comp-label">حداکثر سوال فعال همزمان هر تیم
              <input id="set-max-questions" type="number" min="0" step="1" />
            </label>
            <label class="comp-label">پاداش پیش‌فرض به ازای هر عکس درست بیشتر (بلوط)
              <input id="set-test-reward" type="number" min="0" step="any" />
            </label>
            <label class="comp-label comp-check">
              <input id="set-show-per-class" type="checkbox" />
              <span>نمایش تعداد درست هر دسته در جدول نتایج همه تیم‌ها</span>
            </label>
            <label class="comp-label comp-check">
              <input id="set-show-per-class-photos" type="checkbox" />
              <span>نمایش تعداد عکس هر دسته در جدول نتایج همه تیم‌ها</span>
            </label>
            <div class="row">
              <button id="save-settings" class="primary" type="button">ذخیره تنظیمات</button>
              <button id="rescan-btn" class="ghost-btn" type="button">اسکن دوباره all-photo</button>
              <a class="ghost-btn" href="/api/competition/export.xlsx" style="text-decoration:none">خروجی اکسل</a>
            </div>
            <p class="summary">عکس‌ها را با شماره داخل پوشه <b>all-photo</b> بگذار؛ عکس تست را داخل پوشه <b>test</b> و عکس تست سخت را داخل پوشه <b>test-hard</b>. اگر عکس تست داخل زیرپوشه‌ای به اسم دسته باشد، دقت هم حساب می‌شود.</p>
          </div>

          <div class="class-card" style="min-height:0">
            <h2>ساخت تیم جدید</h2>
            <label class="comp-label">شناسه تیم (انگلیسی، مثلاً boy-21)
              <input id="new-team-id" type="text" placeholder="boy-21" dir="ltr" style="text-align:left" />
            </label>
            <label class="comp-label">نام نمایشی (اختیاری)
              <input id="new-team-name" type="text" placeholder="" />
            </label>
            <label class="comp-label">سرمایه شروع (خالی = پیش‌فرض)
              <input id="new-team-capital" type="number" min="0" step="1" placeholder="" />
            </label>
            <p class="error" id="new-team-error" hidden></p>
            <p class="summary" id="new-team-msg"></p>
            <div class="row">
              <button id="create-team-btn" class="primary" type="button">ساخت تیم</button>
            </div>
          </div>
        </div>

        <h2 class="comp-h">دارایی یک گروه</h2>
        <div class="row" style="justify-content:flex-start">
          <select id="detail-group"></select>
          <button id="detail-btn" class="ghost-btn" type="button">نمایش دارایی</button>
          <button id="delete-group-btn" class="ghost-btn danger" type="button">حذف این تیم</button>
        </div>
        <p class="summary" id="detail-summary"></p>
        <div class="sheet-wrap">
          <table class="sheet-table" id="detail-table" dir="rtl"></table>
        </div>
      </section>

      <section id="panel-run" class="panel">
        <h2 class="comp-h">اجرای تست یک تیم</h2>
        <p class="summary">تیم را انتخاب کن؛ مدل فقط با عکس‌هایی که همان تیم خریده آموزش می‌بیند و بعد عکس‌های تست مجموعه انتخاب‌شده روی آن اجرا می‌شود.</p>
        <div class="row" style="justify-content:flex-start">
          <select id="run-group"></select>
          <select id="run-arch"></select>
          <label>مجموعه تست
            <select id="run-testset">
              <option value="test">تست معمولی (۷۵ عکس)</option>
              <option value="hard">تست سخت (۱۵ عکس)</option>
              <option value="both">هر دو (۹۰ عکس)</option>
            </select>
          </label>
          <label>دور آموزش
            <input id="run-epochs" type="range" min="3" max="40" value="12" />
            <b id="run-epochs-val">۱۲</b>
          </label>
          <button id="run-btn" class="primary" type="button">آموزش مدل تیم و اجرای تست</button>
          <button id="run-cancel-btn" class="ghost-btn danger" type="button" disabled>لغو اجرا</button>
        </div>
        <p class="summary" id="run-dataset">هنوز تیمی انتخاب نشده.</p>
        <div class="progress-wrap">
          <div class="bar"><i id="run-progress" style="width:0%"></i></div>
          <p id="run-log">آماده‌ای؟ تیم را انتخاب کن و دکمه را بزن.</p>
        </div>
        <p class="summary" id="run-summary"></p>
        <h2 class="comp-h">تست‌های قبلی این تیم</h2>
        <div class="sheet-wrap">
          <table class="sheet-table" id="run-history" dir="rtl"></table>
        </div>
        <details class="run-photos" id="run-photos-details">
          <summary id="run-photos-summary">عکس‌های تست</summary>
          <div class="results" id="run-results"></div>
        </details>
      </section>

      <section id="panel-allrun" class="panel">
        <h2 class="comp-h">اجرای تست برای همه تیم‌ها</h2>
        <p class="summary">همهٔ تیم‌هایی که در هر ۳ دسته حداقل ۱ عکس خریده‌اند به‌صورت خودکار آموزش می‌بینند، روی عکس‌های تست مجموعه انتخاب‌شده سنجیده می‌شوند و نمودار وضعیتشان رسم می‌شود.</p>
        <div class="row" style="justify-content:flex-start;flex-wrap:wrap">
          <select id="all-arch"></select>
          <label>دور آموزش
            <input id="all-epochs" type="range" min="3" max="40" value="12" />
            <b id="all-epochs-val">۱۲</b>
          </label>
          <label>مجموعه تست
            <select id="all-testset">
              <option value="test">تست معمولی (۷۵ عکس)</option>
              <option value="hard">تست سخت (۱۵ عکس)</option>
              <option value="both">هر دو (۹۰ عکس)</option>
            </select>
          </label>
          <input id="all-prefix" type="text" placeholder="فیلتر پیشوند (مثلاً test_ یا خالی = همه)" dir="ltr" style="text-align:left;min-width:210px" />
          <button id="run-all-btn" class="primary" type="button">اجرای تست همه تیم‌ها</button>
          <button id="run-all-cancel-btn" class="ghost-btn danger" type="button" disabled>لغو اجرا</button>
        </div>
        <div class="progress-wrap">
          <div class="bar"><i id="all-progress" style="width:0%"></i></div>
          <p id="all-log">آماده‌ای؟ مدل را انتخاب کن و روی دکمه بزن.</p>
        </div>
        <p class="summary" id="all-summary"></p>

        <div class="chart-card">
          <div class="chart-head">
            <h2 class="comp-h" style="margin:0">نمودار دقت تست تیم‌ها</h2>
            <span class="summary" id="all-chart-meta" style="margin:0"></span>
          </div>
          <div class="chart-wrap" id="all-chart"></div>
        </div>

        <div class="class-card" style="min-height:0;margin-top:20px" id="all-scoring-card">
          <div class="chart-head" style="margin-bottom:8px">
            <h2 class="comp-h" style="margin:0">محاسبه و ثبت امتیاز تست (طبق شیوه‌نامه)</h2>
            <span class="summary" id="all-floor-info" style="margin:0"></span>
          </div>
          <p class="summary" style="margin-top:0">
            فرمول: <b>امتیاز تست = (تعداد تصاویر درست تیم − کمترین تعداد درست بین تیم‌ها) × پاداش هر عکس بیشتر</b>
          </p>
          <div class="row" style="justify-content:flex-start;align-items:flex-end;gap:12px">
            <label class="comp-label" style="margin:0;min-width:260px">پاداش به ازای هر عکس درست بیشتر (بلوط)
              <input id="all-reward-per-photo" type="number" min="0" step="any" placeholder="مثلاً 10" />
            </label>
            <button id="all-preview-score-btn" class="ghost-btn" type="button">نمایش جدول ثبت امتیاز</button>
            <button id="all-award-btn" class="primary" type="button">ثبت امتیاز تیم‌ها</button>
          </div>
          <p class="error" id="all-award-error" hidden></p>
          <p class="summary" id="all-award-msg"></p>
          <div id="all-score-preview-wrap" hidden style="margin-top:14px">
            <h3 class="comp-h" style="margin:0 0 8px;font-size:15px">جدول تایید و ثبت امتیاز تست تیم‌ها</h3>
            <div class="sheet-wrap">
              <table class="sheet-table" id="all-score-table" dir="rtl"></table>
            </div>
            <div class="row" style="justify-content:flex-start;margin-top:12px">
              <button id="all-confirm-award-btn" class="primary" type="button">تایید و ثبت نهایی امتیازها</button>
              <button id="all-cancel-preview-btn" class="ghost-btn" type="button">بستن پیش‌نمایش</button>
            </div>
          </div>
        </div>

        <h2 class="comp-h">جدول نتایج همه تیم‌ها</h2>
        <div class="sheet-wrap">
          <table class="sheet-table" id="all-table" dir="rtl"></table>
        </div>
      </section>

          </main>

    <script src="/app.js?v=25"></script>
  </body>
</html>
```

## static/style.css

```css
/* ظاهر یکسان با اسپیس «مسابقه خرید و فروش عکس» — پالت کرم/سبز/کهربایی، فونت وزیرمتن */
:root {
  --bg: #faf6ee;
  --surface: #fffdf8;
  --surface-alt: #f3ecdd;
  --text: #1d2420;
  --dim: #6f7a72;
  --border: #e3dac6;
  --accent: #0d5c4d;
  --accent-ink: #ffffff;
  --amber: #d98a06;
  --red: #b3402e;
  --radius: 14px;
  color-scheme: light dark;
  font-family: "Vazirmatn", system-ui, -apple-system, "Segoe UI", Tahoma, sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #131713;
    --surface: #1d231e;
    --surface-alt: #262e27;
    --text: #eef2ec;
    --dim: #9aa79d;
    --border: #333d35;
    --accent: #2ea88a;
    --accent-ink: #0c1712;
    --amber: #eda52c;
    --red: #e0684f;
  }
}

* { box-sizing: border-box; }
html { direction: rtl; }
html, body { margin: 0; min-height: 100%; }
body {
  direction: rtl;
  text-align: right;
  background: var(--bg);
  color: var(--text);
  max-width: 1024px;
  margin: 0 auto;
  padding: 16px 16px 64px;
  overflow-x: hidden;
  font-size: 16px;
  line-height: 1.6;
}
input, textarea, select, button, table, th, td {
  direction: rtl;
  text-align: right;
  font: inherit;
  color: inherit;
}

/* هدر */
.top { display: flex; flex-direction: column; gap: 6px; margin-bottom: 14px; }
.eyebrow { margin: 0; color: var(--dim); font-size: 12px; }
h1 { margin: 0; font-size: 24px; font-weight: 900; line-height: 1.4; }
.subtitle { margin: 0; color: var(--dim); font-size: 14px; }
.status { color: var(--dim); margin: 0; font-size: 13px; }

/* نوار ۶ آماره */
.stats {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 14px;
}
.stat {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 12px;
}
.stat span { display: block; font-size: 11px; color: var(--dim); }
.stat b { font-size: 18px; font-weight: 800; font-variant-numeric: tabular-nums; }

/* تب‌ها */
.tabs {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  flex-direction: row;
  gap: 8px;
  padding: 8px 0;
  margin-bottom: 18px;
  background: var(--bg);
  overflow-x: auto;
}
.tab, .primary, .ghost, .ghost-btn, .mini {
  border: 0;
  cursor: pointer;
  font: inherit;
  text-align: center;
  min-height: 36px;
}
.tab {
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  padding: 8px 16px;
  border-radius: 999px;
  white-space: nowrap;
}
.tab.on { background: var(--accent); color: var(--accent-ink); font-weight: 700; border-color: var(--accent); }
.panel { display: none; }
.panel.on { display: block; }

/* کارت‌ها */
.classes {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}
.class-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px;
  min-height: 360px;
  min-width: 0;
}
.class-card h2 { margin: 0 0 10px; font-size: 14px; color: var(--dim); font-weight: 700; }
.class-card input[type="text"] {
  width: 100%;
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: var(--radius);
  padding: 10px 12px;
  font: inherit;
  text-align: right;
}
.count { margin: 10px 0 12px; color: var(--amber); font-weight: 700; }
.drop {
  border: 1.5px dashed var(--border);
  border-radius: var(--radius);
  padding: 18px;
  text-align: center;
  background: var(--surface-alt);
  transition: 0.15s ease;
}
.drop.over, .drop.big.over { border-color: var(--accent); }
.drop p, .drop strong { display: block; margin: 0; }
.drop p { color: var(--dim); margin-top: 6px; font-size: 13px; }
.row { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 14px; }
.ghost, .mini, .ghost-btn {
  background: var(--surface);
  border: 1px solid var(--accent);
  color: var(--accent);
  border-radius: 999px;
  padding: 8px 14px;
}
.ghost-btn.danger, .mini.danger { color: var(--red); border-color: var(--red); }
.thumbs {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 6px;
  margin-top: 14px;
}
.thumbs img {
  width: 100%;
  aspect-ratio: 1;
  object-fit: cover;
  border-radius: 10px;
}

.train-bar {
  margin-top: 18px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px 18px;
  display: flex;
  flex-wrap: wrap;
  gap: 12px 18px;
  align-items: center;
}
.sliders { display: flex; gap: 22px; flex-wrap: wrap; flex: 1; }
.sliders label { color: var(--dim); display: flex; align-items: center; gap: 10px; }
.primary {
  background: var(--accent);
  color: var(--accent-ink);
  font-weight: 800;
  border-radius: 999px;
  padding: 12px 22px;
}
.primary:disabled { opacity: 0.5; cursor: wait; }
.progress-wrap { flex: 1 1 100%; }
.bar { height: 10px; background: var(--surface-alt); border-radius: 99px; overflow: hidden; }
.bar i {
  display: block;
  height: 100%;
  width: 0%;
  margin-inline-start: auto;
  background: var(--accent);
}
#train-log, .summary { color: var(--dim); text-align: right; }

.drop.big { padding: 28px; }
.results { display: grid; gap: 10px; }
.result {
  display: grid;
  grid-template-columns: 92px 1fr;
  gap: 12px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 10px;
}
.result img { width: 92px; height: 92px; object-fit: cover; border-radius: 12px; }
.meta { text-align: right; }
.meta b { font-size: 18px; }
.prob { display: flex; align-items: center; gap: 8px; margin-top: 4px; color: var(--dim); font-size: 13px; }
.prob .mini-bar { flex: 1; height: 6px; background: var(--surface-alt); border-radius: 99px; overflow: hidden; }
.prob .mini-bar span { display: block; height: 100%; background: var(--amber); }

.userbar {
  display: flex;
  gap: 10px;
  align-items: center;
  justify-content: flex-start;
  margin-bottom: 12px;
}
#who { color: var(--amber); font-weight: 700; }
.login-card {
  width: min(420px, 100%);
  margin-inline-start: 0;
  margin-inline-end: auto;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 28px 22px;
  text-align: right;
}
.login-card label { display: block; margin: 12px 0; color: var(--dim); }
.login-card input {
  width: 100%;
  margin-top: 6px;
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: var(--radius);
  padding: 10px 12px;
  font: inherit;
  text-align: right;
}
.login-card .primary { width: 100%; margin-top: 8px; }
.error { color: var(--red); }
.album-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
  gap: 12px;
}
.album-item {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  overflow: hidden;
  position: relative;
}
.album-item img { width: 100%; aspect-ratio: 1; object-fit: cover; display: block; }
.album-item button {
  position: absolute;
  inset-inline-start: 8px;
  top: 8px;
  background: var(--surface);
  color: var(--red);
  border: 1px solid var(--red);
  border-radius: 999px;
  padding: 4px 10px;
  cursor: pointer;
}

.sheet-toolbar { margin-bottom: 12px; }
.sheet-toolbar input {
  width: 100%;
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: var(--radius);
  padding: 12px 14px;
  font: inherit;
  direction: rtl;
  text-align: right;
}
.sheet-wrap { overflow-x: auto; direction: rtl; }
.sheet-table { width: 100%; border-collapse: collapse; min-width: 420px; direction: rtl; }
.sheet-table th, .sheet-table td {
  border-bottom: 1px solid var(--border);
  padding: 10px 12px;
  text-align: right;
  unicode-bidi: plaintext;
}
.sheet-table th { color: var(--dim); font-size: 12px; }
.sheet-table tr:hover td { background: var(--surface-alt); }

/* دایره رتبه و ارزش خالص — مثل اسپیس */
.rank-circle {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: var(--surface-alt);
  color: var(--text);
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}
.rank-circle.top { background: var(--amber); color: #fff; }
.worth { color: var(--amber); font-weight: 800; font-size: 18px; font-variant-numeric: tabular-nums; }

/* جدول امتیاز کارتی — مثل اسپیس */
.leader-list { display: grid; gap: 12px; }
.leader-row {
  display: flex;
  align-items: center;
  gap: 14px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 14px 16px;
}
.leader-main { flex: 1; min-width: 0; }
.leader-main b { display: block; font-size: 18px; font-weight: 800; }
.leader-main span { color: var(--dim); font-size: 14px; }
.leader-worth { text-align: left; flex-shrink: 0; }
.leader-worth span { display: block; font-size: 12px; color: var(--dim); }
.leader-worth b { font-size: 20px; font-weight: 800; color: var(--amber); font-variant-numeric: tabular-nums; }
.leader-del { flex-shrink: 0; }

/* مجموعه تست */
.testset-cap { padding: 8px 10px; font-size: 13px; color: var(--dim); }

/* عکس‌های تست در اجرای تست — دراپ‌دان بسته به‌صورت پیش‌فرض */
.run-photos {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 12px 16px;
  margin-top: 18px;
}
.run-photos > summary {
  cursor: pointer;
  font-size: 18px;
  font-weight: 900;
}
.run-photos .results { margin-top: 14px; }
.badge {
  display: inline-block;
  border-radius: 999px;
  padding: 2px 10px;
  font-size: 12px;
  font-weight: 700;
}
.badge.free { background: var(--surface-alt); color: var(--accent); }
.badge.sold { background: var(--surface-alt); color: var(--red); }

.seed-card {
  width: min(640px, 100%);
  margin-inline-end: auto;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 28px 22px;
  text-align: right;
}
.seed-card h2 { margin: 6px 0 8px; font-size: 22px; font-weight: 900; }
.seed-options {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin: 18px 0 14px;
}
.seed-opt {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px 10px;
  cursor: pointer;
  font: inherit;
  color: var(--text);
  text-align: center;
  font-size: 28px;
  font-weight: 800;
}
.seed-opt span {
  display: block;
  margin-top: 6px;
  font-size: 13px;
  font-weight: 500;
  color: var(--dim);
}
.seed-opt:hover { border-color: var(--amber); }
.seed-result {
  margin: 8px 0 0;
  font-size: 22px;
  color: var(--amber);
  text-align: right;
}

@media (max-width: 1100px) {
  .classes { grid-template-columns: 1fr; }
  .seed-options { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .stats { grid-template-columns: repeat(3, minmax(0, 1fr)); }
}

.comp-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin-bottom: 8px; }
.comp-label { display: block; margin: 12px 0; color: var(--dim); font-size: 14px; }
.comp-label input, .comp-label select {
  width: 100%; margin-top: 6px; background: var(--surface); border: 1px solid var(--border);
  color: var(--text); border-radius: var(--radius); padding: 10px 12px; font: inherit; text-align: right;
}
.comp-h { margin: 26px 0 10px; font-size: 18px; font-weight: 900; }
#detail-group, #test-group, #buy-group, #buy-class, #run-group, #run-arch, #run-epochs, #all-arch, #all-epochs, #all-prefix, #epochs, #batch, #photo-search, #photo-class-filter, #photo-pool-filter, #photo-view-mode, #testset-set, #buy-test-group, #q-group, #ms-group, #ms-history-filter {
  background: var(--surface); border: 1px solid var(--border); color: var(--text);
  border-radius: var(--radius); padding: 10px 12px; font: inherit;
}
@media (max-width: 1100px) { .comp-grid { grid-template-columns: 1fr; } }

.chart-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 16px;
  margin-top: 18px;
}
.chart-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 12px;
}
.chart-wrap {
  width: 100%;
  overflow-x: auto;
}
.chart-svg {
  display: block;
  min-width: 100%;
  height: auto;
}
.chart-bar {
  transition: opacity 0.15s ease;
}
.chart-bar:hover {
  opacity: 0.82;
}

/* بخش خرید سوال و نمره‌دهی مصحح */
.q-active-list {
  display: grid;
  gap: 10px;
  margin-top: 10px;
}
.q-item {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: var(--radius);
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.q-item-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.q-item-head b {
  font-size: 16px;
  font-weight: 800;
}
.q-item-meta {
  font-size: 12px;
  color: var(--dim);
}
.q-item-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.q-score-input {
  width: 120px;
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: var(--radius);
  padding: 8px 10px;
  font: inherit;
  text-align: right;
}
.q-item.is-submitted {
  border-style: dashed;
  border-color: var(--amber);
}
.q-submitted-toggle {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 700;
  color: var(--text);
  cursor: pointer;
  user-select: none;
}
.q-submitted-toggle input[type="checkbox"] {
  width: 17px;
  height: 17px;
  accent-color: var(--amber);
  cursor: pointer;
  margin: 0;
}

/* جدول همه خریدها و اتفاق‌ها */
.bought-toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.bought-toolbar input {
  flex: 1 1 240px;
  width: auto;
}
.bought-toolbar select {
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: var(--radius);
  padding: 11px 12px;
  font: inherit;
  min-width: 165px;
}
.sort-th {
  cursor: pointer;
  user-select: none;
  white-space: nowrap;
}
.sort-th:hover {
  color: var(--text);
}
.sort-th.active {
  color: var(--accent);
  font-weight: 800;
}
.sort-ind {
  display: inline-block;
  margin-inline-start: 4px;
  font-size: 10px;
}
.event-thumb {
  width: 56px;
  height: 56px;
  object-fit: cover;
  border-radius: 10px;
  display: block;
}
.event-icon {
  width: 56px;
  height: 56px;
  border-radius: 10px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 800;
  color: var(--accent);
  text-align: center;
  padding: 4px;
}
.event-icon.sell,
.event-icon.sell_question,
.event-icon.manual_sub {
  color: var(--red);
}
.event-icon.manual_add {
  color: var(--accent);
}
.ms-quick-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 6px;
}
.ms-chip {
  min-height: 30px;
  padding: 4px 12px;
  font-size: 13px;
}
.event-icon.buy_question {
  color: var(--amber);
}
.badge.info {
  background: var(--surface-alt);
  color: var(--amber);
}
.delta-pos {
  color: var(--accent);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  direction: ltr;
  display: inline-block;
}
.delta-neg {
  color: var(--red);
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  direction: ltr;
  display: inline-block;
}
.comp-check {
  display: flex;
  align-items: center;
  gap: 10px;
  cursor: pointer;
  color: var(--text);
}
.comp-check input[type="checkbox"] {
  width: 18px;
  height: 18px;
  margin-top: 0;
  accent-color: var(--accent);
  flex-shrink: 0;
}
.event-icon.test_score {
  color: var(--accent);
}
#all-reward-per-photo {
  background: var(--surface);
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: var(--radius);
  padding: 10px 12px;
  font: inherit;
}
```

## .dockerignore

```text
.git
.gitignore
.dockerignore
__pycache__
*.pyc
.venv
venv
dataset
models
userdata
*.pt
*.pth
README.md
docker-compose.yml
run.bat
app.py
```

## .gitignore

```text
__pycache__/
*.py[cod]
.venv/
venv/
.env
.DS_Store
dataset/
dataset_groups/
models/
userdata/
data/
sheet_config.json
~$*.xlsx
*.pt
*.pth
.idea/
.vscode/
```

## Dockerfile

```dockerfile
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --upgrade pip \
    && pip install torch==2.7.0+cpu torchvision==0.22.0+cpu \
        --extra-index-url https://download.pytorch.org/whl/cpu \
    && pip install -r requirements.txt

COPY server.py model_engine.py competition.py accounts.py passwords.xlsx ./
COPY static ./static

RUN mkdir -p dataset dataset_groups models userdata data all-photo test \
    && mkdir -p dataset/class_0 dataset/class_1 dataset/class_2

EXPOSE 7860

CMD ["python", "-m", "uvicorn", "server:app", "--host", "0.0.0.0", "--port", "7860"]
```

## README.md

````markdown
# مسابقه خرید و فروش عکس

وب‌اپ مسابقه برای خرید و فروش عکس‌های شماره‌دار، مدیریت دارایی هر گروه و
آموزش مدل دسته‌بند روی عکس‌های خریده‌شده. **بدون گوگل‌شیت** — همه‌چیز از صفر
داخل خود سایت ساخته و خوانده می‌شود و مرجع داده **دیتابیس SQLite**
(`data/competition.db`) است.

مدل یک CNN کوچک PyTorch (`SmallCNN`) است که از صفر ترین می‌شود؛ ورودی
`128×128` و خروجی یکی از ۳ دسته است. مدل سراسری روی همه عکس‌های خریده‌شده
(به‌علاوه عکس‌های دستی تب آموزش) آموزش می‌بیند و هر گروه هم می‌تواند مدل
خودش را فقط با عکس‌هایی که خریده آموزش بدهد.

## پیش‌نیاز

- Python 3.11+ (محلی)
- یا Docker

## اجرا با Docker (پیشنهادی)

از پوشهٔ پروژه:

```bash
docker compose up --build
```

بعد مرورگر را باز کن:

http://127.0.0.1:7860

توقف:

```bash
docker compose down
```

## اجرای محلی بدون Docker

```bash
python -m pip install torch torchvision
python -m pip install -r requirements.txt
python -m uvicorn server:app --host 127.0.0.1 --port 7860
```

## جریان مسابقه

### ۱) عکس‌ها را در پوشه‌ها بگذار

- `all-photo/` — همه عکس‌های قابل خرید، با شماره در اسم فایل:
  `1.jpg`، `12.jpg` یا `photo-12.jpg` (اولین عدد اسم فایل شماره عکس است).
  سایت با دکمه «اسکن دوباره all-photo» پوشه را می‌خواند.
  مجموعه فعلی ۱۲۰ عکس در سه دسته است: **۱ تا ۴۰ روباه** (دسته ۰)،
  **۴۱ تا ۸۰ راکون** (دسته ۱)، **۸۱ تا ۱۲۰ پاندای قرمز** (دسته ۲).
  دسته هر عکس موقع اسکن از روی شماره‌اش حساب می‌شود؛ اگر عکسی با دسته
  اشتباه ثبت شده باشد، اسکن دوباره آن را اصلاح می‌کند.
  عکس‌ها عمداً شبیه هم انتخاب شده‌اند (کادر و پس‌زمینه مشابه، رنگ
  قهوه‌ای-قرمز، حیوان واضح در مرکز) تا تشخیص دسته از روی عکس به‌سادگی
  ممکن نباشد و مدل واقعاً ویژگی‌های حیوان را یاد بگیرد؛ از عکس‌های
  داخل قفس، سیاه‌سفید، و گونه‌های مشابه ولی متفاوت (مثل سگ راکونی)
  استفاده نشده است. روباه از دیتاست Fox سایت images.cv، راکون و
  پاندای قرمز از Openverse (عکس‌های دارای مجوز آزاد) گرفته شده‌اند.
- `test/` — عکس‌های تست (۲۵ تا از هر دسته، ۷۵ تا در مجموع).
  سیستم خودش از پوشه می‌خواند؛ لازم نیست دستی آپلود کنی. اگر عکس تست
  داخل زیرپوشه‌ای به اسم یکی از دسته‌ها باشد
  (مثلاً `test/class_0/101.jpg`)، دقت تست هم حساب می‌شود.
- `test-hard/` — «تست سخت» (۵ تا از هر دسته، ۱۵ تا در مجموع): عکس‌های
  سیاه‌سفید، رنگ‌های غیرمعمول (روباه سفید، سیاه، خاکستری، فنک)، ژست‌های
  عجیب و حیوان کوچک در کادر — همه با برچسب درست، ولی عمداً سخت. در
  تب «اجرای تست»، «مجموعه تست» و «اجرای تست همه تیم‌ها» یک انتخاب
  «مجموعه تست» هست با سه حالت — تست معمولی (۷۵ عکس)، تست سخت
  (۱۵ عکس) و هر دو (۹۰ عکس) — که پیش‌فرضش تست معمولی است؛ نتیجه در
  تاریخچه با برچسب «معمولی»، «تست سخت» یا «معمولی + سخت» ثبت می‌شود.

### ۲) گروه‌ها

گروه‌ها همان حساب‌های `boy-1` تا `boy-20` و `girl-1` تا `girl-20`
(از `passwords.xlsx`) هستند و با اولین اجرای سرور در دیتابیس ساخته می‌شوند؛
ادمین می‌تواند از API گروه سفارشی هم بسازد. سرمایه شروع پیش‌فرض هر گروه
**۱۰۰۰** است (از تب مسابقه قابل تغییر است؛ فقط روی گروه‌های تازه‌ساخته اثر
می‌گذارد). حذف تیم هم ممکن است (دکمه «حذف این تیم» کنار دارایی گروه):
فقط تیمی که هیچ عکسی ندارد حذف می‌شود؛ تیمی که عکس دارد اول باید
عکس‌هایش را به بانک پس بدهد. حذف تیم دائمی است: شناسه تیم حذف‌شده در
جدول `deleted_groups` در همان دیتابیس SQLite ثبت می‌شود و با ری‌استارت
سرور هم دوباره ساخته نمی‌شود. اگر همان شناسه را دوباره به‌عنوان تیم جدید
بسازی، از جدول حذف‌شده‌ها درمی‌آید و تیم برمی‌گردد.

### ۳) ثبت خرید

از تب **مسابقه**: گروه را انتخاب کن، شماره عکس‌ها را بنویس (تکی یا بازه،
مثلاً `5, 12-15`)، دسته عکس‌ها را برای آموزش مدل گروه انتخاب کن و
**ثبت خرید** را بزن. قیمت پیش‌فرض هر عکس **۱۰۰** است؛ می‌توانی موقع خرید
قیمت دیگری بدهی یا قیمت یک عکس را جداگانه عوض کنی.

موقع ثبت خرید، در یک تراکنش اتمی چک می‌شود:
عکس در `all-photo` هست و پول گروه کافی است (هر عکس را چند گروه و حتی یک
گروه چندبار می‌تواند بخرد). اگر یکی از عکس‌ها نشد، هیچ‌کدام خریده نمی‌شود
و فایلی هم روی دیسک باقی نمی‌ماند. برای شماره‌های ۱ تا ۱۲۰ دسته واقعی عکس
از روی شماره‌اش اعمال می‌شود و کپی یکتای آن خرید به دیتاست آموزشی آن گروه
و به دیتاست سراسری اضافه می‌شود و ردیف خرید در دفتر ثبت می‌شود.

### ۴) فروش

**فروش برگشتی به بانک** با نرخ پیش‌فرض **۸۰٪** قیمت خرید انجام می‌شود؛
با فروش هر شماره، یک نسخه از دارایی همان گروه کم می‌شود و فقط کپی همان نسخه
از دیتاست گروه و دیتاست سراسری حذف می‌شود (بدون دست زدن به نسخه‌های سایر
گروه‌ها یا نسخه‌های دیگر همان گروه).

### ۵) دارایی هر گروه

برای هر گروه: موجودی نقد، عکس‌های خریده‌شده، کل خرید، ارزش دارایی
(جمع قیمت خرید عکس‌ها)، **ارزش خالص = نقد + ارزش دارایی**، تاریخچه کامل
خرید و فروش (دفتر)، و بهترین دقت تست مدل گروه. جدول امتیاز گروه‌ها را
بر اساس ارزش خالص مرتب می‌کند. خروجی اکسل (`گروه‌ها`، `دارایی‌ها`،
`دفتر خرید و فروش`) از تب مسابقه قابل دانلود است.

### ۶) آموزش و تست

- **مدل سراسری:** تب آموزش مدل — روی همه عکس‌های خریده‌شده + عکس‌های دستی.
- **مدل هر گروه:** از تب مسابقه، گروه را انتخاب کن و «آموزش مدل گروه»
  را بزن (هر دسته حداقل ۱ عکس خریده‌شده لازم دارد).
- **تست از پوشه:** از تب مسابقه، گروه (یا مدل سراسری) را انتخاب کن و
  «تست پوشه test» را بزن؛ برای هر عکس شماره، برچسب و درصد اطمینان می‌آید
  و نتیجه در دیتابیس ثبت می‌شود.
- **صفحه «اجرای تست»:** تب جداگانه برای اجرای کامل تست یک تیم — تیم را
  انتخاب کن، تعداد عکس‌های خریده‌شده‌اش در هر دسته را ببین، و با یک
  دکمه «آموزش مدل تیم و اجرای تست» اول مدل فقط با عکس‌های همان تیم
  آموزش می‌بیند و بعد هر ۷۵ عکس تست روی آن اجرا می‌شود؛ پیشرفت آموزش
  زنده نشان داده می‌شود و نتیجه هر عکس (برچسب واقعی در برابر پیش‌بینی
  مدل، درست/غلط) و دقت کلی می‌آید و در سوابق تست تیم ثبت می‌شود.
- تب **تست و برچسب** قدیمی هم هست: عکس تست را دستی وارد کن و برچسب بگیر.

## ساختار پروژه

| فایل | نقش |
| --- | --- |
| `server.py` | API و سرو کردن رابط وب |
| `competition.py` | منطق مسابقه روی SQLite: گروه، عکس، خرید/فروش، دفتر، خروجی اکسل |
| `data/competition.db` | مرجع داده مسابقه (دیتابیس SQLite) |
| `static/` | رابط گرافیکی مرورگر |
| `model_engine.py` | معماری CNN، آموزش، پیش‌بینی |
| `all-photo/` | عکس‌های قابل خرید (شماره‌دار) |
| `test/` | عکس‌های تست (خوانده‌شده از پوشه) |
| `dataset_groups/<گروه>/class_0..2` | عکس‌های خریده‌شده هر گروه، به تفکیک دسته |
| `dataset/class_0..2` | دیتاست سراسری (خریدها + آپلود دستی) |
| `models/` | وزن ذخیره‌شدهٔ مدل (سراسری و هر گروه) |
| `userdata/<user>/photos` | آلبوم عکس هر فرد |
| `app.py` | رابط دسکتاپ قدیمی (اختیاری) |

## API مسابقه

- `GET /api/competition/state` وضعیت مسابقه و تنظیمات
- `POST /api/competition/rescan` اسکن دوباره `all-photo`
- `GET /api/competition/photos` لیست عکس‌ها با وضعیت و مالک
- `GET /api/competition/photos/{number}/image` عکس شماره‌دار
- `GET /api/competition/groups` جدول امتیاز گروه‌ها
- `GET /api/competition/groups/{id}` دارایی و دفتر یک گروه
- `POST /api/competition/buy` ثبت خرید (`group_id`, `numbers`, `class_index`, `price?`)
- `POST /api/competition/sell` فروش برگشتی (`group_id`, `numbers`)
- `POST /api/competition/settings` تنظیم سرمایه شروع، قیمت پیش‌فرض، نرخ فروش
- `POST /api/competition/train/{group_id}` آموزش مدل گروه
- `POST /api/competition/test-folder` تست پوشه `test` با مدل گروه یا سراسری
- `GET /api/competition/export.xlsx` خروجی اکسل گروه‌ها، دارایی‌ها و دفتر

## API قبلی (آموزش دستی)

- `GET /api/state` وضعیت دسته‌ها و آموزش
- `POST /api/classes` اسامی سه دسته (JSON array)
- `POST /api/upload/{0|1|2}` آپلود گروهی عکس برای یک دسته
- `POST /api/train` شروع آموزش سراسری (`epochs`, `batch_size`)
- `POST /api/predict` برچسب‌گذاری گروهی فایل‌های تست

## نکات

- فرمت‌های مجاز: `jpg`, `jpeg`, `png`, `webp`, `bmp`, `gif`
- اگر دقت بد بود، عکس بیشتر بگذار یا دور آموزش را بالا ببر.
- GPU لازم نیست؛ روی CPU هم کار می‌کند (کندتر).
- دیتابیس، عکس‌ها و مدل‌ها روی دیسک می‌مانند (در Docker با volume).
````

## docker-compose.yml

```yaml
services:
  web:
    build: .
    ports:
      - "7860:7860"
    volumes:
      - ./dataset:/app/dataset
      - ./dataset_groups:/app/dataset_groups
      - ./models:/app/models
      - ./userdata:/app/userdata
      - ./data:/app/data
      - ./all-photo:/app/all-photo
      - ./test:/app/test
    container_name: batch-photo-classifier
```

## requirements.txt

```text
Pillow>=10.0.0
numpy>=1.26.0
fastapi>=0.115.0
uvicorn>=0.32.0
python-multipart>=0.0.12
openpyxl>=3.1.2
itsdangerous>=2.2.0
```

## run.bat

```batch
@echo off
cd /d "%~dp0"
python -m pip install torch torchvision
python -m pip install -r requirements.txt
python -m uvicorn server:app --host 127.0.0.1 --port 7860
pause
```
