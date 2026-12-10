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
