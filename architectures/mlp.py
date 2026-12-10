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
