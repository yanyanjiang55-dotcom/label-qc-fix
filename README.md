# label-qc-fix

[简体中文](README_CN.md) · [Codex skill](SKILL.md) · [MIT](LICENSE)

Check LabelMe polygon annotations from X-AnyLabeling and preview geometry repairs before editing a dataset. Run it as a Python CLI or a Codex skill. Built for adjacent greenhouse roofs in aerial imagery, it also supports other polygon labels.

![Synthetic example. Three roof polygons before and after repair](examples/comparison.png)

**Left** shows two overlapping roofs and a self-touching edge on roof 3. **Right** shows proposed edits in yellow. Green marks unchanged polygons and red flags review items. The example is generated entirely from code. It illustrates geometry checks, not measured segmentation accuracy.

## Try it in a virtual environment

Use Python 3.11–3.14. On systems where Python is named `python3`, use that command to create the environment.

```bash
git clone https://github.com/yanyanjiang55-dotcom/label-qc-fix.git
cd label-qc-fix
python -m venv .venv
```

Activate with `.\.venv\Scripts\Activate.ps1` in PowerShell or `source .venv/bin/activate` in Bash.

```bash
python -m pip install -r requirements.txt
python scripts/run_labels.py examples/demo.json
python scripts/run_labels.py examples/demo.json --mode fix
```

Both demo commands leave the annotation untouched. Open the newest `label-qc-results/<UTC timestamp>_fix/demo/comparison.png` and `report.txt`. With the default settings the demo goes from one invalid polygon and one overlapping pair to zero of each. The report is JSON-formatted text. `written` indicates whether the source file was replaced.

## Use your own data

Pass one JSON or a folder containing only annotation JSONs and their images. Directories are scanned recursively. Each JSON needs `imageWidth`, `imageHeight`, `imagePath` (a sibling PNG filename), and `shapes` with `label`, `shape_type` and finite `[x, y]` points. Keep configuration outside the input folder. The entire batch is preflighted before writes. Missing images, inconsistent dimensions or malformed shapes stop the batch.

Run the following commands separately. Review the second command’s preview before choosing the third.

```bash
python scripts/run_labels.py data/train --output results
python scripts/run_labels.py data/train --output results --mode fix
python scripts/run_labels.py data/train --output results --mode fix --apply
```

- **Check** writes a polygon overlay and report. **Fix** also writes an after image and a side-by-side comparison. Each run has its own directory and mirrors input subfolders.
- **Apply** verifies a byte-for-byte backup at `<run>/<relative stem>/backup/<original filename>` before replacing each changed JSON. PNG inputs stay untouched. To undo, close the editor and copy that backup over its corresponding JSON. Backups can contain embedded images. Keep results private. A batch is atomic per file, not across files.
- Polygon IDs refer to the original one-based shape order. Labels and non-polygon shapes are preserved by default. To preview a single-class conversion and removal of all shapes whose labels start with `AUTOLABEL`, run the command below. These two options change the scope of an edit. Add `--apply` only if both are intended.

```bash
python scripts/run_labels.py data/train --mode fix --label greenhouse --drop-prompts
```

## How decisions are made

The checker uses Shapely for validity and the shoelace formula for areas in px². It rounds vertices to the nearest pixel for OpenCV masks. Reports list overlapping pairs across classes. Repairs distribute shared pixels **within each target class**, using the larger interior Euclidean distance. Ties go to the earlier shape. Geometry repair keeps the largest polygon from `make_valid` or the largest connected mask component and simplifies its exterior. It can discard holes or fragments.

| Setting | Default | Effect |
| --- | ---: | --- |
| overlap_pixels / overlap_ratio | 20 / 0.05 | Both intersection pixels and fraction of the smaller mask must exceed the limits |
| duplicate_iou | 0.90 | Flag near duplicates for review even below the pixel cutoff |
| min_area / large_factor | 30 / 4 | Flag areas below 30 or above four times the median |
| max_area_change | 0.05 | Reject proposed geometry if it changes area by more than 5% from the original |
| epsilon | 0.7 | Contour simplification tolerance in pixels |

Pass `--config policy.json` with partial overrides, e.g. `{"overlap_ratio": 0.10}`. See [defaults](scripts/config.json). Rerun checks for all labeled images after changing thresholds. Each report includes the effective configuration, tool version, input and candidate hashes, skipped IDs and post-repair checks.

**Limits.** Out-of-bounds shapes remain for review and are excluded from mask comparisons. Zero-area shapes, near duplicates and rejected changes can leave unresolved issues. Check `blocked` and `remaining_review`. The algorithm does not read image features to locate boundaries. Inspect the overlay before applying. Repeated previews use current annotations, and additional passes may change the result. Full-image masks and pairwise checks favor small tiles over large mosaics.

## Codex and development

Copy `SKILL.md`, `agents/` and `scripts/` together into a new skill folder such as `~/.codex/skills/label-qc-fix-public/`. Keep existing installations separate. Point Codex to the Python interpreter where you installed the dependencies. Example request: “Use label-qc-fix to check the annotations in data/train and show the remaining issues.”

Run `python -m unittest discover -s tests -v`. To regenerate the example, run `python /path/to/examples/generate.py` in an empty folder. Contributions with small reproducible synthetic cases are welcome.
