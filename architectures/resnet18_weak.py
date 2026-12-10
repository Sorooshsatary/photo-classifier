from __future__ import annotations

import torch
from torch import nn
from torchvision import models

from architectures.base import SEED, GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class ResNet18WeakArch(GradientArchitecture):
    key = "resnet18_weak"
    label = "ResNet18-Weak"
    display_label = "ResNet18-Weak (پیش‌فرض)"
    image_size = 160
    pretrained = True
    freeze_backbone_in_train = True
    is_default = True
    order = 40
    noise_scale = 0.85

    def extra_metadata(self) -> dict[str, object]:
        return {"noise_scale": self.noise_scale}

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        net = models.resnet18(weights=weights)
        if pretrained:
            gen = torch.Generator().manual_seed(SEED)
            with torch.no_grad():
                for name, param in net.named_parameters():
                    if ("layer3" in name or "layer4" in name) and "conv" in name:
                        noise = torch.randn(param.shape, generator=gen, device=param.device)
                        param.add_(noise * self.noise_scale * param.std())
        for p in net.parameters():
            p.requires_grad = False
        net.fc = nn.Linear(net.fc.in_features, num_classes)
        return net
