import time
from datetime import datetime
from PySide6.QtCore import QObject, Signal, Slot, Property


class NotificationBridge(QObject):
    """
    Centralized Notification & Machine Audit Engine for Galvo Studio.
    Maintains a reactive, bounded queue of system, job, galvo, motion,
    and security events with read/unread tracking and actionable view routing.
    """
    notificationsChanged = Signal()
    unreadCountChanged = Signal()
    notificationAdded = Signal(dict)
    requestNavigate = Signal(str)

    MAX_HISTORY = 80

    def __init__(self, galvo_bridge=None, cad_bridge=None, jog_bridge=None,
                 serial_bridge=None, settings_bridge=None, parent=None):
        super().__init__(parent)
        self._galvo = galvo_bridge
        self._cad = cad_bridge
        self._jog = jog_bridge
        self._serial = serial_bridge
        self._settings = settings_bridge

        self._notifications = []
        self._id_counter = 1

        # Register listeners to automatic machine signals
        self._bind_signals()

        # Seed welcome & initial system notifications
        app_name = "Galvo Studio"
        if self._settings and hasattr(self._settings, "machineName") and self._settings.machineName:
            app_name = self._settings.machineName

        self.addNotification(
            title="System Initialized",
            message=f"{app_name} engine started. Ready for laser processing.",
            level="success",
            target_view="cad",
            category="system"
        )

    def _bind_signals(self):
        # 1. Galvo Hardware Bridge Events
        if self._galvo:
            if hasattr(self._galvo, "connectionChanged"):
                self._galvo.connectionChanged.connect(self._on_galvo_connection_changed)
            if hasattr(self._galvo, "hardwareAlert"):
                self._galvo.hardwareAlert.connect(self._on_galvo_hardware_alert)
            if hasattr(self._galvo, "laserStateChanged"):
                self._galvo.laserStateChanged.connect(self._on_laser_state_changed)

        # 2. CAD Bridge Events
        if self._cad:
            if hasattr(self._cad, "shapesImported"):
                self._cad.shapesImported.connect(self._on_shapes_imported)
            if hasattr(self._cad, "markingChanged"):
                self._cad.markingChanged.connect(self._on_marking_changed)
            if hasattr(self._cad, "finished"):
                self._cad.finished.connect(self._on_cad_finished)
            if hasattr(self._cad, "error"):
                self._cad.error.connect(self._on_cad_error)
            if hasattr(self._cad, "framingChanged"):
                self._cad.framingChanged.connect(self._on_framing_changed)
            if hasattr(self._cad, "hardwareAlert"):
                self._cad.hardwareAlert.connect(self._on_cad_hardware_alert)

        # 3. Serial Bridge Events (Z-Axis Stepper connection)
        if self._serial:
            if hasattr(self._serial, "connectionStatusChanged"):
                self._serial.connectionStatusChanged.connect(self._on_serial_status_changed)

        # 4. Jog Bridge Events (Z-Focus / Stepper)
        if self._jog:
            if hasattr(self._jog, "hardwareAlert"):
                self._jog.hardwareAlert.connect(self._on_jog_hardware_alert)

        # 5. Settings Bridge Events
        if self._settings:
            if hasattr(self._settings, "settingsSaved"):
                self._settings.settingsSaved.connect(self._on_settings_saved)

    # -------------------------------------------------------------------------
    # Signal Handlers
    # -------------------------------------------------------------------------
    def _on_galvo_connection_changed(self, connected: bool, is_demo: bool, card_name: str):
        if connected and not is_demo:
            self.addNotification(
                title="Galvo Controller Online",
                message=f"Connected to physical hardware card: {card_name or 'Marking Card'}.",
                level="success",
                target_view="laser",
                category="machine"
            )
        elif connected and is_demo:
            self.addNotification(
                title="Simulation / Demo Mode",
                message="Galvo controller running in software simulation mode.",
                level="info",
                target_view="laser",
                category="machine"
            )
        else:
            self.addNotification(
                title="Galvo Controller Offline",
                message="Galvo communication link closed or hardware disconnected.",
                level="warning",
                target_view="laser",
                category="machine"
            )

    def _on_galvo_hardware_alert(self, title: str, msg: str):
        self.addNotification(
            title=title or "Galvo Hardware Alert",
            message=msg,
            level="warning",
            target_view="laser",
            category="machine"
        )

    def _on_laser_state_changed(self, active: bool):
        if active:
            self.addNotification(
                title="Laser Output Armed",
                message="Laser emission gate opened for manual test firing.",
                level="warning",
                target_view="laser",
                category="machine"
            )

    def _on_shapes_imported(self, shapes):
        count = len(shapes) if isinstance(shapes, (list, tuple)) else 1
        self.addNotification(
            title="Design Imported",
            message=f"Successfully loaded {count} entity/entities into CAD workspace.",
            level="info",
            target_view="cad",
            category="job"
        )

    def _on_marking_changed(self, is_marking: bool):
        if is_marking:
            self.addNotification(
                title="Marking In Progress",
                message="Laser marking job sequence is actively executing.",
                level="info",
                target_view="cad",
                category="job"
            )

    def _on_cad_finished(self, summary: dict):
        duration = ""
        if isinstance(summary, dict) and "duration" in summary:
            duration = f" in {summary['duration']:.2f}s"
        self.addNotification(
            title="Marking Completed",
            message=f"Laser marking sequence completed successfully{duration}.",
            level="success",
            target_view="cad",
            category="job"
        )

    def _on_cad_error(self, err_msg: str):
        self.addNotification(
            title="CAD / Marking Error",
            message=str(err_msg),
            level="error",
            target_view="cad",
            category="job"
        )

    def _on_framing_changed(self, is_framing: bool):
        if is_framing:
            self.addNotification(
                title="Red Laser Framing",
                message="Guide laser is projecting workpiece bounding boundary.",
                level="info",
                target_view="cad",
                category="machine"
            )

    def _on_cad_hardware_alert(self, title: str, msg: str):
        self.addNotification(
            title=title or "Laser CAD Alert",
            message=msg,
            level="warning",
            target_view="cad",
            category="machine"
        )

    def _on_serial_status_changed(self, connected: bool, message: str):
        if connected:
            self.addNotification(
                title="Z-Axis Stepper Online",
                message=f"Serial controller connected: {message}",
                level="success",
                target_view="focus",
                category="machine"
            )
        else:
            self.addNotification(
                title="Z-Axis Stepper Offline",
                message=f"Serial controller disconnected: {message}",
                level="warning",
                target_view="focus",
                category="machine"
            )

    def _on_jog_hardware_alert(self, title: str, msg: str):
        self.addNotification(
            title=title or "Motion Safety Alert",
            message=msg,
            level="warning",
            target_view="focus",
            category="machine"
        )

    def _on_settings_saved(self, msg: str):
        self.addNotification(
            title="Configuration Saved",
            message=msg or "System parameters updated.",
            level="success",
            target_view="settings",
            category="system"
        )

    # -------------------------------------------------------------------------
    # Core API & Slots
    # -------------------------------------------------------------------------
    def _format_time_ago(self, created_at: float) -> str:
        diff = time.time() - created_at
        if diff < 10:
            return "Just now"
        elif diff < 60:
            return f"{int(diff)}s ago"
        elif diff < 3600:
            return f"{int(diff // 60)}m ago"
        elif diff < 86400:
            return f"{int(diff // 3600)}h ago"
        else:
            return f"{int(diff // 86400)}d ago"

    @Slot(str, str)
    @Slot(str, str, str)
    @Slot(str, str, str, str)
    @Slot(str, str, str, str, str)
    def addNotification(self, title: str, message: str, level: str = "info",
                        target_view: str = "", category: str = "system"):
        """Adds a new notification to the top of the queue."""
        now = datetime.now()
        timestamp_str = now.strftime("%I:%M:%S %p").lstrip("0")
        created_time = time.time()

        item = {
            "id": self._id_counter,
            "title": str(title),
            "message": str(message),
            "level": str(level).lower(),       # "info", "success", "warning", "error"
            "category": str(category).lower(), # "machine", "job", "security", "system"
            "timestamp": timestamp_str,
            "time_ago": "Just now",
            "created_at": created_time,
            "read": False,
            "target_view": str(target_view).lower()  # "cad", "focus", "laser", "config", "matrix", "settings", "calibrate"
        }
        self._id_counter += 1

        self._notifications.insert(0, item)
        if len(self._notifications) > self.MAX_HISTORY:
            self._notifications = self._notifications[:self.MAX_HISTORY]

        self.notificationsChanged.emit()
        self.unreadCountChanged.emit()
        self.notificationAdded.emit(item)

    @Slot(int)
    def markAsRead(self, notif_id: int):
        """Marks a specific notification as read."""
        changed = False
        for n in self._notifications:
            if n["id"] == notif_id and not n["read"]:
                n["read"] = True
                changed = True
                break
        if changed:
            self.notificationsChanged.emit()
            self.unreadCountChanged.emit()

    @Slot()
    def markAllAsRead(self):
        """Marks all notifications in the queue as read."""
        changed = False
        for n in self._notifications:
            if not n["read"]:
                n["read"] = True
                changed = True
        if changed:
            self.notificationsChanged.emit()
            self.unreadCountChanged.emit()

    @Slot(int)
    def dismiss(self, notif_id: int):
        """Removes a single notification from history."""
        self._notifications = [n for n in self._notifications if n["id"] != notif_id]
        self.notificationsChanged.emit()
        self.unreadCountChanged.emit()

    @Slot()
    def clearAll(self):
        """Clears all notifications."""
        if self._notifications:
            self._notifications = []
            self.notificationsChanged.emit()
            self.unreadCountChanged.emit()

    @Slot(str)
    def navigateTo(self, target_view: str):
        """Requests navigation to a specific view from notification actions."""
        if target_view:
            self.requestNavigate.emit(str(target_view).lower())

    # -------------------------------------------------------------------------
    # Properties for QML
    # -------------------------------------------------------------------------
    @Property("QVariantList", notify=notificationsChanged)
    def list(self):
        # Dynamically refresh time_ago string before exposing to QML
        for n in self._notifications:
            n["time_ago"] = self._format_time_ago(n["created_at"])
        return list(self._notifications)

    @Property(int, notify=unreadCountChanged)
    def unreadCount(self):
        return sum(1 for n in self._notifications if not n["read"])

    @Property(bool, notify=unreadCountChanged)
    def hasUnread(self):
        return any(not n["read"] for n in self._notifications)

