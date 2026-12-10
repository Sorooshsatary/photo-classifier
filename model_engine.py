from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Callable

from PIL import Image
import torch
from torch import nn
import torch.nn.functional as F
from torch.utils.data import DataLoader, Subset
from torchvision import datasets, models, transforms

IMAGE_SIZE = 128
SEED = 42
MIN_EPOCH_SAMPLES = 48
MODEL_NAME = "image_classifier.pt"
LABELS_NAME = "labels.json"
SUPPORTED_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}

MODEL_ARCHS = {
    "small_cnn": {"label": "SmallCNN", "image_size": 128},
    "resnet18_l2": {"label": "ResNet18-L2", "image_size": 160, "up_to": "layer2"},
    "resnet18_l3": {"label": "ResNet18-L3", "image_size": 160, "up_to": "layer3"},
    "resnet18_weak": {"label": "ResNet18-Weak", "image_size": 160, "noise_scale": 0.85},
    "mobilenet_v3": {"label": "MobileNetV3", "image_size": 224},
    "resnet18": {"label": "ResNet18", "image_size": 224},
    "resnet18_shallow": {"label": "ResNet18 Shallow", "image_size": 224},
    "mlp": {"label": "MLP", "image_size": 64},
    "linear": {"label": "Linear (Softmax)", "image_size": 64},
    "knn": {"label": "k-NN", "image_size": 64},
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


class GaussianNoise(nn.Module):
    """Adds zero-mean Gaussian noise to embeddings during training."""

    def __init__(self, noise_scale: float = 0.7) -> None:
        super().__init__()
        self.noise_scale = noise_scale

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        if self.training and self.noise_scale > 0:
            return x + torch.randn_like(x) * self.noise_scale
        return x


class ResNet18Shallow(nn.Module):
    """Pretrained ResNet18 truncated at an intermediate block with a frozen backbone."""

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


class TruncatedResNet(nn.Module):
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


def _build_model(
    arch: str,
    num_classes: int = 3,
    pretrained: bool = False,
    noise_scale: float = 0.7,
    up_to: str = "layer2",
) -> nn.Module:
    if arch == "small_cnn":
        return SmallCNN(num_classes=num_classes)
    if arch in ("resnet18_l2", "resnet18_l3"):
        arch_up_to = str(MODEL_ARCHS[arch]["up_to"])
        return TruncatedResNet(num_classes=num_classes, up_to=arch_up_to, pretrained=pretrained)
    if arch == "mlp":
        return MLPClassifier(num_classes=num_classes, image_size=MODEL_ARCHS["mlp"]["image_size"])
    if arch == "linear":
        return LinearClassifier(num_classes=num_classes, image_size=MODEL_ARCHS["linear"]["image_size"])
    if arch == "knn":
        return KNNClassifier(num_classes=num_classes)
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
    if arch == "resnet18_weak":
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        net = models.resnet18(weights=weights)
        if pretrained:
            n_scale = float(MODEL_ARCHS[arch]["noise_scale"])
            gen = torch.Generator().manual_seed(SEED)
            with torch.no_grad():
                for name, param in net.named_parameters():
                    if ("layer3" in name or "layer4" in name) and "conv" in name:
                        noise = torch.randn(param.shape, generator=gen, device=param.device)
                        param.add_(noise * n_scale * param.std())
        for p in net.parameters():
            p.requires_grad = False
        net.fc = nn.Linear(net.fc.in_features, num_classes)
        return net
    if arch == "resnet18_shallow":
        return ResNet18Shallow(num_classes=num_classes, pretrained=pretrained, up_to=up_to)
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
        transform = eval_transforms(image_size) if arch == "knn" else train_transforms(image_size)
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

        pretrained_arch = arch in (
            "mobilenet_v3",
            "resnet18",
            "resnet18_weak",
            "resnet18_shallow",
            "resnet18_l2",
            "resnet18_l3",
        )
        model = _build_model(arch, num_classes=3, pretrained=pretrained_arch).to(device())
        trace: list[dict] = []
        eval_tfm = eval_transforms(image_size) if eval_paths else None

        if arch == "knn":
            assert isinstance(model, KNNClassifier)
            if should_stop and should_stop():
                raise RuntimeError("آموزش متوقف شد.")
            bank_loader = DataLoader(dataset, batch_size=max(1, min(batch_size, len(dataset))), shuffle=False, num_workers=0)
            feat_chunks: list[torch.Tensor] = []
            label_chunks: list[torch.Tensor] = []
            model.eval()
            with torch.no_grad():
                for images, labels in bank_loader:
                    if should_stop and should_stop():
                        raise RuntimeError("آموزش متوقف شد.")
                    images = images.to(device())
                    feat_chunks.append(model.extract_features(images))
                    label_chunks.append(labels.to(device()))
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

            if progress:
                progress(
                    epochs,
                    epochs,
                    f"ساخت بانک حافظه k-NN با {bank_feats.size(0)} عکس  |  دقت LOO: {last_acc:.0%}  |  خطا: {last_loss:.3f}",
                )
            if eval_paths and eval_tfm is not None:
                t_correct, t_scored = self._eval_on_paths(model, eval_paths, eval_tfm)
                trace.append({
                    "epoch": epochs,
                    "train_acc": round(last_acc * 100.0, 2),
                    "train_loss": round(last_loss, 4),
                    "test_correct": t_correct,
                    "test_scored": t_scored,
                    "test_acc": round((t_correct / t_scored) * 100.0, 2) if t_scored else None,
                })
        else:
            by_class: list[list[int]] = [[], [], []]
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
            balanced_dataset = Subset(dataset, epoch_indices)
            loader_gen = torch.Generator().manual_seed(seed)
            eff_batch = max(1, min(batch_size, len(balanced_dataset)))
            drop_last = (
                arch == "small_cnn"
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
            lr = 1e-2 if arch == "resnet18_shallow" else 1e-3
            eta_min = 1e-3 if arch == "resnet18_shallow" else 3e-4
            optimizer = torch.optim.AdamW(trainable_params, lr=lr, weight_decay=1e-4)
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(
                optimizer, T_max=max(epochs, 1), eta_min=eta_min
            )

            last_acc = 0.0
            last_loss = 0.0
            for epoch in range(1, epochs + 1):
                if should_stop and should_stop():
                    raise RuntimeError("آموزش متوقف شد.")
                if arch in ("small_cnn", "mlp", "linear"):
                    model.train()
                else:
                    # نگه داشتن لایه‌های فریز‌شده در حالت eval برای ثبات BatchNorm روی دیتای کم
                    model.eval()
                    if hasattr(model, "classifier"):
                        model.classifier.train()
                    elif hasattr(model, "fc"):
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
                    t_correct, t_scored = self._eval_on_paths(model, eval_paths, eval_tfm)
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
