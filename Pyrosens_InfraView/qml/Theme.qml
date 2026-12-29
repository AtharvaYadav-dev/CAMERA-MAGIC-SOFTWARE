pragma Singleton
import QtQuick

QtObject {
    id: theme

    property bool isDark: true

    function toggleTheme() {
        isDark = !isDark
        if (typeof themeManager !== "undefined" && themeManager) {
            themeManager.updateTheme(isDark)
        }
    }

    // Backgrounds & Surface Foundations (Galvo Studio Exact Palette)
    readonly property color bgApp: isDark ? "#0A0F1D" : "#F3F6FA"
    readonly property color bgWorkspace: isDark ? "#060A14" : "#EAEFF6"
    readonly property color bgHeader: isDark ? "#0F172A" : "#FFFFFF"
    readonly property color bgSidebar: isDark ? "#0D1527" : "#FFFFFF"
    readonly property color bgCard: isDark ? "#10192D" : "#FFFFFF"
    readonly property color bgCardAlt: isDark ? "#141F36" : "#F8FAFC"
    readonly property color bgCardHeader: isDark ? "#17233D" : "#F1F5F9"
    readonly property color bgCardHover: isDark ? "#1E2D4A" : "#EDF2F7"
    readonly property color bgInput: isDark ? "#0B1120" : "#F1F5F9"

    // Borders & Separators
    readonly property color border: isDark ? "#1E2C4A" : "#DCE3EE"
    readonly property color borderMuted: isDark ? "#19243C" : "#E2E8F0"
    readonly property color borderCard: isDark ? "#1E2C4A" : "#DCE3EE"
    readonly property color borderActive: isDark ? "#00E5FF" : "#192D78"
    readonly property color borderInput: isDark ? "#223150" : "#CBD5E1"

    // Typography
    readonly property color textPrimary: isDark ? "#FFFFFF" : "#0F172A"
    readonly property color textSecondary: isDark ? "#94A3B8" : "#475569"
    readonly property color textMuted: isDark ? "#64748B" : "#94A3B8"
    readonly property color textBrand: isDark ? "#00E5FF" : "#192D78"

    // Functional Accents
    readonly property color primary: isDark ? "#00E5FF" : "#1D4ED8"
    readonly property color accentCyan: isDark ? "#00E5FF" : "#0284C7"
    readonly property color accentAmber: isDark ? "#F59E0B" : "#D97706"
    readonly property color accentGreen: isDark ? "#10B981" : "#059669"
    readonly property color accentRed: isDark ? "#EF4444" : "#DC2626"
    readonly property color accentBlue: isDark ? "#3B82F6" : "#1D4ED8"
    readonly property color accentPurple: isDark ? "#A855F7" : "#7C3AED"

    readonly property int radiusSm: 4
    readonly property int radiusMd: 8
    readonly property int radiusLg: 10
}
