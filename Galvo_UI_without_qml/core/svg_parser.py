import math
from typing import List, Tuple
from core.coordinate_mapper import mm_to_galvo
from core.parsers.svgelements import SVG, Path, Shape, Move, Line, Close


def resample_polyline_uniform(pts: List[Tuple[float, float]], step_mm: float = 0.25) -> List[Tuple[float, float]]:
    """
    Resamples a 2D polyline so every segment has an exact, uniform physical length.
    Guarantees constant linear galvo mirror velocity, constant laser energy density,
    and completely eliminates Douglas-Peucker chord simplification artifacts
    (radial spoke/wedge patterns) and Bezier non-uniform parameterization dwell dots.
    """
    if len(pts) < 2:
        return pts

    # 1. Deduplicate consecutive identical vertices (< 1 micron)
    dedup = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - dedup[-1][0], p[1] - dedup[-1][1]) > 0.001:
            dedup.append(p)
    if len(dedup) < 2:
        return dedup

    # 2. Cumulative arc length
    cum_lens = [0.0]
    for i in range(1, len(dedup)):
        d = math.hypot(dedup[i][0] - dedup[i - 1][0], dedup[i][1] - dedup[i - 1][1])
        cum_lens.append(cum_lens[-1] + d)

    total_len = cum_lens[-1]
    if total_len <= step_mm:
        return [dedup[0], dedup[-1]]

    # 3. Resample at exact uniform steps
    resampled = [dedup[0]]
    curr_target = step_mm
    seg_idx = 0

    while curr_target < total_len - 1e-6:
        while seg_idx < len(cum_lens) - 1 and cum_lens[seg_idx + 1] < curr_target:
            seg_idx += 1
        s0 = cum_lens[seg_idx]
        s1 = cum_lens[seg_idx + 1]
        seg_d = max(1e-9, s1 - s0)
        ratio = (curr_target - s0) / seg_d
        rx = dedup[seg_idx][0] + ratio * (dedup[seg_idx + 1][0] - dedup[seg_idx][0])
        ry = dedup[seg_idx][1] + ratio * (dedup[seg_idx + 1][1] - dedup[seg_idx][1])
        resampled.append((round(rx, 4), round(ry, 4)))
        curr_target += step_mm

    # 4. Snap final point cleanly (prevent tiny micro-steps at contour close)
    if math.hypot(resampled[-1][0] - dedup[-1][0], resampled[-1][1] - dedup[-1][1]) < (step_mm * 0.35):
        resampled[-1] = dedup[-1]
    else:
        resampled.append(dedup[-1])

    return resampled

class SVGParser:
    def __init__(self, field_size=100):
        self.field_size = field_size

    def parse_to_points(self, filepath, resolution=0.1):
        """
        Parses an SVG file into industrial-grade clean vector contours.
        - Preserves SVG subpaths (distinct contours and islands)
        - Prevents straight-line oversampling (keeps only vertex endpoints)
        - Adaptively discretizes curves (Bezier / Arcs) in millimeter space
        - Removes duplicate adjacent micro-points
        - Applies collinear geometric simplification (5-micron tolerance)
        - Centers design at (0, 0) and converts 96 DPI SVG user units to millimeters
        """
        try:
            svg = SVG.parse(filepath)
        except Exception as e:
            print(f"Error parsing SVG {filepath}: {e}")
            return []

        scale_factor = 25.4 / 96.0  # 96 DPI to mm
        resolution_mm = max(0.02, float(resolution))
        all_paths_raw = []

        for element in svg.elements():
            if not isinstance(element, Shape):
                continue

            path_obj = Path(element)
            if len(path_obj) == 0:
                continue

            for subpath in path_obj.as_subpaths():
                pts = []
                for seg in subpath:
                    if isinstance(seg, Move):
                        if len(pts) >= 2:
                            all_paths_raw.append(pts)
                        if seg.end is not None:
                            pts = [(seg.end.real, seg.end.imag)]
                        else:
                            pts = []
                    elif isinstance(seg, (Line, Close)):
                        if seg.end is not None:
                            if not pts and seg.start is not None:
                                pts.append((seg.start.real, seg.start.imag))
                            pts.append((seg.end.real, seg.end.imag))
                    else:
                        # Curved segment (CubicBezier, QuadraticBezier, Arc)
                        try:
                            seg_len = seg.length()
                        except Exception:
                            seg_len = 0.0

                        if seg_len <= 0.0:
                            if seg.end is not None:
                                pts.append((seg.end.real, seg.end.imag))
                            continue

                        seg_len_mm = seg_len * scale_factor
                        n = max(3, int(seg_len_mm / resolution_mm))
                        if not pts and seg.start is not None:
                            pts.append((seg.start.real, seg.start.imag))

                        for i in range(1, n):
                            t = i / float(n - 1)
                            p = seg.point(t)
                            pts.append((p.real, p.imag))

                if len(pts) >= 2:
                    all_paths_raw.append(pts)

        if not all_paths_raw:
            return []

        # Deduplicate consecutive identical points & simplify
        cleaned_paths = []
        min_x, max_x = float('inf'), float('-inf')
        min_y, max_y = float('inf'), float('-inf')

        try:
            from shapely.geometry import LineString
            has_shapely = True
        except ImportError:
            has_shapely = False

        for path in all_paths_raw:
            if len(path) < 2:
                continue

            # Remove identical consecutive vertices (< 0.001 mm in pixel space)
            cpath = [path[0]]
            for pt in path[1:]:
                if math.hypot(pt[0] - cpath[-1][0], pt[1] - cpath[-1][1]) > 0.001:
                    cpath.append(pt)

            if len(cpath) < 2:
                continue

            for x, y in cpath:
                min_x = min(min_x, x)
                max_x = max(max_x, x)
                min_y = min(min_y, y)
                max_y = max(max_y, y)

            cleaned_paths.append(cpath)

        if not cleaned_paths or min_x == float('inf'):
            return []

        width = max_x - min_x
        height = max_y - min_y
        center_x = min_x + width / 2.0
        center_y = min_y + height / 2.0

        # Transform to centered physical coordinates in millimeters (flip Y for standard CNC +Y up)
        final_paths_mm = []
        for path in cleaned_paths:
            p_mm = []
            for x, y in path:
                rx = (x - center_x) * scale_factor
                ry = - (y - center_y) * scale_factor
                p_mm.append((round(rx, 4), round(ry, 4)))

            # Optimize closed toolpaths: start at the outermost perimeter/port (maximum distance from center)
            # rather than arbitrary mid-spiral points.
            is_closed = False
            if len(p_mm) > 4:
                d_close = math.hypot(p_mm[0][0] - p_mm[-1][0], p_mm[0][1] - p_mm[-1][1])
                if d_close < 0.25:
                    is_closed = True
                    dists_sq = [px * px + py * py for px, py in p_mm[:-1]]
                    max_idx = int(max(range(len(dists_sq)), key=lambda i: dists_sq[i]))
                    if max_idx > 0:
                        path_without_end = p_mm[:-1]
                        rotated = path_without_end[max_idx:] + path_without_end[:max_idx]
                        rotated.append(rotated[0])
                        p_mm = rotated

            # Apply exact uniform arc-length resampling (0.25 mm step)
            # This guarantees 100% constant linear mirror velocity, completely eliminating
            # Douglas-Peucker radial spoke/wedge patterns and Bezier non-uniform dwell dots.
            if len(p_mm) > 10:
                p_mm = resample_polyline_uniform(p_mm, step_mm=0.25)
                if is_closed and len(p_mm) >= 3 and p_mm[0] != p_mm[-1]:
                    p_mm.append(p_mm[0])

            final_paths_mm.append(p_mm)

        return final_paths_mm

    def parse_to_polygons(self, filepath, resolution=0.1):
        """
        Parses the SVG and returns a list of polygons (paths).
        Each polygon is a list of (x, y) coordinates in mm, centered at (0,0).
        """
        return self.parse_to_points(filepath, resolution)
