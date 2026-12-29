import os
import math
from glob import glob
from PySide6.QtCore import QPointF
from PySide6.QtGui import QPainterPath, QFont, QFontDatabase, QFontMetrics
from core.mk_lib.tools.jhfparser import JhfFont, SimplexFont, JhfPath
from core.mk_lib.tools.shxparser import ShxFont
from core.mk_lib.tools.ttfparser import TrueTypeFont

class GalvoFontPath:
    """
    Receives drawing commands from MeerK40t font parsers and constructs polygons.
    """
    def __init__(self):
        self.polygons = []
        self.current_poly = []
        self.cursor_x = 0
        self.cursor_y = 0

    def new_path(self):
        if self.current_poly:
            self.polygons.append(self.current_poly)
            self.current_poly = []

    def character_end(self):
        self.new_path()

    def move(self, x, y):
        self.new_path()
        self.cursor_x, self.cursor_y = x, y
        self.current_poly.append((x, y))

    def line(self, x0, y0, x1, y1):
        if not self.current_poly:
            self.current_poly.append((self.cursor_x, self.cursor_y))
        self.current_poly.append((x1, y1))
        self.cursor_x, self.cursor_y = x1, y1

    def quad(self, x0, y0, x1, y1, x2, y2):
        steps = 10
        if not self.current_poly:
            self.current_poly.append((self.cursor_x, self.cursor_y))
            
        start_x, start_y = self.cursor_x, self.cursor_y
        for i in range(1, steps + 1):
            t = i / steps
            x = (1 - t)**2 * start_x + 2 * (1 - t) * t * x1 + t**2 * x2
            y = (1 - t)**2 * start_y + 2 * (1 - t) * t * y1 + t**2 * y2
            self.current_poly.append((x, y))
            
        self.cursor_x, self.cursor_y = x2, y2

    def cubic(self, x0, y0, x1, y1, x2, y2, x3, y3):
        steps = 10
        if not self.current_poly:
            self.current_poly.append((self.cursor_x, self.cursor_y))
            
        start_x, start_y = self.cursor_x, self.cursor_y
        for i in range(1, steps + 1):
            t = i / steps
            x = (1-t)**3 * start_x + 3*(1-t)**2 * t * x1 + 3*(1-t) * t**2 * x2 + t**3 * x3
            y = (1-t)**3 * start_y + 3*(1-t)**2 * t * y1 + 3*(1-t) * t**2 * y2 + t**3 * y3
            self.current_poly.append((x, y))
            
        self.cursor_x, self.cursor_y = x3, y3

    def close(self):
        if self.current_poly and len(self.current_poly) > 1:
            self.current_poly.append(self.current_poly[0])
        self.new_path()

    def arc(self, x0, y0, cx, cy, x1, y1):
        # Simplify arc to a line for now
        self.line(None, None, x1, y1)


class TextParser:
    """
    Unified High-Performance Vector Font Parser for both QML CAD and Desktop UI.
    Supports:
      - Windows System & User TrueType/OpenType fonts
      - Single-line engraving vector fonts (Hershey Simplex, .jhf, .shx)
      - Exact millimeter cap-height scaling
      - Multi-line block layout with alignment (left, center, right)
      - Bold, Italic, and horizontal Slant
      - Direct Cartesian polygons centered at (0, 0) mm
    """
    def __init__(self):
        self.fonts = {}
        self._font_families = []
        self._loaded_app_fonts = {}
        self.load_system_fonts()

    def load_system_fonts(self):
        """Scans standard Windows and local font directories."""
        self.fonts.clear()
        windir = os.environ.get("WINDIR", "C:\\Windows")
        font_dir = os.path.join(windir, "Fonts")
        
        ttf_files = glob(os.path.join(font_dir, "*.ttf")) + glob(os.path.join(font_dir, "*.otf"))
        
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            user_font_dir = os.path.join(local_app_data, "Microsoft", "Windows", "Fonts")
            ttf_files += glob(os.path.join(user_font_dir, "*.ttf"))
            ttf_files += glob(os.path.join(user_font_dir, "*.otf"))
            
        for file in ttf_files:
            name = os.path.basename(file)
            self.fonts[name] = file
            
        local_fonts = os.path.join(os.path.dirname(__file__), "fonts")
        if os.path.exists(local_fonts):
            for file in glob(os.path.join(local_fonts, "*.*")):
                if file.endswith(('.ttf', '.otf', '.jhf', '.shx')):
                    name = os.path.basename(file)
                    self.fonts[name] = file
                    
        self.fonts = dict(sorted(self.fonts.items()))

    def get_available_fonts(self) -> list:
        """Returns clean list of all available fonts for UI selectors."""
        common = [
            "Simplex (Single-Stroke Vector)",
            "Arial",
            "Segoe UI",
            "Calibri",
            "Times New Roman",
            "Consolas",
            "Courier New",
            "Verdana",
            "Tahoma",
            "Trebuchet MS",
            "Georgia",
            "Impact"
        ]
        result = list(common)
        try:
            db_fams = list(QFontDatabase.families())
            for f in db_fams:
                if f not in result:
                    result.append(f)
        except Exception:
            pass

        # Also add any local .jhf / .shx fonts
        for name in self.fonts:
            if name.lower().endswith(('.jhf', '.shx')) and name not in result:
                result.append(name)
        return result

    def _resolve_qfont(self, font_name: str, base_size: int = 200, bold: bool = False, italic: bool = False) -> QFont:
        """Resolves font_name to a QFont, loading custom application font if necessary."""
        family_name = font_name
        if font_name in self.fonts:
            file_path = self.fonts[font_name]
            if file_path not in self._loaded_app_fonts:
                db = QFontDatabase()
                font_id = db.addApplicationFont(file_path)
                if font_id != -1:
                    fams = db.applicationFontFamilies(font_id)
                    if fams:
                        self._loaded_app_fonts[file_path] = fams[0]
            if file_path in self._loaded_app_fonts:
                family_name = self._loaded_app_fonts[file_path]

        qf = QFont(family_name, base_size)
        qf.setBold(bold)
        qf.setItalic(italic)
        return qf

    def render_simplex(self, text: str, font_h_mm: float = 10.0, slant_deg: float = 0.0) -> dict:
        """Renders single-stroke Hershey Simplex CAD font."""
        sfont = SimplexFont('')
        spath = JhfPath()
        sfont.render(spath, text, True, font_h_mm, 1.0, 1.0, 'start')

        strokes = []
        curr = []
        for item in spath.path:
            if item is None:
                if curr: strokes.append(curr); curr = []
            elif isinstance(item, tuple):
                if len(item) == 2:
                    if curr: strokes.append(curr)
                    curr = [item]
                elif len(item) == 4:
                    if not curr: curr.append((item[0], item[1]))
                    elif curr[-1] != (item[0], item[1]):
                        strokes.append(curr)
                        curr = [(item[0], item[1])]
                    curr.append((item[2], item[3]))
        if curr: strokes.append(curr)

        if not strokes:
            return {"success": True, "paths": [], "wMm": 0.0, "hMm": 0.0}

        all_pts = [p for s in strokes for p in s]
        min_x = min(p[0] for p in all_pts)
        max_x = max(p[0] for p in all_pts)
        min_y = min(p[1] for p in all_pts)
        max_y = max(p[1] for p in all_pts)
        cx = (min_x + max_x) / 2.0
        cy = (min_y + max_y) / 2.0

        slant_rad = math.radians(slant_deg)
        clean = []
        for s in strokes:
            poly = []
            for p in s:
                x = p[0] - cx
                y = p[1] - cy
                if slant_deg != 0:
                    x += y * math.tan(slant_rad)
                poly.append([round(x, 4), round(y, 4)])
            if len(poly) >= 2:
                clean.append(poly)

        w = round(max_x - min_x, 3)
        h = round(max_y - min_y, 3)
        return {"success": True, "paths": clean, "wMm": w, "hMm": h}

    def generate_entity(self, text: str, font_name: str = "Segoe UI", font_h_mm: float = 4.0,
                        bold: bool = False, italic: bool = False, align: str = "center",
                        line_spacing: float = 1.0, slant_deg: float = 0.0, char_space: float = 0.0) -> dict:
        """
        High-performance vector generator for QML CAD Text Entities.
        Returns: { 'success': True, 'wMm': float, 'hMm': float, 'paths': list of [[x, y], ...] }
        Coordinates are centered at (0, 0) mm with Cartesian (+Y up).
        """
        if not text:
            return {"success": True, "paths": [], "wMm": 0.0, "hMm": 0.0}

        # 1. Hershey Simplex Single-Stroke
        if font_name and ("Simplex" in font_name or font_name.lower().endswith(".jhf")):
            return self.render_simplex(text, font_h_mm, slant_deg)

        # 2. AutoCAD .SHX single-stroke fonts
        if font_name and font_name.lower().endswith(".shx") and font_name in self.fonts:
            try:
                cfont = ShxFont(self.fonts[font_name])
                path = GalvoFontPath()
                cfont.render(path, text, True, font_h_mm, 1.0, 1.1, align)
                path.new_path()
                clean = [[[round(pt[0], 4), round(pt[1], 4)] for pt in poly] for poly in path.polygons if len(poly) >= 2]
                return {"success": True, "paths": clean, "wMm": font_h_mm * len(text) * 0.7, "hMm": font_h_mm}
            except Exception as e:
                print(f"[TextParser] SHX error: {e}")

        # 3. Standard TrueType / OpenType High-Precision Vector Engine
        try:
            lines = str(text).splitlines()
            if not lines:
                return {"success": True, "paths": [], "wMm": 0.0, "hMm": 0.0}

            base_size = 200
            qf = self._resolve_qfont(font_name, base_size=base_size, bold=bold, italic=italic)
            if char_space != 0:
                qf.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, char_space * (base_size / 4.0))

            fm = QFontMetrics(qf)
            cap_h = fm.capHeight() if fm.capHeight() > 0 else (fm.ascent() * 0.7)
            if cap_h <= 0:
                cap_h = float(base_size)

            scale = font_h_mm / cap_h
            line_h_mm = font_h_mm + line_spacing

            line_widths = [fm.horizontalAdvance(l) * scale for l in lines]
            max_w = max(line_widths) if line_widths else 0.0
            total_h = (len(lines) - 1) * line_h_mm + font_h_mm

            slant_rad = math.radians(slant_deg)
            align_lower = (align or "center").lower()

            all_polys = []
            for idx, line in enumerate(lines):
                if not line:
                    continue
                p = QPainterPath()
                p.addText(0, 0, qf, line)
                lw = line_widths[idx]

                if "left" in align_lower:
                    ox = -max_w / 2.0
                elif "right" in align_lower:
                    ox = max_w / 2.0 - lw
                else:  # center
                    ox = -lw / 2.0

                oy = (total_h / 2.0) - (idx * line_h_mm) - font_h_mm

                for sp in p.toSubpathPolygons():
                    pts = []
                    for k in range(sp.size()):
                        pt = sp.at(k)
                        x = ox + pt.x() * scale
                        y = oy - pt.y() * scale
                        if slant_deg != 0:
                            x += y * math.tan(slant_rad)
                        pts.append([round(x, 4), round(y, 4)])
                    if len(pts) >= 2:
                        all_polys.append(pts)

            return {
                "success": True,
                "paths": all_polys,
                "wMm": round(max_w, 3),
                "hMm": round(total_h, 3)
            }
        except Exception as e:
            print(f"[TextParser] generate_entity error: {e}")
            return {"success": False, "paths": [], "wMm": 0.0, "hMm": 0.0}

    def parse_text(self, text: str, font_name: str, font_size: float = 10.0, bold: bool = False, italic: bool = False, align: str = "start") -> list:
        """
        Backward-compatible method matching original TextParser signature.
        Returns a flat list of polygon contours: [ [(x, y), ...], ... ]
        """
        res = self.generate_entity(
            text=text,
            font_name=font_name,
            font_h_mm=font_size,
            bold=bold,
            italic=italic,
            align=align
        )
        return res.get("paths", [])
