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
