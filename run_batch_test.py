"""تستر خودکار از طریق API برای آموزش و ارزیابی گروهی تیم‌ها.

استفاده:
    python run_batch_test.py
    python run_batch_test.py --arch small_cnn --epochs 12 --prefix test_
    python run_batch_test.py --arch mobilenet_v3 resnet18 --out data/batch_test_results.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


def _nat_key(group_id: str) -> tuple[str, int, str]:
    m = re.match(r"^([^\d]*?)(\d+)$", group_id)
    if m:
        return (m.group(1), int(m.group(2)), group_id)
    return (group_id, 0, group_id)


def api_json(base_url: str, path: str, form: dict[str, object] | None = None) -> dict:
    url = base_url.rstrip("/") + path
    data = None
    headers = {}
    if form is not None:
        encoded = urllib.parse.urlencode(
            {k: str(v) for k, v in form.items() if v is not None}
        ).encode("utf-8")
        data = encoded
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=data, headers=headers, method="POST" if form is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(body).get("detail", body)
        except ValueError:
            detail = body
        raise RuntimeError(f"HTTP {exc.code} on {path}: {detail}") from exc


def wait_training(base_url: str, group_id: str, poll_sec: float = 1.0, timeout_sec: float = 600.0) -> dict:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        st = api_json(base_url, f"/api/competition/train/{urllib.parse.quote(group_id)}/status")
        if not st.get("running"):
            if st.get("error"):
                raise RuntimeError(f"Training failed for {group_id}: {st['error']}")
            if not st.get("done"):
                raise RuntimeError(f"Training did not finish cleanly for {group_id}: {st}")
            return st
        time.sleep(poll_sec)
    raise TimeoutError(f"Training timed out for {group_id}")


def run_for_team(
    base_url: str,
    group_id: str,
    arch: str,
    epochs: int,
    batch_size: int,
    seed: int = 42,
) -> dict:
    ds = api_json(base_url, f"/api/competition/groups/{urllib.parse.quote(group_id)}/dataset")
    if not ds.get("ready"):
        raise RuntimeError(f"{group_id} is not ready: {ds.get('message')}")

    api_json(
        base_url,
        f"/api/competition/train/{urllib.parse.quote(group_id)}",
        form={"epochs": epochs, "batch_size": batch_size, "arch": arch, "seed": seed},
    )
    train_st = wait_training(base_url, group_id)
    metrics = train_st.get("metrics") or {}

    test_res = api_json(
        base_url,
        "/api/competition/test-folder",
        form={"group_id": group_id, "epochs": epochs},
    )

    per_class = [c["count"] for c in ds.get("classes", [])]
    scored = int(test_res.get("scored") or 0)
    correct = int(test_res.get("correct") or 0)
    accuracy = test_res.get("accuracy")
    pass_rate = (accuracy * 100.0) if accuracy is not None else 0.0

    return {
        "group_id": group_id,
        "arch": arch,
        "seed": seed,
        "photos_total": int(ds.get("total") or 0),
        "per_class": "/".join(str(x) for x in per_class),
        "epochs": epochs,
        "train_acc_pct": round(float(metrics.get("accuracy") or 0.0) * 100.0, 2),
        "train_loss": round(float(metrics.get("loss") or 0.0), 4),
        "correct": correct,
        "scored": scored,
        "pass_rate_pct": round(pass_rate, 2),
    }


def write_reports(rows: list[dict], out_csv: Path) -> Path:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "group_id",
        "arch",
        "seed",
        "photos_total",
        "per_class",
        "epochs",
        "train_acc_pct",
        "train_loss",
        "correct",
        "scored",
        "pass_rate_pct",
    ]
    with out_csv.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    out_md = out_csv.with_suffix(".md")
    lines = [
        "| تیم | مدل | seed | کل عکس | عکس هر دسته | دور | دقت آموزش | خطا | درست / کل تست | ریت پاس شدن |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['group_id']} | {r['arch']} | {r['seed']} | {r['photos_total']} | {r['per_class']} | "
            f"{r['epochs']} | {r['train_acc_pct']}% | {r['train_loss']} | "
            f"{r['correct']} / {r['scored']} | **{r['pass_rate_pct']}%** |"
        )

    seeds = sorted({r["seed"] for r in rows})
    if len(seeds) > 1:
        lines.extend(["", "## خلاصه بر اساس تیم (میانگین، کمینه و بیشینه بین seedها)", ""])
        lines.extend([
            "| تیم | مدل | کل عکس | کمینه | بیشینه | میانگین |",
            "| --- | --- | --- | --- | --- | --- |",
        ])
        grouped: dict[tuple[str, str, int], list[float]] = {}
        for r in rows:
            grouped.setdefault((r["group_id"], r["arch"], r["photos_total"]), []).append(r["pass_rate_pct"])
        for (gid, arch, total), vals in grouped.items():
            avg = round(sum(vals) / len(vals), 2)
            lines.append(f"| {gid} | {arch} | {total} | {min(vals)}% | {max(vals)}% | **{avg}%** |")

    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_md


def main() -> None:
    parser = argparse.ArgumentParser(description="Batch API tester for competition teams")
    parser.add_argument("--base-url", default="http://127.0.0.1:7860", help="Server base URL")
    parser.add_argument("--prefix", default="test_", help="Only test groups starting with this prefix")
    parser.add_argument("--groups", nargs="*", default=None, help="Explicit group IDs (overrides --prefix)")
    parser.add_argument(
        "--arch",
        nargs="+",
        default=["resnet18_weak"],
        help="Model arch(s): small_cnn mobilenet_v3 resnet18 resnet18_weak resnet18_l2 resnet18_l3 resnet18_shallow mlp linear knn",
    )
    parser.add_argument("--seed", nargs="+", type=int, default=[42], help="Seed(s) to run")
    parser.add_argument("--epochs", type=int, default=12, help="Training epochs")
    parser.add_argument("--batch-size", type=int, default=8, help="Batch size")
    parser.add_argument("--out", default="data/batch_test_results.csv", help="Output CSV path (also writes .md)")
    args = parser.parse_args()

    groups_resp = api_json(args.base_url, "/api/competition/groups")
    all_ids = [g["id"] for g in groups_resp.get("groups", [])]
    if args.groups:
        wanted = set(args.groups)
        group_ids = sorted([gid for gid in all_ids if gid in wanted], key=_nat_key)
    else:
        group_ids = sorted([gid for gid in all_ids if gid.startswith(args.prefix)], key=_nat_key)
    if not group_ids:
        raise SystemExit("هیچ تیم مطابقی پیدا نشد.")

    rows: list[dict] = []
    for arch in args.arch:
        for seed in args.seed:
            for gid in group_ids:
                row = run_for_team(args.base_url, gid, arch, args.epochs, args.batch_size, seed=seed)
                rows.append(row)
                print(
                    f"{row['group_id']:>8} | {row['arch']:<12} | seed={row['seed']:<4} | "
                    f"photos={row['photos_total']:>3} ({row['per_class']}) | "
                    f"pass={row['correct']}/{row['scored']} ({row['pass_rate_pct']}%)",
                    flush=True,
                )

    out_csv = Path(args.out)
    out_md = write_reports(rows, out_csv)
    print(f"\nSaved: {out_csv} and {out_md}")


if __name__ == "__main__":
    main()
