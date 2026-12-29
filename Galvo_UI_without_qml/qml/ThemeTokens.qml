import QtQuick

QtObject {
    id: theme

    // Color Palette — Industrial High-Contrast Dark
    readonly property color bgApp: "#0A0F1D"
    readonly property color bgHeader: "#0F172A"
    readonly property color bgSidebar: "#0D1424"
    readonly property color bgCard: "#111827"
    readonly property color bgCardElevated: "#162032"
    readonly property color bgInput: "#0D1527"
    readonly property color bgCanvas: "#060A14"

    // Borders
    readonly property color borderCard: "#1E293B"
    readonly property color borderInput: "#334155"
    readonly property color borderFocus: "#00E5FF"

    // Text
    readonly property color textPrimary: "#F8FAFC"
    readonly property color textSecondary: "#94A3B8"
    readonly property color textMuted: "#64748B"

    // Accents & Signals
    readonly property color accentCyan: "#00E5FF"
    readonly property color accentAmber: "#F59E0B"
    readonly property color accentGreen: "#10B981"
    readonly property color accentRed: "#EF4444"
    readonly property color accentBlue: "#3B82F6"
    readonly property color accentPurple: "#8B5CF6"

    // Status Badges
    readonly property color onlineBg: "#052e16"
    readonly property color onlineText: "#4ade80"
    readonly property color onlineBorder: "#14532d"

    readonly property color offlineBg: "#2d0607"
    readonly property color offlineText: "#f87171"
    readonly property color offlineBorder: "#7f1d1d"

    // Canvas Vectors
    readonly property color canvasGrid: "#141E33"
    readonly property color canvasCrosshair: "#24324F"
    readonly property color canvasBoundary: "#00E5FF"
    readonly property color canvasMarkStroke: "#EF4444"
    readonly property color canvasJumpStroke: "#475569"
    readonly property color canvasCursor: "#10B981"
}
