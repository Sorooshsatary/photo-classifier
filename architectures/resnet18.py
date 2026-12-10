from __future__ import annotations

from torch import nn
from torchvision import models

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class ResNet18Arch(GradientArchitecture):
    key = "resnet18"
    label = "ResNet18"
    display_label = "ResNet18 (Transfer Learning)"
    image_size = 224
    pretrained = True
    freeze_backbone_in_train = True
    order = 60

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        net = models.resnet18(weights=weights)
        for p in net.parameters():
            p.requires_grad = False
        net.fc = nn.Linear(net.fc.in_features, num_classes)
        return net
