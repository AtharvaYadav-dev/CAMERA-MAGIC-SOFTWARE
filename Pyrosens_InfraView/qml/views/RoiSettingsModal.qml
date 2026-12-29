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
    width: 520
    height: 520
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property int targetRoiId: -1
    property string savedLabelColor: "#FFFFFF"
    property string savedAlarmColor: "#EF4444"

    function numOr(txt, defVal) {
        var n = parseFloat(txt)
        return isNaN(n) ? defVal : n
    }

    function setColorCombo(combo, hexVal) {
        var norm = String(hexVal || "#00E5FF").toUpperCase()
        var presets = ["#00E5FF", "#10B981", "#F59E0B", "#EF4444", "#A855F7", "#FFFFFF", "#3B82F6"]
        var idx = presets.indexOf(norm)
        if (idx < 0) {
            presets.unshift(norm)
            idx = 0
        }
        combo.model = presets
        combo.currentIndex = idx
    }

    function loadRoi(rid) {
        targetRoiId = rid
        if (typeof cameraBridge === "undefined") return
        var p = cameraBridge.getRoiProperties(rid)
        if (!p || !p.roiID) return
        roiNameInput.text = p.defineName || p.roiName || ""
        emissivityInput.text = Number(p.emissivity !== undefined ? p.emissivity : 1.0).toFixed(2)
        distInput.text = Number(p.distance !== undefined ? p.distance : 1.0).toFixed(1)
        showMinCheck.checked = p.displayMin !== 0
        showAvgCheck.checked = p.displayAvg !== 0
        showMaxCheck.checked = p.displayMax !== 0
        showHotColdCheck.checked = p.displayHotCold !== 0
        hideRoiCheck.checked = p.isHidden === 1
        hideNameCheck.checked = p.hideName === 1
        savedLabelColor = p.labelColor || "#FFFFFF"
        savedAlarmColor = p.alarmColor || "#EF4444"
        setColorCombo(boundaryCombo, p.boundaryColor || "#00E5FF")
        setColorCombo(chartColorCombo, p.chartColor || "#00E5FF")
        chartSrcCombo.currentIndex = Math.max(0, Math.min(2, parseInt(p.chartSource !== undefined ? p.chartSource : "2")))
        open()
    }

    background: Rectangle { color: Theme.bgCard; radius: 10; border.color: Theme.borderActive; border.width: 1.5 }

    ColumnLayout {
        anchors.fill: parent; spacing: 0

        Rectangle {
            Layout.fillWidth: true; height: 46; color: Theme.bgHeader; radius: 10; border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 12
                Text { text: "crop_free"; font.family: "Material Icons"; font.pixelSize: 18; color: Theme.accentCyan }
                Text { text: "ROI PROPERTIES & DISPLAY SETTINGS"; color: Theme.textPrimary; font.pixelSize: 13; font.weight: Font.Bold }
                Item { Layout.fillWidth: true }
                ModernButton { text: "✕"; implicitWidth: 34; implicitHeight: 28; onClicked: root.close() }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: 16; spacing: 10

            GridLayout {
                columns: 2; columnSpacing: 12; rowSpacing: 8; Layout.fillWidth: true
                Text { text: "ROI Label Name"; color: Theme.textSecondary; font.pixelSize: 11 }
                TextField { id: roiNameInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                Text { text: "Emissivity (0.01 - 1.0)"; color: Theme.textSecondary; font.pixelSize: 11 }
                TextField { id: emissivityInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                Text { text: "Target Distance (m)"; color: Theme.textSecondary; font.pixelSize: 11 }
                TextField { id: distInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                Text { text: "Boundary Color"; color: Theme.textSecondary; font.pixelSize: 11 }
                ComboBox { id: boundaryCombo; Layout.fillWidth: true; model: ["#00E5FF", "#10B981", "#F59E0B", "#EF4444", "#A855F7", "#FFFFFF", "#3B82F6"] }

                Text { text: "Chart Line Color"; color: Theme.textSecondary; font.pixelSize: 11 }
                ComboBox { id: chartColorCombo; Layout.fillWidth: true; model: ["#00E5FF", "#10B981", "#F59E0B", "#EF4444", "#A855F7", "#FFFFFF", "#3B82F6"] }

                Text { text: "Chart Temp Source"; color: Theme.textSecondary; font.pixelSize: 11 }
                ComboBox { id: chartSrcCombo; Layout.fillWidth: true; model: ["Min Temperature", "Avg Temperature", "Max Temperature"] }
            }

            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.borderMuted }

            GridLayout {
                columns: 2; Layout.fillWidth: true
                CheckBox { id: showMaxCheck; text: "Display Max Temp"; checked: true }
                CheckBox { id: showAvgCheck; text: "Display Avg Temp"; checked: true }
                CheckBox { id: showMinCheck; text: "Display Min Temp"; checked: true }
                CheckBox { id: showHotColdCheck; text: "Display Hot/Cold Marker"; checked: true }
                CheckBox { id: hideNameCheck; text: "Hide ROI Name" }
                CheckBox { id: hideRoiCheck; text: "Hide Entire ROI" }
            }

            Item { Layout.fillHeight: true }
        }

        Rectangle {
            Layout.fillWidth: true; height: 52; color: Theme.bgHeader; border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 8
                ModernButton {
                    text: "Delete ROI"; danger: true; implicitWidth: 96
                    onClicked: { cameraBridge.deleteRoi(targetRoiId); root.close() }
                }
                Item { Layout.fillWidth: true }
                ModernButton { text: "Cancel"; implicitWidth: 80; onClicked: root.close() }
                ModernButton {
                    text: "Save"; primary: true; implicitWidth: 96
                    onClicked: {
                        cameraBridge.saveRoiProperties(targetRoiId, {
                            defineName: roiNameInput.text,
                            emissivity: root.numOr(emissivityInput.text, 1.0),
                            distance: root.numOr(distInput.text, 1.0),
                            displayMin: showMinCheck.checked ? 1 : 0,
                            displayAvg: showAvgCheck.checked ? 1 : 0,
                            displayMax: showMaxCheck.checked ? 1 : 0,
                            displayHotCold: showHotColdCheck.checked ? 1 : 0,
                            isHidden: hideRoiCheck.checked ? 1 : 0,
                            hideName: hideNameCheck.checked ? 1 : 0,
                            boundaryColor: boundaryCombo.currentText,
                            labelColor: root.savedLabelColor,
                            alarmColor: root.savedAlarmColor,
                            chartColor: chartColorCombo.currentText,
                            chartSource: String(chartSrcCombo.currentIndex)
                        })
                        root.close()
                    }
                }
            }
        }
    }
}
