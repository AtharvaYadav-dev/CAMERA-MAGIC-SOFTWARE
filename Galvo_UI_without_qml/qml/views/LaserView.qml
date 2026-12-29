import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Item {
    id: root

    property bool isRedOn: (typeof galvo !== "undefined" && galvo) ? galvo.redPointerOn : false
    property bool isLaserOn: (typeof galvo !== "undefined" && galvo) ? galvo.isLaserFiring : false

    // Shared parameter slider with explicit implicitHeight so Qt 6 Basic style
    // never collapses Layout height to 0 (which made the slider unclickable/undraggable).
    component LaserParamSlider: Slider {
        id: sld
        property color accentColor: Theme.accentCyan
        Layout.fillWidth: true
        Layout.preferredHeight: 28
        implicitWidth: 240
        implicitHeight: 28
        padding: 4

        background: Rectangle {
            x: sld.leftPadding
            y: sld.topPadding + (sld.availableHeight - height) / 2
            implicitWidth: 200
            implicitHeight: 6
            width: sld.availableWidth
            height: implicitHeight
            radius: 3
            color: Theme.isDark ? "#17233D" : "#E2E8F0"

            Rectangle {
                width: sld.visualPosition * parent.width
                height: parent.height
                radius: 3
                color: sld.accentColor
            }
        }

        handle: Rectangle {
            x: sld.leftPadding + sld.visualPosition * (sld.availableWidth - width)
            y: sld.topPadding + (sld.availableHeight - height) / 2
            implicitWidth: 18
            implicitHeight: 18
            width: implicitWidth
            height: implicitHeight
            radius: 9
            color: sld.pressed ? "#FFFFFF" : sld.accentColor
            border.color: Theme.isDark ? "#0A0F1D" : "#FFFFFF"
            border.width: 2
        }
    }

    Connections {
        target: (typeof galvo !== "undefined" && galvo) ? galvo : null
        function onRedPointerChanged(on) { root.isRedOn = on }
        function onLaserStateChanged(firing) { root.isLaserOn = firing }
        function onParametersChanged() {
            if (typeof galvo !== "undefined" && galvo) {
                root.isRedOn = galvo.redPointerOn
                root.isLaserOn = galvo.isLaserFiring
                if (!powerSlider.pressed && galvo.power > 0 && Math.abs(powerSlider.value - galvo.power) >= 0.5)
                    powerSlider.value = galvo.power
                if (!speedSlider.pressed && Math.abs(speedSlider.value - galvo.speed) >= 0.5)
                    speedSlider.value = galvo.speed
                if (!jumpSlider.pressed && Math.abs(jumpSlider.value - galvo.jumpSpeed) >= 0.5)
                    jumpSlider.value = galvo.jumpSpeed
            }
        }
    }

    ScrollView {
        anchors.fill: parent
        contentWidth: availableWidth
        clip: true

        ColumnLayout {
            width: parent.width
            spacing: 16

            // ================= 1. ACTIVE EMISSION / STATUS BANNER ================= //
            Rectangle {
                Layout.fillWidth: true
                height: 52
                radius: 8
                color: root.isLaserOn 
                       ? (Theme.isDark ? "#381216" : "#FEE2E2")
                       : (root.isRedOn 
                          ? (Theme.isDark ? "#2E200C" : "#FEF3C7") 
                          : (Theme.isDark ? "#10192D" : "#F1F5F9"))
                border.color: root.isLaserOn 
                              ? "#EF4444" 
                              : (root.isRedOn ? "#EF4444" : Theme.border)
                border.width: (root.isLaserOn || root.isRedOn) ? 1.5 : 1

                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 12

                    Rectangle {
                        width: 12
                        height: 12
                        radius: 6
                        color: root.isLaserOn 
                               ? "#EF4444" 
                               : (root.isRedOn ? "#EF4444" : "#10B981")

                        SequentialAnimation on opacity {
                            running: root.isLaserOn || root.isRedOn
                            loops: Animation.Infinite
                            PropertyAnimation { from: 1.0; to: 0.25; duration: 320 }
                            PropertyAnimation { from: 0.25; to: 1.0; duration: 320 }
                        }
                    }

                    Text {
                        text: root.isLaserOn
                              ? "⚠️ MAIN LASER EMISSION ACTIVE — BEAM FIRING"
                              : (root.isRedOn 
                                 ? "🔴 GUIDE RED POINTER ACTIVE" 
                                 : "Laser Standby / Ready")
                        color: root.isLaserOn 
                               ? "#EF4444" 
                               : (root.isRedOn ? "#EF4444" : Theme.textPrimary)
                        font.pixelSize: 13
                        font.weight: Font.Bold
                    }

                    Item { Layout.fillWidth: true }

                    Text {
                        text: (typeof galvo !== "undefined" && galvo) ? galvo.statusMessage : "Ready"
                        color: Theme.textSecondary
                        font.pixelSize: 12
                    }
                }
            }

            // ================= 2. MAIN 2-COLUMN PARAMETERS & CONTROLS ================= //
            RowLayout {
                Layout.fillWidth: true
                spacing: 16
                Layout.alignment: Qt.AlignTop

                // ---------------- COLUMN 1: LASER OPERATING PARAMETERS ---------------- //
                Rectangle {
                    Layout.fillWidth: true
                    Layout.minimumHeight: 460
                    color: Theme.bgCard
                    radius: 10
                    border.color: Theme.border
                    border.width: 1

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 20
                        spacing: 18

                        // Section Header
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                text: "tune"
                                font.family: "Material Icons"
                                font.pixelSize: 18
                                color: Theme.accentCyan
                            }
                            Text {
                                text: "LASER OPERATING PARAMETERS"
                                color: Theme.textSecondary
                                font.pixelSize: 12
                                font.weight: Font.Bold
                                font.letterSpacing: 0.5
                            }
                        }

                        // 1. LASER POWER (%)
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 6

                            RowLayout {
                                Layout.fillWidth: true
                                RowLayout {
                                    spacing: 6
                                    Text {
                                        text: "flash_on"
                                        font.family: "Material Icons"
                                        font.pixelSize: 16
                                        color: "#F59E0B"
                                    }
                                    Text {
                                        text: "1. Laser Power (%)"
                                        color: Theme.textPrimary
                                        font.pixelSize: 13
                                        font.weight: Font.DemiBold
                                    }
                                }
                                Item { Layout.fillWidth: true }
                                Rectangle {
                                    width: 72; height: 26; radius: 5
                                    color: Theme.isDark ? "#17233D" : "#E2E8F0"
                                    border.color: Theme.accentCyan
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        text: (typeof galvo !== "undefined" && galvo && galvo.power > 0 ? galvo.power.toFixed(0) : "20") + " %"
                                        color: Theme.accentCyan
                                        font.pixelSize: 13
                                        font.weight: Font.Bold
                                    }
                                }
                            }

                            LaserParamSlider {
                                id: powerSlider
                                accentColor: "#F59E0B"
                                from: 5; to: 100; stepSize: 1
                                value: (typeof galvo !== "undefined" && galvo && galvo.power > 0) ? galvo.power : 20
                                onMoved: if (typeof galvo !== "undefined" && galvo) galvo.setPower(value)
                                onPressedChanged: if (!pressed && typeof galvo !== "undefined" && galvo) galvo.setPower(value)
                            }
                        }

                        // 2. MARKING SPEED (mm/s)
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 6

                            RowLayout {
                                Layout.fillWidth: true
                                RowLayout {
                                    spacing: 6
                                    Text {
                                        text: "speed"
                                        font.family: "Material Icons"
                                        font.pixelSize: 16
                                        color: Theme.accentCyan
                                    }
                                    Text {
                                        text: "2. Marking Speed (mm/s)"
                                        color: Theme.textPrimary
                                        font.pixelSize: 13
                                        font.weight: Font.DemiBold
                                    }
                                }
                                Item { Layout.fillWidth: true }
                                Rectangle {
                                    width: 88; height: 26; radius: 5
                                    color: Theme.isDark ? "#17233D" : "#E2E8F0"
                                    border.color: Theme.accentCyan
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        text: (typeof galvo !== "undefined" && galvo ? galvo.speed.toFixed(0) : "1000") + " mm/s"
                                        color: Theme.accentCyan
                                        font.pixelSize: 13
                                        font.weight: Font.Bold
                                    }
                                }
                            }

                            LaserParamSlider {
                                id: speedSlider
                                accentColor: Theme.accentCyan
                                from: 10; to: 5000; stepSize: 10
                                value: typeof galvo !== "undefined" && galvo ? galvo.speed : 1000
                                onMoved: if (typeof galvo !== "undefined" && galvo) galvo.setSpeed(value)
                                onPressedChanged: if (!pressed && typeof galvo !== "undefined" && galvo) galvo.setSpeed(value)
                            }
                        }

                        // 3. JUMP SPEED (mm/s)
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 6

                            RowLayout {
                                Layout.fillWidth: true
                                RowLayout {
                                    spacing: 6
                                    Text {
                                        text: "fast_forward"
                                        font.family: "Material Icons"
                                        font.pixelSize: 16
                                        color: "#10B981"
                                    }
                                    Text {
                                        text: "3. Jump Speed (mm/s)"
                                        color: Theme.textPrimary
                                        font.pixelSize: 13
                                        font.weight: Font.DemiBold
                                    }
                                }
                                Item { Layout.fillWidth: true }
                                Rectangle {
                                    width: 88; height: 26; radius: 5
                                    color: Theme.isDark ? "#17233D" : "#E2E8F0"
                                    border.color: "#10B981"
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        text: (typeof galvo !== "undefined" && galvo ? galvo.jumpSpeed.toFixed(0) : "2000") + " mm/s"
                                        color: "#10B981"
                                        font.pixelSize: 13
                                        font.weight: Font.Bold
                                    }
                                }
                            }

                            LaserParamSlider {
                                id: jumpSlider
                                accentColor: "#10B981"
                                from: 50; to: 8000; stepSize: 50
                                value: typeof galvo !== "undefined" && galvo ? galvo.jumpSpeed : 2000
                                onMoved: if (typeof galvo !== "undefined" && galvo) galvo.setJumpSpeed(value)
                                onPressedChanged: if (!pressed && typeof galvo !== "undefined" && galvo) galvo.setJumpSpeed(value)
                            }
                        }
                    }
                }

                // ---------------- COLUMN 2: HARDWARE EMISSION & ALIGNMENT ---------------- //
                Rectangle {
                    Layout.preferredWidth: 380
                    Layout.minimumHeight: 460
                    color: Theme.bgCard
                    radius: 10
                    border.color: Theme.border
                    border.width: 1

                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: 20
                        spacing: 16

                        // Header
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 8
                            Text {
                                text: "settings_remote"
                                font.family: "Material Icons"
                                font.pixelSize: 18
                                color: Theme.accentAmber
                            }
                            Text {
                                text: "TESTING & HARDWARE CONTROL"
                                color: Theme.textSecondary
                                font.pixelSize: 12
                                font.weight: Font.Bold
                                font.letterSpacing: 0.5
                            }
                        }

                        // 1. RED DOT ON / OFF CARD
                        Rectangle {
                            Layout.fillWidth: true
                            height: 78
                            radius: 8
                            color: Theme.isDark ? "#141F36" : "#F8FAFC"
                            border.color: root.isRedOn ? "#EF4444" : Theme.border
                            border.width: root.isRedOn ? 1.5 : 1

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 10
                                spacing: 8

                                RowLayout {
                                    Layout.fillWidth: true
                                    RowLayout {
                                        spacing: 6
                                        Text {
                                            text: "fiber_manual_record"
                                            font.family: "Material Icons"
                                            font.pixelSize: 14
                                            color: root.isRedOn ? "#EF4444" : Theme.textMuted
                                        }
                                        Text {
                                            text: "Red Dot Guide Pointer"
                                            color: Theme.textPrimary
                                            font.pixelSize: 12
                                            font.weight: Font.Bold
                                        }
                                    }
                                    Item { Layout.fillWidth: true }
                                    Rectangle {
                                        width: root.isRedOn ? 62 : 54; height: 20; radius: 10
                                        color: root.isRedOn ? "#450A0A" : (Theme.isDark ? "#1E2C4A" : "#E2E8F0")
                                        border.color: root.isRedOn ? "#EF4444" : "transparent"
                                        Text {
                                            anchors.centerIn: parent
                                            text: root.isRedOn ? "ACTIVE" : "OFF"
                                            color: root.isRedOn ? "#EF4444" : Theme.textMuted
                                            font.pixelSize: 10
                                            font.weight: Font.Bold
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8

                                    // RED DOT ON BUTTON
                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: 34
                                        radius: 6
                                        color: root.isRedOn
                                               ? (redOnMouse.pressed ? "#B91C1C" : (redOnMouse.containsMouse ? "#DC2626" : "#EF4444"))
                                               : (redOnMouse.containsMouse ? (Theme.isDark ? "#28344E" : "#E2E8F0") : (Theme.isDark ? "#1A2640" : "#F1F5F9"))
                                        border.color: root.isRedOn ? "#EF4444" : Theme.border
                                        border.width: root.isRedOn ? 1.5 : 1

                                        RowLayout {
                                            anchors.centerIn: parent
                                            spacing: 6
                                            Text {
                                                text: "play_arrow"
                                                font.family: "Material Icons"
                                                font.pixelSize: 14
                                                color: root.isRedOn ? "#FFFFFF" : Theme.textPrimary
                                            }
                                            Text {
                                                text: "Turn ON"
                                                color: root.isRedOn ? "#FFFFFF" : Theme.textPrimary
                                                font.pixelSize: 12
                                                font.weight: Font.Bold
                                            }
                                        }

                                        MouseArea {
                                            id: redOnMouse
                                             anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: if (typeof galvo !== "undefined" && galvo) galvo.turnRedPointerOn()
                                        }
                                    }

                                    // RED DOT OFF BUTTON
                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: 34
                                        radius: 6
                                        color: !root.isRedOn
                                               ? (redOffMouse.pressed ? "#0369A1" : (redOffMouse.containsMouse ? "#0284C7" : "#0EA5E9"))
                                               : (redOffMouse.containsMouse ? (Theme.isDark ? "#28344E" : "#E2E8F0") : (Theme.isDark ? "#1A2640" : "#F1F5F9"))
                                        border.color: !root.isRedOn ? "#38BDF8" : Theme.border
                                        border.width: !root.isRedOn ? 1.5 : 1

                                        RowLayout {
                                            anchors.centerIn: parent
                                            spacing: 6
                                            Text {
                                                text: "stop"
                                                font.family: "Material Icons"
                                                font.pixelSize: 14
                                                color: !root.isRedOn ? "#FFFFFF" : Theme.textMuted
                                            }
                                            Text {
                                                text: "Turn OFF"
                                                color: !root.isRedOn ? "#FFFFFF" : Theme.textMuted
                                                font.pixelSize: 12
                                                font.weight: Font.Bold
                                            }
                                        }

                                        MouseArea {
                                            id: redOffMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: if (typeof galvo !== "undefined" && galvo) galvo.turnRedPointerOff()
                                        }
                                    }
                                }
                            }
                        }

                        // 2. MAIN LASER ON / OFF CARD
                        Rectangle {
                            Layout.fillWidth: true
                            height: 78
                            radius: 8
                            color: Theme.isDark ? "#141F36" : "#F8FAFC"
                            border.color: root.isLaserOn ? "#EF4444" : Theme.border
                            border.width: root.isLaserOn ? 1.5 : 1

                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: 10
                                spacing: 8

                                RowLayout {
                                    Layout.fillWidth: true
                                    RowLayout {
                                        spacing: 6
                                        Text {
                                            text: "bolt"
                                            font.family: "Material Icons"
                                            font.pixelSize: 15
                                            color: root.isLaserOn ? "#EF4444" : Theme.textMuted
                                        }
                                        Text {
                                            text: "Main Laser Emission"
                                            color: Theme.textPrimary
                                            font.pixelSize: 12
                                            font.weight: Font.Bold
                                        }
                                    }
                                    Item { Layout.fillWidth: true }
                                    Rectangle {
                                        width: 58; height: 20; radius: 10
                                        color: root.isLaserOn ? "#450A0A" : (Theme.isDark ? "#1E2C4A" : "#E2E8F0")
                                        border.color: root.isLaserOn ? "#EF4444" : "transparent"
                                        Text {
                                            anchors.centerIn: parent
                                            text: root.isLaserOn ? "FIRING" : "OFF"
                                            color: root.isLaserOn ? "#EF4444" : Theme.textMuted
                                            font.pixelSize: 10
                                            font.weight: Font.Bold
                                        }
                                    }
                                }

                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: 8

                                    // MAIN LASER ON BUTTON
                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: 34
                                        radius: 6
                                        color: root.isLaserOn
                                               ? (laserOnMouse.pressed ? "#991B1B" : (laserOnMouse.containsMouse ? "#B91C1C" : "#DC2626"))
                                               : (laserOnMouse.containsMouse ? (Theme.isDark ? "#28344E" : "#E2E8F0") : (Theme.isDark ? "#1A2640" : "#F1F5F9"))
                                        border.color: root.isLaserOn ? "#EF4444" : Theme.border
                                        border.width: root.isLaserOn ? 1.5 : 1

                                        RowLayout {
                                            anchors.centerIn: parent
                                            spacing: 6
                                            Text {
                                                text: "flash_on"
                                                font.family: "Material Icons"
                                                font.pixelSize: 14
                                                color: root.isLaserOn ? "#FFFFFF" : Theme.textPrimary
                                            }
                                            Text {
                                                text: "Laser ON"
                                                color: root.isLaserOn ? "#FFFFFF" : Theme.textPrimary
                                                font.pixelSize: 12
                                                font.weight: Font.Bold
                                            }
                                        }

                                        MouseArea {
                                            id: laserOnMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: if (typeof galvo !== "undefined" && galvo) galvo.turnLaserOn()
                                        }
                                    }

                                    // MAIN LASER OFF BUTTON
                                    Rectangle {
                                        Layout.fillWidth: true
                                        height: 34
                                        radius: 6
                                        color: !root.isLaserOn
                                               ? (laserOffMouse.pressed ? "#15803D" : (laserOffMouse.containsMouse ? "#16A34A" : "#10B981"))
                                               : (laserOffMouse.containsMouse ? (Theme.isDark ? "#28344E" : "#E2E8F0") : (Theme.isDark ? "#1A2640" : "#F1F5F9"))
                                        border.color: !root.isLaserOn ? "#34D399" : Theme.border
                                        border.width: !root.isLaserOn ? 1.5 : 1

                                        RowLayout {
                                            anchors.centerIn: parent
                                            spacing: 6
                                            Text {
                                                text: "power_settings_new"
                                                font.family: "Material Icons"
                                                font.pixelSize: 14
                                                color: !root.isLaserOn ? "#FFFFFF" : Theme.textMuted
                                            }
                                            Text {
                                                text: "Laser OFF"
                                                color: !root.isLaserOn ? "#FFFFFF" : Theme.textMuted
                                                font.pixelSize: 12
                                                font.weight: Font.Bold
                                            }
                                        }

                                        MouseArea {
                                            id: laserOffMouse
                                            anchors.fill: parent
                                            hoverEnabled: true
                                            cursorShape: Qt.PointingHandCursor
                                            onClicked: if (typeof galvo !== "undefined" && galvo) galvo.turnLaserOff()
                                        }
                                    }
                                }
                            }
                        }

                        // 3. CENTER MIRRORS (HOME)
                        ModernButton {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 44
                            text: "🎯 Center Galvo Mirrors (Home)"
                            primary: true
                            onClicked: if (typeof galvo !== "undefined" && galvo) galvo.homeGalvo()
                        }

                        Rectangle {
                            Layout.fillWidth: true
                            height: 1
                            color: Theme.border
                        }

                        Item { Layout.fillHeight: true }

                        // 4. EMERGENCY LASER ABORT
                        ModernButton {
                            Layout.fillWidth: true
                            Layout.preferredHeight: 52
                            text: "🛑 EMERGENCY LASER ABORT"
                            danger: true
                            onClicked: if (typeof galvo !== "undefined" && galvo) galvo.emergencyStop()
                        }
                    }
                }
            }
        }
    }
}
