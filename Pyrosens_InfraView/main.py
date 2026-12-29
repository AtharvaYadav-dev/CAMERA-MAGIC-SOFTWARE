"""Pyrosens InfraView Studio (PySide6 + QML Edition) — Entry Point."""

import os
import sys

_app_dir = os.path.dirname(os.path.abspath(__file__))
if os.getcwd() != _app_dir:
    try:
        os.chdir(_app_dir)
    except Exception:
        pass
if _app_dir not in sys.path:
    sys.path.insert(0, _app_dir)

from PySide6.QtCore import Qt, QObject, Slot, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QSplashScreen

from bridges.camera_bridge import CameraBridge
from bridges.device_bridge import DeviceBridge, PlaybackBridge
from bridges.notification_bridge import NotificationBridge
from bridges.video_items import (
    ChartPlotItem,
    HistogramPlotItem,
    LineProfilePlotItem,
    Thermal3DPlotItem,
    ThermalScaleBarItem,
    ThermalVideoItem,
    VisualVideoItem,
)
from core.database import DatabaseManager


DEFAULT_SDK_DIR = r"d:\Atharva\CAMERA MAGIC SOFTWARE\Pyrosens Technologies India Pvt. Ltd\InfraView"


class ThemeManager(QObject):
    """Syncs Windows DWM titlebar dark/light attributes with the QML theme."""

    def __init__(self, win=None, parent=None):
        super().__init__(parent)
        self.win = win

    def setWindow(self, win):
        self.win = win

    @Slot(bool)
    def updateTheme(self, is_dark: bool):
        if sys.platform == "win32" and self.win:
            try:
                import ctypes

                hwnd = int(self.win.winId())
                dwm = ctypes.windll.dwmapi
                dark_mode = ctypes.c_int(1 if is_dark else 0)
                dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode))
                dwm.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(dark_mode), ctypes.sizeof(dark_mode))

                cap_color = ctypes.c_uint32(0x002A170F if is_dark else 0x00FFFFFF)
                dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap_color), ctypes.sizeof(cap_color))

                border_color = ctypes.c_uint32(0x004A2C1E if is_dark else 0x00EEE3DC)
                dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(border_color), ctypes.sizeof(border_color))

                txt_color = ctypes.c_uint32(0x00FFFFFF if is_dark else 0x002A170F)
                dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(txt_color), ctypes.sizeof(txt_color))
            except Exception as exc:
                print(f"[main] DWM titlebar notice: {exc}")


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    QQuickStyle.setStyle("Basic")

    app = QApplication(sys.argv)
    app.setApplicationName("Pyrosens InfraView Studio")
    app.setOrganizationName("Pyrosens")

    # Galvo-themed Splash Screen
    splash = None
    logo_path = os.path.join(_app_dir, "assets", "logo.png")
    try:
        pix = QPixmap(380, 230)
        pix.fill(QColor("#0F172A"))
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QColor("#1E2C4A"))
        p.drawRect(0, 0, 379, 229)

        if os.path.exists(logo_path):
            logo = QPixmap(logo_path).scaled(68, 68, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            p.drawPixmap(156, 22, logo)

        p.setPen(QColor("#FFFFFF"))
        p.setFont(QFont("Segoe UI", 13, QFont.Bold))
        p.drawText(0, 112, 380, 26, Qt.AlignCenter, "PYROSENS INFRAVIEW STUDIO")

        p.setPen(QColor("#94A3B8"))
        p.setFont(QFont("Segoe UI", 9))
        p.drawText(0, 140, 380, 20, Qt.AlignCenter, "Radiometric Thermal Imaging & Analysis Workstation")

        p.setPen(QColor("#00E5FF"))
        p.setFont(QFont("Segoe UI", 9, QFont.DemiBold))
        p.drawText(0, 178, 380, 20, Qt.AlignCenter, "Initializing Thermal SDK & QML Engine...")
        p.end()

        splash = QSplashScreen(pix, Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        splash.show()
        app.processEvents()
    except Exception:
        pass

    font_path = os.path.join(_app_dir, "qml", "fonts", "MaterialIcons-Regular.ttf")
    if os.path.exists(font_path):
        QFontDatabase.addApplicationFont(font_path)

    ico_path = os.path.join(_app_dir, "assets", "logo.ico")
    if os.path.exists(ico_path):
        app.setWindowIcon(QIcon(ico_path))

    # Register QML Custom Painted Items
    qmlRegisterType(ThermalVideoItem, "PyrosensVision", 1, 0, "ThermalVideoItem")
    qmlRegisterType(ThermalScaleBarItem, "PyrosensVision", 1, 0, "ThermalScaleBarItem")
    qmlRegisterType(ChartPlotItem, "PyrosensVision", 1, 0, "ChartPlotItem")
    qmlRegisterType(HistogramPlotItem, "PyrosensVision", 1, 0, "HistogramPlotItem")
    qmlRegisterType(LineProfilePlotItem, "PyrosensVision", 1, 0, "LineProfilePlotItem")
    qmlRegisterType(Thermal3DPlotItem, "PyrosensVision", 1, 0, "Thermal3DPlotItem")
    qmlRegisterType(VisualVideoItem, "PyrosensVision", 1, 0, "VisualVideoItem")

    # Initialize Core Services & Bridges
    db = DatabaseManager(os.path.join(_app_dir, "data", "AOIVData.db"))
    notifications = NotificationBridge()
    sdk_dir = DEFAULT_SDK_DIR if os.path.isdir(DEFAULT_SDK_DIR) else _app_dir

    camera_bridge = CameraBridge(_app_dir, sdk_dir, db, notifications)
    playback_bridge = PlaybackBridge(camera_bridge.palette_mgr, notifications)
    device_bridge = DeviceBridge(_app_dir, db, camera_bridge, notifications)
    theme_manager = ThemeManager()

    app_logo_url = ("file:///" + logo_path.replace("\\", "/")) if os.path.exists(logo_path) else ""

    engine = QQmlApplicationEngine()
    qml_dir = os.path.join(_app_dir, "qml")
    engine.addImportPath(qml_dir)

    ctx = engine.rootContext()
    ctx.setContextProperty("cameraBridge", camera_bridge)
    ctx.setContextProperty("playbackBridge", playback_bridge)
    ctx.setContextProperty("deviceBridge", device_bridge)
    ctx.setContextProperty("notifications", notifications)
    ctx.setContextProperty("themeManager", theme_manager)
    ctx.setContextProperty("appLogoUrl", app_logo_url)

    engine.load(os.path.join(qml_dir, "main.qml"))
    root_objs = engine.rootObjects()
    if not root_objs:
        if splash:
            splash.close()
        print("ERROR: Failed to load qml/main.qml")
        sys.exit(-1)

    win = root_objs[0]
    if splash:
        splash.close()
    theme_manager.setWindow(win)
    theme_manager.updateTheme(True)
    QTimer.singleShot(100, lambda: theme_manager.updateTheme(True))

    cleaned_up = False

    def _on_quit():
        nonlocal cleaned_up
        if cleaned_up:
            return
        cleaned_up = True
        playback_bridge.stopPlayback()
        playback_bridge.player.close()
        device_bridge.shutdown()
        camera_bridge.shutdown()

    app.aboutToQuit.connect(_on_quit)

    print("==================================================")
    print(" PYROSENS INFRAVIEW STUDIO (PySide6 QML) STARTED")
    print("==================================================")

    ret = app.exec()
    _on_quit()
    del engine
    sys.exit(ret)


if __name__ == "__main__":
    main()
