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
