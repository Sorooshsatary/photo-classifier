from __future__ import annotations

from torch import nn

from architectures._resnet_common import TruncatedResNet
from architectures.base import GradientArchitecture
from architectures.registry import register_architecture


@register_architecture
class ResNet18L3Arch(GradientArchitecture):
    key = "resnet18_l3"
    label = "ResNet18-L3"
    display_label = "ResNet18-L3 (تا لایه ۳)"
    image_size = 160
    pretrained = True
    freeze_backbone_in_train = True
    order = 30

    def extra_metadata(self) -> dict[str, object]:
        return {"up_to": "layer3"}

    def build_model(self, num_classes: int = 3, pretrained: bool = False) -> nn.Module:
        return TruncatedResNet(num_classes=num_classes, up_to="layer3", pretrained=pretrained)
