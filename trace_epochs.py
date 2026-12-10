"""تریس دقت آموزش و تست پس از پایان هر دور (Epoch).

استفاده:
    python trace_epochs.py --groups test_3 test_4 test_5 --epochs 12 --seed 42
    python trace_epochs.py --groups test_4 --arch small_cnn mobilenet_v3 --epochs 15
"""
from __future__ import annotations

import argparse
import csv
import tempfile
from pathlib import Path

from model_engine import ImageClassifier, list_images


def main() -> None:
    parser = argparse.ArgumentParser(description="Trace train & test accuracy after every epoch")
    parser.add_argument("--groups", nargs="+", default=["test_3", "test_4", "test_5"], help="Team IDs in dataset_groups/")
    parser.add_argument(
        "--arch",
        nargs="+",
        default=["small_cnn"],
        help="Model arch(s): small_cnn mobilenet_v3 resnet18 resnet18_weak resnet18_shallow mlp linear knn",
    )
    parser.add_argument("--epochs", type=int, default=12, help="Number of epochs")
    parser.add_argument("--batch-size", type=int, default=8, help="Batch size")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--out", default="data/epoch_trace.csv", help="Output CSV path (also writes .md)")
    args = parser.parse_args()

    test_files = list_images(Path("test"))
    if not test_files:
        raise SystemExit("پوشه test خالی است.")

    rows: list[dict] = []
    for arch in args.arch:
        for gid in args.groups:
            ds = Path("dataset_groups") / gid
            if not ds.exists():
                raise SystemExit(f"دیتاست پیدا نشد: {ds}")
            print(f"\n=== {gid} | {arch} | seed={args.seed} ===", flush=True)
            with tempfile.TemporaryDirectory() as tmp:
                clf = ImageClassifier(Path(tmp))
                clf.class_names = ["روباه", "راکون", "پاندای قرمز"]
                res = clf.train(
                    ds,
                    epochs=args.epochs,
                    batch_size=args.batch_size,
                    arch=arch,
                    seed=args.seed,
                    eval_paths=test_files,
                )
                for row in res.get("trace", []):
                    full = {"group_id": gid, "arch": arch, "seed": args.seed, **row}
                    rows.append(full)
                    print(
                        f"epoch {row['epoch']:>2}/{args.epochs} | train_acc={row['train_acc']:>5.1f}% "
                        f"| loss={row['train_loss']:.4f} | test={row['test_correct']}/{row['test_scored']} ({row['test_acc']}%)",
                        flush=True,
                    )

    out_csv = Path(args.out)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = ["group_id", "arch", "seed", "epoch", "train_acc", "train_loss", "test_correct", "test_scored", "test_acc"]
    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)

    out_md = out_csv.with_suffix(".md")
    lines = [
        "| تیم | مدل | seed | دور | دقت آموزش | خطا | درست / کل تست | دقت تست |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['group_id']} | {r['arch']} | {r['seed']} | {r['epoch']} | "
            f"{r['train_acc']}% | {r['train_loss']} | {r['test_correct']} / {r['test_scored']} | **{r['test_acc']}%** |"
        )
    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved: {out_csv} and {out_md}")


if __name__ == "__main__":
    main()
