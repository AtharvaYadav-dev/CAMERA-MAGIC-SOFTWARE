import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import PyrosensVision 1.0
import "components"
import "views"

ApplicationWindow {
    id: window
    visible: true
    width: 1480
    height: 920
    minimumWidth: 1120
    minimumHeight: 720
    title: "Pyrosens InfraView Studio — Thermal Imaging & Radiometric Workstation"
    color: Theme.bgApp

    FontLoader {
        id: materialIconsFont
        source: "fonts/MaterialIcons-Regular.ttf"
    }

    property bool showRightDock: true
    property bool showBottomChart: true
    property int fullscreenCamId: -1
    property int rightTabIdx: 0  // 0=ROIs, 1=Histogram, 2=Profile, 3=3D Surface, 4=Alarms

    readonly property bool isCompact: window.width < 1360
    readonly property bool anyPopupOpen: discoveryModal.visible || camSettingsModal.visible ||
        globalCamModal.visible || roiSettingsModal.visible || alarmModal.visible ||
        playbackModal.visible || ioVisualModal.visible || hlConfigPopup.visible ||
        notifDrawer.visible || layoutPopover.visible
    readonly property bool isTextInputFocused: window.activeFocusItem !== null &&
        (String(window.activeFocusItem).indexOf("TextInput") >= 0 ||
         String(window.activeFocusItem).indexOf("TextField") >= 0 ||
         String(window.activeFocusItem).indexOf("TextArea") >= 0)

    // Global Pro Keyboard Shortcuts (disabled while editing text or inside modal popups)
    Shortcut { sequence: "1"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.setActiveTool("cursor") }
    Shortcut { sequence: "2"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.setActiveTool("point") }
    Shortcut { sequence: "3"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.setActiveTool("line") }
    Shortcut { sequence: "4"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.setActiveTool("ellipse") }
    Shortcut { sequence: "5"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.setActiveTool("rect") }
    Shortcut { sequence: "6"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.setActiveTool("polygon") }
    Shortcut { sequence: "7"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.setActiveTool("drag") }
    Shortcut { sequence: "Space"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.triggerNuc(cameraBridge.activeCamId) }
    Shortcut { sequence: "S"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.captureSnapshot(cameraBridge.activeCamId) }
    Shortcut { sequence: "Ctrl+S"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.captureSnapshot(cameraBridge.activeCamId) }
    Shortcut { sequence: "R"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.toggleRecording(cameraBridge.activeCamId) }
    Shortcut { sequence: "H"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.toggleHotCold() }
    Shortcut { sequence: "F"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: window.fullscreenCamId = (window.fullscreenCamId > 0 ? -1 : cameraBridge.activeCamId) }
    Shortcut { sequence: "Del"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.deleteSelectedRoi() }
    Shortcut { sequence: "Backspace"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.deleteSelectedRoi() }
    Shortcut { sequence: "Ctrl+C"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.copySelectedRoi() }
    Shortcut { sequence: "Ctrl+X"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.cutSelectedRoi() }
    Shortcut { sequence: "Ctrl+V"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.pasteRoi(cameraBridge.activeCamId) }
    Shortcut { sequence: "Ctrl+D"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.duplicateSelectedRoi() }
    Shortcut { sequence: "Left"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.nudgeSelectedRoi(-2, 0) }
    Shortcut { sequence: "Right"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.nudgeSelectedRoi(2, 0) }
    Shortcut { sequence: "Up"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.nudgeSelectedRoi(0, -2) }
    Shortcut { sequence: "Down"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.nudgeSelectedRoi(0, 2) }
    Shortcut { sequence: "Shift+Left"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.nudgeSelectedRoi(-10, 0) }
    Shortcut { sequence: "Shift+Right"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.nudgeSelectedRoi(10, 0) }
    Shortcut { sequence: "Shift+Up"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.nudgeSelectedRoi(0, -10) }
    Shortcut { sequence: "Shift+Down"; enabled: !window.isTextInputFocused && !window.anyPopupOpen; onActivated: cameraBridge.nudgeSelectedRoi(0, 10) }
    Shortcut {
        sequence: "Escape"
        enabled: !window.anyPopupOpen
        onActivated: {
            if (window.fullscreenCamId > 0) window.fullscreenCamId = -1
            else if (cameraBridge.activeTool !== "cursor") cameraBridge.setActiveTool("cursor")
            else cameraBridge.selectRoi(-1)
        }
    }

    function refreshStaticRoiCombos() {
        if (typeof cameraBridge === "undefined") return
        var lst = cameraBridge.roiSummaryList
        var hArr = [{ roiID: 0, roiName: "Full Frame", cameraID: cameraBridge.activeCamId, chartColor: "#00E5FF" }]
        var kArr = [{ roiID: 0, roiName: "Full Frame", cameraID: cameraBridge.activeCamId }]
        for (var i = 0; i < lst.length; i++) {
            hArr.push({ roiID: lst[i].roiID, roiName: lst[i].roiName + " (Cam " + lst[i].cameraID + ")", cameraID: lst[i].cameraID, chartColor: lst[i].chartColor || "#00E5FF" })
            kArr.push({ roiID: lst[i].roiID, roiName: lst[i].roiName + " (Cam " + lst[i].cameraID + ")", cameraID: lst[i].cameraID })
        }
        var prevHistId = histRoiCombo.currentValue
        histRoiCombo.model = hArr
        var foundH = 0
        for (var j = 0; j < hArr.length; j++) { if (hArr[j].roiID === prevHistId) { foundH = j; break } }
        histRoiCombo.currentIndex = foundH

        var prevHlId = hlRoiIn.currentValue
        hlRoiIn.model = kArr
        var foundK = 0
        for (var k = 0; k < kArr.length; k++) { if (kArr[k].roiID === prevHlId) { foundK = k; break } }
        hlRoiIn.currentIndex = foundK
    }

    Component.onCompleted: refreshStaticRoiCombos()

    Connections {
        target: typeof cameraBridge !== "undefined" ? cameraBridge : null
        function onRoisChanged() { window.refreshStaticRoiCombos() }
        function onActiveCameraChanged() { window.refreshStaticRoiCombos() }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ================= TOP HEADER BAR (56px Galvo Studio Style) ================= //
        Rectangle {
            Layout.fillWidth: true
            height: 56
            color: Theme.bgHeader
            border.color: Theme.borderCard
            border.width: 1

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 12
                anchors.rightMargin: 12
                spacing: 6

                // Brand Logo + Title
                Row {
                    spacing: 8
                    Layout.alignment: Qt.AlignVCenter

                    Item {
                        width: 32; height: 32
                        Image {
                            id: hdrLogo
                            anchors.fill: parent
                            source: (typeof appLogoUrl !== "undefined" && appLogoUrl) ? appLogoUrl : ""
                            fillMode: Image.PreserveAspectFit
                            smooth: true
                        }
                        Rectangle {
                            anchors.fill: parent; radius: 6; color: Theme.accentCyan
                            visible: hdrLogo.status !== Image.Ready
                            Text { anchors.centerIn: parent; text: "thermostat"; font.family: "Material Icons"; font.pixelSize: 18; color: "#060A14" }
                        }
                    }

                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        Text {
                            text: "PYROSENS INFRAVIEW"
                            color: Theme.textPrimary
                            font.pixelSize: 13
                            font.weight: Font.Bold
                            font.family: "Segoe UI"
                        }
                        Text {
                            text: "Thermal Analysis Workstation"
                            color: Theme.accentCyan
                            font.pixelSize: 9
                            font.weight: Font.DemiBold
                            visible: window.width >= 1560
                        }
                    }
                }

                // Hardware Online vs Simulation Badge
                Rectangle {
                    height: 26
                    implicitWidth: statusRow.width + 14
                    radius: 13
                    color: (typeof cameraBridge !== "undefined" && cameraBridge.anyHardwareOnline)
                           ? (Theme.isDark ? "#062E20" : "#D1FAE5")
                           : (Theme.isDark ? "#2E2413" : "#FEF3C7")
                    border.color: (typeof cameraBridge !== "undefined" && cameraBridge.anyHardwareOnline)
                                  ? Theme.accentGreen : Theme.accentAmber
                    border.width: 1

                    Row {
                        id: statusRow
                        anchors.centerIn: parent
                        spacing: 5
                        Rectangle {
                            width: 7; height: 7; radius: 4; anchors.verticalCenter: parent.verticalCenter
                            color: (typeof cameraBridge !== "undefined" && cameraBridge.anyHardwareOnline) ? Theme.accentGreen : Theme.accentAmber
                        }
                        Text {
                            text: (typeof cameraBridge !== "undefined" && cameraBridge.anyHardwareOnline)
                                  ? "ONLINE"
                                  : "DEMO"
                            color: Theme.textPrimary
                            font.pixelSize: 10
                            font.weight: Font.Bold
                        }
                    }
                }

                // Scrollable Center Toolbar (matches Galvo Studio responsive header)
                Flickable {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 36
                    contentWidth: navRow.width
                    contentHeight: 36
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    flickableDirection: Flickable.HorizontalFlick

                    Row {
                        id: navRow
                        spacing: 5
                        anchors.verticalCenter: parent.verticalCenter

                        ModernButton {
                            text: "File ▾"; implicitWidth: 56; implicitHeight: 32; fontSize: 11
                            onClicked: fileMenu.popup()
                            Menu {
                                id: fileMenu
                                MenuItem { text: "Open Radiometric Snapshot..."; onTriggered: playbackModal.openWithSnapshotDialog() }
                                MenuItem { text: "Open Recorded Video..."; onTriggered: playbackModal.openWithVideoDialog() }
                                MenuSeparator {}
                                MenuItem { text: "Save Snapshot (.jpg + .aot)"; onTriggered: cameraBridge.captureSnapshot(cameraBridge.activeCamId) }
                                MenuItem { text: cameraBridge.isActiveCamRecording ? "Stop Video Recording" : "Start Video Recording"; onTriggered: cameraBridge.toggleRecording(cameraBridge.activeCamId) }
                                MenuItem { text: cameraBridge.isActiveCamCsvExporting ? "Stop CSV Export" : "Start Live CSV Export"; onTriggered: cameraBridge.toggleCsvExport(cameraBridge.activeCamId) }
                                MenuItem { text: "Generate Inspection Report (HTML)"; onTriggered: cameraBridge.exportInspectionReport(cameraBridge.activeCamId) }
                                MenuSeparator {}
                                MenuItem { text: "Save / Load Workspace..."; onTriggered: { ioVisualModal.initialTab = 4; ioVisualModal.open() } }
                                MenuItem { text: "Exit"; onTriggered: Qt.quit() }
                            }
                        }

                        ModernButton {
                            text: "Cameras (" + ((typeof cameraBridge !== "undefined") ? cameraBridge.connectedCameras.length : 0) + ")"
                            iconName: "sensors"; primary: true; implicitHeight: 32; fontSize: 11
                            onClicked: discoveryModal.open()
                        }

                        ModernButton {
                            text: cameraBridge.layoutMode; iconName: "grid_view"
                            implicitWidth: 66; implicitHeight: 32; fontSize: 11
                            onClicked: layoutPopover.visible ? layoutPopover.close() : layoutPopover.open()
                        }

                        ModernButton {
                            text: "Global Cam"; iconName: "tune"; implicitHeight: 32; fontSize: 11
                            onClicked: { globalCamModal.initialTab = 0; globalCamModal.open() }
                        }

                        ModernButton {
                            text: "LineScan"; iconName: "view_stream"; implicitHeight: 32; fontSize: 11
                            onClicked: { globalCamModal.initialTab = 1; globalCamModal.open() }
                        }

                        ModernButton {
                            text: "Playback"; iconName: "movie"; implicitHeight: 32; fontSize: 11
                            onClicked: playbackModal.open()
                        }

                        ModernButton {
                            text: (typeof cameraBridge !== "undefined" && cameraBridge.activeAlerts.length > 0)
                                  ? ("Alarms (" + cameraBridge.activeAlerts.length + ")") : "Alarms"
                            iconName: "notifications_active"
                            danger: (typeof cameraBridge !== "undefined" && cameraBridge.activeAlerts.length > 0)
                            implicitHeight: 32; fontSize: 11
                            onClicked: alarmModal.open()
                        }

                        ModernButton {
                            text: "Comms"; iconName: "hub"; implicitHeight: 32; fontSize: 11
                            onClicked: { ioVisualModal.initialTab = 0; ioVisualModal.open() }
                        }

                        ModernButton {
                            text: "Settings"; iconName: "settings"; implicitHeight: 32; fontSize: 11
                            onClicked: { ioVisualModal.initialTab = 4; ioVisualModal.open() }
                        }

                        ModernButton {
                            text: ""; iconName: "help_outline"; implicitWidth: 34; implicitHeight: 32
                            onClicked: helpMenu.popup()
                            Menu {
                                id: helpMenu
                                MenuItem { text: "Open User Manual (PDF)"; onTriggered: deviceBridge.openUserManual() }
                                MenuItem { text: "User Roles & About..."; onTriggered: { ioVisualModal.initialTab = 5; ioVisualModal.open() } }
                            }
                        }
                    }
                }

                // Right Quick Dock Toggles + Bell + Theme
                ModernButton {
                    text: "Chart"; iconName: "show_chart"; active: window.showBottomChart
                    implicitWidth: 72; implicitHeight: 32; fontSize: 11
                    onClicked: window.showBottomChart = !window.showBottomChart
                }
                ModernButton {
                    text: "Panel"; iconName: "analytics"; active: window.showRightDock
                    implicitWidth: 72; implicitHeight: 32; fontSize: 11
                    onClicked: window.showRightDock = !window.showRightDock
                }
                ModernButton {
                    text: (typeof notifications !== "undefined" && notifications.unreadCount > 0) ? String(notifications.unreadCount) : ""
                    iconName: "notifications"; implicitWidth: 42; implicitHeight: 32
                    onClicked: {
                        if (typeof notifications !== "undefined") notifications.markAllRead()
                        notifDrawer.visible ? notifDrawer.close() : notifDrawer.open()
                    }
                }
                ModernButton {
                    text: Theme.isDark ? "DARK" : "LIGHT"
                    iconName: Theme.isDark ? "dark_mode" : "light_mode"
                    implicitWidth: 78; implicitHeight: 32; fontSize: 11
                    onClicked: Theme.toggleTheme()
                }
            }
        }

        // ================= MAIN WORKSPACE ROW ================= //
        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // ---------- LEFT 54px ROI & CAPTURE TOOLBOX ---------- //
            Rectangle {
                Layout.fillHeight: true
                width: 54
                color: Theme.bgSidebar
                border.color: Theme.borderCard
                border.width: 1

                ColumnLayout {
                    anchors.fill: parent
                    anchors.topMargin: 10
                    anchors.bottomMargin: 10
                    spacing: 6

                    Repeater {
                        model: [
                            { id: "cursor",  icon: "near_me",                tip: "Cursor (Mouse Hover Temp)" },
                            { id: "point",   icon: "gps_fixed",              tip: "Spot / Point ROI" },
                            { id: "line",    icon: "timeline",               tip: "Line Profile ROI" },
                            { id: "ellipse", icon: "radio_button_unchecked", tip: "Ellipse ROI" },
                            { id: "rect",    icon: "crop_square",            tip: "Rectangle ROI" },
                            { id: "polygon", icon: "pentagon",               tip: "Polygon ROI (Click points, double-click to finish)" },
                            { id: "drag",    icon: "open_with",              tip: "Move / Reposition ROIs" }
                        ]
                        delegate: Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            width: 38; height: 38; radius: 7
                            property bool isActive: typeof cameraBridge !== "undefined" && cameraBridge.activeTool === modelData.id
                            color: isActive ? (Theme.isDark ? "#153252" : "#DBEAFE") : (tMa.containsMouse ? Theme.bgCardHover : "transparent")
                            border.color: isActive ? Theme.accentCyan : "transparent"
                            border.width: 1.5

                            Text {
                                anchors.centerIn: parent
                                text: modelData.icon
                                font.family: "Material Icons"
                                font.pixelSize: 20
                                color: isActive ? Theme.accentCyan : Theme.textSecondary
                            }
                            MouseArea {
                                id: tMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                ToolTip.visible: containsMouse; ToolTip.text: modelData.tip; ToolTip.delay: 250
                                onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.setActiveTool(modelData.id)
                            }
                        }
                    }

                    Rectangle { Layout.alignment: Qt.AlignHCenter; width: 32; height: 1; color: Theme.borderMuted }

                    // Hot/Cold Frame Markers Toggle
                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter; width: 38; height: 38; radius: 7
                        property bool on: typeof cameraBridge !== "undefined" && cameraBridge.showHotCold
                        color: on ? (Theme.isDark ? "#2A1215" : "#FEE2E2") : "transparent"
                        border.color: on ? Theme.accentRed : "transparent"; border.width: 1
                        Text { anchors.centerIn: parent; text: "local_fire_department"; font.family: "Material Icons"; font.pixelSize: 20; color: parent.on ? Theme.accentRed : Theme.textMuted }
                        MouseArea {
                            anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse; ToolTip.text: "Toggle Frame Hot / Cold Markers"
                            onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleHotCold()
                        }
                    }

                    // Hide/Unhide All ROIs
                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter; width: 38; height: 38; radius: 7
                        property bool hidden: typeof cameraBridge !== "undefined" && cameraBridge.hideAllRois
                        color: hidden ? (Theme.isDark ? "#2E2413" : "#FEF3C7") : "transparent"
                        border.color: hidden ? Theme.accentAmber : "transparent"; border.width: 1
                        Text { anchors.centerIn: parent; text: parent.hidden ? "visibility_off" : "visibility"; font.family: "Material Icons"; font.pixelSize: 20; color: parent.hidden ? Theme.accentAmber : Theme.textSecondary }
                        MouseArea {
                            anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse; ToolTip.text: "Hide / Show All ROIs"
                            onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleHideAllRois()
                        }
                    }

                    Rectangle { Layout.alignment: Qt.AlignHCenter; width: 32; height: 1; color: Theme.borderMuted }

                    // Snapshot, Record, CSV quick actions for active camera
                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter; width: 38; height: 38; radius: 7
                        color: sMa.containsMouse ? Theme.bgCardHover : "transparent"
                        Text { anchors.centerIn: parent; text: "photo_camera"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.textSecondary }
                        MouseArea {
                            id: sMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse; ToolTip.text: "Save Radiometric Snapshot (.jpg + .aot)"
                            onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.captureSnapshot(cameraBridge.activeCamId)
                        }
                    }

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter; width: 38; height: 38; radius: 7
                        property bool rec: typeof cameraBridge !== "undefined" && cameraBridge.isActiveCamRecording
                        color: rec ? "#7f1d1d" : (rMa.containsMouse ? Theme.bgCardHover : "transparent")
                        border.color: rec ? Theme.accentRed : "transparent"; border.width: 1
                        Text { anchors.centerIn: parent; text: "fiber_manual_record"; font.family: "Material Icons"; font.pixelSize: 20; color: parent.rec ? "#FFFFFF" : Theme.accentRed }
                        MouseArea {
                            id: rMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse; ToolTip.text: "Start / Stop Video Recording (MP4 + AORAW)"
                            onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleRecording(cameraBridge.activeCamId)
                        }
                    }

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter; width: 38; height: 38; radius: 7
                        property bool exp: typeof cameraBridge !== "undefined" && cameraBridge.isActiveCamCsvExporting
                        color: exp ? (Theme.isDark ? "#062E20" : "#D1FAE5") : (eMa.containsMouse ? Theme.bgCardHover : "transparent")
                        Text { anchors.centerIn: parent; text: "table_view"; font.family: "Material Icons"; font.pixelSize: 20; color: parent.exp ? Theme.accentGreen : Theme.textSecondary }
                        MouseArea {
                            id: eMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse; ToolTip.text: "Start / Stop Live CSV Telemetry Export"
                            onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.toggleCsvExport(cameraBridge.activeCamId)
                        }
                    }

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter; width: 38; height: 38; radius: 7
                        color: repMa.containsMouse ? Theme.bgCardHover : "transparent"
                        Text { anchors.centerIn: parent; text: "assessment"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.accentCyan }
                        MouseArea {
                            id: repMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse; ToolTip.text: "Generate Inspection Report (HTML + Snapshot + ROI Table)"
                            onClicked: if (typeof cameraBridge !== "undefined") cameraBridge.exportInspectionReport(cameraBridge.activeCamId)
                        }
                    }

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter; width: 38; height: 38; radius: 7
                        opacity: (typeof cameraBridge !== "undefined" && cameraBridge.selectedRoiId > 0) ? 1.0 : 0.42
                        color: dupRoiMa.containsMouse ? Theme.bgCardHover : "transparent"
                        Text { anchors.centerIn: parent; text: "content_copy"; font.family: "Material Icons"; font.pixelSize: 19; color: Theme.accentCyan }
                        MouseArea {
                            id: dupRoiMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse; ToolTip.text: "Duplicate Selected ROI (Ctrl+D / Ctrl+C, Ctrl+V)"
                            onClicked: if (typeof cameraBridge !== "undefined" && cameraBridge.selectedRoiId > 0) cameraBridge.duplicateSelectedRoi()
                        }
                    }

                    Rectangle {
                        Layout.alignment: Qt.AlignHCenter; width: 38; height: 38; radius: 7
                        opacity: (typeof cameraBridge !== "undefined" && cameraBridge.selectedRoiId > 0) ? 1.0 : 0.42
                        color: delRoiMa.containsMouse ? (Theme.isDark ? "#3F151A" : "#FEE2E2") : "transparent"
                        Text { anchors.centerIn: parent; text: "delete"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.accentRed }
                        MouseArea {
                            id: delRoiMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                            ToolTip.visible: containsMouse; ToolTip.text: "Delete Selected ROI (Del)"
                            onClicked: if (typeof cameraBridge !== "undefined" && cameraBridge.selectedRoiId > 0) cameraBridge.deleteSelectedRoi()
                        }
                    }

                    Item { Layout.fillHeight: true }
                }
            }

            // ---------- CENTER THERMAL GRID + BOTTOM REAL-TIME CHART ---------- //
            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 8
                Layout.margins: 8

                // Multi-Camera Viewport Area
                Item {
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    // Empty Placeholder when 0 cameras connected
                    Rectangle {
                        anchors.fill: parent
                        visible: typeof cameraBridge === "undefined" || cameraBridge.connectedCameras.length === 0
                        color: Theme.bgWorkspace; radius: 8; border.color: Theme.borderCard; border.width: 1
                        Column {
                            anchors.centerIn: parent; spacing: 12
                            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "sensors_off"; font.family: "Material Icons"; font.pixelSize: 48; color: Theme.textMuted }
                            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "No Thermal Camera Connected"; color: Theme.textPrimary; font.pixelSize: 16; font.weight: Font.Bold }
                            Row {
                                anchors.horizontalCenter: parent.horizontalCenter; spacing: 10
                                ModernButton { text: "Discover Hardware"; primary: true; onClicked: discoveryModal.open() }
                                ModernButton { text: "+ Launch Demo THERMCAM 640"; onClicked: cameraBridge.addDemoCamera("THERMCAM 640 (Demo)", 4, 0) }
                            }
                        }
                    }

                    // Camera Grid
                    GridLayout {
                        anchors.fill: parent
                        visible: typeof cameraBridge !== "undefined" && cameraBridge.connectedCameras.length > 0
                        rowSpacing: 8
                        columnSpacing: 8
                        columns: {
                            if (window.fullscreenCamId > 0) return 1
                            var cnt = cameraBridge.connectedCameras.length
                            var mode = cameraBridge.layoutMode
                            if (mode === "1x1" || cnt <= 1) return 1
                            if (mode === "1x2" || mode === "2x2" || cnt <= 4) return 2
                            return 3
                        }

                        Repeater {
                            model: (typeof cameraBridge !== "undefined") ? cameraBridge.connectedCameras : []
                            delegate: ThermalViewport {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                camModel: modelData
                                isFullscreen: window.fullscreenCamId === modelData.camId
                                visible: window.fullscreenCamId < 0 || window.fullscreenCamId === modelData.camId
                                onOpenCameraSettings: function(cid) { camSettingsModal.loadForCamera(cid) }
                                onOpenRoiSettings: function(rid) { roiSettingsModal.loadRoi(rid) }
                                onToggleFullscreen: function(cid) {
                                    window.fullscreenCamId = (window.fullscreenCamId === cid) ? -1 : cid
                                }
                            }
                        }
                    }
                }

                // Bottom Real-Time Temperature Chart Dock
                Rectangle {
                    visible: window.showBottomChart
                    Layout.fillWidth: true
                    Layout.preferredHeight: 205
                    Layout.maximumHeight: 240
                    color: Theme.bgCard
                    radius: 8
                    border.color: Theme.borderCard
                    border.width: 1
                    clip: true

                    ColumnLayout {
                        anchors.fill: parent; spacing: 0

                        Rectangle {
                            Layout.fillWidth: true; height: 32; color: Theme.bgCardHeader; border.color: Theme.borderMuted; border.width: 1
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 8; spacing: 8
                                Text { text: "show_chart"; font.family: "Material Icons"; font.pixelSize: 16; color: Theme.accentCyan }
                                Text { text: "REAL-TIME TEMPERATURE TREND CHART"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }
                                Item { Layout.fillWidth: true }
                                Text { text: "Window:"; color: Theme.textSecondary; font.pixelSize: 10 }
                                ComboBox {
                                    implicitWidth: 68; implicitHeight: 24; font.pixelSize: 10
                                    model: ["30s", "1m", "5m", "All"]
                                    currentIndex: 1
                                    onActivated: {
                                        var wins = [30.0, 60.0, 300.0, 0.0]
                                        cameraBridge.setChartWindow(wins[currentIndex])
                                    }
                                }
                                Text { text: "Interval:"; color: Theme.textSecondary; font.pixelSize: 10 }
                                ComboBox {
                                    implicitWidth: 74; implicitHeight: 24; font.pixelSize: 10
                                    model: ["0.5s", "1s", "2s", "5s", "10s"]
                                    currentIndex: 1
                                    onActivated: {
                                        var secs = [0.5, 1.0, 2.0, 5.0, 10.0]
                                        cameraBridge.setChartInterval(secs[currentIndex])
                                    }
                                }
                                ModernButton {
                                    text: cameraBridge.chartPaused ? "Resume" : "Pause"
                                    active: cameraBridge.chartPaused
                                    implicitWidth: 64; implicitHeight: 24; fontSize: 10
                                    onClicked: cameraBridge.setChartPaused(!cameraBridge.chartPaused)
                                }
                                ModernButton {
                                    text: "Clear"; implicitWidth: 54; implicitHeight: 24; fontSize: 10
                                    onClicked: cameraBridge.clearChart()
                                }
                            }
                        }

                        ChartPlotItem {
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            isDark: Theme.isDark
                            Component.onCompleted: if (typeof cameraBridge !== "undefined") cameraBridge.registerChartItem(this)
                        }
                    }
                }
            }

            // ---------- RIGHT 370px ANALYTICS & ROI INSPECTOR DOCK ---------- //
            Rectangle {
                visible: window.showRightDock
                Layout.fillHeight: true
                width: 370
                color: Theme.bgCard
                border.color: Theme.borderCard
                border.width: 1

                ColumnLayout {
                    anchors.fill: parent; spacing: 0

                    // KPI Highlight Banner (InfraView "ROI Highlight / Single Value Display")
                    Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: 82; Layout.maximumHeight: 82; color: Theme.bgCardHeader; border.color: Theme.borderMuted; border.width: 1
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 10; spacing: 4
                            RowLayout {
                                Layout.fillWidth: true
                                Text { text: cameraBridge.highlightTitle; color: Theme.textSecondary; font.pixelSize: 10; font.weight: Font.Bold; elide: Text.ElideRight; Layout.fillWidth: true }
                                ComboBox {
                                    implicitWidth: 88; implicitHeight: 22; font.pixelSize: 10
                                    model: ["Max", "Min", "Avg", "VTemp"]
                                    currentIndex: Math.max(0, ["Max", "Min", "Avg", "VTemp"].indexOf(cameraBridge.highlightMetric))
                                    onActivated: cameraBridge.setHighlightMetric(currentText)
                                }
                                Text {
                                    text: "tune"; font.family: "Material Icons"; font.pixelSize: 15; color: Theme.accentCyan
                                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: hlConfigPopup.open() }
                                }
                            }
                            Text {
                                text: cameraBridge.highlightValue
                                color: Theme.accentCyan
                                font.pixelSize: 26
                                font.weight: Font.Bold
                                font.family: "Consolas"
                            }
                        }
                    }

                    // Dock Section Switcher
                    RowLayout {
                        Layout.fillWidth: true; Layout.preferredHeight: 36; Layout.maximumHeight: 36; spacing: 0
                        Repeater {
                            model: ["ROIs", "Hist", "Profile", "3D Map", "Alarms"]
                            delegate: Rectangle {
                                Layout.fillWidth: true; Layout.fillHeight: true
                                color: window.rightTabIdx === index ? Theme.bgCard : Theme.bgSidebar
                                border.color: Theme.borderMuted; border.width: 1
                                Rectangle {
                                    visible: window.rightTabIdx === index
                                    anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 2
                                    color: Theme.accentCyan
                                }
                                Text {
                                    anchors.centerIn: parent; text: modelData
                                    color: window.rightTabIdx === index ? Theme.textPrimary : Theme.textSecondary
                                    font.pixelSize: 10; font.weight: Font.Bold
                                }
                                MouseArea {
                                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        window.rightTabIdx = index
                                        if (typeof cameraBridge !== "undefined") cameraBridge.onRightTabChanged(index)
                                    }
                                }
                            }
                        }
                    }

                    // TAB 0: ROI SUMMARY TABLE
                    ColumnLayout {
                        visible: window.rightTabIdx === 0
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 8; spacing: 6

                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Text { text: "ACTIVE ROIs (" + cameraBridge.roiSummaryList.length + ")"; color: Theme.textSecondary; font.pixelSize: 10; font.weight: Font.Bold }
                            Item { Layout.fillWidth: true }
                            Text {
                                visible: cameraBridge.hasClipboardRoi
                                text: "content_paste"; font.family: "Material Icons"; font.pixelSize: 16; color: Theme.accentCyan
                                MouseArea {
                                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    ToolTip.visible: containsMouse; ToolTip.text: "Paste Copied ROI (Ctrl+V)"
                                    onClicked: cameraBridge.pasteRoi(cameraBridge.activeCamId)
                                }
                            }
                            Text {
                                visible: cameraBridge.selectedRoiId > 0
                                text: "content_copy"; font.family: "Material Icons"; font.pixelSize: 15; color: Theme.textSecondary
                                MouseArea {
                                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    ToolTip.visible: containsMouse; ToolTip.text: "Copy Selected ROI (Ctrl+C)"
                                    onClicked: cameraBridge.copySelectedRoi()
                                }
                            }
                            Text {
                                visible: cameraBridge.selectedRoiId > 0
                                text: "delete"; font.family: "Material Icons"; font.pixelSize: 16; color: Theme.accentRed
                                MouseArea {
                                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    ToolTip.visible: containsMouse; ToolTip.text: "Delete Selected ROI (Del)"
                                    onClicked: cameraBridge.deleteSelectedRoi()
                                }
                            }
                            Text {
                                visible: cameraBridge.roiSummaryList.length > 0
                                text: "delete_sweep"; font.family: "Material Icons"; font.pixelSize: 16; color: Theme.textMuted
                                MouseArea {
                                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                    ToolTip.visible: containsMouse; ToolTip.text: "Clear All ROIs on Camera"
                                    onClicked: cameraBridge.clearCameraRois(cameraBridge.activeCamId)
                                }
                            }
                        }

                        ListView {
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 5
                            model: cameraBridge.roiSummaryList
                            delegate: Rectangle {
                                property bool isRoiSelected: cameraBridge.selectedRoiId === modelData.roiID
                                property var rLive: (cameraBridge.liveRoiStats && cameraBridge.liveRoiStats[String(modelData.roiID)]) ? cameraBridge.liveRoiStats[String(modelData.roiID)] : null
                                property string liveSev: rLive ? (rLive.alarmSeverity || "") : (modelData.alarmSeverity || "")
                                width: ListView.view.width; height: 64; radius: 6
                                color: liveSev !== ""
                                       ? (Theme.isDark ? "#2A1215" : "#FEE2E2")
                                       : (isRoiSelected ? (Theme.isDark ? "#102841" : "#E0F2FE") : Theme.bgCardAlt)
                                border.color: liveSev !== ""
                                              ? Theme.accentRed
                                              : (isRoiSelected ? Theme.accentCyan : Theme.borderCard)
                                border.width: isRoiSelected ? 2 : 1

                                MouseArea {
                                    anchors.fill: parent
                                    onClicked: {
                                        cameraBridge.selectRoi(modelData.roiID)
                                        cameraBridge.setHighlightSource(modelData.cameraID, modelData.roiID, "Max")
                                    }
                                    onDoubleClicked: roiSettingsModal.loadRoi(modelData.roiID)
                                }

                                ColumnLayout {
                                    anchors.fill: parent; anchors.margins: 8; spacing: 3
                                    RowLayout {
                                        Layout.fillWidth: true; spacing: 6
                                        Rectangle { width: 8; height: 8; radius: 4; color: modelData.chartColor || Theme.accentCyan }
                                        Text { text: modelData.roiName + " (" + modelData.roiType + ")"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold; Layout.fillWidth: true; elide: Text.ElideRight }
                                        CheckBox {
                                            checked: modelData.chartEnabled
                                            scale: 0.78
                                            ToolTip.visible: hovered; ToolTip.text: "Plot on Trend Chart"
                                            onToggled: cameraBridge.setRoiChartEnabled(modelData.cameraID, modelData.roiID, checked)
                                        }
                                        Text {
                                            text: "settings"; font.family: "Material Icons"; font.pixelSize: 15; color: Theme.textSecondary
                                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: roiSettingsModal.loadRoi(modelData.roiID) }
                                        }
                                        Text {
                                            text: "delete"; font.family: "Material Icons"; font.pixelSize: 15; color: Theme.accentRed
                                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: cameraBridge.deleteRoi(modelData.roiID) }
                                        }
                                    }
                                    RowLayout {
                                        Layout.fillWidth: true; spacing: 8
                                        Text { text: "Min " + (rLive ? rLive.minTemp : modelData.minTemp); color: Theme.accentCyan; font.pixelSize: 10; font.family: "Consolas" }
                                        Text { text: "Avg " + (rLive ? rLive.avgTemp : modelData.avgTemp); color: Theme.textSecondary; font.pixelSize: 10; font.family: "Consolas" }
                                        Text { text: "Max " + (rLive ? rLive.maxTemp : modelData.maxTemp); color: Theme.accentRed; font.pixelSize: 10; font.weight: Font.Bold; font.family: "Consolas" }
                                        Item { Layout.fillWidth: true }
                                        Text { text: "ΔT " + (rLive ? rLive.deltaTemp : (modelData.deltaTemp || "--")); color: Theme.accentAmber; font.pixelSize: 10; font.family: "Consolas" }
                                    }
                                }
                            }
                        }
                    }

                    // TAB 1: PIXEL HISTOGRAM
                    ColumnLayout {
                        visible: window.rightTabIdx === 1
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 8; spacing: 8

                        RowLayout {
                            Layout.fillWidth: true; spacing: 6
                            Text { text: "ROI:"; color: Theme.textSecondary; font.pixelSize: 10 }
                            ComboBox {
                                id: histRoiCombo; Layout.fillWidth: true; implicitHeight: 26; font.pixelSize: 10
                                textRole: "roiName"; valueRole: "roiID"
                                onActivated: {
                                    var item = model[currentIndex]
                                    if (item) cameraBridge.setHistogramSource(item.cameraID || cameraBridge.activeCamId, item.roiID, item.chartColor || "#00E5FF", parseInt(histBinsCombo.currentText))
                                }
                            }
                            ComboBox {
                                id: histBinsCombo; implicitWidth: 66; implicitHeight: 26; font.pixelSize: 10
                                model: ["16", "32", "64"]
                                currentIndex: 1
                                onActivated: {
                                    var item = (histRoiCombo.model && histRoiCombo.currentIndex >= 0) ? histRoiCombo.model[histRoiCombo.currentIndex] : null
                                    cameraBridge.setHistogramSource(item ? (item.cameraID || cameraBridge.activeCamId) : cameraBridge.activeCamId, item ? item.roiID : 0, item ? (item.chartColor || "#00E5FF") : "#00E5FF", parseInt(currentText))
                                }
                            }
                        }

                        HistogramPlotItem {
                            Layout.fillWidth: true; Layout.fillHeight: true
                            isDark: Theme.isDark
                            Component.onCompleted: if (typeof cameraBridge !== "undefined") cameraBridge.registerHistogramItem(this)
                        }
                    }

                    // TAB 2: SPATIAL LINE PROFILE
                    ColumnLayout {
                        visible: window.rightTabIdx === 2
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 8; spacing: 6
                        Text {
                            text: "SPATIAL TEMPERATURE PROFILE (Line ROI or Center Scan)"
                            color: Theme.textSecondary; font.pixelSize: 10; font.weight: Font.Bold
                        }
                        LineProfilePlotItem {
                            Layout.fillWidth: true; Layout.fillHeight: true
                            isDark: Theme.isDark
                            Component.onCompleted: if (typeof cameraBridge !== "undefined") cameraBridge.registerProfileItem(this)
                        }
                    }

                    // TAB 3: 3D THERMAL SURFACE ELEVATION MAP
                    ColumnLayout {
                        visible: window.rightTabIdx === 3
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 8; spacing: 6
                        Thermal3DPlotItem {
                            Layout.fillWidth: true; Layout.fillHeight: true
                            isDark: Theme.isDark
                            Component.onCompleted: if (typeof cameraBridge !== "undefined") cameraBridge.register3DItem(this)
                        }
                    }

                    // TAB 4: LIVE ALARM FEED
                    ColumnLayout {
                        visible: window.rightTabIdx === 4
                        Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 8; spacing: 8

                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: "ACTIVE ALERTS & RECENT EVENTS"; color: Theme.textSecondary; font.pixelSize: 10; font.weight: Font.Bold }
                            Item { Layout.fillWidth: true }
                            ModernButton { text: "Configure"; implicitHeight: 24; fontSize: 10; onClicked: alarmModal.open() }
                        }

                        ListView {
                            Layout.fillWidth: true; Layout.fillHeight: true; clip: true; spacing: 4
                            model: cameraBridge.alarmLogs
                            delegate: Rectangle {
                                width: ListView.view.width; height: 44; radius: 6
                                color: modelData.Severity === "Critical" ? (Theme.isDark ? "#2A1215" : "#FEE2E2") : Theme.bgCardAlt
                                border.color: modelData.Severity === "Critical" ? Theme.accentRed : Theme.accentAmber; border.width: 1
                                ColumnLayout {
                                    anchors.fill: parent; anchors.margins: 6; spacing: 1
                                    RowLayout {
                                        Layout.fillWidth: true
                                        Text { text: modelData.CameraName + " • " + modelData.ROIName; color: Theme.textPrimary; font.pixelSize: 10; font.weight: Font.Bold; Layout.fillWidth: true }
                                        Text { text: modelData.Timestamp.slice(11); color: Theme.textMuted; font.pixelSize: 9; font.family: "Consolas" }
                                    }
                                    Text { text: modelData.Condition + " -> " + Number(modelData.MeasuredTemp).toFixed(1) + "°"; color: Theme.textSecondary; font.pixelSize: 10; elide: Text.ElideRight; Layout.fillWidth: true }
                                }
                            }
                        }
                    }
                }
            }
        }

        // ================= BOTTOM STATUS BAR (30px) ================= //
        Rectangle {
            Layout.fillWidth: true
            height: 30
            color: Theme.bgHeader
            border.color: Theme.borderCard
            border.width: 1

            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14; spacing: 12
                Text {
                    text: {
                        var t = cameraBridge.activeTool
                        if (t === "point") return "TOOL: Spot ROI — Click anywhere on thermal image to place temperature probe"
                        if (t === "line") return "TOOL: Line ROI — Click and drag across target for thermal line profile"
                        if (t === "ellipse") return "TOOL: Ellipse ROI — Click and drag to measure elliptical zone"
                        if (t === "rect") return "TOOL: Rectangle ROI — Click and drag to measure rectangular zone"
                        if (t === "polygon") return "TOOL: Polygon ROI — Click vertices, double-click or right-click to close polygon"
                        if (t === "drag") return "TOOL: Move ROI — Click and drag existing ROIs to reposition"
                        return "TOOL: Cursor — Move over thermal image for live pixel temperature • Right-click for quick actions"
                    }
                    color: Theme.accentCyan
                    font.pixelSize: 10
                    font.weight: Font.DemiBold
                }
                Item { Layout.fillWidth: true }
                Text {
                    property var actTelemetry: (typeof cameraBridge !== "undefined" && cameraBridge.liveTelemetry[String(cameraBridge.activeCamId)])
                    text: actTelemetry && actTelemetry.acquireMs !== undefined ? ("Pipeline: " + Number(actTelemetry.acquireMs).toFixed(1) + " ms") : ""
                    color: Theme.accentGreen; font.pixelSize: 10; font.family: "Consolas"; font.weight: Font.Bold
                }
                Text { text: "Keys: [1-7] Tools • [Space] NUC • [S] Snap • [R] Rec • [F] Fullscreen"; color: Theme.textMuted; font.pixelSize: 10; visible: !isCompact }
                Text { text: "Layout: " + cameraBridge.layoutMode; color: Theme.textSecondary; font.pixelSize: 10 }
                Text { text: "User: " + deviceBridge.currentUser.name + " (" + deviceBridge.currentUser.role + ")"; color: Theme.textMuted; font.pixelSize: 10 }
            }
        }
    }

    // ================= NOTIFICATION DRAWER ================= //
    Popup {
        id: notifDrawer
        x: window.width - width - 16
        y: 62
        width: 360
        height: 420
        padding: 0
        background: Rectangle { color: Theme.bgCard; radius: 8; border.color: Theme.borderActive; border.width: 1.5 }
        ColumnLayout {
            anchors.fill: parent; spacing: 0
            Rectangle {
                Layout.fillWidth: true; height: 40; color: Theme.bgHeader; radius: 8
                RowLayout {
                    anchors.fill: parent; anchors.margins: 10
                    Text { text: "SYSTEM NOTIFICATIONS"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }
                    Item { Layout.fillWidth: true }
                    ModernButton { text: "Clear"; implicitWidth: 56; implicitHeight: 24; fontSize: 10; onClicked: notifications.clearHistory() }
                }
            }
            ListView {
                Layout.fillWidth: true; Layout.fillHeight: true; clip: true; Layout.margins: 8; spacing: 6
                model: (typeof notifications !== "undefined") ? notifications.history : []
                delegate: Rectangle {
                    width: ListView.view.width; height: 52; radius: 6; color: Theme.bgCardAlt; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 8; spacing: 2
                        RowLayout {
                            Layout.fillWidth: true
                            Text { text: modelData.title; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold; Layout.fillWidth: true }
                            Text { text: modelData.time; color: Theme.textMuted; font.pixelSize: 9; font.family: "Consolas" }
                        }
                        Text { text: modelData.message; color: Theme.textSecondary; font.pixelSize: 10; elide: Text.ElideRight; Layout.fillWidth: true }
                    }
                }
            }
        }
    }

    // ================= LAYOUT & CONNECTED CAMERAS POPOVER ================= //
    Popup {
        id: layoutPopover
        x: Math.min(window.width - width - 16, 340)
        y: 62
        width: 310
        padding: 12
        background: Rectangle { color: Theme.bgCard; radius: 8; border.color: Theme.borderActive; border.width: 1.5 }
        ColumnLayout {
            width: parent ? (layoutPopover.width - 24) : 286; spacing: 10
            Text { text: "GRID LAYOUT"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
            RowLayout {
                Layout.fillWidth: true; spacing: 6
                Repeater {
                    model: ["1x1", "1x2", "2x2", "2x3", "3x3"]
                    delegate: ModernButton {
                        text: modelData
                        active: cameraBridge.layoutMode === modelData
                        Layout.fillWidth: true; implicitHeight: 28; fontSize: 10
                        onClicked: cameraBridge.setLayoutMode(modelData)
                    }
                }
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderMuted }
            Text { text: "CONNECTED CAMERAS (" + cameraBridge.connectedCameras.length + ")"; color: Theme.textPrimary; font.pixelSize: 11; font.weight: Font.Bold }
            Repeater {
                model: cameraBridge.connectedCameras
                delegate: RowLayout {
                    Layout.fillWidth: true; spacing: 6
                    Text {
                        property var liveC: cameraBridge.cameraStates[String(modelData.camId)]
                        text: (liveC ? liveC.name : modelData.name) + " (" + modelData.ip + ")"
                        color: Theme.textSecondary; font.pixelSize: 11; Layout.fillWidth: true; elide: Text.ElideRight
                    }
                    ModernButton { text: "✕"; danger: true; implicitWidth: 28; implicitHeight: 24; fontSize: 10; onClicked: cameraBridge.disconnectCamera(modelData.camId) }
                }
            }
        }
    }

    // ================= SIMPLE VALUE / ROI HIGHLIGHT CONFIG ================= //
    Popup {
        id: hlConfigPopup
        modal: true; focus: true; anchors.centerIn: Overlay.overlay
        width: 380; padding: 14
        background: Rectangle { color: Theme.bgCard; radius: 8; border.color: Theme.borderActive; border.width: 1.5 }
        ColumnLayout {
            width: parent ? (hlConfigPopup.width - 28) : 352; spacing: 10
            Text { text: "ROI HIGHLIGHT / SINGLE VALUE SETTINGS"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
            TextField { id: hlTitleIn; placeholderText: "Custom KPI Title (optional)"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
            ComboBox { id: hlRoiIn; Layout.fillWidth: true; textRole: "roiName"; valueRole: "roiID" }
            ComboBox { id: hlMetricIn; Layout.fillWidth: true; model: ["Max", "Min", "Avg", "VTemp"] }
            RowLayout {
                Layout.fillWidth: true
                Item { Layout.fillWidth: true }
                ModernButton { text: "Cancel"; implicitWidth: 74; onClicked: hlConfigPopup.close() }
                ModernButton {
                    text: "Apply"; primary: true; implicitWidth: 80
                    onClicked: {
                        var item = (hlRoiIn.model && hlRoiIn.currentIndex >= 0) ? hlRoiIn.model[hlRoiIn.currentIndex] : null
                        cameraBridge.setHighlightConfig(item ? (item.cameraID || cameraBridge.activeCamId) : cameraBridge.activeCamId, item ? item.roiID : 0, hlMetricIn.currentText, hlTitleIn.text)
                        hlConfigPopup.close()
                    }
                }
            }
        }
    }

    // ================= MODALS & TOASTS ================= //
    DiscoveryModal { id: discoveryModal }
    CameraSettingsModal { id: camSettingsModal }
    GlobalCamAndLineScanModal { id: globalCamModal }
    RoiSettingsModal { id: roiSettingsModal }
    AlarmAnalysisModal { id: alarmModal }
    PlaybackModal { id: playbackModal }
    IoVisualGlobalModal { id: ioVisualModal }
    ToastOverlay { }
}
