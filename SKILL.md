---
name: label-qc-fix
description: Check local LabelMe polygon annotations and preview or apply conservative geometry repairs. Use for explicit annotation QC or repair requests, including 跑标注质检 and 修复标注.
---

# Label QC Fix

Run `scripts/run_labels.py` with the skill's Python environment. Resolve its path relative to this file. Use absolute paths for user data and the output folder. If the user has not specified the target, ask which file or dataset to inspect.

- Default to `python scripts/run_labels.py TARGET --output OUTPUT`. Input is one JSON or a directory of annotations with adjacent PNGs. On failed validation, report the file and ask about the mismatch. Never invent an image path, scale coordinates or skip a bad file silently.
- Preview repairs with `--mode fix`. Write only when the user explicitly requests modifying annotations, using `--mode fix --apply`. Only pass `--label NAME` for an explicitly requested single-class conversion and `--drop-prompts` for explicit AUTOLABEL cleanup. Keep original images and previous runs intact.
- Read `scripts/config.json` and use `--config PATH` for overrides. After changing thresholds, rerun checks across the labeled dataset before comparing runs. Keep evaluation data separate unless the user includes it.
- Read each report.txt as JSON. Report input and proposed counts, written state, original IDs of blocked or remaining issues, image and backup paths, and limitations. Preview reports describe proposed results. Geometric validity cannot establish the true boundary. If a batch fails, inspect written reports and backups before retrying.
