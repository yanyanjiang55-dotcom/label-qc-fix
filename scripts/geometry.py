"""Geometry checks and conservative repair proposals. IDs are one-based."""

from itertools import combinations
from statistics import median

import cv2
import numpy as np
from shapely import Polygon, make_valid


def area(points):
    a = np.asarray(points, dtype=np.float64)
    if len(a) < 3:
        return 0.0
    x, y = a.T
    return float(abs(x @ np.roll(y, -1) - y @ np.roll(x, -1)) / 2)


def polygon_parts(g):
    if g.geom_type == "Polygon" and not g.is_empty:
        yield g
    for child in getattr(g, "geoms", ()):
        yield from polygon_parts(child)


def largest(g):
    part = max(polygon_parts(g), key=lambda x: x.area, default=None)
    if part is None:
        return None
    return [[float(x), float(y)] for x, y in list(part.exterior.coords)[:-1]]


def raster(points, size):
    mask = np.zeros(size, np.uint8)
    if len(points) >= 3:
        cv2.fillPoly(mask, [np.rint(points).astype(np.int32)], 1)
    return mask


def overlaps(masks, cfg):
    counts = {i: int(m.sum()) for i, m in masks.items()}
    for i, j in combinations(masks, 2):
        n = cv2.countNonZero(cv2.bitwise_and(masks[i], masks[j]))
        if not n:
            continue
        ratio = n / min(counts[i], counts[j])
        iou = n / (counts[i] + counts[j] - n)
        if (n > cfg["overlap_pixels"] and ratio > cfg["overlap_ratio"]) or iou > cfg[
            "duplicate_iou"
        ]:
            yield dict(
                ids=[i, j], pixels=n, ratio=ratio, iou=iou, duplicate=iou > cfg["duplicate_iou"]
            )


def audit(points, size, cfg):
    areas = {i: area(p) for i, p in points.items()}
    values = list(areas.values())
    stats = [min(values), median(values), max(values)] if values else []
    invalid = [i for i, p in points.items() if len(p) < 3 or not Polygon(p).is_valid]
    outside = [
        i
        for i, p in points.items()
        if any(not (0 <= x < size[1] and 0 <= y < size[0]) for x, y in p)
    ]
    masks = {i: raster(p, size) for i, p in points.items() if i not in outside}
    return dict(
        polygons=len(points),
        invalid=invalid,
        outside=outside,
        small=[i for i, a in areas.items() if a < cfg["min_area"]],
        large=[i for i, a in areas.items() if a > stats[1] * cfg["large_factor"]],
        area_min_median_max=stats,
        overlaps=list(overlaps(masks, cfg)),
    )


def contour(mask, epsilon):
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count <= 1:
        return None
    main = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
    contours, _ = cv2.findContours(
        (labels == main).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE
    )
    line = max(contours, key=cv2.contourArea)
    q = cv2.approxPolyDP(line, epsilon, True).reshape(-1, 2).astype(float).tolist()
    if len(q) < 3 or not area(q):
        return None
    if not Polygon(q).is_valid:
        q = largest(make_valid(Polygon(q)))
    return q


def repair(points, size, cfg):
    """Compare every candidate to the input, including after simplification."""
    result = points.copy()
    blocked = {}

    def accept(i, q):
        old = area(points[i])
        if not q or not old or not Polygon(q).is_valid:
            blocked[i] = "degenerate or unrepresentable geometry"
        elif abs(area(q) - old) > old * cfg["max_area_change"]:
            blocked[i] = f"area guard: {old:.3f} -> {area(q):.3f}"
        elif area(q) < cfg["min_area"]:
            blocked[i] = "candidate below minimum area"
        else:
            result[i] = q
            return
        result[i] = points[i]

    outside = set(audit(points, size, cfg)["outside"])
    for i, p in points.items():
        if i in outside or len(p) < 3:
            blocked[i] = "outside image or fewer than three points"
        elif not Polygon(p).is_valid:
            accept(i, largest(make_valid(Polygon(p))))
    masks = {i: raster(p, size) for i, p in result.items() if i not in blocked}
    hits = list(overlaps(masks, cfg))
    # Exact and near duplicates need a human decision. Never drop an instance.
    for hit in hits:
        if hit["duplicate"]:
            for i in hit["ids"]:
                blocked[i] = "possible duplicate"
                result[i] = points[i]
    distances = {}
    kept = {}
    for hit in hits:
        i, j = hit["ids"]
        if i in blocked or j in blocked:
            continue
        for k in (i, j):
            if k not in distances:
                kept[k] = masks[k].copy()
                distances[k] = cv2.distanceTransform(
                    np.pad(masks[k], 1), cv2.DIST_L2, cv2.DIST_MASK_PRECISE
                )[1:-1, 1:-1]
        shared = (masks[i] & masks[j]).astype(bool)
        wins = distances[i] >= distances[j]
        kept[i][shared & ~wins] = 0
        kept[j][shared & wins] = 0
    for i, mask in kept.items():
        if not np.array_equal(mask, masks[i]):
            accept(i, contour(mask, cfg["epsilon"]))
    return result, blocked
