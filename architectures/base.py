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
