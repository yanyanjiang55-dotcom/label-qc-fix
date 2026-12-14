"""Create a synthetic PNG and LabelMe annotations without external imagery."""

import json
from pathlib import Path

from PIL import Image, ImageDraw


def create(folder):
    image = Image.new("RGB", (320, 180), "#253b34")
    draw = ImageDraw.Draw(image)
    for y in range(0, 180, 9):
        draw.line((0, y, 320, y + 25), fill="#344c3f", width=3)
    shapes = []
    for i, (y, end) in enumerate([(16, 61), (58, 100), (105, 147)]):
        for k in range(36):
            value = 130 + int(80 * (1 - abs(k - 18) / 18))
            draw.line((24, y + k, 292, y + k + 14), fill=(value - 20, value, value + 18))
        for x in range(30, 292, 22):
            edge = y + (x - 24) * 14 / 268
            draw.line((x, edge, x, edge + 35), fill="#7996a4")
        points = [[24, y], [292, y + 14], [292, end + 14], [24, end]]
        if i == 2:
            points += [[24, 135], [28, 135], [24, 135]]
        shapes.append(dict(label="greenhouse", shape_type="polygon", points=points, flags={}))
    path = folder / "demo.json"
    if path.exists() or (folder / "demo.png").exists():
        raise FileExistsError("Use an empty folder")
    image.save(folder / "demo.png")
    path.write_text(
        json.dumps(
            dict(
                imagePath="demo.png",
                imageHeight=180,
                imageWidth=320,
                imageData=None,
                flags={},
                shapes=shapes,
            ),
            indent=2,
        )
        + "\n",
        encoding="utf8",
    )
    return path


if __name__ == "__main__":
    create(Path.cwd())
