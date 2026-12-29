import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import ".."
import "../components"

Popup {
    id: root
    modal: true
    focus: true
    anchors.centerIn: Overlay.overlay
    width: Math.min(720, parent ? parent.width - 48 : 700)
    height: Math.min(540, parent ? parent.height - 48 : 520)
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property alias initialTab: tabs.currentIndex

    background: Rectangle { color: Theme.bgCard; radius: 10; border.color: Theme.borderActive; border.width: 1.5 }

    function numOr(txt, defVal) {
        var n = parseFloat(txt)
        return isNaN(n) ? defVal : n
    }

    onOpened: {
        if (typeof deviceBridge !== "undefined") {
            var ls = deviceBridge.lineScanConfig
            lsDirCombo.currentIndex = Math.max(0, ["Left", "Right", "Top", "Bottom"].indexOf(ls.direction || "Left"))
            lsTrigCombo.currentIndex = Math.max(0, ["Continuous", "External Edge", "Software"].indexOf(ls.triggerMode || "Continuous"))
            lsXInput.text = String(ls.indexX !== undefined ? ls.indexX : 0)
            lsYInput.text = String(ls.indexY !== undefined ? ls.indexY : 240)
            lsLenInput.text = String(ls.lineLength !== undefined ? ls.lineLength : 640)
            lsSpeedInput.text = String(ls.objectSpeed !== undefined ? ls.objectSpeed : 0.25)
            lsFpsInput.text = String(ls.fps !== undefined ? ls.fps : 30)
            lsLinesInput.text = String(ls.numLines !== undefined ? ls.numLines : 2)
            lsContChk.checked = Boolean(ls.continuous)
            lsEnableChk.checked = ls.enabled !== undefined ? Boolean(ls.enabled) : false
        }
        if (typeof cameraBridge !== "undefined") {
            var gc = cameraBridge.globalCameraConfig
            gPalCombo.currentIndex = Math.max(0, gc.paletteId !== undefined ? gc.paletteId : 0)
            gUnitCombo.currentIndex = (gc.tempUnit === 0) ? 1 : (gc.tempUnit === 2 ? 2 : 0)
            gEmisInput.text = Number(gc.emissivity !== undefined ? gc.emissivity : 1.0).toFixed(2)
            gNucInput.text = String(gc.nucInterval !== undefined ? gc.nucInterval : 10)
            gFontInput.text = String(gc.roiFontSize !== undefined ? gc.roiFontSize : cameraBridge.roiFontSize)
            gInvChk.checked = Boolean(gc.invertPalette)
            gScaleChk.checked = gc.showThermalScale !== false
        }
    }

    ColumnLayout {
        anchors.fill: parent; spacing: 0

        Rectangle {
            Layout.fillWidth: true; height: 48; color: Theme.bgHeader; radius: 10; border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 12; spacing: 10
                Text { text: "tune"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.accentCyan }
                Text { text: "GLOBAL CAMERA SETTINGS & LINE SCAN CONFIGURATION"; color: Theme.textPrimary; font.pixelSize: 13; font.weight: Font.Bold }
                Item { Layout.fillWidth: true }
                ModernButton { text: "✕"; implicitWidth: 34; implicitHeight: 28; onClicked: root.close() }
            }
        }

        TabBar {
            id: tabs; Layout.fillWidth: true
            TabButton { text: "Global Camera Settings (All Cameras)" }
            TabButton { text: "Line Scan Configuration" }
        }

        StackLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; currentIndex: tabs.currentIndex

            // TAB 0: GLOBAL CAMERA SETTINGS
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 16; spacing: 12
                Text { text: "Applied simultaneously to every connected thermal camera:"; color: Theme.textSecondary; font.pixelSize: 11 }
                GridLayout {
                    columns: 2; columnSpacing: 14; rowSpacing: 10; Layout.fillWidth: true
                    Text { text: "Color Palette"; color: Theme.textSecondary; font.pixelSize: 11 }
                    ComboBox { id: gPalCombo; Layout.fillWidth: true; model: (typeof cameraBridge !== "undefined") ? cameraBridge.paletteOptions : []; textRole: "name"; valueRole: "id" }

                    Text { text: "Temperature Unit"; color: Theme.textSecondary; font.pixelSize: 11 }
                    ComboBox { id: gUnitCombo; Layout.fillWidth: true; model: ["Celsius (°C)", "Fahrenheit (°F)", "Kelvin (K)"] }

                    Text { text: "Emissivity (0.01 - 1.0)"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: gEmisInput; text: "1.00"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    Text { text: "Auto NUC Interval (min)"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: gNucInput; text: "10"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    Text { text: "ROI Label Font Size (px)"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: gFontInput; text: "11"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    CheckBox { id: gInvChk; text: "Invert Color Palette" }
                    CheckBox { id: gScaleChk; text: "Display Thermal Scale Bar"; checked: true }
                }
                Item { Layout.fillHeight: true }
                RowLayout {
                    Layout.fillWidth: true
                    Item { Layout.fillWidth: true }
                    ModernButton {
                        text: "Apply to All Cameras"; primary: true; implicitHeight: 34
                        onClicked: {
                            var u = gUnitCombo.currentIndex === 1 ? 0 : (gUnitCombo.currentIndex === 2 ? 2 : 1)
                            cameraBridge.applyGlobalCameraSettings({
                                paletteId: gPalCombo.currentIndex,
                                tempUnit: u,
                                emissivity: root.numOr(gEmisInput.text, 1.0),
                                nucInterval: Math.max(1, Math.round(root.numOr(gNucInput.text, 10))),
                                roiFontSize: Math.max(8, Math.round(root.numOr(gFontInput.text, 11))),
                                invertPalette: gInvChk.checked,
                                showThermalScale: gScaleChk.checked
                            })
                            root.close()
                        }
                    }
                }
            }

            // TAB 1: LINE SCAN CONFIGURATION (configLS.xml parity)
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 16; spacing: 12
                GridLayout {
                    columns: 4; columnSpacing: 12; rowSpacing: 10; Layout.fillWidth: true
                    Text { text: "Scan Direction"; color: Theme.textSecondary; font.pixelSize: 11 }
                    ComboBox { id: lsDirCombo; Layout.fillWidth: true; model: ["Left", "Right", "Top", "Bottom"] }

                    Text { text: "Trigger Mode"; color: Theme.textSecondary; font.pixelSize: 11 }
                    ComboBox { id: lsTrigCombo; Layout.fillWidth: true; model: ["Continuous", "External Edge", "Software"] }

                    Text { text: "Index X (px)"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: lsXInput; text: "0"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    Text { text: "Index Y (px)"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: lsYInput; text: "240"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    Text { text: "Line Length (px)"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: lsLenInput; text: "640"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    Text { text: "Object Speed (m/s)"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: lsSpeedInput; text: "0.25"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    Text { text: "Line FPS"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: lsFpsInput; text: "30"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    Text { text: "Num of Lines"; color: Theme.textSecondary; font.pixelSize: 11 }
                    TextField { id: lsLinesInput; text: "2"; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                    CheckBox { id: lsContChk; text: "Continuous Waterfall"; checked: true }
                    CheckBox { id: lsEnableChk; text: "Enable LineScan Now"; checked: true }
                }
                Item { Layout.fillHeight: true }
                RowLayout {
                    Layout.fillWidth: true
                    Item { Layout.fillWidth: true }
                    ModernButton {
                        text: "Disable LineScan"; implicitHeight: 32
                        onClicked: {
                            deviceBridge.saveLineScanConfig({ enabled: false, indexY: Math.round(root.numOr(lsYInput.text, 240)) })
                            root.close()
                        }
                    }
                    ModernButton {
                        text: "Apply LineScan"; primary: true; implicitHeight: 32
                        onClicked: {
                            deviceBridge.saveLineScanConfig({
                                direction: lsDirCombo.currentText,
                                triggerMode: lsTrigCombo.currentText,
                                indexX: Math.round(root.numOr(lsXInput.text, 0)),
                                indexY: Math.round(root.numOr(lsYInput.text, 240)),
                                lineLength: Math.round(root.numOr(lsLenInput.text, 640)),
                                objectSpeed: root.numOr(lsSpeedInput.text, 0.25),
                                fps: Math.round(root.numOr(lsFpsInput.text, 30)),
                                numLines: Math.round(root.numOr(lsLinesInput.text, 2)),
                                continuous: lsContChk.checked,
                                enabled: lsEnableChk.checked
                            })
                            root.close()
                        }
                    }
                }
            }
        }
    }
}
