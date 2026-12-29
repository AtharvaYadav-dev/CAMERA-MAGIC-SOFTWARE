"""Toast & notification drawer bridge modeled on Galvo Studio (thread-safe)."""

from datetime import datetime
from PySide6.QtCore import QObject, Property, Qt, QThread, Signal, Slot


class NotificationBridge(QObject):
    toastTriggered = Signal(str, str, str)  # title, message, level (info|success|warning|error)
    historyChanged = Signal()
    unreadChanged = Signal()
    _pushRequested = Signal(str, str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._history = []
        self._unread = 0
        self._pushRequested.connect(self._do_push, Qt.ConnectionType.QueuedConnection)

    @Property("QVariantList", notify=historyChanged)
    def history(self):
        return self._history

    @Property(int, notify=unreadChanged)
    def unreadCount(self):
        return self._unread

    @Slot(str, str, str)
    def push(self, title: str, message: str, level: str = "info"):
        if QThread.currentThread() == self.thread():
            self._do_push(str(title), str(message), str(level))
        else:
            self._pushRequested.emit(str(title), str(message), str(level))

    @Slot(str, str, str)
    def _do_push(self, title: str, message: str, level: str):
        ts = datetime.now().strftime("%H:%M:%S")
        entry = {"title": title, "message": message, "level": level, "time": ts}
        self._history.insert(0, entry)
        if len(self._history) > 100:
            self._history = self._history[:100]
        self._unread += 1
        self.historyChanged.emit()
        self.unreadChanged.emit()
        self.toastTriggered.emit(title, message, level)

    @Slot()
    def markAllRead(self):
        self._unread = 0
        self.unreadChanged.emit()

    @Slot()
    def clearHistory(self):
        self._history = []
        self._unread = 0
        self.historyChanged.emit()
        self.unreadChanged.emit()
