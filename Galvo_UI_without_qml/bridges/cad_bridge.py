import sys
import os
import time
import math
import json
import copy
import datetime
import uuid
from PySide6.QtCore import QObject, Signal, Slot, Property, Qt, QThread
from PySide6.QtGui import QPainterPath, QFont, QPolygonF, QFontDatabase, QFontMetrics
from PySide6.QtWidgets import QApplication

_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _root not in sys.path:
    sys.path.insert(0, _root)

from core.motion_planner import MotionPlanner, compute_hatch_geometry
from core.coordinate_mapper import CoordinateConfig
from core.mk_lib.tools.jhfparser import SimplexFont, JhfPath
from machine.galvo_threads import ExecutionThread, PreviewThread
from core.dxf import DXFParser
from core.svg_parser import SVGParser
from core.text_parser import TextParser
from core.gerber_parser import GerberParser
from core.image_parser import ImageParser
from configparser import ConfigParser
from PySide6.QtCore import QUrl
from urllib.parse import unquote

try:
    import qrcode
except ImportError:
    qrcode = None


class MockMainWindow:
    """Lightweight adapter providing required galvo controller & planner attributes if QWidget is used."""
    def __init__(self, galvo_controller):
        self.galvo_controller = galvo_controller
        self.planner = MotionPlanner()
        self.galvo_config = CoordinateConfig()
        self.galvo_threads = {}


class FileImportWorker(QThread):
    """Parses DXF/SVG/Gerber/Raster vector files off the main Qt GUI thread."""
    completed = Signal(dict)
    progress = Signal(float, str)
    error = Signal(str)

    def __init__(self, local_path, ext, field_size, parent=None):
        super().__init__(parent)
        self.local_path = local_path
        self.ext = ext
        self.field_size = field_size

    def run(self):
        try:
            file_name = os.path.basename(self.local_path)
            ext_label = self.ext.lstrip('.').upper() if self.ext else "VECTOR"
            self.progress.emit(8.0, f"Reading {file_name}...")
            if self.isInterruptionRequested():
                return

            polygons = []
            if self.ext == ".dxf":
                parser = DXFParser(self.local_path)
                self.progress.emit(35.0, f"Parsing {ext_label} entities...")
                if self.isInterruptionRequested():
                    return
                polygons = parser.parse_to_polygons(field_size=self.field_size)
            elif self.ext == ".svg":
                parser = SVGParser(field_size=self.field_size)
                self.progress.emit(35.0, f"Parsing {ext_label} vector paths...")
                if self.isInterruptionRequested():
                    return
                polygons = parser.parse_to_polygons(self.local_path)
            elif self.ext in ('.gbr', '.gtl', '.gbl', '.gto', '.gbo', '.gts', '.gbs', '.gml', '.gtp', '.gbp', '.drl', '.txt'):
                parser = GerberParser(self.local_path)
                self.progress.emit(35.0, f"Parsing {ext_label} PCB artwork...")
                if self.isInterruptionRequested():
                    return
                polygons = parser.parse_to_polygons(field_size=self.field_size)
            elif self.ext in ('.bmp', '.jpg', '.jpeg', '.png'):
                parser = ImageParser(field_size=self.field_size)
                self.progress.emit(35.0, "Processing raster scanlines...")
                if self.isInterruptionRequested():
                    return
                polygons = parser.parse_to_polygons(self.local_path)
            else:
                parser = SVGParser(field_size=self.field_size)
                self.progress.emit(35.0, f"Parsing {ext_label} vector paths...")
                if self.isInterruptionRequested():
                    return
                polygons = parser.parse_to_polygons(self.local_path)

            if self.isInterruptionRequested():
                return

            if not polygons:
                self.error.emit(f"No vector curves or polylines found in {file_name}.")
                return

            total_polys = len(polygons)
            self.progress.emit(62.0, f"Optimizing {total_polys} vector path(s)...")

            # Deduplicate identical overlapping paths (e.g. SVG Fill + Stroke exports) and compute bounds
            dedup_polys = []
            seen_polys = set()
            min_x, max_x = float('inf'), float('-inf')
            min_y, max_y = float('inf'), float('-inf')
            step_notify = max(1, total_polys // 15)

            for idx, poly in enumerate(polygons):
                if self.isInterruptionRequested():
                    return
                if not poly or len(poly) < 2:
                    continue
                poly_key = tuple((round(float(pt[0]), 3), round(float(pt[1]), 3)) for pt in poly)
                poly_key_rev = tuple(reversed(poly_key))
                if poly_key in seen_polys or poly_key_rev in seen_polys:
                    continue
                seen_polys.add(poly_key)
                dedup_polys.append(poly)
                for pt in poly:
                    px = float(pt[0])
                    py = float(pt[1])
                    if px < min_x:
                        min_x = px
                    if px > max_x:
                        max_x = px
                    if py < min_y:
                        min_y = py
                    if py > max_y:
                        max_y = py
                if idx % step_notify == 0:
                    pct = 62.0 + 18.0 * ((idx + 1) / total_polys)
                    self.progress.emit(pct, f"Analyzing geometry ({idx + 1}/{total_polys})...")

            if min_x == float('inf') or not dedup_polys:
                self.error.emit("Invalid geometry found.")
                return

            bw = float(max_x - min_x) if max_x > min_x else 10.0
            bh = float(max_y - min_y) if max_y > min_y else 10.0
            cx = float((min_x + max_x) / 2.0)
            cy = float((min_y + max_y) / 2.0)

            # Center coordinates relative to design center (cx, cy) so (0, 0) is shape center
            raw_centered = []
            rel_paths = []
            total_dedup = len(dedup_polys)
            step_center = max(1, total_dedup // 15)
            for idx, poly in enumerate(dedup_polys):
                if self.isInterruptionRequested():
                    return
                centered_poly = [(float(pt[0]) - cx, float(pt[1]) - cy) for pt in poly]
                raw_centered.append(centered_poly)
                rel_paths.append([[round(p[0], 4), round(p[1], 4)] for p in centered_poly])
                if idx % step_center == 0:
                    pct = 80.0 + 17.0 * ((idx + 1) / total_dedup)
                    self.progress.emit(pct, f"Preparing canvas vectors ({idx + 1}/{total_dedup})...")

            shape_name = os.path.splitext(file_name)[0]
            self.progress.emit(100.0, f"Finalizing {file_name}...")

            result = {
                "shape_name": shape_name,
                "file_name": file_name,
                "local_path": self.local_path,
                "ext": self.ext,
                "cx": cx,
                "cy": cy,
                "bw": bw,
                "bh": bh,
                "rel_paths": rel_paths,
                "raw_polygons": raw_centered,
                "poly_count": len(raw_centered)
            }
            self.completed.emit(result)

        except Exception as e:
            self.error.emit(str(e))


class CadBridge(QObject):
    """
    High-Performance QObject Bridge connecting the QML CAD Canvas directly
    to the Galvo Hardware Controller, MotionPlanner, Red-Light Guide (F1),
    Laser Execution Engine (F2), and Vector DXF/SVG/Gerber/BMP Parsers.
    """
    cadStateChanged = Signal()
    framingChanged = Signal(bool)
    markingChanged = Signal(bool)
    partMarked = Signal()
    pauseChanged = Signal(bool)
    laserPositionChanged = Signal(float, float, bool)  # x_mm, y_mm, is_laser_active
    progressChanged = Signal(int, int, float)  # current, total, percent (0.0 to 100.0)
    shapeCountChanged = Signal(int)
    shapesImported = Signal(list)              # Emits list of parsed shapes for QML
    statusMessageChanged = Signal(str)
    autoFocusZChanged = Signal(bool)
    fieldSizeChanged = Signal(float)
    fieldSettingsChanged = Signal(float, float, float, float) # size, off_x, off_y, angle
    hardwareAlert = Signal(str, str) # title, message
    hatchProfilesChanged = Signal()
    pensChanged = Signal(list)
    importStateChanged = Signal()
    continuousModeChanged = Signal(bool)

    CONFIG_FILE = os.path.join(_root, "config", "config.ini")
    PENS_CONFIG_FILE = os.path.join(_root, "config", "pens.json")

    def __init__(self, galvo_bridge=None, jog_bridge=None, parent=None):
        super().__init__(parent)
        self.galvo_bridge = galvo_bridge
        self.jog_bridge = jog_bridge
        self.mw = getattr(galvo_bridge, 'mw', None)
        if self.mw:
            self.galvo_controller = self.mw.galvo_controller
            self.planner = self.mw.planner
            self.galvo_config = self.mw.galvo_config
        else:
            self.galvo_controller = galvo_bridge.controller if galvo_bridge else None
            self.planner = MotionPlanner()
            self.galvo_config = CoordinateConfig()

        self._shapes = []
        self._is_framing = False
        self._is_marking = False
        self._is_paused = False
        self._auto_focus_z = True             # Enabled by default
        self._shape_count = 0
        self._field_size = 70.0
        self._offset_x = 0.0
        self._offset_y = 0.0
        self._angle = 0.0
        self._status_message = "Ready"
        self._mark_progress = 0.0
        self._mark_current_cmd = 0
        self._mark_total_cmds = 0
        self._live_laser_x = 0.0
        self._live_laser_y = 0.0
        self._live_laser_active = False
        self._mark_start_time = 0.0
        self._mark_paused_accum = 0.0
        self._mark_pause_start = 0.0
        self._mark_elapsed_sec = 0.0
        self._mark_remaining_sec = 0.0
        self._mark_elapsed_str = "00:00"
        self._mark_remaining_str = "--:--"
        self._mark_is_continuous = False
        self._continuous_mode = False
        self._continuous_pass_num = 1

        self.preview_thread = None
        self.exec_thread = None
        self._import_worker = None
        self._abandoned_import_workers = []
        self._import_seq = 0
        self._is_importing_file = False
        self._import_progress = 0.0
        self._import_file_name = ""
        self._import_stage = ""
        self._raw_imported_shapes = {}
        self._cad_owns_framing = False
        self._cad_owns_marking = False
        self._framing_mark_selected_only = False
        self._framing_selected_index = -1

        # Load persisted [GalvoField] and Hatch Profiles from config/config.ini
        self._mark_contour = True
        self._mark_contour_first = True
        self._hatch_profiles = {1: self._default_hatch_profile(), 2: self._default_hatch_profile(), 3: self._default_hatch_profile()}
        self._load_config()
        self._load_hatch_profiles()
        self._pens = []
        self._load_pens()
        self._sync_calibration_and_field_size()

        if self.galvo_bridge:
            try:
                self.galvo_bridge.connectionChanged.connect(self._sync_calibration_and_field_size)
                self.galvo_bridge.executionStateChanged.connect(self._sync_execution_state)
                self.galvo_bridge.progressUpdated.connect(self._sync_progress)
                self.galvo_bridge.laserCursorMoved.connect(self._sync_cursor)
            except Exception as e:
                print(f"[CadBridge] Connection listener error: {e}")

        # Available Fonts for CAD text entity creation via unified TextParser
        self.text_parser = TextParser()
        self._available_fonts = self.text_parser.get_available_fonts()

        # Adapter for legacy CadCanvasWidget if requested
        self._adapter = MockMainWindow(self.galvo_controller)
        self.cad_widget = None

    def _sync_execution_state(self):
        if not self.galvo_bridge:
            return
        if not self._cad_owns_marking and not (self.exec_thread and self.exec_thread.isRunning()):
            is_p = self.galvo_bridge.isPrinting
            if is_p != self._is_marking:
                self._is_marking = is_p
                self.markingChanged.emit(is_p)
        if not self._cad_owns_framing and not (self.preview_thread and self.preview_thread.isRunning()):
            is_r = self.galvo_bridge.isRedLightActive
            if is_r != self._is_framing:
                self._is_framing = is_r
                self.framingChanged.emit(is_r)

    def _sync_progress(self, pct):
        if self._cad_owns_marking:
            return
        self._mark_progress = pct
        self.progressChanged.emit(int(pct), 100, pct)

    def _sync_cursor(self, x, y):
        if self._cad_owns_marking:
            return
        self._live_laser_x = x
        self._live_laser_y = y
        self.laserPositionChanged.emit(x, y, self._is_marking)

    def _on_galvo_connection_changed(self, connected, is_demo, msg):
        """Called whenever galvo hardware connection state changes."""
        self._sync_calibration_and_field_size()

    def _compute_optical_scale(self, verbose=False):
        """
        Checks if a .cor calibration file is loaded and computes native optical scale.
        Returns: (calib_scale, galvo_units_per_mm, lens_size)
        """
        calib_scale = None
        ctrl = self.galvo_controller
        if ctrl and getattr(ctrl, 'connection', None):
            if hasattr(ctrl.connection, 'calibration'):
                calib = ctrl.connection.calibration
                if calib and getattr(calib, 'is_valid', False) and getattr(calib, 'scale', None) is not None:
                    calib_scale = calib.scale

        # Fallback to local newest100mm.cor if controller connection not initialized yet (matching main.py line 86-89)
        if calib_scale is None:
            cor_path = os.path.join(_root, "calibration", "newest100mm.cor")
            if os.path.exists(cor_path):
                try:
                    from core.calibration import GalvoCalibration
                    calib_obj = GalvoCalibration(cor_path)
                    if calib_obj.is_valid and calib_obj.scale is not None:
                        calib_scale = calib_obj.scale
                except Exception:
                    pass

        if calib_scale:
            galvo_units_per_mm = float(calib_scale)
            lens_size = 65535.0 / calib_scale
            self.galvo_config.field_size = lens_size
            self.galvo_config.calib_scale = galvo_units_per_mm
            if verbose:
                print(f"[CadBridge] Lens Field: {lens_size:.1f}mm | Optical Scale: {galvo_units_per_mm:.2f} bits/mm (.cor calibration)")
        else:
            lens_size = self._field_size if self._field_size > 0 else 70.0
            galvo_units_per_mm = 65535.0 / lens_size
            self.galvo_config.field_size = lens_size
            self.galvo_config.calib_scale = None
            if verbose:
                print(f"[CadBridge] Lens Field: {lens_size:.1f}mm | Linear Scale: {galvo_units_per_mm:.2f} bits/mm")

        return calib_scale, galvo_units_per_mm, lens_size

    def _sync_calibration_and_field_size(self):
        return self._compute_optical_scale(verbose=True)

    # ---------------- Field Configuration (config.ini [GalvoField]) ---------------- #

    def _load_config(self):
        """Loads lens field size and geometric mapping from config/config.ini."""
        if not os.path.exists(self.CONFIG_FILE):
            return
        parser = ConfigParser()
        try:
            parser.read(self.CONFIG_FILE)
            if parser.has_section("GalvoField"):
                self._field_size = float(parser.get("GalvoField", "field_size", fallback="70.0"))
                self._offset_x = float(parser.get("GalvoField", "offset_x", fallback="0.0"))
                self._offset_y = float(parser.get("GalvoField", "offset_y", fallback="0.0"))
                self._angle = float(parser.get("GalvoField", "angle", fallback="0.0"))
                self.galvo_config.field_size = self._field_size
                self.galvo_config.offset_x = self._offset_x
                self.galvo_config.offset_y = self._offset_y
                self.galvo_config.angle = self._angle

                self.galvo_config.galvo_1_is_x = parser.getboolean("GalvoField", "galvo1_x", fallback=False)
                self.galvo_config.g1_negate = parser.getboolean("GalvoField", "g1_negate", fallback=False)
                self.galvo_config.g1_scale = float(parser.get("GalvoField", "g1_scale", fallback="100.0"))
                self.galvo_config.g1_bulge = float(parser.get("GalvoField", "g1_barrel", fallback="1.0"))
                self.galvo_config.g1_skew = float(parser.get("GalvoField", "g1_par", fallback="1.0"))
                self.galvo_config.g1_trapezoid = float(parser.get("GalvoField", "g1_trapezoid", fallback="1.0"))

                self.galvo_config.g2_negate = parser.getboolean("GalvoField", "g2_negate", fallback=False)
                self.galvo_config.g2_scale = float(parser.get("GalvoField", "g2_scale", fallback="100.0"))
                self.galvo_config.g2_bulge = float(parser.get("GalvoField", "g2_barrel", fallback="1.0"))
                self.galvo_config.g2_skew = float(parser.get("GalvoField", "g2_par", fallback="1.0"))
                self.galvo_config.g2_trapezoid = float(parser.get("GalvoField", "g2_trapezoid", fallback="1.0"))

                self._pos_after_mark = parser.get("GalvoField", "pos_after_mark", fallback="confgalvocent")
                self._sp_x = float(parser.get("GalvoField", "sp_x", fallback="0.0"))
                self._sp_y = float(parser.get("GalvoField", "sp_y", fallback="0.0"))

                print(f"[CadBridge] Loaded [GalvoField]: field_size={self._field_size}mm, offset=({self._offset_x}, {self._offset_y}), angle={self._angle}°")
        except Exception as e:
            print(f"[CadBridge] Error loading config.ini [GalvoField]: {e}")

    def _save_config(self):
        """Saves lens field size and geometric mapping to config/config.ini."""
        os.makedirs(os.path.dirname(self.CONFIG_FILE), exist_ok=True)
        parser = ConfigParser()
        if os.path.exists(self.CONFIG_FILE):
            parser.read(self.CONFIG_FILE)
        if not parser.has_section("GalvoField"):
            parser.add_section("GalvoField")
        parser.set("GalvoField", "field_size", f"{self._field_size:.1f}")
        parser.set("GalvoField", "offset_x", f"{self._offset_x:.2f}")
        parser.set("GalvoField", "offset_y", f"{self._offset_y:.2f}")
        parser.set("GalvoField", "angle", f"{self._angle:.2f}")
        try:
            with open(self.CONFIG_FILE, "w", encoding="utf-8") as f:
                parser.write(f)
            print(f"[CadBridge] Saved [GalvoField] field_size={self._field_size:.1f}mm to {self.CONFIG_FILE}")
        except Exception as e:
            print(f"[CadBridge] Error saving config.ini [GalvoField]: {e}")


    def _to_py(self, val):
        """Recursively converts QJSValue / QVariant / nested containers to native Python objects."""
        if hasattr(val, "toVariant"):
            return self._to_py(val.toVariant())
        if isinstance(val, dict):
            return {str(k): self._to_py(v) for k, v in val.items()}
        if isinstance(val, (list, tuple)):
            return [self._to_py(v) for v in val]
        return val

    def _default_pens(self):
        return [
            {"id": 0, "name": "Pen 0 (Default)", "color": "#00E5FF", "speed": 300, "power": 50, "freq": 35, "passes": 1},
            {"id": 1, "name": "Pen 1 (Blue)",    "color": "#2563EB", "speed": 400, "power": 40, "freq": 45, "passes": 1},
            {"id": 2, "name": "Pen 2 (Red)",     "color": "#EF4444", "speed": 200, "power": 75, "freq": 30, "passes": 2},
            {"id": 3, "name": "Pen 3 (Green)",   "color": "#10B981", "speed": 500, "power": 30, "freq": 60, "passes": 1},
            {"id": 4, "name": "Pen 4 (Amber)",   "color": "#F59E0B", "speed": 350, "power": 60, "freq": 40, "passes": 1},
            {"id": 5, "name": "Pen 5 (Purple)",  "color": "#A855F7", "speed": 250, "power": 70, "freq": 35, "passes": 1},
            {"id": 6, "name": "Pen 6 (Cyan)",    "color": "#06B6D4", "speed": 400, "power": 25, "freq": 70, "passes": 1},
            {"id": 7, "name": "Pen 7 (Brown)",   "color": "#854D0E", "speed": 150, "power": 85, "freq": 25, "passes": 3},
        ]

    def _normalize_pen(self, p: dict, fallback_id: int = 0) -> dict:
        pid = int(p.get("id", fallback_id) if p.get("id") is not None else fallback_id)
        return {
            "id": pid,
            "name": str(p.get("name") or f"Pen {pid}"),
            "color": str(p.get("color") or "#00E5FF"),
            "speed": max(1.0, float(p.get("speed", 300) or 300)),
            "power": max(0.0, min(100.0, float(p.get("power", 50) if p.get("power") is not None else 50))),
            "freq": max(1.0, min(200.0, float(p.get("freq", 35) or 35))),
            "passes": max(1, int(p.get("passes", 1) or 1)),
        }

    def _load_pens(self):
        loaded = []
        if os.path.exists(self.PENS_CONFIG_FILE):
            try:
                with open(self.PENS_CONFIG_FILE, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, list) and raw:
                    loaded = [self._normalize_pen(p, i) for i, p in enumerate(raw) if isinstance(p, dict)]
            except Exception as e:
                print(f"[CadBridge] Error loading {self.PENS_CONFIG_FILE}: {e}")
        self._pens = loaded if loaded else self._default_pens()

    def _save_pens_to_disk(self):
        try:
            os.makedirs(os.path.dirname(self.PENS_CONFIG_FILE), exist_ok=True)
            with open(self.PENS_CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(self._pens, f, indent=2)
        except Exception as e:
            print(f"[CadBridge] Error saving {self.PENS_CONFIG_FILE}: {e}")

    def _get_pen_params(self, pen_id: int) -> dict:
        for p in self._pens:
            if int(p.get("id", -1)) == int(pen_id):
                return p
        return self._pens[0] if self._pens else {"id": 0, "name": "Pen 0 (Default)", "color": "#00E5FF", "speed": 300.0, "power": 20.0, "freq": 35.0, "passes": 1}

    @Slot(result=list)
    def getPens(self):
        return copy.deepcopy(self._pens)

    @Slot(list)
    def savePens(self, pens_list):
        py_list = self._to_py(pens_list)
        if not isinstance(py_list, list) or not py_list:
            return
        self._pens = [self._normalize_pen(p, i) for i, p in enumerate(py_list) if isinstance(p, dict)]
        self._save_pens_to_disk()
        self.pensChanged.emit(self.getPens())

    @Slot(str, str, result=int)
    def addPen(self, name="", color=""):
        next_id = max((int(p.get("id", 0)) for p in self._pens), default=-1) + 1
        distinct = ["#EC4899", "#14B8A6", "#EAB308", "#6366F1", "#F97316", "#84CC16", "#06B6D4", "#A855F7", "#F43F5E", "#3B82F6"]
        chosen_color = str(color).strip() or distinct[(next_id - 8) % len(distinct)]
        chosen_name = str(name).strip() or f"Pen {next_id}"
        new_pen = self._normalize_pen({
            "id": next_id,
            "name": chosen_name,
            "color": chosen_color,
            "speed": 500,
            "power": 50,
            "freq": 35,
            "passes": 1,
        }, next_id)
        self._pens.append(new_pen)
        self._save_pens_to_disk()
        self.pensChanged.emit(self.getPens())
        return next_id

    @Slot(int, str)
    def updatePenColor(self, pen_id, color):
        for p in self._pens:
            if int(p.get("id", -1)) == int(pen_id):
                p["color"] = str(color)
                self._save_pens_to_disk()
                self.pensChanged.emit(self.getPens())
                return

    @Slot(int, str, result=bool)
    def updatePenName(self, pen_id, name):
        for p in self._pens:
            if int(p.get("id", -1)) == int(pen_id):
                p["name"] = str(name).strip() or p["name"]
                self._save_pens_to_disk()
                self.pensChanged.emit(self.getPens())
                return True
        return False

    @Slot(int)
    def deletePen(self, pen_id):
        if int(pen_id) == 0:
            return
        before = len(self._pens)
        self._pens = [p for p in self._pens if int(p.get("id", -1)) != int(pen_id)]
        if len(self._pens) != before:
            self._save_pens_to_disk()
            self.pensChanged.emit(self.getPens())

    @Slot(float)
    def setFieldSize(self, size: float):
        """Updates and persists Galvo lens optical field size (mm)."""
        if size <= 0:
            return
        self._field_size = float(size)
        self.galvo_config.field_size = self._field_size
        self._save_config()
        self.fieldSizeChanged.emit(self._field_size)
        self.cadStateChanged.emit()
        self._set_status(f"Optical Field Size updated to {self._field_size:.1f} mm")

    @Slot(float, float, float, float)
    def setFieldSettings(self, size: float, off_x: float, off_y: float, angle: float):
        """Updates and persists full Galvo lens & coordinate transformation settings."""
        if size > 0:
            self._field_size = float(size)
            self.galvo_config.field_size = self._field_size
        self._offset_x = float(off_x)
        self._offset_y = float(off_y)
        self._angle = float(angle)
        self.galvo_config.offset_x = self._offset_x
        self.galvo_config.offset_y = self._offset_y
        self.galvo_config.angle = self._angle
        self._save_config()
        self.fieldSizeChanged.emit(self._field_size)
        self.fieldSettingsChanged.emit(self._field_size, self._offset_x, self._offset_y, self._angle)
        self.cadStateChanged.emit()
        self._set_status(f"Field settings applied ({self._field_size:.1f}mm, off=[{self._offset_x:.1f}, {self._offset_y:.1f}], rot={self._angle:.1f}°)")

    @Slot(float, float, float, float, bool, bool, float, float, float, float, bool, float, float, float, float, str, float, float)
    def setFullGalvoConfig(self, field_size: float, off_x: float, off_y: float, angle: float, galvo1_x: bool,
                           g1_neg: bool, g1_scale: float, g1_bar: float, g1_par: float, g1_trap: float,
                           g2_neg: bool, g2_scale: float, g2_bar: float, g2_par: float, g2_trap: float,
                           pos_after: str, sp_x: float, sp_y: float, save_to_disk: bool = False):
        """Applies complete optical distortion correction, mirror mappings, and park positions."""
        changed = (
            abs(self._field_size - float(field_size)) > 0.001 or
            abs(self._offset_x - float(off_x)) > 0.001 or
            abs(self._offset_y - float(off_y)) > 0.001 or
            abs(self._angle - float(angle)) > 0.001 or
            abs(self.galvo_config.g1_scale - float(g1_scale)) > 0.0001 or
            abs(self.galvo_config.g2_scale - float(g2_scale)) > 0.0001
        )
        if field_size > 0:
            self._field_size = float(field_size)
            self.galvo_config.field_size = self._field_size
        self._offset_x = float(off_x)
        self._offset_y = float(off_y)
        self._angle = float(angle)
        self.galvo_config.offset_x = self._offset_x
        self.galvo_config.offset_y = self._offset_y
        self.galvo_config.angle = self._angle

        self.galvo_config.galvo_1_is_x = bool(galvo1_x)
        self.galvo_config.g1_negate = bool(g1_neg)
        self.galvo_config.g1_scale = float(g1_scale)
        self.galvo_config.g1_bulge = float(g1_bar)
        self.galvo_config.g1_skew = float(g1_par)
        self.galvo_config.g1_trapezoid = float(g1_trap)

        self.galvo_config.g2_negate = bool(g2_neg)
        self.galvo_config.g2_scale = float(g2_scale)
        self.galvo_config.g2_bulge = float(g2_bar)
        self.galvo_config.g2_skew = float(g2_par)
        self.galvo_config.g2_trapezoid = float(g2_trap)

        self._pos_after_mark = str(pos_after)
        self._sp_x = float(sp_x)
        self._sp_y = float(sp_y)

        if save_to_disk:
            self._save_config()

        if changed:
            self.fieldSizeChanged.emit(self._field_size)
            self.fieldSettingsChanged.emit(self._field_size, self._offset_x, self._offset_y, self._angle)
            self.cadStateChanged.emit()

    # ---------------- Properties for QML ---------------- #

    def get_auto_focus_z(self) -> bool:
        return self._auto_focus_z

    def set_auto_focus_z(self, val: bool):
        if self._auto_focus_z != val:
            self._auto_focus_z = val
            self.autoFocusZChanged.emit(self._auto_focus_z)

    def get_is_framing(self) -> bool:
        return self._is_framing

    def get_is_marking(self) -> bool:
        return self._is_marking

    def get_is_paused(self) -> bool:
        return self._is_paused

    def get_shape_count(self) -> int:
        return self._shape_count

    def get_field_size(self) -> float:
        return self._field_size

    def get_status_message(self) -> str:
        return self._status_message

    @Slot(str)
    def set_status_message(self, msg: str):
        self._set_status(str(msg))

    isFraming = Property(bool, get_is_framing, notify=framingChanged)
    isMarking = Property(bool, get_is_marking, notify=markingChanged)
    markProgress = Property(float, lambda self: self._mark_progress, notify=progressChanged)
    markCurrentCmd = Property(int, lambda self: self._mark_current_cmd, notify=progressChanged)
    markTotalCmds = Property(int, lambda self: self._mark_total_cmds, notify=progressChanged)
    isPaused = Property(bool, lambda self: self._is_paused, notify=pauseChanged)
    liveLaserX = Property(float, lambda self: self._live_laser_x, notify=laserPositionChanged)
    liveLaserY = Property(float, lambda self: self._live_laser_y, notify=laserPositionChanged)
    liveLaserActive = Property(bool, lambda self: self._live_laser_active, notify=laserPositionChanged)
    markElapsedStr = Property(str, lambda self: self._mark_elapsed_str, notify=progressChanged)
    markRemainingStr = Property(str, lambda self: self._mark_remaining_str, notify=progressChanged)
    markElapsedSec = Property(float, lambda self: self._mark_elapsed_sec, notify=progressChanged)
    markRemainingSec = Property(float, lambda self: self._mark_remaining_sec, notify=progressChanged)
    autoFocusZ = Property(bool, get_auto_focus_z, set_auto_focus_z, notify=autoFocusZChanged)
    shapeCount = Property(int, get_shape_count, notify=shapeCountChanged)
    fieldSize = Property(float, get_field_size, setFieldSize, notify=fieldSizeChanged)
    offsetX = Property(float, lambda self: self._offset_x, notify=fieldSettingsChanged)
    offsetY = Property(float, lambda self: self._offset_y, notify=fieldSettingsChanged)
    fieldAngle = Property(float, lambda self: self._angle, notify=fieldSettingsChanged)
    galvo1X = Property(bool, lambda self: getattr(self.galvo_config, 'galvo_1_is_x', False), notify=cadStateChanged)
    g1Scale = Property(float, lambda self: getattr(self.galvo_config, 'g1_scale', 100.0), notify=cadStateChanged)
    g2Scale = Property(float, lambda self: getattr(self.galvo_config, 'g2_scale', 100.0), notify=cadStateChanged)
    statusMessage = Property(str, get_status_message, set_status_message, notify=statusMessageChanged)
    availableFonts = Property(list, lambda self: self._available_fonts, constant=True)
    isImportingFile = Property(bool, lambda self: self._is_importing_file, notify=importStateChanged)
    importProgress = Property(float, lambda self: self._import_progress, notify=importStateChanged)
    importFileName = Property(str, lambda self: self._import_file_name, notify=importStateChanged)
    importStage = Property(str, lambda self: self._import_stage, notify=importStateChanged)
    continuousMode = Property(bool, lambda self: self._continuous_mode, lambda self, v: self.setContinuousMode(v), notify=continuousModeChanged)

    @Slot(result=list)
    def getAvailableFonts(self) -> list:
        """Returns full list of TrueType and Vector fonts available on system."""
        return self._available_fonts

    @Slot(str, str, float, bool, bool, result='QVariant')
    def measureText(self, text: str, font_family: str, font_height_mm: float, bold: bool, italic: bool):
        """
        Calculates exact CAD millimeter bounding dimensions for a given text string,
        font family, font height, and style.
        """
        try:
            h_mm = max(0.5, float(font_height_mm))
            if not text:
                return {"wMm": round(h_mm * 2.0, 2), "hMm": round(h_mm, 2)}

            if font_family and font_family.startswith("Simplex"):
                # Approximate 0.7 aspect ratio for Simplex stroke characters
                w_mm = len(text) * h_mm * 0.7
                return {"wMm": round(w_mm, 2), "hMm": round(h_mm, 2)}

            base_size = 200
            qf = QFont(font_family if font_family else "Arial", base_size)
            qf.setBold(bool(bold))
            qf.setItalic(bool(italic))
            fm = QFontMetrics(qf)
            cap_h = fm.capHeight() if fm.capHeight() > 0 else (fm.ascent() * 0.7)
            if cap_h <= 0:
                cap_h = float(base_size)
            scale = h_mm / cap_h
            lines = text.split("\n")
            max_adv = max(fm.horizontalAdvance(l) for l in lines) if lines else fm.horizontalAdvance(text)
            w_mm = float(max_adv * scale)
            total_h = len(lines) * h_mm
            return {"wMm": round(w_mm, 2), "hMm": round(total_h, 2)}
        except Exception as e:
            print(f"[CadBridge] measureText error: {e}")
        return {"wMm": round(float(len(text) * font_height_mm * 0.7), 2), "hMm": round(float(font_height_mm), 2)}

    @Slot('QVariant', int, int, float, float, result='QVariant')
    def applyArray(self, shape_dict: dict, count_x: int, count_y: int, inc_x_mm: float, inc_y_mm: float):
        """
        Replicates the given shape entity into a 2D array grid of count_x by count_y items.
        Returns list of newly generated shape entities.
        """
        if not shape_dict or (count_x <= 1 and count_y <= 1):
            return []

        base = dict(shape_dict)
        base_x = float(base.get("xMm", 0.0))
        base_y = float(base.get("yMm", 0.0))
        orig_id = int(base.get("id", 1))
        orig_name = str(base.get("name", "Shape"))

        new_shapes = []
        idx = 1
        for ix in range(count_x):
            for iy in range(count_y):
                if ix == 0 and iy == 0:
                    continue
                clone = copy.deepcopy(base)
                clone["id"] = orig_id + 1000 + idx
                clone["name"] = f"{orig_name}_r{iy+1}_c{ix+1}"
                clone["xMm"] = round(base_x + ix * inc_x_mm, 3)
                clone["yMm"] = round(base_y + iy * inc_y_mm, 3)
                new_shapes.append(clone)
                idx += 1

        print(f"[CadBridge] Generated array replication: {len(new_shapes)} clones from {orig_name}")
        return new_shapes

    # ---------------- Focal Alignment (Matching main.py) ---------------- #

    def _align_z_to_focus(self) -> bool:
        """
        Homes Z axis to limit switch and moves stepper head directly to
        the calculated workpiece focus height (matching main.py lines 2795-2838).
        """
        if not self.jog_bridge:
            return True

        target_z = float(getattr(self.jog_bridge, 'targetFocusZ', 27.0))
        current_z = float(getattr(self.jog_bridge, 'zPos', -999.0))

        # If already at focus plane, no need to re-home and re-move
        if abs(current_z - target_z) < 0.05:
            print(f"[CadBridge] Z-Axis already positioned at focal plane: {current_z:.2f} mm")
            return True

        self._set_status(f"Aligning Z-Axis to workpiece focus: {target_z:.2f} mm...")
        print(f"[CadBridge] Initiating Z-axis focal alignment: current={current_z:.2f} mm -> target={target_z:.2f} mm")

        stepper = getattr(self.jog_bridge, 'stepper', None)
        if stepper and getattr(stepper.connection, 'is_initialized', False):
            app_inst = QApplication.instance()
            print(f"[CadBridge] Homing Z axis to physical limit switch...")
            if not stepper.home_z(app_instance=app_inst):
                print("[CadBridge] Warning: Z-axis limit homing failed. Moving directly to target focus.")
            
            print(f"[CadBridge] Moving Z axis to focus position: {target_z:.2f} mm")
            z_speed = max(1, int(round(getattr(self.jog_bridge, '_feed_rate', stepper.default_speed))))
            stepper.move_z_absolute(target_z, speed=z_speed)
            self.jog_bridge._z = target_z
            self.jog_bridge.zPosChanged.emit(target_z)

            # Wait until stepper motor finishes moving before starting laser
            import time
            start_wait = time.time()
            while time.time() < getattr(stepper, 'next_ready_time', time.time()) and (time.time() - start_wait) < 60.0:
                if app_inst:
                    app_inst.processEvents()
                time.sleep(0.05)
        else:
            # Simulation / Demo mode
            self.jog_bridge.moveToTargetFocus()

        self._set_status(f"Z-Axis aligned at focal plane ({target_z:.2f} mm)")
        print(f"[CadBridge] Z-Axis aligned at focal plane: {target_z:.2f} mm")
        return True

    @Slot()
    def moveToFocus(self):
        """Manually commands Z stepper axis to go to calculated focus plane."""
        self._align_z_to_focus()

    # ---------------- Shape Synchronization ---------------- #

    @Slot(str, str, float, result='QVariant')
    def generateBarcodeEntity(self, code_type: str, content: str, size_mm: float) -> dict:
        """
        Generates industrial ISO/IEC compliant 2D QR Code, 1D Code 128, and DataMatrix ECC 200 vector geometry.
        - Primary engine: zxing-cpp (Standard C++ ISO engine for phones, cameras, & industrial scanners)
        - Fallbacks: qrcode (border=4) and reportlab (Code128 / DataMatrix)
        - Run-length horizontal merging for laser optimization and fast QML Canvas rendering
        - Outputs standard wMm, hMm, rects, and closed polygon vector paths
        """
        content = str(content).strip() if content else "12345"
        size_mm = max(5.0, float(size_mm or 20.0))
        code_type_lower = code_type.lower()

        rects = []
        paths = []
        out_w = size_mm
        out_h = size_mm

        grid = None
        is_linear_1d = False

        # 1. Primary engine: zxing-cpp
        try:
            import zxingcpp
            import numpy as np

            if "matrix" in code_type_lower:
                bc = zxingcpp.create_barcode(content, zxingcpp.BarcodeFormat.DataMatrix)
                bm = zxingcpp.write_barcode_to_image(bc)
                grid = (np.array(bm) == 0).astype(int)
                out_w = size_mm
                out_h = size_mm

            elif "128" in code_type_lower or "bar" in code_type_lower:
                bc = zxingcpp.create_barcode(content, zxingcpp.BarcodeFormat.Code128)
                bm = zxingcpp.write_barcode_to_image(bc)
                arr = np.array(bm)
                mid_row = arr[len(arr) // 2]
                grid = (mid_row == 0).astype(int)
                is_linear_1d = True
                out_w = size_mm
                out_h = round(size_mm * 0.35, 3)

            else:
                bc = zxingcpp.create_barcode(content, zxingcpp.BarcodeFormat.QRCode)
                bm = zxingcpp.write_barcode_to_image(bc)
                grid = (np.array(bm) == 0).astype(int)
                out_w = size_mm
                out_h = size_mm

        except Exception as zx_err:
            print(f"[CadBridge] zxingcpp generation notice: {zx_err}")
            grid = None

        # 2. Resilient fallbacks
        if grid is None:
            if "matrix" in code_type_lower:
                try:
                    from reportlab.graphics.barcode import createBarcodeDrawing
                    d = createBarcodeDrawing('ECC200DataMatrix', value=content)
                    bc = d.contents[0]
                    raw = bc.encoded
                    cw = len(raw[0])
                    # Add 1 module quiet zone border
                    grid = [[0] * (cw + 2)] + [[0] + list(r) + [0] for r in raw] + [[0] * (cw + 2)]
                    out_w = size_mm
                    out_h = size_mm
                except Exception as dm_err:
                    print(f"[CadBridge] DataMatrix reportlab fallback error: {dm_err}")

            elif "128" in code_type_lower or "bar" in code_type_lower:
                try:
                    out_h = round(size_mm * 0.35, 3)
                    CODE128_PATTERNS = [
                        '11011001100', '11001101100', '11001100110', '10010011000', '10010001100',
                        '10001001100', '10011001000', '10011000100', '10001100100', '11001001000',
                        '11001000100', '11000100100', '10110011100', '10011011100', '10011001110',
                        '10111001100', '10011101100', '10011100110', '11001110010', '11001011100',
                        '11001001110', '11011100100', '11001110100', '11101101110', '11101001100',
                        '11100101100', '11100100110', '11101100100', '11100110100', '11100110010',
                        '11011011000', '11011000110', '11000110110', '10100011000', '10001011000',
                        '10001000110', '10110001000', '10001101000', '10001100010', '11010001000',
                        '11000101000', '11000100010', '10110111000', '10110001110', '10001101110',
                        '10111011000', '10111000110', '10001110110', '11101110110', '11010001110',
                        '11000101110', '11011101000', '11011100010', '11011101110', '11101011000',
                        '11101000110', '11100010110', '11101101000', '11101100010', '11100011010',
                        '11101111010', '11001000010', '11110001010', '10100110000', '10100001100',
                        '10010110000', '10010000110', '10000101100', '10000100110', '10110010000',
                        '10110000100', '10011010000', '10011000010', '10000110100', '10000110010',
                        '11000010010', '11001010000', '11110111010', '11000010100', '10001111010',
                        '10100111100', '10010111100', '10010011110', '10111100100', '10011110100',
                        '10011110010', '11110100100', '11110010100', '11110010010', '11011011110',
                        '11011110110', '11110110110', '10101111000', '10100011110', '10001011110',
                        '10111101000', '10111100010', '11110101000', '11110100010', '10111011110',
                        '10111101110', '11101011110', '11110101110', '11010000100', '11010010000',
                        '11010011100', '1100011101011'
                    ]
                    values = [104]
                    for ch in content:
                        v = ord(ch) - 32
                        values.append(v if 0 <= v <= 95 else 0)
                    checksum = values[0]
                    for i in range(1, len(values)):
                        checksum = (checksum + i * values[i]) % 103
                    values.append(checksum)
                    values.append(106)
                    raw_bits = ''.join(CODE128_PATTERNS[v] for v in values)
                    # Add mandatory 10-module quiet zones on both sides
                    bit_str = ('0' * 10) + raw_bits + ('0' * 10)
                    grid = [int(b) for b in bit_str]
                    is_linear_1d = True
                except Exception as bar_err:
                    print(f"[CadBridge] Code 128 fallback error: {bar_err}")

            else:
                try:
                    import qrcode
                    qr = qrcode.QRCode(
                        error_correction=qrcode.constants.ERROR_CORRECT_M,
                        box_size=1,
                        border=4
                    )
                    qr.add_data(content)
                    qr.make(fit=True)
                    grid = qr.get_matrix()
                    out_w = size_mm
                    out_h = size_mm
                except Exception as qr_err:
                    print(f"[CadBridge] QR Code fallback error: {qr_err}")

        # 3. Convert binary grid into run-length merged rectangles and closed paths
        if grid is not None:
            if is_linear_1d:
                n_bits = len(grid)
                mod_w = out_w / float(n_bits)
                bi = 0
                while bi < n_bits:
                    if grid[bi]:
                        sb = bi
                        while bi < n_bits and grid[bi]:
                            bi += 1
                        bw = (bi - sb) * mod_w
                        bx0 = round(-out_w / 2.0 + sb * mod_w, 3)
                        bx1 = round(bx0 + bw, 3)
                        by0 = round(-out_h / 2.0, 3)
                        by1 = round(out_h / 2.0, 3)
                        rects.append({
                            "x": bx0,
                            "y": by1,
                            "w": round(bx1 - bx0, 3),
                            "h": out_h
                        })
                        paths.append([
                            [bx0, by0], [bx1, by0],
                            [bx1, by1], [bx0, by1], [bx0, by0]
                        ])
                    else:
                        bi += 1
            else:
                rows = len(grid)
                cols = len(grid[0]) if rows > 0 else 1
                mod_w = out_w / float(cols)
                mod_h = out_h / float(rows)

                # 2D maximal greedy rectangle merging (merges contiguous horizontal and vertical module blocks)
                visited = [[False] * cols for _ in range(rows)]
                for r in range(rows):
                    for c in range(cols):
                        if grid[r][c] and not visited[r][c]:
                            # Find contiguous span along row r
                            w_span = 0
                            while c + w_span < cols and grid[r][c + w_span] and not visited[r][c + w_span]:
                                w_span += 1
                            # Expand vertically while all columns in span are unvisited and solid
                            h_span = 1
                            while r + h_span < rows:
                                if all(grid[r + h_span][c + i] and not visited[r + h_span][c + i] for i in range(w_span)):
                                    h_span += 1
                                else:
                                    break
                            # Mark cells as visited
                            for dr in range(h_span):
                                for dc in range(w_span):
                                    visited[r + dr][c + dc] = True

                            lx0 = round(-out_w / 2.0 + c * mod_w, 3)
                            lx1 = round(-out_w / 2.0 + (c + w_span) * mod_w, 3)
                            ly0 = round(out_h / 2.0 - (r + h_span) * mod_h, 3)
                            ly1 = round(out_h / 2.0 - r * mod_h, 3)

                            rects.append({
                                "x": lx0,
                                "y": ly1,
                                "w": round(lx1 - lx0, 3),
                                "h": round(ly1 - ly0, 3)
                            })
                            paths.append([
                                [lx0, ly0], [lx1, ly0],
                                [lx1, ly1], [lx0, ly1], [lx0, ly0]
                            ])

        return {
            "success": True,
            "type": code_type,
            "text": content,
            "wMm": out_w,
            "hMm": out_h,
            "rects": rects,
            "paths": paths
        }

    @Slot("QVariantMap", result="QVariantMap")
    @Slot(str, str, float, result="QVariantMap")
    def generateTextEntity(self, *args) -> dict:
        """
        Generates industrial-grade vector outline geometry and bounding dimensions (wMm, hMm)
        for text entities with high-resolution math and cKDTree optimization.
        - Supports TrueType / OpenType system fonts
        - Supports Hershey Simplex single-stroke CAD fonts
        - Supports multi-line blocks with line-spacing and alignment (left, center, right)
        - Supports CircleText arc distribution
        Returns: { 'success': True, 'wMm': float, 'hMm': float, 'paths': list of [[x, y], ...] }
        """
        if len(args) == 1 and isinstance(args[0], dict):
            shp = args[0]
        elif len(args) >= 3:
            shp = {
                "text": str(args[0]),
                "fontFamily": str(args[1]),
                "hMm": float(args[2]),
                "fontType": "TrueType Font"
            }
        else:
            return {"success": False, "paths": [], "wMm": 10.0, "hMm": 4.0}

        raw_text = str(shp.get("text", "TEXT"))
        if not raw_text:
            raw_text = "TEXT"

        font_family = str(shp.get("fontFamily", "Segoe UI"))
        font_type = str(shp.get("fontType", "TrueType Font"))
        font_h_mm = max(0.5, float(shp.get("hMm", 4.0)))
        bold = bool(shp.get("bold", False))
        italic = bool(shp.get("italic", False))
        char_space = float(shp.get("charSpace", 0.0))
        line_space = float(shp.get("lineSpace", 0.0))
        char_width_pct = max(10.0, float(shp.get("charWidthPct", 100.0))) / 100.0
        slant_deg = float(shp.get("angle", 0.0))
        slant_rad = math.radians(slant_deg)
        text_align = str(shp.get("textAlign", "center")).lower()
        circle_text = bool(shp.get("circleText", False))
        circle_diam = max(1.0, float(shp.get("circleDiameter", 20.0)))
        circle_base_angle = float(shp.get("circleBaseAngle", 90.0))

        # 1. CircleText Mode
        if circle_text:
            try:
                radius_mm = circle_diam / 2.0
                total_len = len(raw_text)
                if total_len > 0:
                    char_w = font_h_mm * 0.7 * char_width_pct
                    angular_step_rad = char_w / radius_mm
                    start_angle_rad = math.radians(circle_base_angle) + (total_len - 1) * angular_step_rad / 2.0
                    base_sz = 200
                    qf_c = QFont(font_family if not font_family.startswith("Simplex") else "Arial", base_sz)
                    qf_c.setBold(bold)
                    qf_c.setItalic(italic)
                    fm_c = QFontMetrics(qf_c)
                    cap_h_c = fm_c.capHeight() if fm_c.capHeight() > 0 else (fm_c.ascent() * 0.7)
                    if cap_h_c <= 0: cap_h_c = float(base_sz)
                    scale_c = font_h_mm / cap_h_c

                    clean_polys = []
                    for i, ch in enumerate(raw_text):
                        theta = start_angle_rad - i * angular_step_rad
                        char_cx = radius_mm * math.cos(theta)
                        char_cy = radius_mm * math.sin(theta)
                        rot_tangent = theta - math.pi / 2.0

                        path = QPainterPath()
                        path.addText(0, 0, qf_c, ch)
                        br = path.boundingRect()
                        if br.width() <= 0 or br.height() <= 0:
                            continue

                        cos_t = math.cos(rot_tangent)
                        sin_t = math.sin(rot_tangent)

                        for sp in path.toSubpathPolygons():
                            pts = []
                            for k in range(sp.size()):
                                pt = sp.at(k)
                                lx0 = (pt.x() - br.center().x()) * scale_c * char_width_pct
                                ly0 = -(pt.y() - br.center().y()) * scale_c
                                if slant_deg != 0:
                                    lx0 += ly0 * math.tan(slant_rad)
                                rx0 = char_cx + lx0 * cos_t - ly0 * sin_t
                                ry0 = char_cy + lx0 * sin_t + ly0 * cos_t
                                pts.append([round(rx0, 4), round(ry0, 4)])
                            if len(pts) >= 2:
                                clean_polys.append(pts)

                    return {"success": True, "paths": clean_polys, "wMm": circle_diam, "hMm": circle_diam}
            except Exception as e:
                print(f"[CadBridge] CircleText entity generation error: {e}")

        # Standard or Single-Stroke Vector Text via Unified TextParser
        return self.text_parser.generate_entity(
            text=raw_text,
            font_name=font_family,
            font_h_mm=font_h_mm,
            bold=bold,
            italic=italic,
            align=text_align,
            line_spacing=line_space,
            slant_deg=slant_deg,
            char_space=char_space
        )

    @Slot("QVariantMap", str, result="QVariantMap")
    @Slot("QVariantMap", str, str, result="QVariantMap")
    def exportBarcodeFile(self, shape_dict: dict, format_ext: str, target_path: str = "") -> dict:
        """
        Exports a 2D QR Code, 1D Code 128, or DataMatrix entity to DXF, SVG, or PNG format.
        If target_path is omitted or empty, prompts user with a native QFileDialog.
        """
        try:
            from PySide6.QtWidgets import QFileDialog
            import re

            format_ext = str(format_ext).strip().lower()
            if format_ext not in ["dxf", "svg", "png"]:
                format_ext = "dxf"

            code_type = str(shape_dict.get("barcodeType") or shape_dict.get("type", "qrcode"))
            text_content = str(shape_dict.get("text", "12345"))
            size_mm = float(shape_dict.get("wMm", 20.0))

            # Ensure we have up-to-date geometry
            rects = shape_dict.get("rects")
            paths = shape_dict.get("paths")
            w_mm = float(shape_dict.get("wMm", size_mm))
            h_mm = float(shape_dict.get("hMm", size_mm))

            if not rects or not paths:
                gen_data = self.generateBarcodeEntity(code_type, text_content, size_mm)
                rects = gen_data.get("rects", [])
                paths = gen_data.get("paths", [])
                w_mm = gen_data.get("wMm", w_mm)
                h_mm = gen_data.get("hMm", h_mm)

            # Determine default save folder
            save_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "qr", "Barcode DXF")
            os.makedirs(save_dir, exist_ok=True)

            shp_name = str(shape_dict.get("name") or code_type or "Barcode")
            clean_name = re.sub(r'[^a-zA-Z0-9_\-]', '_', shp_name)
            default_target = os.path.join(save_dir, f"{clean_name}.{format_ext}")

            if not target_path:
                filters = {
                    "dxf": "DXF Vector CAD File (*.dxf)",
                    "svg": "SVG Scalable Vector Graphics (*.svg)",
                    "png": "PNG High-Resolution Image (*.png)"
                }
                filter_str = f"{filters.get(format_ext, 'All Files (*)')};;All Files (*)"
                chosen, _ = QFileDialog.getSaveFileName(
                    None,
                    f"Export {format_ext.upper()} Code - {shp_name}",
                    default_target,
                    filter_str
                )
                if not chosen:
                    return {"success": False, "cancelled": True}
                target_path = chosen

            if not target_path.lower().endswith(f".{format_ext}"):
                target_path += f".{format_ext}"

            # 1. DXF Vector CAD Export
            if format_ext == "dxf":
                import ezdxf
                doc = ezdxf.new("R2010")
                msp = doc.modelspace()
                for rc in rects:
                    x0 = float(rc["x"])
                    y0 = float(rc["y"]) - float(rc["h"])
                    x1 = float(rc["x"]) + float(rc["w"])
                    y1 = float(rc["y"])
                    msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True)

                if bool(shape_dict.get("hatched")) and shape_dict.get("hatch_lines"):
                    h_layer = doc.layers.add("HATCH")
                    h_layer.color = 1
                    for hl in shape_dict["hatch_lines"]:
                        pts = hl.get("points", [])
                        for i in range(len(pts) - 1):
                            msp.add_line(pts[i], pts[i+1], dxfattribs={"layer": "HATCH"})

                doc.saveas(target_path)

            # 2. SVG Scalable Vector Graphics Export
            elif format_ext == "svg":
                min_x = round(-w_mm / 2.0, 3)
                min_y = round(-h_mm / 2.0, 3)
                with open(target_path, "w", encoding="utf-8") as f:
                    f.write('<?xml version="1.0" encoding="UTF-8"?>\n')
                    f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{min_x} {min_y} {w_mm} {h_mm}" width="{w_mm}mm" height="{h_mm}mm">\n')
                    f.write('  <g fill="black">\n')
                    for rc in rects:
                        rx = float(rc["x"])
                        ry = -float(rc["y"])
                        rw = float(rc["w"])
                        rh = float(rc["h"])
                        f.write(f'    <rect x="{rx:.3f}" y="{ry:.3f}" width="{rw:.3f}" height="{rh:.3f}"/>\n')
                    f.write('  </g>\n</svg>\n')

            # 3. PNG High-Resolution Scannable Raster Image
            elif format_ext == "png":
                from PySide6.QtGui import QImage, QPainter, QColor
                from PySide6.QtCore import QRectF

                px_w = 1200
                px_h = max(300, int(round(1200 * (h_mm / max(1.0, w_mm)))))
                scale_px = px_w / max(1.0, w_mm)

                img = QImage(px_w, px_h, QImage.Format_ARGB32)
                img.fill(QColor("white"))
                p = QPainter(img)
                p.translate(px_w / 2.0, px_h / 2.0)
                for rc in rects:
                    rx = float(rc["x"]) * scale_px
                    ry = -float(rc["y"]) * scale_px
                    rw = float(rc["w"]) * scale_px
                    rh = float(rc["h"]) * scale_px
                    p.fillRect(QRectF(rx, ry, rw + 0.5, rh + 0.5), QColor("#0A0F1D"))
                p.end()
                img.save(target_path)

            self._set_status(f"Exported {format_ext.upper()} to: {os.path.basename(target_path)}")
            return {"success": True, "filePath": target_path, "format": format_ext}

        except Exception as exp_err:
            print(f"[CadBridge] exportBarcodeFile error: {exp_err}")
            self._set_status(f"Export failed: {str(exp_err)}")
            return {"success": False, "error": str(exp_err)}

    @Slot(list)
    def updateShapes(self, shapes: list):
        """Synchronizes current QML vector shapes model to Python backend."""
        py_shapes = self._to_py(shapes)
        self._shapes = py_shapes if isinstance(py_shapes, list) else []
        self._shape_count = len(self._shapes)
        # Purge deleted imported raw shapes from cache immediately
        if hasattr(self, "_raw_imported_shapes") and self._raw_imported_shapes:
            active_keys = {s.get("rawKey") for s in self._shapes if isinstance(s, dict) and s.get("rawKey")}
            self._raw_imported_shapes = {k: v for k, v in self._raw_imported_shapes.items() if k in active_keys}
        self.shapeCountChanged.emit(self._shape_count)

        # Dynamically keep Red Light Framing bounds in sync if user moves/resizes/edits shapes while active
        if self._is_framing and self._cad_owns_framing:
            job = self._compile_cad_job(
                shapes=self._shapes,
                mark_selected_only=self._framing_mark_selected_only,
                selected_index=self._framing_selected_index,
                bounds_only=True,
            )
            if job.get("ok"):
                if self.preview_thread and self.preview_thread.isRunning():
                    self.preview_thread.update_bounds(
                        job["g_min_x"], job["g_max_x"], job["g_min_y"], job["g_max_y"]
                    )
            else:
                self._stop_framing()

    # ---------------- Hatch Profiles Management (EZCad & main.py) ---------------- #

    def _default_hatch_profile(self):
        """Default hatch profile parameters matching main.py lines 2364-2384 and EZCad defaults."""
        return {
            "enable": False,
            "all_calc": False,
            "follow_edge": False,
            "cross_hatch": False,
            "type": "Bidirectional",
            "angle": 0.0,
            "count": 1,
            "line_space": 0.05,
            "avg_dist": False,
            "edge_off": 0.0,
            "start_off": 0.0,
            "end_off": 0.0,
            "line_red": 0.0,
            "num_loops": 0,
            "loop_dist": 0.05,
            "auto_rot": False,
            "rot_angle": 10.0,
            "pen_no": 0
        }

    def _load_hatch_profiles(self):
        """Loads Hatch 1, 2, 3 profiles from config/config.ini matching main.py lines 2386-2397."""
        if not os.path.exists(self.CONFIG_FILE):
            return
        parser = ConfigParser()
        try:
            parser.read(self.CONFIG_FILE)
            if parser.has_section("hatch_general"):
                self._mark_contour = parser.getboolean("hatch_general", "mark_contour", fallback=True)
                self._mark_contour_first = parser.getboolean("hatch_general", "mark_contour_first", fallback=True)
            elif parser.has_option("hatch_profile_1", "mark_contour"):
                self._mark_contour = parser.getboolean("hatch_profile_1", "mark_contour", fallback=True)

            for idx in [1, 2, 3]:
                sec = f"hatch_profile_{idx}"
                if parser.has_section(sec):
                    p = self._hatch_profiles[idx]
                    p["enable"] = parser.getboolean(sec, "enable", fallback=p["enable"])
                    p["all_calc"] = parser.getboolean(sec, "all_calc", fallback=p["all_calc"])
                    p["follow_edge"] = parser.getboolean(sec, "follow_edge", fallback=p["follow_edge"])
                    p["cross_hatch"] = parser.getboolean(sec, "cross_hatch", fallback=p["cross_hatch"])
                    p["type"] = parser.get(sec, "type", fallback=p["type"])
                    try: p["angle"] = float(parser.get(sec, "angle", fallback=str(p["angle"])))
                    except: pass
                    try: p["count"] = int(float(parser.get(sec, "count", fallback=str(p["count"]))))
                    except: pass
                    try: p["line_space"] = float(parser.get(sec, "line_space", fallback=str(p["line_space"])))
                    except: pass
                    p["avg_dist"] = parser.getboolean(sec, "avg_dist", fallback=p["avg_dist"])
                    try: p["edge_off"] = float(parser.get(sec, "edge_off", fallback=str(p["edge_off"])))
                    except: pass
                    try: p["start_off"] = float(parser.get(sec, "start_off", fallback=str(p["start_off"])))
                    except: pass
                    try: p["end_off"] = float(parser.get(sec, "end_off", fallback=str(p["end_off"])))
                    except: pass
                    try: p["line_red"] = float(parser.get(sec, "line_red", fallback=str(p["line_red"])))
                    except: pass
                    try: p["num_loops"] = int(float(parser.get(sec, "num_loops", fallback=str(p["num_loops"]))))
                    except: pass
                    try: p["loop_dist"] = float(parser.get(sec, "loop_dist", fallback=str(p["loop_dist"])))
                    except: pass
                    p["auto_rot"] = parser.getboolean(sec, "auto_rot", fallback=p["auto_rot"])
                    try: p["rot_angle"] = float(parser.get(sec, "rot_angle", fallback=str(p["rot_angle"])))
                    except: pass
                    try: p["pen_no"] = int(float(parser.get(sec, "pen_no", fallback=str(p.get("pen_no", 0)))))
                    except: pass
            print(f"[CadBridge] Loaded 3 Hatch Profiles from {self.CONFIG_FILE} (mark_contour={self._mark_contour})")
        except Exception as e:
            print(f"[CadBridge] Error loading hatch profiles from config: {e}")

    def _save_hatch_profiles_to_file(self):
        """Saves Hatch 1, 2, 3 profiles to config/config.ini matching main.py lines 2420-2424."""
        try:
            parser = ConfigParser()
            if os.path.exists(self.CONFIG_FILE):
                parser.read(self.CONFIG_FILE)
            if not parser.has_section("hatch_general"):
                parser.add_section("hatch_general")
            parser.set("hatch_general", "mark_contour", str(self._mark_contour))
            parser.set("hatch_general", "mark_contour_first", str(self._mark_contour_first))

            for idx in [1, 2, 3]:
                sec = f"hatch_profile_{idx}"
                if not parser.has_section(sec):
                    parser.add_section(sec)
                p = self._hatch_profiles[idx]
                for k, v in p.items():
                    parser.set(sec, k, str(v))
            with open(self.CONFIG_FILE, "w", encoding="utf-8") as f:
                parser.write(f)
            print(f"[CadBridge] Saved 3 Hatch Profiles to {self.CONFIG_FILE}")
            self.hatchProfilesChanged.emit()
        except Exception as e:
            print(f"[CadBridge] Error writing hatch profiles to config: {e}")

    @Slot(result="QVariantMap")
    def getAllHatchProfiles(self):
        """Returns all 3 profiles + mark contour flags for QML dialog."""
        return {
            "1": dict(self._hatch_profiles[1]),
            "2": dict(self._hatch_profiles[2]),
            "3": dict(self._hatch_profiles[3]),
            "mark_contour": self._mark_contour,
            "mark_contour_first": self._mark_contour_first
        }

    @Slot(int, result="QVariantMap")
    def getHatchProfile(self, idx: int):
        """Returns a single hatch profile by index (1, 2, 3)."""
        return dict(self._hatch_profiles.get(idx, self._default_hatch_profile()))

    @Slot(int, "QVariantMap")
    def saveHatchProfile(self, idx: int, profile: dict):
        """Updates and persists a single hatch profile."""
        if idx not in self._hatch_profiles:
            return
        self._hatch_profiles[idx].update(profile)
        self._save_hatch_profiles_to_file()

    @Slot("QVariantMap", bool, bool)
    def saveAllHatchProfiles(self, profiles: dict, mark_contour: bool, mark_contour_first: bool = True):
        """Updates all 3 profiles and contour ordering in memory and writes to config.ini."""
        self._mark_contour = mark_contour
        self._mark_contour_first = mark_contour_first
        for idx in [1, 2, 3]:
            str_k = str(idx)
            if str_k in profiles:
                self._hatch_profiles[idx].update(profiles[str_k])
            elif idx in profiles:
                self._hatch_profiles[idx].update(profiles[idx])
        self._save_hatch_profiles_to_file()

    @staticmethod
    def _is_single_stroke_text(shp: dict) -> bool:
        """Returns True if shape is a single-stroke font (Hershey Simplex / .jhf / .shx)."""
        if not isinstance(shp, dict) or shp.get("type") != "text":
            return False
        ffamily = str(shp.get("fontFamily", "")).strip().lower()
        if "simplex" in ffamily or ffamily.endswith(".jhf") or ffamily.endswith(".shx"):
            return True
        if ffamily:
            # Explicit TrueType/OpenType family overrides any stale Single-Stroke fontType flag
            return False
        ftype = str(shp.get("fontType", "")).lower()
        return "single-stroke" in ftype or "shx" in ftype

    @staticmethod
    def _is_closed_poly(poly: list, tol: float = 0.02) -> bool:
        """Returns True if a polyline has >= 3 vertices and its endpoints are closed within tol mm."""
        if not poly or len(poly) < 3:
            return False
        return math.hypot(poly[0][0] - poly[-1][0], poly[0][1] - poly[-1][1]) <= tol

    @Slot("QVariantMap", result=list)
    def computeHatchPreviewLines(self, shp: dict):
        """
        Computes hatch vector lines in shape / bed millimeters
        for direct high-fidelity visual preview on CadCanvas.
        """
        try:
            if self._is_single_stroke_text(shp):
                if bool(shp.get("hatched", False)):
                    self._set_status("Single-stroke font uses open strokes; choose a TrueType Font (e.g. Arial/Segoe UI) to hatch.")
                return []
            polys = self._shape_to_polygons(shp)
            if not polys:
                return []

            active_cfgs = []
            shape_pen = int(shp.get("penId", 0) or 0)
            shape_hatch = shp.get("hatch_profiles")
            has_custom_hatch = isinstance(shape_hatch, dict) and len(shape_hatch) > 0
            source_profiles = shape_hatch if has_custom_hatch else self._hatch_profiles

            for k in [1, 2, 3]:
                p = source_profiles.get(k) or source_profiles.get(str(k))
                if p and p.get("enable", False):
                    if has_custom_hatch and p.get("pen_no") is not None:
                        chosen_pen = int(p.get("pen_no", 0) or 0)
                    else:
                        chosen_pen = shape_pen
                    cfg = {
                        'enable': True,
                        'follow_edge': p.get("follow_edge", False),
                        'all_calc': p.get("all_calc", False),
                        'cross_hatch': p.get("cross_hatch", False),
                        'type': p.get("type", "Bidirectional"),
                        'angle': float(p.get("angle", 0.0) or 0.0),
                        'pen_no': chosen_pen,
                        'count': int(p.get("count", 1) or 1),
                        'line_space': float(p.get("line_space", 0.05) or 0.05),
                        'avg_distribute': p.get("avg_dist", False),
                        'edge_offset': float(p.get("edge_off", 0.0) or 0.0),
                        'start_offset': float(p.get("start_off", 0.0) or 0.0),
                        'end_offset': float(p.get("end_off", 0.0) or 0.0),
                        'line_reduction': float(p.get("line_red", 0.0) or 0.0),
                        'num_loops': int(p.get("num_loops", 0) or 0),
                        'loop_distance': float(p.get("loop_dist", 0.05) or 0.05),
                        'auto_rotate': p.get("auto_rot", False),
                        'rotate_angle': float(p.get("rot_angle", 10.0) or 10.0),
                        'hatch_idx': k
                    }
                    active_cfgs.append(cfg)

            if not active_cfgs and bool(shp.get("hatched", False)):
                active_cfgs.append({
                    'enable': True,
                    'follow_edge': False,
                    'all_calc': False,
                    'cross_hatch': False,
                    'type': "Bidirectional",
                    'angle': 45.0,
                    'pen_no': shape_pen,
                    'count': 1,
                    'line_space': 0.05,
                    'avg_distribute': False,
                    'edge_offset': 0.0,
                    'start_offset': 0.0,
                    'end_offset': 0.0,
                    'line_reduction': 0.0,
                    'num_loops': 0,
                    'loop_distance': 0.05,
                    'auto_rotate': False,
                    'rotate_angle': 10.0,
                    'hatch_idx': 1
                })

            if not active_cfgs:
                return []

            all_lines = []
            for cfg in active_cfgs:
                segs = compute_hatch_geometry(polys, cfg, galvo_units_per_mm=1.0)
                pen_id = int(cfg.get("pen_no", shape_pen))
                for s in segs:
                    if len(s) >= 2:
                        all_lines.append({
                            "pen_id": pen_id,
                            "points": [[float(pt[0]), float(pt[1])] for pt in s]
                        })
            return all_lines
        except Exception as e:
            print(f"[CadBridge] Preview hatch error: {e}")
            return []

    # ---------------- Vector Geometry Conversion ---------------- #

    def _shape_to_polygons(self, shp: dict) -> list:
        """
        Converts a single QML shape dictionary into a list of 2D millimeter polygons
        relative to the center origin (0, 0).
        Discretizes drawn entities (circles, rectangles, lines, polygons, curves,
        QR code, DataMatrix, barcodes, text) with smooth arc discretization and
        cKDTree nearest-neighbor path optimization.
        Returns: list of [(x, y), ...] polygons.
        """
        stype = shp.get("type", "rect")
        cx = float(shp.get("xMm", 0.0))
        cy = float(shp.get("yMm", 0.0))
        w = float(shp.get("wMm", 10.0))
        h = float(shp.get("hMm", 10.0))
        rot_deg = float(shp.get("rotation", 0.0))
        rot_rad = math.radians(rot_deg)
        cos_a = math.cos(rot_rad)
        sin_a = math.sin(rot_rad)

        def rotate_and_shift(lx, ly):
            rx = cx + lx * cos_a - ly * sin_a
            ry = cy + lx * sin_a + ly * cos_a
            return (rx, ry)

        polys = []

        if stype == "group" and shp.get("children"):
            for ch in shp.get("children", []):
                ch_flat = dict(ch)
                ch_rel_x = float(ch.get("relX", 0.0))
                ch_rel_y = float(ch.get("relY", 0.0))
                child_center_x, child_center_y = rotate_and_shift(ch_rel_x, ch_rel_y)
                ch_flat["xMm"] = child_center_x
                ch_flat["yMm"] = child_center_y
                ch_flat["rotation"] = (float(ch.get("rotation", 0.0)) + rot_deg) % 360
                child_polys = self._shape_to_polygons(ch_flat)
                polys.extend(child_polys)
            return polys

        # 1. Imported CAD / Vector Files (DXF, SVG, Gerber, BMP, Images)
        if bool(shp.get("isImported", False)) or (stype in ["dxf", "svg", "gerber", "bmp"]):
            raw_key = shp.get("rawKey")
            orig_w = float(shp.get("orig_w") or shp.get("origW") or shp.get("wMm") or 1.0)
            orig_h = float(shp.get("orig_h") or shp.get("origH") or shp.get("hMm") or 1.0)
            sx = (w / orig_w) if orig_w > 0 else 1.0
            sy = (h / orig_h) if orig_h > 0 else 1.0

            if raw_key and hasattr(self, "_raw_imported_shapes") and raw_key in self._raw_imported_shapes:
                raw_polys = self._raw_imported_shapes[raw_key]
                return [[rotate_and_shift(p[0] * sx, p[1] * sy) for p in subpath] for subpath in raw_polys if len(subpath) >= 2]
            raw_paths = shp.get("paths", [])
            if raw_paths:
                return [[rotate_and_shift(p[0] * sx, p[1] * sy) for p in subpath] for subpath in raw_paths if len(subpath) >= 2]

        # 2. Precision Geometry for Drawn Canvas Shapes
        try:
            if stype == "circle":
                # Circle / Ellipse: Discretized with exact math and perfect closure
                rx = w / 2.0
                ry = h / 2.0
                num_pts = max(36, int(2 * math.pi * max(rx, ry) / 0.05))
                circle_pts = []
                for i in range(num_pts + 1):
                    theta = 2 * math.pi * i / num_pts
                    lx = rx * math.cos(theta)
                    ly = ry * math.sin(theta)
                    circle_pts.append(rotate_and_shift(lx, ly))
                return [circle_pts]

            elif stype == "rect":
                # Rectangle: Clean 4-corner closed polygon
                corners = [
                    rotate_and_shift(-w / 2.0, -h / 2.0),
                    rotate_and_shift(w / 2.0, -h / 2.0),
                    rotate_and_shift(w / 2.0, h / 2.0),
                    rotate_and_shift(-w / 2.0, h / 2.0),
                    rotate_and_shift(-w / 2.0, -h / 2.0)
                ]
                return [corners]

            elif stype == "line":
                raw_paths = shp.get("paths", [])
                if raw_paths and len(raw_paths[0]) >= 2:
                    p0 = rotate_and_shift(raw_paths[0][0][0], raw_paths[0][0][1])
                    p1 = rotate_and_shift(raw_paths[0][1][0], raw_paths[0][1][1])
                else:
                    p0 = rotate_and_shift(-w / 2.0, 0.0)
                    p1 = rotate_and_shift(w / 2.0, 0.0)
                return [[p0, p1]]

            elif stype in ["polygon", "curve"]:
                raw_paths = shp.get("paths", [])
                raw_pts = shp.get("points", [])
                subpaths = raw_paths if raw_paths else ([raw_pts] if raw_pts else [])
                is_c = bool(shp.get("closed", False))
                if "closed" not in shp:
                    is_c = (stype == "polygon" and not str(shp.get("name", "")).startswith("Polyline"))
                out_polys = []
                for sp in subpaths:
                    if len(sp) >= 2:
                        pts = [rotate_and_shift(p[0], p[1]) for p in sp]
                        if is_c and pts[0] != pts[-1]:
                            pts.append(pts[0])
                        out_polys.append(pts)
                return out_polys

            elif stype in ["qrcode", "barcode128", "datamatrix"]:
                raw_rects = shp.get("rects", [])
                if not raw_rects:
                    b_res = self.generateBarcodeEntity(stype, shp.get("text", "12345"), w)
                    raw_rects = b_res.get("rects", [])
                if raw_rects:
                    out_polys = []
                    for rc in raw_rects:
                        rx0 = float(rc["x"])
                        ry0 = float(rc["y"]) - float(rc["h"])
                        rx1 = float(rc["x"]) + float(rc["w"])
                        ry1 = float(rc["y"])
                        corners = [
                            rotate_and_shift(rx0, ry0),
                            rotate_and_shift(rx1, ry0),
                            rotate_and_shift(rx1, ry1),
                            rotate_and_shift(rx0, ry1),
                            rotate_and_shift(rx0, ry0)
                        ]
                        out_polys.append(corners)
                    return out_polys

            elif stype == "text":
                raw_paths = shp.get("paths", [])
                generated_here = False
                if not raw_paths:
                    ent = self.generateTextEntity(shp)
                    raw_paths = ent.get("paths", [])
                    generated_here = True

                if raw_paths:
                    all_xs = [p[0] for sub in raw_paths for p in sub]
                    all_ys = [p[1] for sub in raw_paths for p in sub]
                    if all_xs and all_ys and not generated_here:
                        cur_w = max(all_xs) - min(all_xs)
                        cur_h = max(all_ys) - min(all_ys)
                        orig_w = float(shp.get("origW") or 0.0)
                        orig_h = float(shp.get("origH") or 0.0)
                        ref_w = orig_w if orig_w > 0 else cur_w
                        ref_h = orig_h if orig_h > 0 else cur_h
                        target_w = float(shp.get("wMm", ref_w))
                        target_h = float(shp.get("hMm", ref_h))
                        if ref_w > 0 and ref_h > 0 and target_w > 0 and target_h > 0:
                            sx = target_w / ref_w
                            sy = target_h / ref_h
                            if abs(sx - 1.0) > 0.01 or abs(sy - 1.0) > 0.01:
                                raw_paths = [[[pt[0] * sx, pt[1] * sy] for pt in sub] for sub in raw_paths]

                    polys = []
                    for sp in raw_paths:
                        if len(sp) >= 2:
                            pts = [rotate_and_shift(p[0], p[1]) for p in sp]
                            polys.append(pts)
                    return polys

        except Exception as geom_err:
            print(f"[CadBridge] Geometry conversion warning: {geom_err}")

        # Fallback handling

        # Generic fallback if not matched above
        raw_paths = shp.get("paths", [])
        if raw_paths:
            for subpath in raw_paths:
                pts = [rotate_and_shift(p[0], p[1]) for p in subpath]
                if len(pts) >= 2:
                    polys.append(pts)
        else:
            raw_pts = shp.get("points", [])
            if len(raw_pts) >= 2:
                polys.append([rotate_and_shift(p[0], p[1]) for p in raw_pts])

        return polys

    @Slot(list, str, result="QVariantMap")
    @Slot(list, result="QVariantMap")
    def exportCanvasToDxf(self, shapes=None, target_path: str = "") -> dict:
        """
        Exports the entire drawn CAD canvas to an industry-standard DXF file.
        All drawn shapes (lines, circles, rectangles, polygons, curves, barcodes, text)
        are exported as native DXF entities (CIRCLE, LINE, LWPOLYLINE).
        """
        try:
            from PySide6.QtWidgets import QFileDialog
            active = self._extract_active_shapes(shapes)
            if not active:
                return {"success": False, "error": "No shapes on canvas to export"}

            save_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "qr", "Barcode DXF")
            os.makedirs(save_dir, exist_ok=True)
            default_target = os.path.join(save_dir, "canvas_export.dxf")

            if not target_path:
                chosen, _ = QFileDialog.getSaveFileName(
                    None,
                    "Export Canvas to DXF File",
                    default_target,
                    "DXF Vector CAD File (*.dxf);;All Files (*)"
                )
                if not chosen:
                    return {"success": False, "cancelled": True}
                target_path = chosen

            if not target_path.lower().endswith(".dxf"):
                target_path += ".dxf"

            import ezdxf
            doc = ezdxf.new("R2010")
            msp = doc.modelspace()

            for shp in active:
                stype = shp.get("type", "rect")
                cx = float(shp.get("xMm", 0.0))
                cy = float(shp.get("yMm", 0.0))
                w = float(shp.get("wMm", 10.0))
                h = float(shp.get("hMm", 10.0))
                rot_deg = float(shp.get("rotation", 0.0))
                rot_rad = math.radians(rot_deg)
                cos_a = math.cos(rot_rad)
                sin_a = math.sin(rot_rad)

                def rotate_and_shift(lx, ly):
                    return (cx + lx * cos_a - ly * sin_a, cy + lx * sin_a + ly * cos_a)

                if stype == "circle":
                    diam = max(w, h) if abs(w - h) < 1e-4 else (w + h) / 2.0
                    msp.add_circle((cx, cy), diam / 2.0)
                elif stype == "rect":
                    corners = [
                        rotate_and_shift(-w / 2.0, -h / 2.0),
                        rotate_and_shift(w / 2.0, -h / 2.0),
                        rotate_and_shift(w / 2.0, h / 2.0),
                        rotate_and_shift(-w / 2.0, h / 2.0),
                    ]
                    msp.add_lwpolyline(corners, close=True)
                elif stype == "line":
                    raw_paths = shp.get("paths", [])
                    if raw_paths and len(raw_paths[0]) >= 2:
                        p0 = rotate_and_shift(raw_paths[0][0][0], raw_paths[0][0][1])
                        p1 = rotate_and_shift(raw_paths[0][1][0], raw_paths[0][1][1])
                    else:
                        p0 = rotate_and_shift(-w / 2.0, 0.0)
                        p1 = rotate_and_shift(w / 2.0, 0.0)
                    msp.add_line(p0, p1)
                elif stype in ["polygon", "curve"]:
                    raw_paths = shp.get("paths", [])
                    raw_pts = shp.get("points", [])
                    subpaths = raw_paths if raw_paths else ([raw_pts] if raw_pts else [])
                    is_c = bool(shp.get("closed", False)) or (stype == "polygon")
                    for sp in subpaths:
                        if len(sp) >= 2:
                            pts = [rotate_and_shift(p[0], p[1]) for p in sp]
                            if is_c and pts[0] == pts[-1]: pts = pts[:-1]
                            msp.add_lwpolyline(pts, close=is_c)
                elif stype in ["qrcode", "barcode128", "datamatrix"]:
                    raw_rects = shp.get("rects", [])
                    if not raw_rects:
                        b_res = self.generateBarcodeEntity(stype, shp.get("text", "12345"), w)
                        raw_rects = b_res.get("rects", [])
                    for rc in raw_rects:
                        rx0 = float(rc["x"])
                        ry0 = float(rc["y"]) - float(rc["h"])
                        rx1 = float(rc["x"]) + float(rc["w"])
                        ry1 = float(rc["y"])
                        corners = [
                            rotate_and_shift(rx0, ry0),
                            rotate_and_shift(rx1, ry0),
                            rotate_and_shift(rx1, ry1),
                            rotate_and_shift(rx0, ry1)
                        ]
                        msp.add_lwpolyline(corners, close=True)
                elif stype == "text":
                    polys = self._shape_to_polygons(shp)
                    for poly in polys:
                        if len(poly) >= 2:
                            msp.add_lwpolyline(poly, close=(poly[0] == poly[-1]))

            doc.saveas(target_path)
            self._set_status(f"Exported Canvas to DXF: {os.path.basename(target_path)}")
            return {"success": True, "filePath": target_path}
        except Exception as e:
            print(f"[CadBridge] exportCanvasToDxf error: {e}")
            self._set_status(f"Export DXF failed: {e}")
            return {"success": False, "error": str(e)}

    def _flatten_active_shape(self, item: dict) -> list:
        """Recursively flattens a visible shape or transformed group into world-mm shape dicts."""
        if not isinstance(item, dict) or item.get("visible", True) is False:
            return []
        if item.get("type") == "group" and item.get("children"):
            gx = float(item.get("xMm", 0.0) or 0.0)
            gy = float(item.get("yMm", 0.0) or 0.0)
            rot_deg = float(item.get("rotation", 0.0) or 0.0)
            rot_rad = math.radians(rot_deg)
            cos_a = math.cos(rot_rad)
            sin_a = math.sin(rot_rad)
            out = []
            for ch in item.get("children", []):
                if not isinstance(ch, dict) or ch.get("visible", True) is False:
                    continue
                rx = float(ch.get("relX", 0.0) or 0.0)
                ry = float(ch.get("relY", 0.0) or 0.0)
                flat_ch = dict(ch)
                flat_ch["xMm"] = gx + rx * cos_a - ry * sin_a
                flat_ch["yMm"] = gy + rx * sin_a + ry * cos_a
                flat_ch["rotation"] = (float(ch.get("rotation", 0.0) or 0.0) + rot_deg) % 360.0
                if flat_ch.get("penId") is None:
                    flat_ch["penId"] = item.get("penId", 0)
                if item.get("hatched") and not ch.get("hatched"):
                    flat_ch["hatched"] = True
                    if item.get("hatch_profiles"):
                        flat_ch["hatch_profiles"] = item.get("hatch_profiles")
                    if "mark_contour" not in ch and "mark_contour" in item:
                        flat_ch["mark_contour"] = bool(item.get("mark_contour"))
                    if "mark_contour_first" not in ch and "mark_contour_first" in item:
                        flat_ch["mark_contour_first"] = bool(item.get("mark_contour_first"))
                out.extend(self._flatten_active_shape(flat_ch))
            return out
        return [item]

    def _extract_active_shapes(self, shapes=None, mark_selected_only=False, selected_index=-1) -> list:
        source = self._to_py(shapes if shapes is not None else self._shapes)
        if not isinstance(source, list) or not source:
            return []
        sel_idx = int(selected_index) if selected_index is not None else -1
        if mark_selected_only:
            if 0 <= sel_idx < len(source):
                candidates = [source[sel_idx]]
            else:
                return []
        else:
            candidates = list(source)

        active = []
        for s in candidates:
            active.extend(self._flatten_active_shape(s))
        return active

    def _transform_mm_to_galvo(self, x_mm: float, y_mm: float):
        """Maps canvas millimeters (center origin, +Y up) into clamped 16-bit DAC coordinates (0..65535)."""
        gx, gy = self.galvo_config.apply_transform(float(x_mm), float(y_mm))
        gx = max(0.0, min(65535.0, float(gx)))
        gy = max(0.0, min(65535.0, float(gy)))
        return gx, gy

    def _compile_cad_job(self, shapes=None, mark_selected_only=False, selected_index=-1, bounds_only=False) -> dict:
        """
        Compiles active CAD shapes into calibrated 16-bit DAC bounds and MotionPlanner commands.
        Handles all vector primitives, text, barcodes, groups, per-pen parameters, and hatch profiles.
        """
        source = self._to_py(shapes if shapes is not None else self._shapes)
        if not isinstance(source, list) or not source:
            return {"ok": False, "reason": "empty_canvas"}

        sel_idx = int(selected_index) if selected_index is not None else -1
        if mark_selected_only and not (0 <= sel_idx < len(source)):
            return {"ok": False, "reason": "none_selected"}

        active = self._extract_active_shapes(source, mark_selected_only, sel_idx)
        if not active:
            return {"ok": False, "reason": "hidden_or_empty"}

        _, galvo_units_per_mm, lens_size = self._compute_optical_scale(verbose=False)

        mm_min_x, mm_max_x = float("inf"), float("-inf")
        mm_min_y, mm_max_y = float("inf"), float("-inf")
        g_min_x, g_max_x = float("inf"), float("-inf")
        g_min_y, g_max_y = float("inf"), float("-inf")
        point_count = 0

        def _acc_pt(pt_mm):
            nonlocal mm_min_x, mm_max_x, mm_min_y, mm_max_y, g_min_x, g_max_x, g_min_y, g_max_y, point_count
            xmm, ymm = float(pt_mm[0]), float(pt_mm[1])
            mm_min_x = min(mm_min_x, xmm)
            mm_max_x = max(mm_max_x, xmm)
            mm_min_y = min(mm_min_y, ymm)
            mm_max_y = max(mm_max_y, ymm)
            gx, gy = self._transform_mm_to_galvo(xmm, ymm)
            g_min_x = min(g_min_x, gx)
            g_max_x = max(g_max_x, gx)
            g_min_y = min(g_min_y, gy)
            g_max_y = max(g_max_y, gy)
            point_count += 1

        compiled_shapes = []
        for shp in active:
            polys_mm = self._shape_to_polygons(shp)
            is_hatched = bool(shp.get("hatched", False))
            is_single_stroke = self._is_single_stroke_text(shp)
            hatch_items = self.computeHatchPreviewLines(shp) if (is_hatched and not is_single_stroke) else []

            valid_polys = [p for p in polys_mm if len(p) >= 2]
            for poly in valid_polys:
                for pt in poly:
                    _acc_pt(pt)
            for hl in hatch_items:
                pts = hl.get("points", [])
                if len(pts) >= 2:
                    for pt in pts:
                        _acc_pt(pt)

            if valid_polys or hatch_items:
                compiled_shapes.append((shp, valid_polys, hatch_items))

        if point_count == 0 or not compiled_shapes:
            return {"ok": False, "reason": "no_geometry"}

        result = {
            "ok": True,
            "galvo_units_per_mm": galvo_units_per_mm,
            "lens_size": lens_size,
            "mm_min_x": mm_min_x,
            "mm_max_x": mm_max_x,
            "mm_min_y": mm_min_y,
            "mm_max_y": mm_max_y,
            "g_min_x": int(round(g_min_x)),
            "g_max_x": int(round(g_max_x)),
            "g_min_y": int(round(g_min_y)),
            "g_max_y": int(round(g_max_y)),
            "initial_power": float(getattr(self.galvo_controller, "live_power", 20.0) or 20.0),
            "initial_freq": float(getattr(self.galvo_controller, "live_freq", 35.0) or 35.0),
        }

        if bounds_only:
            return result

        # Compile full MotionPlanner command queue
        self.planner.clear()
        raw_jump = float(getattr(self.galvo_bridge, "jumpSpeed", 2000.0) or 2000.0) if self.galvo_bridge else 2000.0
        jump_speed = max(1000, int(raw_jump * galvo_units_per_mm))

        last_power = None
        last_freq = None
        initial_power = None
        initial_freq = None

        def _ensure_pen_params(p_cfg: dict):
            nonlocal last_power, last_freq, initial_power, initial_freq
            # CAD jobs always use hardware slider power (ctrl.live_power), NOT pen JSON power.
            # Power is locked in executeMark via ctrl.live_power = job["initial_power"].
            # We only track initial_power for the job result dict (from ctrl.live_power directly),
            # and do NOT emit set_params — that would override the hardware slider with stale pen JSON values.
            pwr = float(getattr(self.galvo_controller, "live_power", 20.0) or 20.0)
            frq = float(p_cfg.get("freq", 35.0))
            if initial_power is None:
                initial_power = pwr
                initial_freq = frq
            # No set_params emitted — power is managed exclusively via ctrl.live_power / set_laser_power()

        def _emit_polyline_mm(pts_mm: list, mark_speed_dac: int):
            if len(pts_mm) < 2:
                return
            g_pts = [self._transform_mm_to_galvo(pt[0], pt[1]) for pt in pts_mm]
            self.planner.add_jump(g_pts[0][0], g_pts[0][1], speed=jump_speed)
            prev_x, prev_y = g_pts[0]
            for gx, gy in g_pts[1:]:
                if abs(gx - prev_x) < 0.2 and abs(gy - prev_y) < 0.2 and len(g_pts) > 2:
                    continue
                self.planner.add_mark(gx, gy, speed=mark_speed_dac)
                prev_x, prev_y = gx, gy

        for shp, valid_polys, hatch_items in compiled_shapes:
            pen_id = int(shp.get("penId", 0) or 0)
            pen_cfg = self._get_pen_params(pen_id)
            passes = max(1, int(pen_cfg.get("passes", 1) or 1))
            # Speed comes from hardware slider (galvo_bridge.speed), not pen JSON.
            # Pen JSON speed only matters for the pen palette UI preview; actual marking
            # speed is always driven by the Speed slider the user set on the hardware panel.
            slider_speed = float(getattr(self.galvo_bridge, "speed", 1000.0) or 1000.0) if self.galvo_bridge else 1000.0
            contour_speed_dac = max(100, int(slider_speed * galvo_units_per_mm))

            is_hatched = bool(shp.get("hatched", False))
            is_single_stroke = self._is_single_stroke_text(shp)
            if not is_hatched or is_single_stroke:
                mark_contour = True
            elif "mark_contour" in shp:
                mark_contour = bool(shp.get("mark_contour"))
            elif not hatch_items:
                mark_contour = True
            else:
                mark_contour = bool(self._mark_contour)

            contour_polys = (
                valid_polys
                if mark_contour
                else [p for p in valid_polys if not self._is_closed_poly(p)]
            )

            mark_contour_first = bool(shp.get("mark_contour_first", self._mark_contour_first))
            for _ in range(passes):
                if mark_contour_first:
                    if contour_polys:
                        _ensure_pen_params(pen_cfg)
                        for poly in contour_polys:
                            _emit_polyline_mm(poly, contour_speed_dac)
                    for hl in hatch_items:
                        pts = hl.get("points", [])
                        if len(pts) < 2:
                            continue
                        h_pen_cfg = self._get_pen_params(int(hl.get("pen_id", pen_id) or pen_id))
                        h_speed_dac = max(100, int(slider_speed * galvo_units_per_mm))
                        _ensure_pen_params(h_pen_cfg)
                        _emit_polyline_mm(pts, h_speed_dac)
                else:
                    for hl in hatch_items:
                        pts = hl.get("points", [])
                        if len(pts) < 2:
                            continue
                        h_pen_cfg = self._get_pen_params(int(hl.get("pen_id", pen_id) or pen_id))
                        h_speed_dac = max(100, int(slider_speed * galvo_units_per_mm))
                        _ensure_pen_params(h_pen_cfg)
                        _emit_polyline_mm(pts, h_speed_dac)
                    if contour_polys:
                        _ensure_pen_params(pen_cfg)
                        for poly in contour_polys:
                            _emit_polyline_mm(poly, contour_speed_dac)

        self.planner.commit_to_send_queue()
        if not self.planner.send_queue:
            return {"ok": False, "reason": "no_geometry"}

        if self.mw and getattr(self.mw, "planner", None) not in (None, self.planner):
            self.mw.planner.send_queue = self.planner.send_queue
            self.mw.planner.preview_queue = self.planner.preview_queue

        if initial_power is not None:
            result["initial_power"] = initial_power
        if initial_freq is not None:
            result["initial_freq"] = initial_freq
        return result

    def _alert_empty_reason(self, title: str, reason: str):
        if reason == "none_selected":
            msg = "No object selected. Click a shape on canvas or uncheck 'Selected'."
        elif reason == "hidden_or_empty":
            msg = "Selected object is hidden or invalid. Make it visible first."
        elif reason == "no_geometry":
            msg = "Object has no valid vector geometry to process."
        else:
            msg = "Canvas is empty. Draw or import an object first."
        self.hardwareAlert.emit(title, msg)
        self._set_status(msg)

    @staticmethod
    def _format_duration_str(seconds: float) -> str:
        s = max(0, int(seconds))
        return f"{s // 60:02d}:{s % 60:02d}"

    # ---------------- Red Light Framing (F1) ---------------- #

    @Slot()
    @Slot(list)
    @Slot(list, bool, int)
    def toggleFraming(self, shapes=None, mark_selected_only=False, selected_index=-1):
        """
        Toggles the Guide Red Pointer Framing (F1) across active CAD canvas shapes.
        """
        if self._is_framing:
            self._stop_framing()
            return

        if self._is_marking:
            self._set_status("Cannot start Red Light Framing while marking is active.")
            return

        if shapes is not None:
            py_shapes = self._to_py(shapes)
            self._shapes = py_shapes if isinstance(py_shapes, list) else []
            self._shape_count = len(self._shapes)

        job = self._compile_cad_job(
            shapes=self._shapes,
            mark_selected_only=mark_selected_only,
            selected_index=selected_index,
            bounds_only=True,
        )
        if not job.get("ok"):
            self._alert_empty_reason("Red Light Guide", job.get("reason", "empty_canvas"))
            self._cad_owns_framing = False
            self._is_framing = False
            self.framingChanged.emit(False)
            return

        self._framing_mark_selected_only = bool(mark_selected_only)
        self._framing_selected_index = int(selected_index) if selected_index is not None else -1

        ctrl = self.galvo_controller
        if ctrl and getattr(ctrl, "connection", None):
            try:
                if hasattr(ctrl.connection, "laser_off"):
                    ctrl.connection.laser_off()
                if hasattr(ctrl.connection, "quench_laser_for_framing"):
                    ctrl.connection.quench_laser_for_framing()
                if self.preview_thread and self.preview_thread.isRunning():
                    self._stop_preview_thread_only()
                self.preview_thread = PreviewThread(
                    ctrl, job["g_min_x"], job["g_max_x"], job["g_min_y"], job["g_max_y"]
                )
                self.preview_thread.finished_signal.connect(self._on_framing_finished)
                self.preview_thread.start()
            except Exception as e:
                print(f"[CadBridge] PreviewThread start error: {e}")
                self._stop_preview_thread_only()
                self._cad_owns_framing = False
                self._is_framing = False
                self.framingChanged.emit(False)
                self._set_status(f"Red Light Framing error: {e}")
                return

        self._cad_owns_framing = True
        self._is_framing = True
        self.framingChanged.emit(True)

        w_mm = max(0.0, job["mm_max_x"] - job["mm_min_x"])
        h_mm = max(0.0, job["mm_max_y"] - job["mm_min_y"])
        mode_tag = "" if (ctrl and getattr(ctrl, "connection", None)) else " [Offline]"
        self._set_status(f"Red Light Framing ACTIVE{mode_tag}: {w_mm:.2f} x {h_mm:.2f} mm")

    def _stop_preview_thread_only(self):
        th = self.preview_thread
        self.preview_thread = None
        if th is not None:
            try:
                th.finished_signal.disconnect(self._on_framing_finished)
            except Exception:
                pass
            if th.isRunning():
                th.running = False
                th.wait(1000)

    def _stop_framing(self, quiet=False):
        self._stop_preview_thread_only()

        ctrl = self.galvo_controller
        if ctrl and getattr(ctrl, "connection", None):
            conn = ctrl.connection
            try:
                if hasattr(conn, "reddot_off"):
                    conn.reddot_off()
                if hasattr(conn, "buf_abort"):
                    conn.buf_abort()
                if hasattr(conn, "quench_laser_for_framing"):
                    conn.quench_laser_for_framing()
                elif hasattr(conn, "laser_off"):
                    conn.laser_off()
            except Exception as e:
                print(f"[CadBridge] Error stopping red light framing: {e}")

        if self.mw:
            self.mw.galvo_preview_active = False

        self._cad_owns_framing = False
        if self._is_framing:
            self._is_framing = False
            self.framingChanged.emit(False)
        if not quiet:
            self._set_status("Red Light Framing stopped.")

    def _on_framing_finished(self, success):
        """Invoked if PreviewThread exits unexpectedly (e.g., USB hardware unplug)."""
        self.preview_thread = None
        if self._cad_owns_framing or self._is_framing:
            self._cad_owns_framing = False
            self._is_framing = False
            self.framingChanged.emit(False)
            self._set_status("Red Light Framing stopped (hardware disconnected)." if not success else "Red Light Framing stopped.")

    # ---------------- Laser Marking Execution (F2) ---------------- #

    @Slot()
    @Slot(list)
    @Slot(list, bool, int)
    @Slot(list, bool, int, int)
    def executeMark(self, shapes=None, mark_selected_only=False, selected_index=-1, loop_count=None):
        """
        Executes calibrated vector + hatch laser marking (F2) for CAD canvas shapes.
        """
        if self._is_marking:
            self.abortMark()
            return

        if self._is_framing:
            self._stop_framing(quiet=True)

        if shapes is not None:
            py_shapes = self._to_py(shapes)
            self._shapes = py_shapes if isinstance(py_shapes, list) else []
            self._shape_count = len(self._shapes)

        job = self._compile_cad_job(
            shapes=self._shapes,
            mark_selected_only=mark_selected_only,
            selected_index=selected_index,
            bounds_only=False,
        )
        if not job.get("ok"):
            self._alert_empty_reason("Start Laser Mark", job.get("reason", "empty_canvas"))
            return

        ctrl = self.galvo_controller
        if not ctrl or not getattr(ctrl, "is_connected", False) or not getattr(ctrl, "connection", None):
            self.hardwareAlert.emit(
                "Hardware Not Connected",
                "Connect GT5Motion controller or Simulation mode before starting laser marking.",
            )
            self._set_status("Cannot mark: Galvo controller is not connected.")
            return

        if self._auto_focus_z:
            try:
                self._align_z_to_focus()
            except Exception as z_err:
                print(f"[CadBridge] Auto Z-focus alignment warning: {z_err}")

        if loop_count is None:
            loops = 999999 if self._continuous_mode else 1
        else:
            loops = max(1, int(loop_count))
        if self.mw and hasattr(self.mw, "programgalvo_widgets"):
            try:
                self.mw.wh.invokeMethod(self.mw.programgalvo_widgets.pgmloopcount, "set", str(loops))
            except Exception:
                pass

        queue_snapshot = list(self.planner.send_queue)
        raw_total_cmds = len(queue_snapshot) * loops
        is_huge_loop = (loops >= 99999 or raw_total_cmds > 2000000000)
        total_cmds = len(queue_snapshot) if is_huge_loop else raw_total_cmds
        total_cmds = min(2147483647, max(1, int(total_cmds)))

        ctrl.is_paused = False
        ctrl._stop_after_current_pass = False
        ctrl.live_power = job["initial_power"]
        ctrl.live_freq = job["initial_freq"]

        self._mark_progress = 0.0
        self._mark_current_cmd = 0
        self._mark_total_cmds = total_cmds
        self._mark_start_time = time.time()
        self._mark_paused_accum = 0.0
        self._mark_pause_start = 0.0
        self._mark_elapsed_sec = 0.0
        self._mark_remaining_sec = 0.0
        self._mark_elapsed_str = "00:00"
        self._mark_is_continuous = is_huge_loop
        self._continuous_pass_num = 1
        self._mark_remaining_str = "LOOP #1" if is_huge_loop else "--:--"
        self._live_laser_active = False

        self._cad_owns_marking = True
        self._is_marking = True
        self._is_paused = False
        self.markingChanged.emit(True)
        self.pauseChanged.emit(False)
        self.progressChanged.emit(0, total_cmds, 0.0)

        self.exec_thread = ExecutionThread(ctrl, queue_snapshot, loop_count=loops)
        self.exec_thread.progress_signal.connect(self._on_exec_progress)
        self.exec_thread.finished_signal.connect(self._on_exec_finished)
        self.exec_thread.start()

        loop_label = "Continuous" if is_huge_loop else f"{loops} loop(s)"
        self._set_status(f"Laser Marking ACTIVE ({len(queue_snapshot)} cmds, {loop_label})...")

    def _on_exec_progress(self, idx: int, total: int, x: float, y: float, ctype: str):
        if not self._is_marking or not self._cad_owns_marking:
            return
        safe_total = min(2147483647, max(1, int(total)))
        current = min(safe_total, max(0, int(idx) + 1))
        pct = min(100.0, round((current / safe_total) * 100.0, 1))

        now = time.time()
        paused_offset = self._mark_paused_accum
        if self._is_paused and self._mark_pause_start > 0.0:
            paused_offset += (now - self._mark_pause_start)
        elapsed = max(0.0, now - self._mark_start_time - paused_offset)

        self._mark_current_cmd = current
        self._mark_total_cmds = safe_total
        self._mark_progress = pct
        self._mark_elapsed_sec = elapsed
        self._mark_elapsed_str = self._format_duration_str(elapsed)

        c_str = str(ctype or "")
        if c_str.startswith("pass_complete:"):
            try:
                completed_num = int(c_str.split(":", 1)[1])
            except Exception:
                completed_num = self._continuous_pass_num
            self._continuous_pass_num = completed_num + 1
            self.partMarked.emit()
            if self._mark_is_continuous:
                self._mark_remaining_str = f"LOOP #{self._continuous_pass_num}"
                self._set_status(f"Laser Marking ACTIVE (Continuous Loop #{self._continuous_pass_num})...")

        if self._mark_is_continuous:
            self._mark_remaining_sec = 0.0
            self._mark_remaining_str = f"LOOP #{self._continuous_pass_num}"
        elif current >= 5 and current < safe_total and elapsed > 0.1:
            rem = elapsed * (safe_total - current) / float(current)
            self._mark_remaining_sec = rem
            self._mark_remaining_str = self._format_duration_str(rem)
        elif current >= safe_total:
            self._mark_remaining_sec = 0.0
            self._mark_remaining_str = "00:00"

        if ctype in ("jump", "mark"):
            cx, cy = self.galvo_config.reverse_transform(float(x), float(y))
            self._live_laser_x = float(cx)
            self._live_laser_y = float(cy)
            self._live_laser_active = (ctype == "mark" and not self._is_paused)
            self.laserPositionChanged.emit(self._live_laser_x, self._live_laser_y, self._live_laser_active)

        self.progressChanged.emit(current, safe_total, pct)

    def _on_exec_finished(self, success: bool):
        self.exec_thread = None
        if not self._cad_owns_marking:
            return

        now = time.time()
        elapsed = max(0.0, now - self._mark_start_time - self._mark_paused_accum)
        self._cad_owns_marking = False
        self._is_marking = False
        self._is_paused = False
        self._live_laser_active = False

        if success and self._mark_total_cmds > 0:
            self._mark_progress = 100.0
            self._mark_current_cmd = self._mark_total_cmds
            self._mark_elapsed_sec = elapsed
            self._mark_elapsed_str = self._format_duration_str(elapsed)
            self._mark_remaining_sec = 0.0
            self._mark_remaining_str = "00:00"
            self.progressChanged.emit(self._mark_total_cmds, self._mark_total_cmds, 100.0)

        self.markingChanged.emit(False)
        self.pauseChanged.emit(False)
        self.laserPositionChanged.emit(self._live_laser_x, self._live_laser_y, False)
        self._set_status("Laser Marking completed successfully." if success else "Laser Marking stopped.")

    @Slot()
    def abortMark(self):
        """Immediate abort for marking or framing (Escape hotkey)."""
        if self.preview_thread or self._is_framing:
            self._stop_framing(quiet=True)

        eth = self.exec_thread
        self.exec_thread = None
        ctrl = self.galvo_controller
        if ctrl:
            ctrl.is_paused = False
        if eth is not None:
            try:
                eth.progress_signal.disconnect(self._on_exec_progress)
            except Exception:
                pass
            try:
                eth.finished_signal.disconnect(self._on_exec_finished)
            except Exception:
                pass
            eth.abort()

        if ctrl and getattr(ctrl, "connection", None):
            conn = ctrl.connection
            try:
                if hasattr(conn, "stop"):
                    conn.stop()
                if hasattr(conn, "reddot_off"):
                    conn.reddot_off()
                if hasattr(conn, "quench_all_laser_outputs"):
                    conn.quench_all_laser_outputs()
            except Exception as e:
                print(f"[CadBridge] Abort hardware quench warning: {e}")

        if eth is not None and eth.isRunning():
            eth.wait(1000)

        if ctrl and getattr(ctrl, "connection", None) and hasattr(ctrl.connection, "quench_all_laser_outputs"):
            try:
                ctrl.connection.quench_all_laser_outputs()
            except Exception:
                pass

        if self.galvo_bridge and (self.galvo_bridge.isPrinting or self.galvo_bridge.isRedLightActive):
            self.galvo_bridge.abortPrint()
        elif self.mw and not self._cad_owns_marking and hasattr(self.mw, "printgalvo_widgets"):
            self.mw.printGalvoAction(self.mw.printgalvo_widgets.printabortgalvo)

        self._cad_owns_marking = False
        self._cad_owns_framing = False
        self._is_marking = False
        self._is_framing = False
        self._is_paused = False
        self._live_laser_active = False
        self._mark_progress = 0.0
        self._mark_current_cmd = 0
        self._mark_total_cmds = 0
        self._mark_remaining_str = "--:--"
        self.markingChanged.emit(False)
        self.framingChanged.emit(False)
        self.pauseChanged.emit(False)
        self.laserPositionChanged.emit(0.0, 0.0, False)
        self.progressChanged.emit(0, 0, 0.0)
        self._set_status("Operation ABORTED.")

    @Slot(bool)
    def setContinuousMode(self, enabled: bool):
        """Updates continuous-loop behavior (defaults OFF; if unchecked mid-run, finishes current pass cleanly and stops)."""
        want = bool(enabled)
        if self._continuous_mode != want:
            self._continuous_mode = want
            self.continuousModeChanged.emit(want)
        ctrl = self.galvo_controller
        if self._is_marking and self._cad_owns_marking:
            if not want and self._mark_is_continuous:
                self._mark_is_continuous = False
                if ctrl:
                    ctrl._stop_after_current_pass = True
                self._set_status("Continuous OFF: finishing current pass before stopping...")
            elif want and ctrl and getattr(ctrl, "_stop_after_current_pass", False):
                ctrl._stop_after_current_pass = False
                self._mark_is_continuous = True
                self._set_status(f"Continuous ON: resuming continuous loop (#{self._continuous_pass_num})...")

    @Slot()
    def togglePause(self):
        """Toggles Pause/Resume for laser marking (F3 hotkey)."""
        ctrl = self.galvo_controller
        if self._cad_owns_marking and ctrl:
            new_paused = not bool(getattr(ctrl, "is_paused", False))
            ctrl.is_paused = new_paused
            now = time.time()
            if new_paused:
                self._mark_pause_start = now
                if getattr(ctrl, "connection", None) and hasattr(ctrl.connection, "laser_off"):
                    try:
                        ctrl.connection.laser_off()
                    except Exception:
                        pass
            else:
                if self._mark_pause_start > 0.0:
                    self._mark_paused_accum += (now - self._mark_pause_start)
                    self._mark_pause_start = 0.0
            self._is_paused = new_paused
            if new_paused:
                self._live_laser_active = False
                self.laserPositionChanged.emit(self._live_laser_x, self._live_laser_y, False)
            self.pauseChanged.emit(new_paused)
            self._set_status("Laser Marking PAUSED" if new_paused else "Laser Marking RESUMED")
            return

        if self.galvo_bridge:
            self.galvo_bridge.pausePrint()
        elif self.mw:
            self.mw.printGalvoAction(self.mw.printgalvo_widgets.printpausegalvo)

        is_p = bool(getattr(ctrl, "is_paused", False)) if ctrl else False
        self._is_paused = is_p
        self.pauseChanged.emit(is_p)
        self._set_status("Laser Marking PAUSED" if is_p else "Laser Marking RESUMED")

    # ---------------- File Import (DXF / SVG / Gerber / Raster / BMP) ---------------- #

    @Slot(str)
    def importFile(self, file_path: str):
        """
        Asynchronously loads a CAD vector or raster file off the UI thread with progress updates.
        """
        if not file_path:
            return

        if self._is_importing_file:
            self._set_status(f"Already loading {self._import_file_name or 'file'}...")
            return

        u = QUrl(file_path)
        if u.isLocalFile():
            local_path = u.toLocalFile()
        else:
            local_path = file_path
            if local_path.startswith("file:///"):
                local_path = local_path[8:]
            local_path = unquote(local_path)

        local_path = os.path.normpath(local_path)
        self._last_imported_path = local_path

        if not os.path.exists(local_path):
            msg = f"File not found: {local_path}"
            self._set_status(msg)
            self.hardwareAlert.emit("Import Error", msg)
            return

        file_name = os.path.basename(local_path)
        ext = os.path.splitext(local_path)[1].lower()

        self._import_seq += 1
        req_seq = self._import_seq
        self._is_importing_file = True
        self._import_progress = 4.0
        self._import_file_name = file_name
        self._import_stage = f"Preparing to load {file_name}..."
        self.importStateChanged.emit()
        self._set_status(f"Loading {file_name}...")

        worker = FileImportWorker(local_path, ext, self._field_size, parent=self)
        self._import_worker = worker
        worker.progress.connect(lambda pct, msg, s=req_seq: self._on_import_progress(s, pct, msg))
        worker.completed.connect(lambda res, s=req_seq: self._on_import_completed(s, res))
        worker.error.connect(lambda err, s=req_seq: self._on_import_error(s, err))
        worker.finished.connect(lambda w=worker: self._cleanup_import_worker(w))
        worker.start()

    @Slot()
    def cancelImport(self):
        """Cancels an active asynchronous file import and unlocks the UI."""
        if not self._is_importing_file:
            return
        self._import_seq += 1
        cancelled_name = self._import_file_name
        if self._import_worker is not None:
            self._import_worker.requestInterruption()
            if self._import_worker.isRunning():
                self._abandoned_import_workers.append(self._import_worker)
            self._import_worker = None
        self._is_importing_file = False
        self._import_progress = 0.0
        self._import_stage = "Cancelled"
        self.importStateChanged.emit()
        self._set_status(f"Cancelled loading '{cancelled_name}'.")

    def _cleanup_import_worker(self, worker):
        if self._import_worker is worker:
            self._import_worker = None
        if worker in self._abandoned_import_workers:
            self._abandoned_import_workers.remove(worker)
        worker.deleteLater()

    def _on_import_progress(self, seq: int, pct: float, msg: str):
        if seq != self._import_seq or not self._is_importing_file:
            return
        self._import_progress = float(max(0.0, min(100.0, pct)))
        self._import_stage = str(msg)
        self.importStateChanged.emit()

    def _on_import_completed(self, seq: int, result: dict):
        if seq != self._import_seq:
            return

        file_name = result.get("file_name", "Design")
        ext = result.get("ext", "")
        bw = float(result.get("bw", 10.0))
        bh = float(result.get("bh", 10.0))
        subpaths = result.get("rel_paths", [])
        raw_polys = result.get("raw_polygons", [])

        new_id = int(len(self._shapes) + 1)
        raw_key = f"imported_{uuid.uuid4().hex}"
        self._raw_imported_shapes[raw_key] = raw_polys

        stype = (
            "svg" if ext == ".svg" else (
                "dxf" if ext == ".dxf" else (
                    "gerber" if ext in ('.gbr', '.gtl', '.gbl', '.gto', '.gbo', '.gts', '.gbs', '.gml', '.gtp', '.gbp', '.drl', '.txt') else (
                        "bmp" if ext in ('.bmp', '.jpg', '.jpeg', '.png') else "polygon"
                    )
                )
            )
        )

        qml_shape = {
            "id": new_id,
            "rawKey": raw_key,
            "isImported": True,
            "name": file_name,
            "type": stype,
            "xMm": 0.0,
            "yMm": 0.0,
            "wMm": float(round(bw, 3)),
            "hMm": float(round(bh, 3)),
            "orig_w": float(round(bw, 4)),
            "orig_h": float(round(bh, 4)),
            "rotation": 0.0,
            "speed": float(getattr(self.galvo_bridge, 'speed', 1000.0) if self.galvo_bridge else 1000.0),
            "power": float(getattr(self.galvo_controller, 'live_power', 20.0) or 20.0),
            "frequency": float(getattr(self.galvo_bridge, 'frequency', 35.0) if self.galvo_bridge else 35.0),
            "hatched": False,
            "visible": True,
            "locked": False,
            "paths": subpaths
        }

        if self.galvo_bridge:
            self.galvo_bridge._file_path = result.get("local_path", self._last_imported_path)
            self.galvo_bridge._file_name = file_name
            self.galvo_bridge._design_width = round(bw, 2)
            self.galvo_bridge._design_height = round(bh, 2)
            self.galvo_bridge._stroke_count = len(subpaths)

        self._shapes.append(qml_shape)
        self._is_importing_file = False
        self._import_progress = 100.0
        self._import_stage = f"Loaded {file_name}"
        self.importStateChanged.emit()

        self.shapeCountChanged.emit(len(self._shapes))
        self.shapesImported.emit([qml_shape])
        self.cadStateChanged.emit()
        self._set_status(f"Imported '{file_name}' ({len(subpaths)} strokes, {bw:.1f}x{bh:.1f} mm)")

        if bw > self._field_size or bh > self._field_size:
            self.hardwareAlert.emit(
                "Design Exceeds Field Size",
                f"'{file_name}' is {bw:.1f}x{bh:.1f} mm (field is {self._field_size:.1f}x{self._field_size:.1f} mm). Scale or reposition on the canvas."
            )

    def _on_import_error(self, seq: int, err: str):
        if seq != self._import_seq:
            return
        file_name = self._import_file_name or "file"
        self._is_importing_file = False
        self._import_progress = 0.0
        self._import_stage = "Failed"
        self.importStateChanged.emit()
        msg = f"Failed to load '{file_name}': {err}"
        self._set_status(msg)
        self.hardwareAlert.emit("Import Failed", msg)


    @Slot()
    def reimportLastFile(self):
        """Re-parses the most recently imported CAD file with updated galvo_config."""
        if hasattr(self, '_last_imported_path') and self._last_imported_path and os.path.exists(self._last_imported_path):
            self.importFile(self._last_imported_path)

    # ---------------- Legacy Adapter Fallback ---------------- #

    @Slot()
    def openCadEditor(self):
        """Optional fallback to launch the separate QWidget window if desired."""
        from ui.cad_canvas import CadCanvasWidget
        if self.cad_widget is None:
            self.cad_widget = CadCanvasWidget(main_window=self._adapter)
            self.cad_widget.setWindowTitle("Galvo Studio - 2D CAD Canvas & Hatching Editor")
            self.cad_widget.resize(1150, 750)
        self.cad_widget.show()
        self.cad_widget.raise_()
        self.cad_widget.activateWindow()

    def _set_status(self, msg: str):
        self._status_message = str(msg)
        self.statusMessageChanged.emit(self._status_message)
        print(f"[CadBridge] {msg}")
