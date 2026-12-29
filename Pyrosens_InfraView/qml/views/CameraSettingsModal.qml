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
    width: Math.min(820, parent ? parent.width - 48 : 800)
    height: Math.min(680, parent ? parent.height - 48 : 650)
    padding: 0
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

    property int targetCamId: 1
    property var camData: ({})

    function numOr(txt, defVal) {
        var n = parseFloat(txt)
        return isNaN(n) ? defVal : n
    }

    function loadForCamera(cid) {
        targetCamId = cid
        camData = ({})
        if (typeof cameraBridge === "undefined") return
        var list = cameraBridge.connectedCameras
        for (var i = 0; i < list.length; i++) {
            if (list[i].camId === cid) {
                camData = list[i]
                break
            }
        }
        nameInput.text = camData.name || "Camera"
        rangeCombo.currentIndex = camData.tempRangeIdx !== undefined ? camData.tempRangeIdx : 0
        emissivityInput.text = Number(camData.emissivity !== undefined ? camData.emissivity : 1.0).toFixed(2)
        emisPresetCombo.currentIndex = 0
        unitCombo.currentIndex = (camData.tempUnit === 0) ? 1 : (camData.tempUnit === 2 ? 2 : 0)
        autoNucCheck.checked = Boolean(camData.autoNuc)
        nucIntervalInput.text = String(camData.nucInterval !== undefined ? camData.nucInterval : 10)
        paletteCombo.currentIndex = Math.max(0, camData.paletteId !== undefined ? camData.paletteId : 0)
        invertCheck.checked = Boolean(camData.invertPalette)
        autoSpanCheck.checked = Boolean(camData.autoSpan)
        spanLowInput.text = String(camData.spanMinDisp !== undefined ? camData.spanMinDisp : 0)
        spanHighInput.text = String(camData.spanMaxDisp !== undefined ? camData.spanMaxDisp : 150)
        flipCheck.checked = Boolean(camData.flip)
        mirrorCheck.checked = Boolean(camData.mirror)
        hudStatus.checked = camData.showStatus !== false
        hudMin.checked = camData.showMinTemp !== false
        hudMax.checked = camData.showMaxTemp !== false
        hudVtemp.checked = camData.showVTemp !== false
        hudFps.checked = camData.showFps !== false
        hudScale.checked = camData.showThermalScale !== false
        hudFocus.checked = camData.showOpticalFocus !== false
        hudZoom.checked = camData.showDigitalZoom !== false
        hudFit.checked = camData.showFitDisplay !== false
        hudMirror.checked = camData.showMirror !== false
        hudFlip.checked = camData.showFlip !== false
        hudInvert.checked = camData.showInvertPalette !== false
        hudPalette.checked = camData.showColorPalette !== false
        hudUnit.checked = camData.showTempUnit !== false
        hudIso.checked = camData.showIsotherm !== false
        isoListView.model = cameraBridge.getIsotherms(cid)
        open()
    }

    Connections {
        target: typeof cameraBridge !== "undefined" ? cameraBridge : null
        function onIsothermsChanged() {
            if (root.visible) isoListView.model = cameraBridge.getIsotherms(root.targetCamId)
        }
    }

    background: Rectangle {
        color: Theme.bgCard; radius: 10; border.color: Theme.borderActive; border.width: 1.5
    }

    ColumnLayout {
        anchors.fill: parent; spacing: 0

        Rectangle {
            Layout.fillWidth: true; height: 48; color: Theme.bgHeader; radius: 10
            border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 12
                Text { text: "tune"; font.family: "Material Icons"; font.pixelSize: 20; color: Theme.accentCyan }
                Text { text: "CAMERA SETTINGS — " + (camData.name || ""); color: Theme.textPrimary; font.pixelSize: 13; font.weight: Font.Bold }
                Item { Layout.fillWidth: true }
                ModernButton { text: "✕"; implicitWidth: 34; implicitHeight: 28; onClicked: root.close() }
            }
        }

        ScrollView {
            Layout.fillWidth: true; Layout.fillHeight: true; contentWidth: availableWidth; clip: true

            ColumnLayout {
                width: parent.width; spacing: 12

                // Radiometric & Thermal Parameters
                Rectangle {
                    Layout.fillWidth: true; Layout.margins: 14
                    implicitHeight: radGrid.implicitHeight + 56
                    color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 12; spacing: 10
                        Text { text: "RADIOMETRIC & CALIBRATION PARAMETERS"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                        GridLayout {
                            id: radGrid; columns: 4; columnSpacing: 12; rowSpacing: 8; Layout.fillWidth: true

                            Text { text: "Camera Name"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { id: nameInput; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                            Text { text: "Temp Range"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { id: rangeCombo; Layout.fillWidth: true; model: (typeof cameraBridge !== "undefined") ? cameraBridge.tempRangeOptions : []; textRole: "label"; valueRole: "id" }

                            Text { text: "Emissivity (0.01-1.0)"; color: Theme.textSecondary; font.pixelSize: 11 }
                            RowLayout {
                                Layout.fillWidth: true; spacing: 6
                                TextField { id: emissivityInput; Layout.preferredWidth: 70; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                                ComboBox {
                                    id: emisPresetCombo
                                    Layout.fillWidth: true; model: (typeof cameraBridge !== "undefined") ? cameraBridge.emissivityPresets : []
                                    textRole: "label"; valueRole: "value"
                                    onActivated: if (currentIndex > 0) emissivityInput.text = Number(currentValue).toFixed(2)
                                }
                            }

                            Text { text: "Temp Unit"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { id: unitCombo; Layout.fillWidth: true; model: ["Celsius (°C)", "Fahrenheit (°F)", "Kelvin (K)"] }

                            CheckBox { id: autoNucCheck; text: "Auto NUC"; checked: true }
                            RowLayout {
                                Text { text: "NUC (min):"; color: Theme.textSecondary; font.pixelSize: 11 }
                                TextField { id: nucIntervalInput; Layout.preferredWidth: 60; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            }
                            Text { text: "IP / Serial"; color: Theme.textSecondary; font.pixelSize: 11 }
                            Text { text: (camData.ip || "") + " / " + (camData.serial || ""); color: Theme.textMuted; font.pixelSize: 10; font.family: "Consolas" }
                        }
                    }
                }

                // Display, Palette, Span & Orientation
                Rectangle {
                    Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14
                    implicitHeight: dispGrid.implicitHeight + 56
                    color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 12; spacing: 10
                        Text { text: "PALETTE, SPAN & IMAGE ORIENTATION"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                        GridLayout {
                            id: dispGrid; columns: 4; columnSpacing: 12; rowSpacing: 8; Layout.fillWidth: true

                            Text { text: "Color Palette"; color: Theme.textSecondary; font.pixelSize: 11 }
                            ComboBox { id: paletteCombo; Layout.fillWidth: true; model: (typeof cameraBridge !== "undefined") ? cameraBridge.paletteOptions : []; textRole: "name"; valueRole: "id" }

                            CheckBox { id: invertCheck; text: "Invert Palette" }
                            CheckBox { id: autoSpanCheck; text: "Auto Span" }

                            Text { text: "Span Low"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { id: spanLowInput; enabled: !autoSpanCheck.checked; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                            Text { text: "Span High"; color: Theme.textSecondary; font.pixelSize: 11 }
                            TextField { id: spanHighInput; enabled: !autoSpanCheck.checked; Layout.fillWidth: true; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }

                            CheckBox { id: mirrorCheck; text: "Mirror Horizontal" }
                            CheckBox { id: flipCheck; text: "Flip Vertical" }
                            ModernButton { text: "Focus OUT (-)"; implicitHeight: 28; onClicked: cameraBridge.focusOut(targetCamId) }
                            ModernButton { text: "Focus IN (+)"; implicitHeight: 28; onClicked: cameraBridge.focusIn(targetCamId) }
                        }
                    }
                }

                // Isotherm Builder
                Rectangle {
                    Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14
                    implicitHeight: isoCol.implicitHeight + 24
                    color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        id: isoCol; anchors.fill: parent; anchors.margins: 12; spacing: 8
                        Text { text: "ISOTHERM HIGHLIGHT BANDS"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                        RowLayout {
                            Layout.fillWidth: true; spacing: 8
                            ComboBox { id: isoCond; model: ["Between T1-T2", "Above T1", "Below T1"]; implicitWidth: 130 }
                            TextField { id: isoT1; text: "80"; placeholderText: "T1"; implicitWidth: 65; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            TextField { id: isoT2; text: "150"; placeholderText: "T2"; implicitWidth: 65; enabled: isoCond.currentIndex === 0; color: Theme.textPrimary; background: Rectangle { color: Theme.bgInput; border.color: Theme.borderInput; radius: 4 } }
                            ComboBox { id: isoColor; model: ["#00E5FF", "#10B981", "#EF4444", "#F59E0B", "#A855F7"]; implicitWidth: 100 }
                            ModernButton {
                                text: "+ Add Isotherm"; primary: true; implicitHeight: 28
                                onClicked: cameraBridge.addIsotherm(targetCamId, isoCond.currentIndex, root.numOr(isoT1.text, 0), root.numOr(isoT2.text, 100), isoColor.currentText)
                            }
                        }
                        Repeater {
                            id: isoListView
                            delegate: RowLayout {
                                Layout.fillWidth: true; spacing: 8
                                Rectangle { width: 14; height: 14; radius: 3; color: modelData.colorHex }
                                Text { text: (modelData.condition === 0 ? "Between " + modelData.temp1 + " & " + modelData.temp2 : (modelData.condition === 1 ? "Above " + modelData.temp1 : "Below " + modelData.temp1)); color: Theme.textPrimary; font.pixelSize: 11 }
                                Item { Layout.fillWidth: true }
                                ModernButton { text: "Remove"; danger: true; implicitHeight: 24; implicitWidth: 70; fontSize: 10; onClicked: cameraBridge.removeIsotherm(targetCamId, index) }
                            }
                        }
                    }
                }
                // HUD Display Checkboxes (InfraView Individual Camera Display Toggles)
                Rectangle {
                    Layout.fillWidth: true; Layout.leftMargin: 14; Layout.rightMargin: 14; Layout.bottomMargin: 14
                    implicitHeight: hudGrid.implicitHeight + 56
                    color: Theme.bgCardAlt; radius: 8; border.color: Theme.borderCard; border.width: 1
                    ColumnLayout {
                        anchors.fill: parent; anchors.margins: 12; spacing: 8
                        Text { text: "STREAM HUD DISPLAY ELEMENTS"; color: Theme.accentCyan; font.pixelSize: 11; font.weight: Font.Bold }
                        GridLayout {
                            id: hudGrid; columns: 3; Layout.fillWidth: true
                            CheckBox { id: hudStatus; text: "Status Dot"; checked: true }
                            CheckBox { id: hudMax; text: "Frame Max"; checked: true }
                            CheckBox { id: hudMin; text: "Frame Min"; checked: true }
                            CheckBox { id: hudVtemp; text: "VTemp"; checked: true }
                            CheckBox { id: hudFps; text: "FPS"; checked: true }
                            CheckBox { id: hudScale; text: "Thermal Scale"; checked: true }
                            CheckBox { id: hudPalette; text: "Color Palette"; checked: true }
                            CheckBox { id: hudInvert; text: "Invert Button"; checked: true }
                            CheckBox { id: hudUnit; text: "Unit Toggle"; checked: true }
                            CheckBox { id: hudMirror; text: "Mirror Btn"; checked: true }
                            CheckBox { id: hudFlip; text: "Flip Btn"; checked: true }
                            CheckBox { id: hudFocus; text: "Optical Focus"; checked: true }
                            CheckBox { id: hudZoom; text: "Digital Zoom"; checked: true }
                            CheckBox { id: hudFit; text: "Fit Display"; checked: true }
                            CheckBox { id: hudIso; text: "Isotherms"; checked: true }
                        }
                    }
                }
            }
        }

        // Footer
        Rectangle {
            Layout.fillWidth: true; height: 52; color: Theme.bgHeader; border.color: Theme.borderCard; border.width: 1
            RowLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 10
                Item { Layout.fillWidth: true }
                ModernButton { text: "Cancel"; implicitWidth: 90; onClicked: root.close() }
                ModernButton {
                    text: "Apply & Save"; primary: true; implicitWidth: 120
                    onClicked: {
                        var unitVal = unitCombo.currentIndex === 1 ? 0 : (unitCombo.currentIndex === 2 ? 2 : 1)
                        cameraBridge.saveCameraSettings(targetCamId, {
                            name: nameInput.text,
                            tempRangeIdx: rangeCombo.currentIndex,
                            emissivity: root.numOr(emissivityInput.text, 1.0),
                            tempUnit: unitVal,
                            autoNuc: autoNucCheck.checked,
                            nucInterval: Math.max(1, Math.round(root.numOr(nucIntervalInput.text, 10))),
                            paletteId: paletteCombo.currentIndex,
                            invertPalette: invertCheck.checked,
                            autoSpan: autoSpanCheck.checked,
                            spanMinDisp: root.numOr(spanLowInput.text, 0),
                            spanMaxDisp: root.numOr(spanHighInput.text, 100),
                            flip: flipCheck.checked,
                            mirror: mirrorCheck.checked,
                            showStatus: hudStatus.checked,
                            showMaxTemp: hudMax.checked,
                            showMinTemp: hudMin.checked,
                            showVTemp: hudVtemp.checked,
                            showFps: hudFps.checked,
                            showThermalScale: hudScale.checked,
                            showColorPalette: hudPalette.checked,
                            showInvertPalette: hudInvert.checked,
                            showTempUnit: hudUnit.checked,
                            showMirror: hudMirror.checked,
                            showFlip: hudFlip.checked,
                            showOpticalFocus: hudFocus.checked,
                            showDigitalZoom: hudZoom.checked,
                            showFitDisplay: hudFit.checked,
                            showIsotherm: hudIso.checked
                        })
                        root.close()
                    }
                }
            }
        }
    }
}
