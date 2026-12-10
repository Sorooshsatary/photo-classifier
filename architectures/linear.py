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
