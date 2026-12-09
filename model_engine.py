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
