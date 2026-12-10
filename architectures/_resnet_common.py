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
