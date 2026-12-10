from __future__ import annotations

import torch
from torch import nn
import torch.nn.functional as F
from torchvision import models

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


class ResNet18Shallow(nn.Module):
    """Pretrained ResNet18 truncated at an intermediate block with L2-normalized features."""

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


@register_architecture
class ResNet18ShallowArch(GradientArchitecture):
    key = "resnet18_shallow"
    label = "ResNet18 Shallow"
    display_label = "ResNet18 Shallow (تا لایه ۲ + L2)"
    image_size = 224
    pretrained = True
    lr = 1e-2
    eta_min = 1e-3
    freeze_backbone_in_train = True
    order = 70

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return ResNet18Shallow(num_classes=num_classes, pretrained=pretrained, up_to="layer2")
