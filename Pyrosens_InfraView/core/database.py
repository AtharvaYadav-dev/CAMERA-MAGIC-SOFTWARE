"""SQLite persistence layer compatible with InfraView's AOIVData.db."""

import json
import os
import sqlite3
import threading
from datetime import datetime
from typing import Any, Dict, List, Optional


class DatabaseManager:
    """Thread-safe SQLite repository for cameras, ROIs, alarms, settings, and workspaces."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._lock = threading.RLock()
        self._mem_uri: Optional[str] = None
        self._mem_anchor: Optional[sqlite3.Connection] = None
        if db_path == ":memory:":
            self._mem_uri = f"file:aoiv_mem_{id(self)}?mode=memory&cache=shared"
            self._mem_anchor = sqlite3.connect(self._mem_uri, uri=True, check_same_thread=False)
        else:
            parent_dir = os.path.dirname(os.path.abspath(db_path))
            if parent_dir:
                os.makedirs(parent_dir, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        if self._mem_uri is not None:
            con = sqlite3.connect(self._mem_uri, uri=True, check_same_thread=False, timeout=10.0)
        else:
            con = sqlite3.connect(self.db_path, check_same_thread=False, timeout=10.0)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA busy_timeout=5000")
        if self._mem_uri is None:
            try:
                con.execute("PRAGMA journal_mode=WAL")
            except Exception:
                pass
        return con

    def _ensure_schema(self) -> None:
        with self._lock:
            con = self._connect()
            try:
                cur = con.cursor()
                # Extra helper tables for Alarm Log, Delta/RoC Alarms, and Workspaces
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_ALARM_LOG (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        Timestamp TEXT,
                        CameraID INTEGER,
                        CameraName TEXT,
                        ROIID INTEGER,
                        ROIName TEXT,
                        RuleType TEXT,
                        Condition TEXT,
                        MeasuredTemp REAL,
                        ThresholdTemp REAL,
                        Severity TEXT,
                        Acknowledged INTEGER DEFAULT 0
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_ALARM_RULES (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        CameraID INTEGER,
                        ROIID INTEGER,
                        ROIName TEXT,
                        RuleKind TEXT,
                        TempSource TEXT,
                        Threshold REAL,
                        CriticalThreshold REAL,
                        RefCameraID INTEGER DEFAULT 0,
                        RefROIID INTEGER DEFAULT 0,
                        IntervalSec INTEGER DEFAULT 60,
                        DefermentSec INTEGER DEFAULT 0,
                        AudioMode TEXT DEFAULT 'Once',
                        CaptureSnapshot INTEGER DEFAULT 0,
                        RecordVideo INTEGER DEFAULT 0,
                        VisualAlert INTEGER DEFAULT 1,
                        EmailAlert INTEGER DEFAULT 0,
                        SmsAlert INTEGER DEFAULT 0,
                        IsActive INTEGER DEFAULT 1
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_ISOTHERM_CONFIG (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        CameraID INTEGER,
                        Condition INTEGER,
                        Temp1 REAL,
                        Temp2 REAL,
                        ColorHex TEXT,
                        IsEnabled INTEGER DEFAULT 1
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_GLOBAL_EXT (
                        Key TEXT PRIMARY KEY,
                        Value TEXT
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_CAMERA_CONFIGURED (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        CameraIP TEXT,
                        CameraSerialNumber TEXT,
                        CameraModel TEXT,
                        CameraType INTEGER DEFAULT 4,
                        LastStatus INTEGER DEFAULT 0,
                        AddedAt TEXT,
                        SystemIP TEXT,
                        SystemMAC TEXT
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_CAMERA_CONFIGURED_SETTINGS (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        CameraID INTEGER,
                        CameraName TEXT DEFAULT 'Camera1',
                        SelectedTempRange INTEGER DEFAULT 0,
                        Emissivity REAL DEFAULT 1.0,
                        SelectedTempUnit INTEGER DEFAULT 1,
                        NUCEnabled INTEGER DEFAULT 1,
                        NUCInterval INTEGER DEFAULT 10,
                        SelectedPalette INTEGER DEFAULT 0,
                        InvertPallete INTEGER DEFAULT 0,
                        AutoAdjust INTEGER DEFAULT 1,
                        SpanMin REAL DEFAULT 0.0,
                        SpanMax REAL DEFAULT 150.0,
                        ImageFlip INTEGER DEFAULT 0,
                        ImageMirror TEXT DEFAULT '0',
                        CameraFPS INTEGER DEFAULT 30,
                        RecordFrame INTEGER DEFAULT 1,
                        ShowStatus INTEGER DEFAULT 1,
                        ShowMinTemp INTEGER DEFAULT 1,
                        ShowMaxTemp INTEGER DEFAULT 1,
                        ShowVTemp INTEGER DEFAULT 1,
                        ShowFPS INTEGER DEFAULT 1,
                        ShowOpticalFocus INTEGER DEFAULT 1,
                        ShowDigitalZoom INTEGER DEFAULT 1,
                        ShowFitToDisplay INTEGER DEFAULT 1,
                        ShowMirror INTEGER DEFAULT 1,
                        ShowFlip INTEGER DEFAULT 1,
                        ShowInvertPalette INTEGER DEFAULT 1,
                        ShowIsotherm INTEGER DEFAULT 1,
                        ShowColorPalette INTEGER DEFAULT 1,
                        ShowTempUnit INTEGER DEFAULT 1,
                        ShowThermalScale INTEGER DEFAULT 1
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_CAMERA_GLOBAL_SETTINGS (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        ROIFontSize INTEGER DEFAULT 11,
                        SelectedPalette INTEGER DEFAULT 0,
                        InvertPalette INTEGER DEFAULT 0,
                        TemperatureUnit INTEGER DEFAULT 1,
                        Emissivity REAL DEFAULT 1.0,
                        DisplayThermalScale INTEGER DEFAULT 1,
                        NUCInterval INTEGER DEFAULT 10
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_ROI_List (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        CameraID INTEGER,
                        TYPE INTEGER DEFAULT 1,
                        NAME TEXT,
                        UserDefinedName TEXT,
                        Description TEXT DEFAULT '',
                        IsCompute INTEGER DEFAULT 1,
                        IsAlarm INTEGER DEFAULT 0,
                        IsRecordingEnabled INTEGER DEFAULT 0,
                        StartX INTEGER DEFAULT 0,
                        StartY INTEGER DEFAULT 0,
                        EndX INTEGER DEFAULT 0,
                        EndY INTEGER DEFAULT 0,
                        Width INTEGER DEFAULT 0,
                        Height INTEGER DEFAULT 0,
                        Emissivity REAL DEFAULT 1.0,
                        ComputeEmissivity INTEGER DEFAULT 0,
                        Transitivity REAL DEFAULT 1.0,
                        ComputeTransitivity INTEGER DEFAULT 0,
                        IsActive INTEGER DEFAULT 1,
                        AddedBy INTEGER DEFAULT 1,
                        CreatedAt TEXT,
                        DeactivedAt TEXT,
                        TOTALINDEXES INTEGER DEFAULT 0,
                        PolyVertices TEXT DEFAULT '0;0'
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_ROI_Property (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        ROIListID INTEGER,
                        Emissivity REAL DEFAULT 1.0,
                        Distance REAL DEFAULT 1.0,
                        DisplayMin INTEGER DEFAULT 1,
                        DisplayAvg INTEGER DEFAULT 1,
                        DisplayMax INTEGER DEFAULT 1,
                        DisplayHotCold INTEGER DEFAULT 1,
                        IsHidden INTEGER DEFAULT 0,
                        HideName INTEGER DEFAULT 0,
                        BoundaryColor TEXT DEFAULT '#00E5FF',
                        LabelColor TEXT DEFAULT '#FFFFFF',
                        AlarmColor TEXT DEFAULT '#EF4444',
                        ChartColor TEXT DEFAULT '#00E5FF',
                        ChartSource TEXT DEFAULT '2',
                        OPC_TAG TEXT DEFAULT 'NONE',
                        IsActive INTEGER DEFAULT 1,
                        CreatedAt TEXT
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_VISUAL_CAMERA (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        CAMID INTEGER DEFAULT 1,
                        IP TEXT,
                        URL TEXT,
                        USERNAME TEXT DEFAULT 'admin',
                        PASSWORD TEXT DEFAULT 'admin',
                        RESOLUTIONX INTEGER DEFAULT 1280,
                        RESOLUTIONY INTEGER DEFAULT 720,
                        AddedAt TEXT,
                        IsActive INTEGER DEFAULT 1,
                        SystemIP TEXT DEFAULT ''
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_User_Master (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        TYPEID INTEGER UNIQUE,
                        NAME TEXT
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_User_Data (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        USER_TYPE INTEGER DEFAULT 1,
                        NAME TEXT,
                        PASSWORD TEXT,
                        EMAIL TEXT DEFAULT '',
                        COMPANY TEXT DEFAULT 'ThermCam',
                        IsActive INTEGER DEFAULT 1,
                        CREATED_DATE TEXT
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_Software_Features_Data (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        NAME TEXT,
                        DESCRIPTION TEXT,
                        ACTIVE INTEGER DEFAULT 1,
                        ISACTIVE INTEGER DEFAULT 1
                    )
                    """
                )
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS AO_CAMERA_OPC_SETTINGS (
                        ID INTEGER PRIMARY KEY AUTOINCREMENT,
                        CAM_ID INTEGER,
                        OPC_TAG_ID INTEGER DEFAULT 1,
                        OPC_TAG TEXT
                    )
                    """
                )
                if cur.execute("SELECT COUNT(*) FROM AO_User_Master").fetchone()[0] == 0:
                    cur.executemany(
                        "INSERT INTO AO_User_Master (TYPEID, NAME) VALUES (?, ?)",
                        [(1, "Admin"), (2, "Operator"), (3, "Viewer")],
                    )
                if cur.execute("SELECT COUNT(*) FROM AO_User_Data WHERE IsActive=1").fetchone()[0] == 0:
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    cur.executemany(
                        "INSERT INTO AO_User_Data (USER_TYPE, NAME, PASSWORD, EMAIL, COMPANY, IsActive, CREATED_DATE) VALUES (?, ?, ?, ?, ?, 1, ?)",
                        [
                            (1, "admin", "admin", "admin@thermcam.local", "ThermCam", now),
                            (2, "demo", "demo", "demo@thermcam.local", "ThermCam", now),
                        ],
                    )
                if cur.execute("SELECT COUNT(*) FROM AO_Software_Features_Data WHERE ISACTIVE=1").fetchone()[0] == 0:
                    cur.executemany(
                        "INSERT INTO AO_Software_Features_Data (NAME, DESCRIPTION, ACTIVE, ISACTIVE) VALUES (?, ?, ?, ?)",
                        [
                            ("Live Thermal Acquisition", "Stream & Radiometric Processing", 1, 1),
                            ("ROI & Isotherm Analytics", "Spot/Line/Area/Polygon ROIs", 1, 1),
                            ("Alarm & Relay Automation", "Thresholds, Audio & Digital Out", 1, 1),
                            ("Playback & Export", "AOT/AORAW/CSV/HTML Inspection", 1, 1),
                        ],
                    )
                if cur.execute("SELECT COUNT(*) FROM AO_CAMERA_GLOBAL_SETTINGS").fetchone()[0] == 0:
                    cur.execute(
                        "INSERT INTO AO_CAMERA_GLOBAL_SETTINGS (ROIFontSize, SelectedPalette, InvertPalette, TemperatureUnit, Emissivity, DisplayThermalScale, NUCInterval) VALUES (11, 0, 0, 1, 1.0, 1, 10)"
                    )
                con.commit()
            finally:
                con.close()

    # ---------- Cameras ----------
    def get_configured_cameras(self) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    "SELECT * FROM AO_CAMERA_CONFIGURED ORDER BY ID ASC"
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()

    def upsert_configured_camera(
        self,
        ip: str,
        serial: str,
        model: str,
        cam_type: int,
        system_ip: str = "",
        system_mac: str = "",
        status: int = 1,
    ) -> int:
        with self._lock:
            con = self._connect()
            try:
                row = None
                if serial:
                    row = con.execute(
                        "SELECT ID FROM AO_CAMERA_CONFIGURED WHERE CameraSerialNumber = ?", (serial,)
                    ).fetchone()
                if not row:
                    row = con.execute(
                        "SELECT ID FROM AO_CAMERA_CONFIGURED WHERE CameraIP = ?", (ip,)
                    ).fetchone()
                now = datetime.now().strftime("%d-%m-%Y %H:%M:%S")
                if row:
                    cam_id = int(row["ID"])
                    con.execute(
                        """UPDATE AO_CAMERA_CONFIGURED
                           SET CameraIP=?, CameraSerialNumber=?, CameraModel=?, CameraType=?, LastStatus=?, SystemIP=?, SystemMAC=?
                           WHERE ID=?""",
                        (ip, serial, model, cam_type, status, system_ip, system_mac, cam_id),
                    )
                else:
                    cur = con.execute(
                        """INSERT INTO AO_CAMERA_CONFIGURED
                           (CameraIP, CameraSerialNumber, CameraModel, CameraType, LastStatus, AddedAt, SystemIP, SystemMAC)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (ip, serial, model, cam_type, status, now, system_ip, system_mac),
                    )
                    cam_id = int(cur.lastrowid)
                con.commit()
                return cam_id
            finally:
                con.close()

    def set_camera_status(self, cam_id: int, status: int) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute("UPDATE AO_CAMERA_CONFIGURED SET LastStatus=? WHERE ID=?", (int(status), int(cam_id)))
                con.commit()
            finally:
                con.close()

    @staticmethod
    def _default_camera_settings(cam_id: int) -> Dict[str, Any]:
        return {
            "CameraID": cam_id,
            "CameraName": f"Camera{cam_id}",
            "SelectedTempRange": 0,
            "Emissivity": 1.0,
            "SelectedTempUnit": 1,
            "NUCEnabled": 1,
            "NUCInterval": 10,
            "SelectedPalette": 0,
            "InvertPallete": 0,
            "AutoAdjust": 1,
            "SpanMin": 0.0,
            "SpanMax": 150.0,
            "ImageFlip": 0,
            "ImageMirror": "0",
            "CameraFPS": 30,
            "RecordFrame": 1,
            "ShowStatus": 1,
            "ShowMinTemp": 1,
            "ShowMaxTemp": 1,
            "ShowVTemp": 1,
            "ShowFPS": 1,
            "ShowOpticalFocus": 1,
            "ShowDigitalZoom": 1,
            "ShowFitToDisplay": 1,
            "ShowMirror": 1,
            "ShowFlip": 1,
            "ShowInvertPalette": 1,
            "ShowIsotherm": 1,
            "ShowColorPalette": 1,
            "ShowTempUnit": 1,
            "ShowThermalScale": 1,
        }

    def get_camera_settings(self, cam_id: int) -> Dict[str, Any]:
        defaults = self._default_camera_settings(cam_id)
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    "SELECT * FROM AO_CAMERA_CONFIGURED_SETTINGS WHERE CameraID = ?",
                    (cam_id,),
                ).fetchone()
                if not row:
                    return defaults
                merged = dict(defaults)
                for k, v in dict(row).items():
                    if v is not None:
                        merged[k] = v
                try:
                    pal = int(merged.get("SelectedPalette", 0))
                except (TypeError, ValueError):
                    pal = 0
                merged["SelectedPalette"] = max(0, pal)
                mir_raw = str(merged.get("ImageMirror", "0")).strip().lower()
                merged["ImageMirror"] = "1" if mir_raw in ("1", "true", "yes") else "0"
                return merged
            finally:
                con.close()

    def save_camera_settings(self, cam_id: int, settings: Dict[str, Any]) -> None:
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    "SELECT * FROM AO_CAMERA_CONFIGURED_SETTINGS WHERE CameraID = ?",
                    (cam_id,),
                ).fetchone()
                defaults = self._default_camera_settings(cam_id)
                if row:
                    for k, v in dict(row).items():
                        if v is not None:
                            defaults[k] = v
                cols = [
                    "CameraName", "SelectedTempRange", "Emissivity", "SelectedTempUnit",
                    "NUCEnabled", "NUCInterval", "SelectedPalette", "InvertPallete",
                    "AutoAdjust", "SpanMin", "SpanMax", "ImageFlip", "ImageMirror",
                    "CameraFPS", "RecordFrame", "ShowStatus", "ShowMinTemp", "ShowMaxTemp",
                    "ShowVTemp", "ShowFPS", "ShowOpticalFocus", "ShowDigitalZoom",
                    "ShowFitToDisplay", "ShowMirror", "ShowFlip", "ShowInvertPalette",
                    "ShowIsotherm", "ShowColorPalette", "ShowTempUnit", "ShowThermalScale",
                ]
                vals = []
                for c in cols:
                    v = settings.get(c, defaults.get(c))
                    if c == "SelectedPalette":
                        try:
                            v = max(0, int(v))
                        except (TypeError, ValueError):
                            v = 0
                    vals.append(v)
                if row:
                    assigns = ", ".join(f"{c}=?" for c in cols)
                    con.execute(
                        f"UPDATE AO_CAMERA_CONFIGURED_SETTINGS SET {assigns} WHERE CameraID=?",
                        vals + [cam_id],
                    )
                else:
                    placeholders = ", ".join(["?"] * (len(cols) + 1))
                    con.execute(
                        f"INSERT INTO AO_CAMERA_CONFIGURED_SETTINGS (CameraID, {', '.join(cols)}) VALUES ({placeholders})",
                        [cam_id] + vals,
                    )
                con.commit()
            finally:
                con.close()

    def get_global_camera_settings(self) -> Dict[str, Any]:
        defaults = {
            "ROIFontSize": 11,
            "SelectedPalette": 0,
            "InvertPalette": 0,
            "TemperatureUnit": 1,
            "Emissivity": 1.0,
            "DisplayThermalScale": 1,
            "NUCInterval": 10,
        }
        with self._lock:
            con = self._connect()
            try:
                row = con.execute("SELECT * FROM AO_CAMERA_GLOBAL_SETTINGS ORDER BY ID ASC LIMIT 1").fetchone()
                if not row:
                    return defaults
                for k, v in dict(row).items():
                    if k in defaults and v is not None:
                        defaults[k] = v
                return defaults
            finally:
                con.close()

    def save_global_camera_settings(self, cfg: Dict[str, Any]) -> None:
        with self._lock:
            con = self._connect()
            try:
                row = con.execute("SELECT ID FROM AO_CAMERA_GLOBAL_SETTINGS ORDER BY ID ASC LIMIT 1").fetchone()
                vals = (
                    max(8, min(28, int(cfg.get("ROIFontSize", 11)))),
                    max(0, int(cfg.get("SelectedPalette", 0))),
                    int(bool(cfg.get("InvertPalette", 0))),
                    int(cfg.get("TemperatureUnit", 1)),
                    float(cfg.get("Emissivity", 1.0)),
                    int(bool(cfg.get("DisplayThermalScale", 1))),
                    max(1, int(cfg.get("NUCInterval", 10))),
                )
                if row:
                    con.execute(
                        """UPDATE AO_CAMERA_GLOBAL_SETTINGS
                           SET ROIFontSize=?, SelectedPalette=?, InvertPalette=?, TemperatureUnit=?,
                               Emissivity=?, DisplayThermalScale=?, NUCInterval=?
                           WHERE ID=?""",
                        vals + (int(row["ID"]),),
                    )
                else:
                    con.execute(
                        """INSERT INTO AO_CAMERA_GLOBAL_SETTINGS
                           (ROIFontSize, SelectedPalette, InvertPalette, TemperatureUnit, Emissivity, DisplayThermalScale, NUCInterval)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        vals,
                    )
                con.commit()
            finally:
                con.close()

    # ---------- ROIs ----------
    def get_rois(self, cam_id: Optional[int] = None) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                sql = """
                    SELECT rl.ID as roiID, rl.CameraID as cameraID, rl.TYPE as roiType,
                           rl.NAME as roiName, rl.UserDefinedName as defineName,
                           rl.StartX as startX, rl.StartY as startY, rl.EndX as endX, rl.EndY as endY,
                           rl.Width as width, rl.Height as height, rl.PolyVertices as polyVertices,
                           rp.Emissivity as emissivity, rp.Distance as distance,
                           rp.DisplayMin as displayMin, rp.DisplayAvg as displayAvg,
                           rp.DisplayMax as displayMax, rp.DisplayHotCold as displayHotCold,
                           rp.IsHidden as isHidden, rp.HideName as hideName,
                           rp.BoundaryColor as boundaryColor, rp.LabelColor as labelColor,
                           rp.AlarmColor as alarmColor, rp.ChartColor as chartColor,
                           rp.ChartSource as chartSource
                    FROM AO_ROI_List rl
                    LEFT JOIN AO_ROI_Property rp ON rp.ROIListID = rl.ID
                    WHERE rl.IsActive = 1
                """
                params: tuple = ()
                if cam_id is not None:
                    sql += " AND rl.CameraID = ?"
                    params = (cam_id,)
                sql += " ORDER BY rl.ID ASC"
                rows = con.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()

    def create_roi(
        self,
        cam_id: int,
        roi_type: int,
        name: str,
        start_x: int,
        start_y: int,
        end_x: int,
        end_y: int,
        poly_vertices: str = "0;0",
        boundary_color: str = "#00E5FF",
        chart_color: str = "#00E5FF",
    ) -> int:
        with self._lock:
            con = self._connect()
            try:
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                w = abs(end_x - start_x)
                h = abs(end_y - start_y)
                cur = con.execute(
                    """INSERT INTO AO_ROI_List
                       (CameraID, TYPE, NAME, UserDefinedName, Description, IsCompute, IsAlarm,
                        IsRecordingEnabled, StartX, StartY, EndX, EndY, Width, Height,
                        Emissivity, ComputeEmissivity, Transitivity, ComputeTransitivity,
                        IsActive, AddedBy, CreatedAt, TOTALINDEXES, PolyVertices)
                       VALUES (?, ?, ?, ?, '', 1, 0, 0, ?, ?, ?, ?, ?, ?, 1.0, 0, 1.0, 0, 1, 1, ?, 0, ?)""",
                    (cam_id, roi_type, name, name, start_x, start_y, end_x, end_y, w, h, now, poly_vertices),
                )
                roi_id = int(cur.lastrowid)
                con.execute(
                    """INSERT INTO AO_ROI_Property
                       (ROIListID, Emissivity, Distance, DisplayMin, DisplayAvg, DisplayMax,
                        DisplayHotCold, IsHidden, HideName, BoundaryColor, LabelColor,
                        AlarmColor, ChartColor, ChartSource, OPC_TAG, IsActive, CreatedAt)
                       VALUES (?, 1.0, 1.0, 1, 1, 1, 1, 0, 0, ?, '#FFFFFF', '#EF4444', ?, '2', 'NONE', 1, ?)""",
                    (roi_id, boundary_color, chart_color, now),
                )
                con.commit()
                return roi_id
            finally:
                con.close()

    def update_roi_coords(
        self, roi_id: int, start_x: int, start_y: int, end_x: int, end_y: int, poly_vertices: Optional[str] = None
    ) -> None:
        with self._lock:
            con = self._connect()
            try:
                w = abs(end_x - start_x)
                h = abs(end_y - start_y)
                if poly_vertices is not None:
                    con.execute(
                        "UPDATE AO_ROI_List SET StartX=?, StartY=?, EndX=?, EndY=?, Width=?, Height=?, PolyVertices=? WHERE ID=?",
                        (start_x, start_y, end_x, end_y, w, h, poly_vertices, roi_id),
                    )
                else:
                    con.execute(
                        "UPDATE AO_ROI_List SET StartX=?, StartY=?, EndX=?, EndY=?, Width=?, Height=? WHERE ID=?",
                        (start_x, start_y, end_x, end_y, w, h, roi_id),
                    )
                con.commit()
            finally:
                con.close()

    def update_roi_properties(self, roi_id: int, props: Dict[str, Any]) -> None:
        with self._lock:
            con = self._connect()
            try:
                if "defineName" in props:
                    con.execute(
                        "UPDATE AO_ROI_List SET UserDefinedName=? WHERE ID=?",
                        (props["defineName"], roi_id),
                    )
                if "emissivity" in props:
                    con.execute(
                        "UPDATE AO_ROI_List SET Emissivity=? WHERE ID=?",
                        (float(props["emissivity"]), roi_id),
                    )
                cur = con.execute(
                    """UPDATE AO_ROI_Property
                       SET Emissivity=?, Distance=?, DisplayMin=?, DisplayAvg=?, DisplayMax=?,
                           DisplayHotCold=?, IsHidden=?, HideName=?, BoundaryColor=?,
                           LabelColor=?, AlarmColor=?, ChartColor=?, ChartSource=?
                       WHERE ROIListID=?""",
                    (
                        float(props.get("emissivity", 1.0)),
                        float(props.get("distance", 1.0)),
                        int(props.get("displayMin", 1)),
                        int(props.get("displayAvg", 1)),
                        int(props.get("displayMax", 1)),
                        int(props.get("displayHotCold", 1)),
                        int(props.get("isHidden", 0)),
                        int(props.get("hideName", 0)),
                        str(props.get("boundaryColor", "#00E5FF")),
                        str(props.get("labelColor", "#FFFFFF")),
                        str(props.get("alarmColor", "#EF4444")),
                        str(props.get("chartColor", "#00E5FF")),
                        str(props.get("chartSource", "2")),
                        roi_id,
                    ),
                )
                if cur.rowcount == 0:
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    con.execute(
                        """INSERT INTO AO_ROI_Property
                           (ROIListID, Emissivity, Distance, DisplayMin, DisplayAvg, DisplayMax,
                            DisplayHotCold, IsHidden, HideName, BoundaryColor, LabelColor,
                            AlarmColor, ChartColor, ChartSource, OPC_TAG, IsActive, CreatedAt)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NONE', 1, ?)""",
                        (
                            roi_id,
                            float(props.get("emissivity", 1.0)),
                            float(props.get("distance", 1.0)),
                            int(props.get("displayMin", 1)),
                            int(props.get("displayAvg", 1)),
                            int(props.get("displayMax", 1)),
                            int(props.get("displayHotCold", 1)),
                            int(props.get("isHidden", 0)),
                            int(props.get("hideName", 0)),
                            str(props.get("boundaryColor", "#00E5FF")),
                            str(props.get("labelColor", "#FFFFFF")),
                            str(props.get("alarmColor", "#EF4444")),
                            str(props.get("chartColor", "#00E5FF")),
                            str(props.get("chartSource", "2")),
                            now,
                        ),
                    )
                con.commit()
            finally:
                con.close()

    def delete_roi(self, roi_id: int) -> None:
        with self._lock:
            con = self._connect()
            try:
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                con.execute(
                    "UPDATE AO_ROI_List SET IsActive=0, DeactivedAt=? WHERE ID=?",
                    (now, roi_id),
                )
                con.commit()
            finally:
                con.close()

    # ---------- Alarms ----------
    def get_alarm_rules(self) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    "SELECT * FROM AO_ALARM_RULES WHERE IsActive=1 ORDER BY ID DESC"
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()

    def add_alarm_rule(self, rule: Dict[str, Any]) -> int:
        with self._lock:
            con = self._connect()
            try:
                cur = con.execute(
                    """INSERT INTO AO_ALARM_RULES
                       (CameraID, ROIID, ROIName, RuleKind, TempSource, Threshold, CriticalThreshold,
                        RefCameraID, RefROIID, IntervalSec, DefermentSec, AudioMode,
                        CaptureSnapshot, RecordVideo, VisualAlert, EmailAlert, SmsAlert, IsActive)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
                    (
                        int(rule.get("cameraId", 1)),
                        int(rule.get("roiId", 0)),
                        str(rule.get("roiName", "Frame")),
                        str(rule.get("ruleKind", "Above")),
                        str(rule.get("tempSource", "Max")),
                        float(rule.get("threshold", 100.0)),
                        float(rule.get("criticalThreshold", 150.0)),
                        int(rule.get("refCameraId", 0)),
                        int(rule.get("refRoiId", 0)),
                        int(rule.get("intervalSec", 60)),
                        int(rule.get("defermentSec", 0)),
                        str(rule.get("audioMode", "Once")),
                        int(bool(rule.get("captureSnapshot", False))),
                        int(bool(rule.get("recordVideo", False))),
                        int(bool(rule.get("visualAlert", True))),
                        int(bool(rule.get("emailAlert", False))),
                        int(bool(rule.get("smsAlert", False))),
                    ),
                )
                con.commit()
                return int(cur.lastrowid)
            finally:
                con.close()

    def delete_alarm_rule(self, rule_id: int) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute("UPDATE AO_ALARM_RULES SET IsActive=0 WHERE ID=?", (rule_id,))
                con.commit()
            finally:
                con.close()

    def log_alarm_event(self, event: Dict[str, Any]) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute(
                    """INSERT INTO AO_ALARM_LOG
                       (Timestamp, CameraID, CameraName, ROIID, ROIName, RuleType, Condition,
                        MeasuredTemp, ThresholdTemp, Severity, Acknowledged)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                    (
                        event.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                        int(event.get("cameraId", 1)),
                        str(event.get("cameraName", "Camera1")),
                        int(event.get("roiId", 0)),
                        str(event.get("roiName", "Frame")),
                        str(event.get("ruleType", "Above")),
                        str(event.get("condition", "")),
                        float(event.get("measuredTemp", 0.0)),
                        float(event.get("thresholdTemp", 0.0)),
                        str(event.get("severity", "Warning")),
                    ),
                )
                con.commit()
            finally:
                con.close()

    def get_alarm_logs(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    "SELECT * FROM AO_ALARM_LOG ORDER BY ID DESC LIMIT ?", (limit,)
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()

    def clear_alarm_logs(self) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute("DELETE FROM AO_ALARM_LOG")
                con.commit()
            finally:
                con.close()

    def acknowledge_alarm_logs(self, log_id: int = -1) -> None:
        with self._lock:
            con = self._connect()
            try:
                if int(log_id) > 0:
                    con.execute("UPDATE AO_ALARM_LOG SET Acknowledged=1 WHERE ID=?", (int(log_id),))
                else:
                    con.execute("UPDATE AO_ALARM_LOG SET Acknowledged=1")
                con.commit()
            finally:
                con.close()

    # ---------- Global Key-Value Settings ----------
    def get_global_config(self) -> Dict[str, Any]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute("SELECT Key, Value FROM AO_GLOBAL_EXT").fetchall()
                cfg = {r["Key"]: r["Value"] for r in rows}
                return cfg
            finally:
                con.close()

    def set_global_config(self, data: Dict[str, Any]) -> None:
        with self._lock:
            con = self._connect()
            try:
                for k, v in data.items():
                    val = json.dumps(v) if isinstance(v, (dict, list)) else str(v)
                    con.execute(
                        "INSERT INTO AO_GLOBAL_EXT (Key, Value) VALUES (?, ?) "
                        "ON CONFLICT(Key) DO UPDATE SET Value=excluded.Value",
                        (str(k), val),
                    )
                con.commit()
            finally:
                con.close()

    # ---------- Isotherms ----------
    def get_isotherms(self, cam_id: int) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    "SELECT * FROM AO_ISOTHERM_CONFIG WHERE CameraID=? ORDER BY ID ASC",
                    (cam_id,),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()

    def save_isotherms(self, cam_id: int, items: List[Dict[str, Any]]) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute("DELETE FROM AO_ISOTHERM_CONFIG WHERE CameraID=?", (cam_id,))
                for it in items:
                    con.execute(
                        """INSERT INTO AO_ISOTHERM_CONFIG (CameraID, Condition, Temp1, Temp2, ColorHex, IsEnabled)
                           VALUES (?, ?, ?, ?, ?, ?)""",
                        (
                            cam_id,
                            int(it.get("condition", 0)),
                            float(it.get("temp1_c", 0.0)),
                            float(it.get("temp2_c", 100.0)),
                            str(it.get("colorHex", "#00E5FF")),
                            int(bool(it.get("enabled", True))),
                        ),
                    )
                con.commit()
            finally:
                con.close()

    # ---------- Visual Cameras & Users ----------
    def get_visual_cameras(self) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    "SELECT * FROM AO_VISUAL_CAMERA WHERE IsActive=1 ORDER BY ID ASC"
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()

    def add_visual_camera(
        self, ip: str, url: str, username: str, password: str, res_x: int = 1280, res_y: int = 720, cam_id: int = 1
    ) -> int:
        with self._lock:
            con = self._connect()
            try:
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                cur = con.execute(
                    """INSERT INTO AO_VISUAL_CAMERA
                       (CAMID, IP, URL, USERNAME, PASSWORD, RESOLUTIONX, RESOLUTIONY, AddedAt, IsActive, SystemIP)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, '')""",
                    (int(cam_id), ip, url, username, password, res_x, res_y, now),
                )
                con.commit()
                return int(cur.lastrowid)
            finally:
                con.close()

    def delete_visual_camera(self, vc_id: int) -> None:
        with self._lock:
            con = self._connect()
            try:
                con.execute("UPDATE AO_VISUAL_CAMERA SET IsActive=0 WHERE ID=?", (vc_id,))
                con.commit()
            finally:
                con.close()

    def authenticate_user(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                row = con.execute(
                    """SELECT u.*, m.NAME as RoleName
                       FROM AO_User_Data u
                       LEFT JOIN AO_User_Master m ON m.TYPEID = u.USER_TYPE
                       WHERE LOWER(u.NAME)=LOWER(?) AND u.PASSWORD=? AND u.IsActive=1""",
                    (username, password),
                ).fetchone()
                return dict(row) if row else None
            finally:
                con.close()

    def get_users(self) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    """SELECT u.ID, u.USER_TYPE, u.NAME, u.EMAIL, u.COMPANY, u.IsActive,
                              COALESCE(m.NAME, 'User') as RoleName
                       FROM AO_User_Data u
                       LEFT JOIN AO_User_Master m ON m.TYPEID = u.USER_TYPE
                       WHERE u.IsActive=1 ORDER BY u.ID ASC"""
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()

    def add_user(self, name: str, password: str, user_type: int, email: str = "") -> int:
        clean_name = name.strip()
        if not clean_name:
            return -1
        with self._lock:
            con = self._connect()
            try:
                dup = con.execute(
                    "SELECT ID FROM AO_User_Data WHERE LOWER(NAME)=LOWER(?) AND IsActive=1", (clean_name,)
                ).fetchone()
                if dup:
                    return -1
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                cur = con.execute(
                    """INSERT INTO AO_User_Data (USER_TYPE, NAME, PASSWORD, EMAIL, IsActive, CREATED_DATE)
                       VALUES (?, ?, ?, ?, 1, ?)""",
                    (int(user_type), clean_name, password, email, now),
                )
                con.commit()
                return int(cur.lastrowid)
            finally:
                con.close()

    def get_software_features(self) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    "SELECT ID, NAME, DESCRIPTION, ACTIVE FROM AO_Software_Features_Data WHERE ISACTIVE=1 ORDER BY ID ASC"
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()

    def get_camera_opc_tags(self, cam_id: int) -> List[Dict[str, Any]]:
        with self._lock:
            con = self._connect()
            try:
                rows = con.execute(
                    "SELECT ID, CAM_ID, OPC_TAG_ID, OPC_TAG FROM AO_CAMERA_OPC_SETTINGS WHERE CAM_ID=? ORDER BY ID ASC",
                    (cam_id,),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                con.close()
