from __future__ import annotations

from torch import nn
from torchvision import models

from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class MobileNetV3Arch(GradientArchitecture):
    key = "mobilenet_v3"
    label = "MobileNetV3"
    display_label = "MobileNetV3 (Transfer Learning)"
    image_size = 224
    pretrained = True
    freeze_backbone_in_train = True
    order = 50

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
        net = models.mobilenet_v3_small(weights=weights)
        for p in net.parameters():
            p.requires_grad = False
        in_features = net.classifier[-1].in_features
        net.classifier[-1] = nn.Linear(in_features, num_classes)
        return net
