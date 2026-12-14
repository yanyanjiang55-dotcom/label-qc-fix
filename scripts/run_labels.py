"""Command-line interface for label-qc-fix."""

import argparse
import copy
import json
import math
import os
import tempfile
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from geometry import audit, repair
from PIL import Image, ImageDraw, ImageFont

VERSION = "0.1.0"
DEFAULT = Path(__file__).with_name("config.json")


def settings(path):
    config = json.loads(DEFAULT.read_bytes())
    if path:
        overrides = json.loads(path.read_bytes())
        if not isinstance(overrides, dict) or set(overrides) - set(config):
            raise ValueError("Unknown configuration keys")
        config.update(overrides)
    for key, v in config.items():
        if (
            type(v) not in (int, float)
            or not math.isfinite(v)
            or v < 0
            or (key.endswith(("ratio", "iou", "change")) and v > 1)
        ):
            raise ValueError(f"Invalid threshold: {key}")
    return config


def read(path):
    raw = path.read_bytes()
    doc = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(doc, dict) or not isinstance(doc.get("shapes"), list):
        raise ValueError("Expected a LabelMe shapes list")
    for i, s in enumerate(doc["shapes"], 1):
        if (
            not isinstance(s, dict)
            or not all(isinstance(s.get(k), str) for k in ("shape_type", "label"))
            or not isinstance(s.get("points"), list)
        ):
            raise ValueError(f"Malformed shape #{i}")
        for xy in s["points"]:
            if (
                not isinstance(xy, list)
                or len(xy) != 2
                or not all(type(n) in (int, float) and math.isfinite(n) for n in xy)
            ):
                raise ValueError(f"Malformed point in #{i}")
    name = doc.get("imagePath")
    if (
        not isinstance(name, str)
        or "/" in name
        or "\\" in name
        or ":" in name
        or Path(name).suffix.lower() != ".png"
    ):
        raise ValueError("imagePath must name a local PNG sibling")
    pic = path.parent / name
    if pic.is_symlink() or not pic.is_file():
        raise ValueError(f"Missing PNG or symbolic link: {pic}")
    size = (doc.get("imageHeight"), doc.get("imageWidth"))
    with Image.open(pic) as im:
        if not all(type(n) is int for n in size) or size[::-1] != im.size or im.format != "PNG":
            raise ValueError("PNG format or dimensions disagree with JSON")
        im.load()
    return raw, doc, pic, size


def plot(pic, points, issues, changed, scale):
    with Image.open(pic) as im:
        image = im.convert("RGB").resize(
            (im.width * scale, im.height * scale), Image.Resampling.NEAREST
        )
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=17)
    for i, p in points.items():
        if not p:
            continue
        xy = [(x * scale, y * scale) for x, y in p]
        color = "#ff495a" if i in issues else "#ffce39" if i in changed else "#36f59b"
        draw.line(xy + [xy[0]], fill=color, width=4 if i in issues or i in changed else 2)
        center = tuple((min(axis) + max(axis)) / 2 for axis in zip(*xy))
        draw.text(
            center,
            str(i),
            fill=color,
            font=font,
            anchor="mm",
            stroke_width=2,
            stroke_fill="#142034",
        )
    return image


def issue_ids(stats):
    return set(stats["small"] + stats["large"] + stats["invalid"] + stats["outside"]) | {
        i for pair in stats["overlaps"] for i in pair["ids"]
    }


def commit(path, raw, data, folder):
    backup = folder / "backup" / path.name
    backup.parent.mkdir()
    with backup.open("xb") as f:
        f.write(raw)
    if backup.read_bytes() != raw:
        raise OSError("Backup verification failed")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
    try:
        tmp.chmod(path.stat().st_mode)
        if path.read_bytes() != raw:
            raise RuntimeError("Annotation changed during processing")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def process(path, folder, args, cfg, fingerprint):
    raw, doc, pic, size = read(path)
    if sha256(raw).digest() != fingerprint:
        raise RuntimeError(f"Input changed after preflight: {path}")
    folder.mkdir(parents=True)
    shapes = dict(enumerate(doc["shapes"], 1))
    prompts = [i for i, s in shapes.items() if s["label"].startswith("AUTOLABEL")]
    points = {
        i: s["points"]
        for i, s in shapes.items()
        if s["shape_type"] == "polygon" and i not in prompts
    }
    before = audit(points, size, cfg)
    fixing = args.mode == "fix"
    result, blocked = points.copy(), {}
    if fixing:
        groups = {}
        for i, polygon in points.items():
            label = args.label or shapes[i]["label"]
            groups.setdefault(label, {})[i] = polygon
        for group in groups.values():
            proposals, skipped = repair(group, size, cfg)
            result.update(proposals)
            blocked.update(skipped)
    after = audit(result, size, cfg) if fixing else before
    changed = [i for i, p in points.items() if p != result[i]]
    proposed = copy.deepcopy(doc)
    retained = []
    for i, s in enumerate(proposed["shapes"], 1):
        if args.drop_prompts and i in prompts:
            continue
        if i in result:
            s["points"] = result[i]
            if args.label:
                s["label"] = args.label
        retained.append(s)
    proposed["shapes"] = retained
    data = (
        json.dumps(proposed, ensure_ascii=False, indent=2, allow_nan=False).encode() + b"\n"
        if proposed != doc
        else raw
    )
    report = dict(
        version=VERSION,
        mode=args.mode,
        apply=args.apply,
        config=cfg,
        source=path.name,
        source_sha256=sha256(raw).hexdigest(),
        candidate_sha256=sha256(data).hexdigest(),
        labels_before=Counter(s["label"] for s in shapes.values()),
        labels_after=Counter(s["label"] for s in retained),
        prompts=prompts,
        removed_prompts=prompts if args.drop_prompts else [],
        target_label=args.label,
        non_polygons=[i for i, s in shapes.items() if s["shape_type"] != "polygon"],
        before=before,
        after=after,
        changed_geometry=changed,
        blocked=blocked,
        remaining_review=sorted(issue_ids(after) | set(blocked)),
        written=False,
    )
    scale = max(1, min(3, 2048 // max(size)))
    overlay = plot(pic, points, issue_ids(before), [], scale)
    overlay.save(folder / "overlay.png")
    if fixing:
        candidate = plot(pic, result, issue_ids(after) | set(blocked), changed, scale)
        candidate.save(folder / "after.png")
        split = Image.new("RGB", (overlay.width * 2 + 8, overlay.height), "#152131")
        split.paste(overlay)
        split.paste(candidate, (overlay.width + 8, 0))
        split.save(folder / "comparison.png")

    def save_report():
        (folder / "report.txt").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8"
        )

    save_report()
    if args.apply and data != raw:
        commit(path, raw, data, folder)
        report["written"] = True
        save_report()
    print(
        f"{path.name}: {len(points)} polygons, {len(changed)} geometry changes, review {report['remaining_review']} -> {folder}"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path)
    parser.add_argument("--output", type=Path, default=Path("label-qc-results"))
    parser.add_argument("--config", type=Path)
    parser.add_argument("--mode", choices=("check", "fix"), default="check")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--label")
    parser.add_argument("--drop-prompts", action="store_true")
    args = parser.parse_args(argv)
    if args.mode == "check" and (args.apply or args.label is not None or args.drop_prompts):
        parser.error("Use --mode fix for repair options")
    if args.label is not None and (
        not args.label.strip() or args.label.startswith("AUTOLABEL")
    ):
        parser.error("Choose a non-empty, non-prompt label")
    cfg = settings(args.config)
    if args.target.is_symlink():
        parser.error("Symbolic links are unsupported")
    target = args.target.resolve(strict=True)
    root = target if target.is_dir() else target.parent
    output = args.output.resolve()
    if root.is_relative_to(output):
        parser.error("Choose a separate output folder or a child of the input folder")
    files = (
        sorted(p for p in target.rglob("*.json") if not p.is_relative_to(output))
        if target.is_dir()
        else [target]
    )
    if not files:
        parser.error("No JSON files found")
    batch = {}
    for path in files:
        if (
            path.suffix.lower() != ".json"
            or path.is_symlink()
            or not path.resolve().is_relative_to(root)
            or any((p / ".label-qc-run").exists() for p in path.parents)
        ):
            parser.error(f"Expected source JSON outside generated runs: {path}")
        try:
            batch[path] = sha256(read(path)[0]).digest()
        except (ValueError, OSError) as exc:
            raise ValueError(f"{path}: {exc}") from exc
    run = output / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ") + "_" + args.mode)
    run.mkdir(parents=True, exist_ok=False)
    (run / ".label-qc-run").touch()
    for path, fingerprint in batch.items():
        process(path, run / path.relative_to(root).with_suffix(""), args, cfg, fingerprint)


if __name__ == "__main__":
    main()
