"""تعریف دسته‌های خرید تصادفی (دسته ۱ و دسته ۲) منطبق بر grouped_120_a4.pdf."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FAKE_PHOTOS_DIR = ROOT / "fake-photos"


@dataclass(frozen=True)
class PoolSlot:
    slot: int
    is_fake: bool
    photo_number: int | None = None
    fake_file: str | None = None


@dataclass(frozen=True)
class PoolSpec:
    pool_id: str
    label: str
    price_key: str
    default_price: float
    fake_percent: int
    slots: tuple[PoolSlot, ...]

    @property
    def total_slots(self) -> int:
        return len(self.slots)

    @property
    def fake_count(self) -> int:
        return sum(1 for s in self.slots if s.is_fake)

    @property
    def real_numbers(self) -> set[int]:
        return {s.photo_number for s in self.slots if not s.is_fake and s.photo_number is not None}


_POOL1_REAL = (
    10, 55, 111, 4, 56, 86, 11, 54, 81, 37, 41, 109,
    26, 73, 94, 25, 53, 120, 31, 68, 90, 12, 49, 100,
)
_POOL1_FAKES = (
    "hyena11.jpg", "hyena31.jpg", "hyena158.jpg", "hyena49.jpg",
    "hyena154.jpg", "hyena65.jpg", "hyena86.jpg", "hyena79.jpg",
    "hyena88.jpg", "hyena42.jpg", "hyena46.jpg", "hyena183.jpg",
    "hyena80.jpg", "hyena1.jpg", "hyena91.jpg", "hyena17.jpg",
)

_POOL2_REAL = (
    5, 66, 97, 33, 71, 113, 22, 72, 116, 29, 51, 92, 24, 78, 112, 19,
    45, 104, 13, 64, 102, 35, 44, 85, 36, 69, 114, 27, 62, 108, 14, 76,
    119, 23, 74, 103, 21, 42, 117, 32, 77, 99, 38, 79, 87, 30, 47, 83,
    20, 59, 89, 17, 52, 93, 40, 60, 118, 34, 61, 106, 3, 67, 82, 1,
)
_POOL2_FAKES = (
    "hyena127.jpg", "hyena99.jpg", "hyena30.jpg", "hyena28.jpg",
    "hyena21.jpg", "hyena51.jpg", "hyena10.jpg", "hyena100.jpg",
    "hyena22.jpg", "hyena18.jpg", "hyena156.jpg", "hyena128.jpg",
    "hyena77.jpg", "hyena14.jpg", "hyena15.jpg", "hyena20.jpg",
)


def _build_slots(real_nums: tuple[int, ...], fake_files: tuple[str, ...]) -> tuple[PoolSlot, ...]:
    items = [PoolSlot(slot=i, is_fake=False, photo_number=num) for i, num in enumerate(real_nums, start=1)]
    offset = len(real_nums)
    items.extend(
        PoolSlot(slot=offset + i, is_fake=True, fake_file=fname)
        for i, fname in enumerate(fake_files, start=1)
    )
    return tuple(items)


POOLS: dict[str, PoolSpec] = {
    "pool1": PoolSpec(
        pool_id="pool1",
        label="دسته ۱ (۴۰٪ فیک — ۴۰ عکس)",
        price_key="pool1_price",
        default_price=30.0,
        fake_percent=40,
        slots=_build_slots(_POOL1_REAL, _POOL1_FAKES),
    ),
    "pool2": PoolSpec(
        pool_id="pool2",
        label="دسته ۲ (۲۰٪ فیک — ۸۰ عکس)",
        price_key="pool2_price",
        default_price=40.0,
        fake_percent=20,
        slots=_build_slots(_POOL2_REAL, _POOL2_FAKES),
    ),
}


def get_pool_spec(pool_id: str) -> PoolSpec:
    spec = POOLS.get(str(pool_id or "").strip())
    if spec is None:
        raise ValueError(f"دسته خرید نامعتبر است: {pool_id}")
    return spec


def photo_pool_tag(number: int) -> str:
    if number in POOLS["pool1"].real_numbers:
        return "pool1"
    if number in POOLS["pool2"].real_numbers:
        return "pool2"
    return "custom_only"


def fake_photo_file(filename: str) -> Path | None:
    safe_name = Path(str(filename or "")).name
    if not safe_name:
        return None
    base = FAKE_PHOTOS_DIR.resolve()
    target = (base / safe_name).resolve()
    if target.parent != base or not target.is_file():
        return None
    return target
