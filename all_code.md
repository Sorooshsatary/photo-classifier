# Photo Classifier - All Project Code

## Table of Contents

- [accounts.py](#accountspy)
- [app.py](#apppy)
- [competition.py](#competitionpy)
- [model_engine.py](#model-enginepy)
- [run_batch_test.py](#run-batch-testpy)
- [server.py](#serverpy)
- [trace_epochs.py](#trace-epochspy)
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
- خرید: در یک تراکنش دیتابیس انجام می‌شود؛ عکس فقط به یک گروه فروخته می‌شود،
  پول گروه کم می‌شود، عکس به دیتاست آموزشی آن گروه (به دسته انتخاب‌شده) و به
  دیتاست سراسری کپی می‌شود و ردیف دفتر ثبت می‌شود.
- فروش: برگشت به بانک با نرخ sellback_rate ضربدر قیمت خرید.
"""
from __future__ import annotations

import contextlib
import json
import re
import shutil
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from model_engine import SUPPORTED_EXTS, list_images

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
ALL_PHOTO = ROOT / "all-photo"
TEST_DIR = ROOT / "test"
GROUP_DATASET = ROOT / "dataset_groups"
DB_PATH = DATA_DIR / "competition.db"
# تیم‌های حذف‌شده در جدول deleted_groups در همین SQLite ثبت می‌شوند تا با
# ری‌استارت سرور دوباره ساخته نشوند.

DEFAULT_SETTINGS = {
    "starting_capital": "1000",
    "default_photo_price": "100",
    "sellback_rate": "0.8",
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
            CREATE TABLE IF NOT EXISTS holdings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                group_id TEXT NOT NULL,
                photo_number INTEGER NOT NULL,
                bought_price REAL NOT NULL,
                class_index INTEGER NOT NULL,
                bought_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS deleted_groups (
                id TEXT PRIMARY KEY, deleted_at TEXT NOT NULL);
            """
        )
        # مهاجرت دیتابیس‌های قدیمی: ستون‌های درست/دارای برچسب و دور آموزش را اضافه کن
        existing = [r[1] for r in conn.execute("PRAGMA table_info(test_runs)").fetchall()]
        for col in ("correct", "scored"):
            if col not in existing:
                conn.execute(f"ALTER TABLE test_runs ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0")
        if "epochs" not in existing:
            conn.execute("ALTER TABLE test_runs ADD COLUMN epochs INTEGER")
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


def get_settings() -> dict:
    init_db()
    with _connect() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    out = dict(DEFAULT_SETTINGS)
    out.update({r["key"]: r["value"] for r in rows})
    return {
        "starting_capital": float(out["starting_capital"]),
        "default_photo_price": float(out["default_photo_price"]),
        "sellback_rate": float(out["sellback_rate"]),
    }


def set_settings(**kwargs) -> dict:
    init_db()
    allowed = {"starting_capital", "default_photo_price", "sellback_rate"}
    parsed: dict[str, str] = {}
    for key, value in kwargs.items():
        if key not in allowed or value is None:
            continue
        num = float(value)
        if key in ("starting_capital", "default_photo_price") and num < 0:
            raise ValueError("مقدار نمی‌تواند منفی باشد.")
        if key == "sellback_rate" and not (0.0 <= num <= 1.0):
            raise ValueError("نرخ فروش برگشتی باید بین ۰ تا ۱ باشد.")
        parsed[key] = str(num)
    with _lock, _connect() as conn:
        for key, value in parsed.items():
            conn.execute(
                "INSERT INTO settings(key, value) VALUES(?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, value),
            )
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


def ensure_group(group_id: str, name: str | None = None) -> dict:
    init_db()
    group_id = str(group_id).strip()
    if not group_id:
        raise ValueError("شناسه گروه خالی است.")
    # ساخت دوبارهٔ یک تیم حذف‌شده یعنی برگرداندنش: از لیست حذف‌شده‌ها درمی‌آید.
    deleted = _load_deleted_groups()
    if group_id in deleted:
        deleted.discard(group_id)
        _save_deleted_groups(deleted)
    settings = get_settings()
    with _lock, _connect() as conn:
        row = conn.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO groups(id, name, cash, starting_capital, created_at) "
                "VALUES(?, ?, ?, ?, ?)",
                (group_id, name or group_id, settings["starting_capital"],
                 settings["starting_capital"], _now()),
            )
            row = conn.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone()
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
    gid = str(group_id).strip()
    if not gid:
        raise ValueError("شناسه گروه خالی است.")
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
    return group_portfolio(gid)


def delete_group(group_id: str) -> dict:
    """حذف یک تیم. فقط وقتی ممکن است که تیم هیچ عکسی نداشته باشد؛
    در غیر این صورت اول باید عکس‌هایش را به بانک پس بدهد."""
    init_db()
    group_id = str(group_id).strip()
    if not group_id:
        raise ValueError("شناسه گروه خالی است.")
    with _lock, _connect() as conn:
        _group_row(conn, group_id)
        owned = conn.execute(
            "SELECT COUNT(*) FROM holdings WHERE group_id=?", (group_id,)
        ).fetchone()[0]
        if owned:
            raise ValueError(
                f"این تیم هنوز {owned} عکس دارد؛ اول عکس‌هایش را به بانک پس بده.")
        conn.execute("DELETE FROM holdings WHERE group_id=?", (group_id,))
        conn.execute(
            "DELETE FROM test_run_items WHERE run_id IN "
            "(SELECT id FROM test_runs WHERE group_id=?)", (group_id,))
        conn.execute("DELETE FROM test_runs WHERE group_id=?", (group_id,))
        conn.execute("DELETE FROM groups WHERE id=?", (group_id,))
    # ثبت در فایل حذف‌شده‌ها تا با ری‌استارت سرور دوباره ساخته نشود.
    deleted = _load_deleted_groups()
    deleted.add(group_id)
    _save_deleted_groups(deleted)
    shutil.rmtree(GROUP_DATASET / group_id, ignore_errors=True)
    return {"deleted": group_id}


def _group_row(conn, group_id: str):
    row = conn.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone()
    if row is None:
        raise ValueError(f"گروه پیدا نشد: {group_id}")
    return row


def class_for_number(number: int) -> int | None:
    """دسته واقعی عکس از روی شماره‌اش: ۱–۴۰ روباه (۰)، ۴۱–۸۰ راکون (۱)، ۸۱–۱۲۰ پاندای قرمز (۲)."""
    if 1 <= number <= 40:
        return 0
    if 41 <= number <= 80:
        return 1
    if 81 <= number <= 120:
        return 2
    return None


def rescan_photos() -> dict:
    """all-photo/ را اسکن کن؛ عکس جدید را با قیمت پیش‌فرض اضافه کن.

    دسته هر عکس از روی شماره‌اش حساب می‌شود، پس عکس‌های قدیمی که با
    دسته پیش‌فرض ۰ ثبت شده‌اند هم اینجا اصلاح می‌شوند. اگر عکس فروخته‌شده‌ای
    دسته‌اش عوض شد، کپی‌هایش در پوشه‌های دیتاست هم به دسته درست منتقل می‌شوند
    تا فروش برگشتی بعدی از جای درست پاکشان کند.
    """
    init_db()
    settings = get_settings()
    ALL_PHOTO.mkdir(parents=True, exist_ok=True)
    TEST_DIR.mkdir(parents=True, exist_ok=True)
    added, updated, skipped = 0, 0, 0
    with _lock, _connect() as conn:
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
                if cls is not None and int(row["class_index"]) != cls:
                    source = ALL_PHOTO / row["rel_path"]
                    holders = conn.execute(
                        "SELECT DISTINCT group_id FROM holdings WHERE photo_number=?",
                        (number,),
                    ).fetchall()
                    if source.is_file():
                        for h in holders:
                            _remove_from_datasets(h["group_id"], number, int(row["class_index"]))
                            _copy_to_datasets(h["group_id"], number, source, cls)
                    conn.execute(
                        "UPDATE holdings SET class_index=? WHERE photo_number=?",
                        (cls, number),
                    )
                    conn.execute(
                        "UPDATE photos SET class_index=? WHERE number=?", (cls, number)
                    )
                    touched = True
                if touched:
                    updated += 1
    total = len(list_images(ALL_PHOTO))
    return {"added": added, "updated": updated, "skipped_no_number": skipped,
            "files_in_folder": total}


def list_photos(status: str | None = None) -> list[dict]:
    """همه عکس‌ها با تعداد خریدشان (چند نسخه الان دست تیم‌هاست)."""
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT p.*, COALESCE((SELECT COUNT(*) FROM holdings h "
            "WHERE h.photo_number = p.number), 0) AS purchase_count "
            "FROM photos p ORDER BY p.number"
        ).fetchall()
    return [dict(r) for r in rows]


def list_all_holdings() -> list[dict]:
    """دارایی همه تیم‌ها، تجمیع‌شده برای هر (تیم، عکس)."""
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT h.group_id, h.photo_number, COUNT(*) AS quantity, "
            "SUM(h.bought_price) AS total_paid, MAX(h.class_index) AS class_index, "
            "p.filename, p.price FROM holdings h "
            "JOIN photos p ON p.number = h.photo_number "
            "GROUP BY h.group_id, h.photo_number ORDER BY h.photo_number, h.group_id"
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
    return get_photo(number)


def _copy_to_datasets(group_id: str, number: int, source: Path, class_index: int) -> None:
    for dest_root in (GROUP_DATASET / group_id / f"class_{class_index}",
                      ROOT / "dataset" / f"class_{class_index}"):
        dest_root.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, dest_root / f"{group_id}_{number}{source.suffix.lower()}")


def _remove_from_datasets(group_id: str, number: int, class_index: int) -> None:
    for dest_root in (GROUP_DATASET / group_id / f"class_{class_index}",
                      ROOT / "dataset" / f"class_{class_index}"):
        for path in dest_root.glob(f"{group_id}_{number}.*"):
            path.unlink(missing_ok=True)


def buy_photos(group_id: str, numbers_text: str, class_index: int = 0,
               price_override: float | None = None) -> dict:
    """خرید چند عکس در یک تراکنش؛ اگر یکی نشد، هیچ‌کدام انجام نمی‌شود.

    هر عکس را هر تیم می‌تواند بخرد، حتی اگر تیم دیگری هم خریده باشد؛
    هر خرید یک نسخه جدا در دارایی آن تیم است (خرید دوباره همان عکس برای
    همان تیم هم با ثبت دوباره فرم ممکن است).
    """
    if class_index not in (0, 1, 2):
        raise ValueError("دسته باید ۰، ۱ یا ۲ باشد.")
    numbers = parse_numbers(numbers_text)
    if not numbers:
        raise ValueError("هیچ شماره عکسی ندادی.")
    init_db()
    with _lock, _connect() as conn:
        group = _group_row(conn, str(group_id).strip())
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
            price = float(price_override) if price_override is not None else float(row["price"])
            if price < 0:
                raise ValueError("قیمت نمی‌تواند منفی باشد.")
            total += price
            plan.append((dict(row), price, source))
        if cash < total:
            raise ValueError(
                f"موجودی گروه {cash:.0f} است ولی مجموع خرید {total:.0f} است.")
        bought = []
        for photo, price, source in plan:
            cash -= price
            conn.execute(
                "INSERT INTO holdings(group_id, photo_number, bought_price, "
                "class_index, bought_at) VALUES(?, ?, ?, ?, ?)",
                (group["id"], photo["number"], price, class_index, _now()),
            )
            conn.execute(
                "UPDATE groups SET cash=? WHERE id=?", (cash, group["id"])
            )
            conn.execute(
                "INSERT INTO transactions(group_id, photo_number, type, price, "
                "balance_after, created_at) VALUES(?, ?, 'buy', ?, ?, ?)",
                (group["id"], photo["number"], price, cash, _now()),
            )
            _copy_to_datasets(group["id"], photo["number"], source, class_index)
            bought.append({**photo, "price_paid": price, "class_index": class_index})
        return {"group": group["id"], "bought": bought, "total": total,
                "cash_after": cash}


def sell_photos(group_id: str, numbers_text: str) -> dict:
    """فروش برگشتی به بانک با نرخ sellback_rate؛ هر شماره یک نسخه پس می‌دهد."""
    numbers = parse_numbers(numbers_text)
    if not numbers:
        raise ValueError("هیچ شماره عکسی ندادی.")
    settings = get_settings()
    rate = settings["sellback_rate"]
    init_db()
    with _lock, _connect() as conn:
        group = _group_row(conn, str(group_id).strip())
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
            conn.execute("DELETE FROM holdings WHERE id=?", (row["id"],))
            conn.execute("UPDATE groups SET cash=? WHERE id=?", (cash, group["id"]))
            conn.execute(
                "INSERT INTO transactions(group_id, photo_number, type, price, "
                "balance_after, created_at) VALUES(?, ?, 'sell', ?, ?, ?)",
                (group["id"], number, price, cash, _now()),
            )
            remaining = conn.execute(
                "SELECT COUNT(*) FROM holdings WHERE group_id=? AND photo_number=? AND class_index=?",
                (group["id"], number, int(row["class_index"])),
            ).fetchone()[0]
            if not remaining:
                _remove_from_datasets(group["id"], number, int(row["class_index"]))
            sold.append({"number": number, "price": price})
        return {"group": group["id"], "sold": sold, "total": total,
                "cash_after": cash, "sellback_rate": rate}


def group_portfolio(group_id: str) -> dict:
    init_db()
    with _connect() as conn:
        group = _group_row(conn, str(group_id).strip())
        holdings = conn.execute(
            "SELECT h.photo_number AS number, COUNT(*) AS quantity, "
            "SUM(h.bought_price) AS bought_price, MAX(h.class_index) AS class_index, "
            "p.filename FROM holdings h JOIN photos p ON p.number = h.photo_number "
            "WHERE h.group_id=? GROUP BY h.photo_number ORDER BY h.photo_number",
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
            "SELECT accuracy FROM test_runs WHERE group_id=? AND accuracy IS NOT NULL "
            "ORDER BY id DESC LIMIT 1", (group["id"],)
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
    with _connect() as conn:
        if group_id:
            rows = conn.execute(
                "SELECT * FROM transactions WHERE group_id=? ORDER BY id DESC LIMIT ?",
                (group_id, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM transactions ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
    return [dict(r) for r in rows]


def record_test_run(group_id: str | None, model: str, results: list[dict],
                    accuracy: float | None, correct: int | None = None,
                    scored: int | None = None, epochs: int | None = None) -> dict:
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
            "accuracy, correct, scored, epochs, created_at) "
            "VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (group_id, model, len(results),
             sum(confs) / len(confs) if confs else None,
             json.dumps(counts, ensure_ascii=False),
             accuracy, correct, scored, epochs, _now()),
        )
        run_id = cur.lastrowid
        for r in results:
            conn.execute(
                "INSERT INTO test_run_items(run_id, photo_number, file, label, "
                "predicted_index, truth, confidence) VALUES(?, ?, ?, ?, ?, ?, ?)",
                (run_id, r.get("number"), r.get("file") or "",
                 r.get("label", "?"), r.get("index"), r.get("truth"),
                 r.get("confidence")),
            )
    return {"id": run_id, "group_id": group_id, "model": model,
            "total": len(results), "counts": counts, "accuracy": accuracy,
            "correct": correct, "scored": scored, "epochs": epochs}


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


def export_xlsx(path: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    boards = leaderboard()
    wb = Workbook()
    header_fill = PatternFill("solid", fgColor="E8C07A")
    header_font = Font(bold=True)

    def sheet(title: str, headers: list[str], rows: list[list]):
        ws = wb.active if title == "گروه‌ها" else wb.create_sheet(title)
        ws.title = title
        ws.append(headers)
        for cell in ws[1]:
            cell.font = header_font
            cell.fill = header_fill
        for row in rows:
            ws.append(row)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 18

    sheet("گروه‌ها",
          ["گروه", "موجودی نقد", "تعداد عکس", "ارزش دارایی", "ارزش خالص",
           "کل خرید", "کل فروش", "بهترین دقت تست"],
          [[b["id"], b["cash"], b["holdings_count"], b["holdings_value"],
            b["net_worth"], b["total_spent"], b["total_earned_sell"],
            b["best_accuracy"]] for b in boards])
    sheet("دارایی‌ها", ["شماره عکس", "مالک", "تعداد", "قیمت خرید", "دسته", "فایل"],
          [[h["number"], b["id"], h["quantity"], h["bought_price"], h["class_index"],
            h["filename"]]
           for b in boards for h in b["holdings"]])
    sheet("دفتر خرید و فروش",
          ["گروه", "شماره عکس", "نوع", "قیمت", "موجودی بعد", "تاریخ"],
          [[t["group_id"], t["photo_number"], t["type"], t["price"],
            t["balance_after"], t["created_at"]] for t in ledger(limit=5000)])
    wb.save(path)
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
from torch.utils.data import DataLoader, Subset
from torchvision import datasets, models, transforms

IMAGE_SIZE = 128
SEED = 42
MODEL_NAME = "image_classifier.pt"
LABELS_NAME = "labels.json"
SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}

MODEL_ARCHS = {
    "small_cnn": {"label": "SmallCNN", "image_size": 128},
    "mobilenet_v3": {"label": "MobileNetV3", "image_size": 224},
    "resnet18": {"label": "ResNet18", "image_size": 224},
}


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


class SmallCNN(nn.Module):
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


def _build_model(arch: str, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
    if arch == "small_cnn":
        return SmallCNN(num_classes=num_classes)
    if arch == "mobilenet_v3":
        weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        net = models.mobilenet_v3_small(weights=weights)
        for p in net.parameters():
            p.requires_grad = False
        in_features = net.classifier[-1].in_features
        net.classifier[-1] = nn.Linear(in_features, num_classes)
        return net
    if arch == "resnet18":
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        net = models.resnet18(weights=weights)
        for p in net.parameters():
            p.requires_grad = False
        net.fc = nn.Linear(net.fc.in_features, num_classes)
        return net
    raise ValueError(f"معماری مدل پشتیبانی نمی‌شود: {arch}")


def train_transforms(image_size: int = IMAGE_SIZE) -> transforms.Compose:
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
    return transforms.Compose(
        [
            transforms.Resize((image_size, image_size)),
            transforms.ToTensor(),
            transforms.Normalize([0.485, 0.456, 0.406], [0.229, 0.224, 0.225]),
        ]
    )


class ImageClassifier:
    def __init__(self, work_dir: Path) -> None:
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.model_path = work_dir / MODEL_NAME
        self.labels_path = work_dir / LABELS_NAME
        self.class_names: list[str] = ["دسته ۱", "دسته ۲", "دسته ۳"]
        self.arch: str = "small_cnn"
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
            arch = payload.get("arch", "small_cnn")
            if arch not in MODEL_ARCHS:
                arch = "small_cnn"
            self.arch = arch
            self.model = _build_model(arch, num_classes=3, pretrained=False)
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
        if arch not in MODEL_ARCHS:
            raise ValueError(f"معماری مدل پشتیبانی نمی‌شود: {arch}")
        if not dataset_root.exists():
            raise ValueError("پوشه داده پیدا نشد.")

        _set_seed(seed)
        image_size = MODEL_ARCHS[arch]["image_size"]
        transform = train_transforms(image_size)
        dataset = datasets.ImageFolder(str(dataset_root), transform=transform)
        if len(dataset.classes) != 3:
            raise ValueError("باید دقیقاً ۳ دسته عکس داشته باشی.")
        if len(dataset) < 3:
            raise ValueError("حداقل ۱ عکس در هر دسته لازم است.")

        counts = [0, 0, 0]
        for _, label in dataset.samples:
            counts[label] += 1
        if min(counts) < 1:
            raise ValueError("حداقل ۱ عکس در هر دسته لازم است.")

        by_class: list[list[int]] = [[], [], []]
        for idx, (_, label) in enumerate(dataset.samples):
            by_class[label].append(idx)
        max_count = max(len(c) for c in by_class)
        balanced_indices: list[int] = []
        for cls_indices in by_class:
            # تضمین حضور همهٔ عکس‌های خریده‌شده در هر دور، همراه با متوازن‌سازی دسته‌ها
            repeats, rem = divmod(max_count, len(cls_indices))
            balanced_indices.extend(cls_indices * repeats + cls_indices[:rem])
        balanced_dataset = Subset(dataset, balanced_indices)
        loader_gen = torch.Generator().manual_seed(seed)
        eff_batch = max(1, min(batch_size, len(balanced_dataset)))
        loader = DataLoader(
            balanced_dataset,
            batch_size=eff_batch,
            shuffle=True,
            drop_last=len(balanced_dataset) > eff_batch,
            generator=loader_gen,
            num_workers=0,
        )

        model = _build_model(arch, num_classes=3, pretrained=(arch != "small_cnn")).to(device())
        criterion = nn.CrossEntropyLoss()
        trainable_params = [p for p in model.parameters() if p.requires_grad]
        optimizer = torch.optim.AdamW(trainable_params, lr=1e-3, weight_decay=1e-4)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
            optimizer, T_max=max(epochs, 1), eta_min=1e-5
        )

        last_acc = 0.0
        last_loss = 0.0
        trace: list[dict] = []
        eval_tfm = eval_transforms(image_size) if eval_paths else None
        for epoch in range(1, epochs + 1):
            if should_stop and should_stop():
                raise RuntimeError("آموزش متوقف شد.")
            if arch == "small_cnn":
                model.train()
            else:
                # نگه داشتن لایه‌های فریز‌شده در حالت eval برای ثبات BatchNorm روی دیتای کم
                model.eval()
                if arch == "mobilenet_v3":
                    model.classifier.train()
                elif arch == "resnet18":
                    model.fc.train()
            running_loss = 0.0
            correct = 0
            seen = 0
            for images, labels in loader:
                if should_stop and should_stop():
                    raise RuntimeError("آموزش متوقف شد.")
                images = images.to(device())
                labels = labels.to(device())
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
            if progress:
                progress(
                    epoch,
                    epochs,
                    f"دور {epoch}/{epochs}  |  دقت آموزش: {last_acc:.0%}  |  خطا: {last_loss:.3f}",
                )
            if eval_paths and eval_tfm is not None:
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
                trace.append({
                    "epoch": epoch,
                    "train_acc": round(last_acc * 100.0, 2),
                    "train_loss": round(last_loss, 4),
                    "test_correct": t_correct,
                    "test_scored": t_scored,
                    "test_acc": round((t_correct / t_scored) * 100.0, 2) if t_scored else None,
                })

        model.eval()
        self.arch = arch
        self.model = model
        self.save()
        self.save_labels()
        out: dict[str, object] = {"accuracy": last_acc, "loss": last_loss}
        if eval_paths:
            out["trace"] = trace
        return out

    def predict_paths(self, paths: list[Path]) -> list[dict]:
        if self.model is None:
            raise ValueError("اول مدل را آموزش بده.")
        tfm = eval_transforms(MODEL_ARCHS.get(self.arch, {}).get("image_size", IMAGE_SIZE))
        self.model.eval()
        results: list[dict] = []
        with torch.no_grad():
            for path in paths:
                try:
                    image = Image.open(path).convert("RGB")
                    results.append(self._predict_image(str(path), image, tfm))
                except Exception as exc:
                    results.append(self._error_result(str(path), str(exc)))
        return results

    def predict_images(self, items: list[tuple[str, Image.Image]]) -> list[dict]:
        if self.model is None:
            raise ValueError("اول مدل را آموزش بده.")
        tfm = eval_transforms(MODEL_ARCHS.get(self.arch, {}).get("image_size", IMAGE_SIZE))
        self.model.eval()
        results: list[dict] = []
        with torch.no_grad():
            for name, image in items:
                try:
                    results.append(self._predict_image(name, image.convert("RGB"), tfm))
                except Exception as exc:
                    results.append(self._error_result(name, str(exc)))
        return results

    def _predict_image(self, name: str, image: Image.Image, tfm) -> dict:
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
    parser.add_argument("--arch", nargs="+", default=["small_cnn"], help="Model arch(s): small_cnn mobilenet_v3 resnet18")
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
from model_engine import MODEL_ARCHS, SEED, SUPPORTED_EXTS, ImageClassifier, list_images
from competition import ALL_PHOTO, GROUP_DATASET, TEST_DIR, parse_numbers, parse_photo_number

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

app = FastAPI(title="دسته‌بند گروهی عکس — مسابقه خرید و فروش عکس")
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SESSION_SECRET", "batch-photo-classifier-local"),
    same_site="lax",
    https_only=False,
)

# مرجع داده مسابقه: SQLite — بدون گوگل‌شیت. گروه‌ها از حساب‌ها ساخته می‌شوند.
competition.init_db()
competition.ensure_groups(list(USERS.keys()))
try:
    competition.rescan_photos()
except Exception:
    pass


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

@app.get("/api/competition/state")
def competition_state() -> dict:
    photos = competition.list_photos()
    return {
        "settings": competition.get_settings(),
        "photos_total": len(photos),
        "photos_purchases": sum(int(p.get("purchase_count") or 0) for p in photos),
        "test_total": len(list_images(TEST_DIR)),
        "groups_count": len(competition.leaderboard()),
        "classes": classifier.class_names,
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
    return FileResponse(path)


@app.get("/api/competition/groups")
def competition_groups() -> dict:
    return {"groups": competition.leaderboard()}


@app.get("/api/competition/groups/{group_id}")
def competition_group(group_id: str) -> dict:
    try:
        return competition.group_portfolio(group_id)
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
    try:
        out = competition.delete_group(group_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    shutil.rmtree(MODELS / f"group_{group_id}", ignore_errors=True)
    return out


@app.post("/api/competition/settings")
def competition_settings(starting_capital: float | None = Form(None),
                         default_photo_price: float | None = Form(None),
                         sellback_rate: float | None = Form(None)) -> dict:
    try:
        return competition.set_settings(starting_capital=starting_capital,
                                        default_photo_price=default_photo_price,
                                        sellback_rate=sellback_rate)
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/competition/photos/{number}/price")
def competition_set_price(number: int, price: float = Form(...)) -> dict:
    try:
        return competition.set_photo_price(number, price)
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


@app.get("/api/competition/ledger")
def competition_ledger(group_id: str | None = None, limit: int = 200) -> dict:
    return {"items": competition.ledger(group_id, limit)}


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
                            arch: str = Form("small_cnn"),
                            seed: int = Form(SEED)) -> dict:
    if arch not in MODEL_ARCHS:
        raise HTTPException(400, f"مدل نامعتبر: {arch}")
    epochs = max(3, min(40, int(epochs)))
    batch_size = max(2, min(16, int(batch_size)))
    dataset_root = GROUP_DATASET / group_id
    if not dataset_root.exists():
        raise HTTPException(400, "این گروه هنوز عکسی نخریده است.")
    state = group_train_states.setdefault(group_id, {
        "running": False, "epoch": 0, "total": 0,
        "message": "هنوز آموزشی شروع نشده.", "error": None, "done": False,
        "metrics": None,
    })
    with train_lock:
        if state["running"]:
            raise HTTPException(409, "آموزش این گروه در حال اجراست.")
        state.update({"running": True, "epoch": 0, "total": epochs,
                      "message": f"شروع آموزش ({MODEL_ARCHS[arch]['label']})...",
                      "error": None, "done": False, "metrics": None})
    group_classifier = ImageClassifier(MODELS / f"group_{group_id}")
    group_classifier.class_names = classifier.class_names

    def work() -> None:
        try:
            if train_exec_lock.locked():
                state["message"] = "در صف انتظار آموزش..."
            with train_exec_lock:
                state["message"] = f"شروع آموزش ({MODEL_ARCHS[arch]['label']})..."
                metrics = group_classifier.train(
                    dataset_root, epochs=epochs, batch_size=batch_size,
                    progress=lambda e, total, msg: state.update(
                        {"epoch": e, "total": total, "message": msg}),
                    arch=arch,
                    seed=seed,
                )
            state.update({"metrics": metrics, "done": True, "message": "آموزش مدل گروه تمام شد."})
        except Exception as exc:
            state["error"] = str(exc)
            state["message"] = str(exc)
        finally:
            state["running"] = False

    threading.Thread(target=work, daemon=True).start()
    return {"group": group_id, "train": state}


@app.get("/api/competition/train/{group_id}/status")
def competition_train_status(group_id: str) -> dict:
    state = group_train_states.get(group_id)
    if not state:
        return {"group": group_id, "running": False, "epoch": 0, "total": 0,
                "message": "هنوز آموزشی شروع نشده.", "error": None,
                "done": False, "metrics": None}
    return {"group": group_id, **state}


@app.get("/api/competition/groups/{group_id}/dataset")
def competition_group_dataset(group_id: str) -> dict:
    root = GROUP_DATASET / group_id
    classes = classifier.class_names
    per_class = []
    for i, name in enumerate(classes):
        files = list_images(root / f"class_{i}") if root.exists() else []
        per_class.append({"index": i, "name": name, "count": len(files)})
    total = sum(c["count"] for c in per_class)
    ready = all(c["count"] >= 1 for c in per_class)
    return {"group": group_id, "classes": per_class, "total": total,
            "ready": ready,
            "message": "آماده آموزش است." if ready else
            "برای آموزش، هر دسته حداقل ۱ عکس خریده‌شده لازم دارد."}


@app.post("/api/competition/test-folder")
def competition_test_folder(group_id: str | None = Form(None),
                           epochs: int | None = Form(None)) -> dict:
    files = list_images(TEST_DIR)
    if not files:
        raise HTTPException(400, "پوشه test خالی است؛ عکس تست داخل آن بگذار.")
    if group_id:
        model = ImageClassifier(MODELS / f"group_{group_id}")
        arch_info = MODEL_ARCHS.get(model.arch)
        if arch_info:
            model_label = f"مدل گروه {group_id} ({arch_info['label']})"
        else:
            model_label = f"مدل گروه {group_id}"
        if not model.is_ready():
            raise HTTPException(400, f"مدل گروه {group_id} هنوز آموزش ندیده است.")
    else:
        model = classifier
        model_label = "مدل سراسری"
        if not model.is_ready():
            raise HTTPException(400, "اول مدل سراسری را آموزش بده.")
    results = model.predict_paths(files)
    correct = 0
    scored = 0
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
        row["file"] = path.relative_to(TEST_DIR).as_posix()
        row["truth"] = truth
        if truth is not None and row.get("index", -1) >= 0:
            scored += 1
            if row["index"] == truth:
                correct += 1
        try:
            row["thumb"] = _thumb_data_url(Image.open(path).convert("RGB"))
        except Exception:
            row["thumb"] = ""
    accuracy = (correct / scored) if scored else None
    run = competition.record_test_run(group_id, model_label, results, accuracy,
                                      correct=correct, scored=scored, epochs=epochs)
    counts: dict[str, int] = {name: 0 for name in model.class_names}
    for row in results:
        if row.get("index", -1) >= 0:
            counts[row["label"]] = counts.get(row["label"], 0) + 1
    return {"results": results, "counts": counts, "classes": model.class_names,
            "model": model_label, "accuracy": accuracy,
            "scored": scored, "correct": correct, "run": run}


@app.get("/api/competition/test-runs")
def competition_test_runs() -> dict:
    return {"items": competition.list_test_runs()}


@app.get("/api/competition/test-runs/{run_id}/items")
def competition_test_run_items(run_id: int) -> dict:
    return {"items": competition.list_test_run_items(run_id),
            "classes": classifier.class_names}


@app.get("/api/competition/test-photos")
def competition_test_photos() -> dict:
    items = []
    for path in list_images(TEST_DIR):
        parent = path.parent.name
        cls = None
        if parent.startswith("class_"):
            try:
                cls = int(parent.split("_", 1)[1])
            except ValueError:
                cls = None
        items.append({"class_index": cls,
                      "file": path.relative_to(TEST_DIR).as_posix(),
                      "name": path.name})
    return {"photos": items}


@app.get("/api/competition/test-photos/image")
def competition_test_photo_image(file: str):
    path = (TEST_DIR / file).resolve()
    if not path.is_relative_to(TEST_DIR.resolve()) or not path.is_file():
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
    seed: int = Form(SEED),
) -> dict:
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
                "message": "شروع آموزش...",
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
                train_state["message"] = "شروع آموزش..."
                metrics = classifier.train(
                    DATASET,
                    epochs=epochs,
                    batch_size=batch_size,
                    progress=lambda e, total, msg: train_state.update(
                        {"epoch": e, "total": total, "message": msg}
                    ),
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

from model_engine import ImageClassifier, list_images


def main() -> None:
    parser = argparse.ArgumentParser(description="Trace train & test accuracy after every epoch")
    parser.add_argument("--groups", nargs="+", default=["test_3", "test_4", "test_5"], help="Team IDs in dataset_groups/")
    parser.add_argument("--arch", nargs="+", default=["small_cnn"], help="Model arch(s): small_cnn mobilenet_v3 resnet18")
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

## static/app.js

```javascript
const toFa = (n) => String(n).replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[d]);
const $ = (sel) => document.querySelector(sel);

const state = {
  comp: null,
  compPhotos: [],
  compGroups: [],
  compHoldings: [],
  photoSearch: "",
  leaderSearch: "",
  boughtSearch: "",
  testPhotos: [],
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

document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b === btn));
    document.querySelectorAll(".panel").forEach((panel) => {
      panel.classList.toggle("on", panel.id === `panel-${btn.dataset.tab}`);
    });
  });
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

// ---------------- مسابقه ----------------
async function loadCompetition() {
  const data = await api("/api/competition/state");
  state.comp = data;
  $("#set-capital").value = data.settings.starting_capital;
  $("#set-price").value = data.settings.default_photo_price;
  $("#set-sellback").value = data.settings.sellback_rate;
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
  setSelectOptions($("#detail-group"), opts);
  setSelectOptions($("#test-group"), `<option value="">مدل سراسری</option>` + opts, "");
  setSelectOptions($("#run-group"), opts);
  if (state.compGroups.length) showRunDataset(false);
  $("#buy-class").innerHTML = (data.classes || []).map((n, i) => `<option value="${i}">${escapeHtml(n)}</option>`).join("");
  renderLeaderboard();
  const photos = await api("/api/competition/photos");
  state.compPhotos = photos.photos || [];
  renderPhotos();
  const holdings = await api("/api/competition/holdings");
  state.compHoldings = holdings.holdings || [];
  renderBoughtPhotos();
  const testPhotos = await api("/api/competition/test-photos");
  state.testPhotos = testPhotos.photos || [];
  renderTestset();
  const ledger = await api("/api/competition/ledger?limit=100");
  renderLedger(ledger.items || []);
}

function renderLeaderboard() {
  const q = (state.leaderSearch || "").trim();
  const groups = state.compGroups.filter((g) => !q || String(g.id).includes(q));
  $("#leader-table").innerHTML = groups.map((g) => `<div class="leader-row">
      <span class="rank-circle${g.rank <= 3 ? " top" : ""}">${toFa(g.rank)}</span>
      <div class="leader-main"><b>${escapeHtml(g.id)}</b><span>نقد: ${toFa(Math.round(g.cash))} · عکس: ${toFa(g.holdings_count)} · ارزش عکس‌ها: ${toFa(Math.round(g.holdings_value))}${g.best_accuracy == null ? "" : " · دقت: " + toFa(Math.round(g.best_accuracy * 100)) + "٪"}</span></div>
      <div class="leader-worth"><span>ارزش خالص</span><b>${toFa(Math.round(g.net_worth))}</b></div>
      <button class="mini danger leader-del" type="button" data-del-group="${escapeHtml(g.id)}">حذف</button>
    </div>`).join("") || `<div class="leader-row">تیمی پیدا نشد.</div>`;
}

function renderPhotos() {
  const q = (state.photoSearch || "").trim();
  const items = state.compPhotos.filter((p) => !q || String(p.number).includes(q));
  $("#photo-table").innerHTML = `
    <thead><tr><th>شماره</th><th>عکس</th><th>قیمت</th><th>تعداد خرید</th><th>دسته</th></tr></thead>
    <tbody>${items.map((p) => `<tr>
      <td>${toFa(p.number)}</td>
      <td><img src="/api/competition/photos/${p.number}/image" alt="" style="width:56px;height:56px;object-fit:cover;border-radius:10px" /></td>
      <td>${toFa(Math.round(p.price))}</td>
      <td>${toFa(p.purchase_count || 0)}</td>
      <td>${toFa(p.class_index + 1)}</td>
    </tr>`).join("") || `<tr><td colspan="5">عکسی در all-photo نیست.</td></tr>`}</tbody>`;
}

function renderBoughtPhotos() {
  const q = (state.boughtSearch || "").trim();
  const items = (state.compHoldings || []).filter((h) => !q || String(h.photo_number).includes(q) || String(h.group_id || "").includes(q));
  $("#bought-table").innerHTML = `
    <thead><tr><th>شماره</th><th>عکس</th><th>تعداد</th><th>ارزش کل</th><th>مالک</th><th>دسته</th></tr></thead>
    <tbody>${items.map((h) => `<tr>
      <td>${toFa(h.photo_number)}</td>
      <td><img src="/api/competition/photos/${h.photo_number}/image" alt="" style="width:56px;height:56px;object-fit:cover;border-radius:10px" /></td>
      <td>${toFa(h.quantity)}</td>
      <td>${toFa(Math.round(h.total_paid))}</td>
      <td>${escapeHtml(h.group_id || "—")}</td><td>${toFa(h.class_index + 1)}</td>
    </tr>`).join("") || `<tr><td colspan="6">هنوز عکسی خریده نشده.</td></tr>`}</tbody>`;
}

function renderTestset() {
  const el = $("#testset-grid");
  if (!el) return;
  el.innerHTML = (state.testPhotos || []).map((t) => `<div class="album-item">
      <img src="/api/competition/test-photos/image?file=${encodeURIComponent(t.file)}" alt="" />
      <div class="testset-cap">${t.class_index == null ? "بدون دسته" : "دسته " + toFa(t.class_index + 1)} · ${escapeHtml(t.name)}</div>
    </div>`).join("") || `<p class="summary">عکس تستی نیست.</p>`;
}

function renderLedger(items) {
  $("#ledger-table").innerHTML = `
    <thead><tr><th>گروه</th><th>شماره عکس</th><th>نوع</th><th>قیمت</th><th>موجودی بعد</th><th>تاریخ</th></tr></thead>
    <tbody>${items.map((t) => `<tr>
      <td>${escapeHtml(t.group_id)}</td><td>${toFa(t.photo_number)}</td>
      <td>${t.type === "buy" ? `<span class="badge free">خرید</span>` : `<span class="badge sold">فروش به بانک</span>`}</td><td>${toFa(Math.round(t.price))}</td>
      <td>${toFa(Math.round(t.balance_after))}</td><td>${fmtLocal(t.created_at)}</td>
    </tr>`).join("") || `<tr><td colspan="6">هنوز خریدی ثبت نشده.</td></tr>`}</tbody>`;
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

async function doBuyOrSell(kind) {
  const err = $("#buy-error");
  err.hidden = true;
  $("#buy-msg").textContent = "";
  const body = new FormData();
  body.append("group_id", $("#buy-group").value);
  body.append("numbers", $("#buy-numbers").value);
  if (kind === "buy") {
    body.append("class_index", $("#buy-class").value);
    if ($("#buy-price").value) body.append("price", $("#buy-price").value);
  }
  try {
    const data = await api(kind === "buy" ? "/api/competition/buy" : "/api/competition/sell", { method: "POST", body });
    $("#buy-msg").textContent = kind === "buy"
      ? `${toFa(data.bought.length)} عکس خریده شد · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`
      : `${toFa(data.sold.length)} عکس فروخته شد · مجموع ${toFa(Math.round(data.total))} · موجودی بعد ${toFa(Math.round(data.cash_after))}`;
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
  body.append("default_photo_price", $("#set-price").value);
  body.append("sellback_rate", $("#set-sellback").value);
  try {
    await api("/api/competition/settings", { method: "POST", body });
    await loadCompetition();
    alert("تنظیمات ذخیره شد.");
  } catch (ex) { alert(ex.message); }
});
$("#rescan-btn").addEventListener("click", async () => { await api("/api/competition/rescan", { method: "POST" }); await loadCompetition(); });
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
  const btn = e.target.closest("[data-del-group]");
  if (!btn) return;
  deleteGroup(btn.dataset.delGroup);
});
$("#photo-search").addEventListener("input", (e) => { state.photoSearch = e.target.value; renderPhotos(); });
$("#leader-search").addEventListener("input", (e) => { state.leaderSearch = e.target.value; renderLeaderboard(); });
$("#bought-search").addEventListener("input", (e) => { state.boughtSearch = e.target.value; renderBoughtPhotos(); });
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
}

// کارت نتیجه یک عکس تست — هم برای اجرای تازه، هم برای دیدن اجرای قبلی از جدول
function resultCard(item, classes) {
  const predIndex = item.index ?? item.predicted_index;
  const photoNum = item.number ?? item.photo_number;
  const ok = item.truth != null && predIndex === item.truth;
  const truth = item.truth == null ? "؟" : escapeHtml((classes || [])[item.truth] || ("دسته " + (item.truth + 1)));
  const thumb = item.thumb || `/api/competition/test-photos/image?file=${encodeURIComponent(item.file || "")}`;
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

async function renderRunHistory() {
  const id = $("#run-group").value;
  const data = await api("/api/competition/test-runs");
  const items = (data.items || []).filter((r) => !id || r.group_id === id);
  $("#run-history").innerHTML = `
    <thead><tr><th>تاریخ</th><th>مدل</th><th>معماری</th><th>دقت</th><th>درست / دارای برچسب</th><th>دور آموزش</th><th></th></tr></thead>
    <tbody>${items.map((r) => `<tr>
      <td>${fmtLocal(r.created_at)}</td>
      <td>${escapeHtml(r.model || "")}</td>
      <td>${escapeHtml(parseRunArch(r.model))}</td>
      <td>${r.accuracy == null ? "—" : toFa(Math.round(r.accuracy * 100)) + "٪"}</td>
      <td>${toFa(r.correct || 0)} / ${toFa(r.scored || 0)}</td>
      <td>${r.epochs == null ? "—" : toFa(r.epochs)}</td>
      <td><button class="mini" type="button" data-run-id="${r.id}">عکس‌ها</button></td>
    </tr>`).join("") || `<tr><td colspan="7">هنوز تستی برای این تیم ثبت نشده.</td></tr>`}</tbody>`;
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
$("#run-btn").addEventListener("click", async () => {
  const id = $("#run-group").value;
  if (!id) { alert("اول یک تیم انتخاب کن."); return; }
  const btn = $("#run-btn");
  btn.disabled = true;
  $("#run-results").innerHTML = "";
  $("#run-photos-summary").textContent = "عکس‌های تست";
  $("#run-summary").textContent = "";
  const setProgress = (pct, msg) => {
    $("#run-progress").style.width = `${Math.max(0, Math.min(100, pct))}%`;
    $("#run-log").textContent = msg;
  };
  try {
    const body = new FormData();
    body.append("epochs", $("#run-epochs").value);
    body.append("batch_size", "8");
    body.append("arch", $("#run-arch").value);
    await api(`/api/competition/train/${encodeURIComponent(id)}`, { method: "POST", body });
    const epochs = Number($("#run-epochs").value);
    let st = null;
    for (let i = 0; i < 600; i++) {
      await new Promise((r) => setTimeout(r, 2000));
      st = await api(`/api/competition/train/${encodeURIComponent(id)}/status`);
      setProgress(st.total ? (st.epoch / st.total) * 90 : 10, `در حال آموزش مدل ${id}... ${st.message}`);
      if (!st.running) break;
    }
    if (!st || st.error) throw new Error(st?.error || "آموزش تمام نشد.");
    if (!st.done) throw new Error("آموزش در زمان مورد انتظار تمام نشد؛ دوباره تلاش کن.");
    setProgress(92, "آموزش تمام شد؛ در حال اجرای تست‌ها...");
    const tBody = new FormData();
    tBody.append("group_id", id);
    tBody.append("epochs", $("#run-epochs").value);
    const data = await api("/api/competition/test-folder", { method: "POST", body: tBody });
    setProgress(100, "تمام شد.");
    const acc = data.accuracy == null ? "" : ` · دقت ${toFa(Math.round(data.accuracy * 100))}٪ روی ${toFa(data.scored)} عکس دارای برچسب واقعی (${toFa(data.correct)} درست)`;
    $("#run-summary").textContent = `${data.model} · ${toFa(data.results.length)} عکس تست${acc}`;
    $("#run-photos-summary").textContent = `عکس‌های تست (${toFa(data.results.length)} عکس)`;
    $("#run-results").innerHTML = data.results.map((item) => resultCard(item, data.classes)).join("");
    $("#run-photos-details").open = true;
    await loadCompetition();
    renderRunHistory();
  } catch (ex) {
    setProgress(0, ex.message);
    alert(ex.message);
  } finally {
    btn.disabled = false;
  }
});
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
    <link rel="stylesheet" href="/style.css?v=6" />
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
      <button class="tab" data-tab="bought" type="button">جدول عکس‌های خریده‌شده</button>
      <button class="tab" data-tab="buy" type="button">ثبت خرید</button>
      <button class="tab" data-tab="photos" type="button">مجموعه عکس‌ها</button>
      <button class="tab" data-tab="testset" type="button">مجموعه تست</button>
      <button class="tab" data-tab="run" type="button">اجرای تست</button>
      <button class="tab" data-tab="ledger" type="button">دفتر خرید و فروش</button>
      <button class="tab" data-tab="teams" type="button">تیم‌ها و تنظیمات</button>
    </nav>

    <main>
      <section id="panel-leader" class="panel on">
        <div class="sheet-toolbar"><input id="leader-search" type="text" placeholder="جستجوی تیم..." /></div>
        <div class="leader-list" id="leader-table"></div>
      </section>

      <section id="panel-bought" class="panel">
        <div class="sheet-toolbar">
          <input id="bought-search" type="search" placeholder="جستجو: شماره عکس، تیم..." />
        </div>
        <div class="sheet-wrap">
          <table class="sheet-table" id="bought-table" dir="rtl"></table>
        </div>
      </section>

      <section id="panel-buy" class="panel">
        <div class="class-card" style="min-height:0;max-width:640px">
          <h2>ثبت خرید / فروش</h2>
          <label class="comp-label">گروه
            <select id="buy-group"></select>
          </label>
          <label class="comp-label">شماره عکس‌ها (مثلاً 5, 12-15)
            <input id="buy-numbers" type="text" placeholder="5, 12-15" dir="ltr" style="text-align:left" />
          </label>
          <label class="comp-label">دسته عکس‌های خریده‌شده (برای آموزش مدل گروه)
            <select id="buy-class"></select>
          </label>
          <label class="comp-label">قیمت هر عکس (خالی = قیمت ثبت‌شده عکس)
            <input id="buy-price" type="number" min="0" step="1" placeholder="" />
          </label>
          <p class="error" id="buy-error" hidden></p>
          <p class="summary" id="buy-msg"></p>
          <div class="row">
            <button id="buy-btn" class="primary" type="button">ثبت خرید</button>
            <button id="sell-btn" class="ghost-btn" type="button">فروش برگشتی به بانک</button>
          </div>
        </div>
      </section>

      <section id="panel-photos" class="panel">
        <div class="sheet-toolbar">
          <input id="photo-search" type="search" placeholder="جستجو: شماره عکس..." />
        </div>
        <div class="sheet-wrap">
          <table class="sheet-table" id="photo-table" dir="rtl"></table>
        </div>
      </section>

      <section id="panel-testset" class="panel">
        <div class="album-grid" id="testset-grid"></div>
        <h2 class="comp-h">تست از پوشه test</h2>
        <div class="row" style="justify-content:flex-start">
          <select id="test-group"><option value="">مدل سراسری</option></select>
          <button id="train-group-btn" class="ghost-btn" type="button">آموزش مدل گروه</button>
          <button id="test-folder-btn" class="primary" type="button">تست پوشه test</button>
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
            <label class="comp-label">قیمت پیش‌فرض هر عکس
              <input id="set-price" type="number" min="0" step="1" />
            </label>
            <label class="comp-label">نرخ فروش برگشتی (۰ تا ۱)
              <input id="set-sellback" type="number" min="0" max="1" step="0.05" />
            </label>
            <div class="row">
              <button id="save-settings" class="primary" type="button">ذخیره تنظیمات</button>
              <button id="rescan-btn" class="ghost-btn" type="button">اسکن دوباره all-photo</button>
              <a class="ghost-btn" href="/api/competition/export.xlsx" style="text-decoration:none">خروجی اکسل</a>
            </div>
            <p class="summary">عکس‌ها را با شماره داخل پوشه <b>all-photo</b> بگذار؛ عکس تست را داخل پوشه <b>test</b>. اگر عکس تست داخل زیرپوشه‌ای به اسم دسته باشد، دقت هم حساب می‌شود.</p>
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
        <p class="summary">تیم را انتخاب کن؛ مدل فقط با عکس‌هایی که همان تیم خریده آموزش می‌بیند و بعد هر ۶۰ عکس تست روی آن اجرا می‌شود.</p>
        <div class="row" style="justify-content:flex-start">
          <select id="run-group"></select>
          <select id="run-arch">
            <option value="small_cnn">SmallCNN (پیش‌فرض)</option>
            <option value="mobilenet_v3">MobileNetV3 (Transfer Learning)</option>
            <option value="resnet18">ResNet18 (Transfer Learning)</option>
          </select>
          <label>دور آموزش
            <input id="run-epochs" type="range" min="3" max="40" value="12" />
            <b id="run-epochs-val">۱۲</b>
          </label>
          <button id="run-btn" class="primary" type="button">آموزش مدل تیم و اجرای تست</button>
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

          </main>

    <script src="/app.js?v=6"></script>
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
#detail-group, #test-group, #buy-group, #buy-class, #run-group, #run-epochs, #epochs, #batch {
  background: var(--surface); border: 1px solid var(--border); color: var(--text);
  border-radius: var(--radius); padding: 10px 12px; font: inherit;
}
@media (max-width: 1100px) { .comp-grid { grid-template-columns: 1fr; } }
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
- `test/` — عکس‌های تست (۲۰ تا از هر دسته، ۶۰ تا در مجموع).
  سیستم خودش از پوشه می‌خواند؛ لازم نیست دستی آپلود کنی. اگر عکس تست
  داخل زیرپوشه‌ای به اسم یکی از دسته‌ها باشد
  (مثلاً `test/class_0/101.jpg`)، دقت تست هم حساب می‌شود.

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

موقع ثبت خرید، در یک تراکنش دیتابیس چک می‌شود:
عکس در `all-photo` هست، قبلاً فروخته نشده، و پول گروه کافی است.
اگر یکی از عکس‌ها نشد، هیچ‌کدام خریده نمی‌شود. عکس خریده‌شده به دیتاست
آموزشی آن گروه (در دسته انتخاب‌شده) و به دیتاست سراسری کپی می‌شود و
ردیف خرید در دفتر ثبت می‌شود.

### ۴) فروش

**فروش برگشتی به بانک** با نرخ پیش‌فرض **۸۰٪** قیمت خرید انجام می‌شود؛
عکس دوباره آزاد می‌شود و از دیتاست گروه حذف می‌شود.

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
  آموزش می‌بیند و بعد هر ۶۰ عکس تست روی آن اجرا می‌شود؛ پیشرفت آموزش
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
