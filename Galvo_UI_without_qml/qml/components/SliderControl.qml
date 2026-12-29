import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Item {
    id: sld
    property string title: "Power"
    property string unit: "%"
    property real min: 0
    property real max: 100
    property real step: 1
    property real value: 10
    property int decimals: 0
    property color activeColor: Theme.accentCyan
    signal valueModified(real newVal)

    implicitWidth: 240
    implicitHeight: 46

    ColumnLayout {
        anchors.fill: parent
        spacing: 4

        RowLayout {
            Layout.fillWidth: true
            Text {
                text: sld.title
                font.family: "Inter"
                font.pixelSize: 11
                font.weight: Font.DemiBold
                color: Theme.textSecondary
                Layout.fillWidth: true
            }
            Text {
                text: sld.value.toFixed(sld.decimals) + " " + sld.unit
                font.family: "IBM Plex Mono"
                font.pixelSize: 12
                font.weight: Font.Bold
                color: sld.activeColor
            }
        }

        Slider {
            id: sliderControl
            Layout.fillWidth: true
            from: sld.min
            to: sld.max
            stepSize: sld.step
            value: sld.value

            onMoved: {
                sld.value = value
                sld.valueModified(value)
            }

            background: Rectangle {
                x: sliderControl.leftPadding
                y: sliderControl.topPadding + sliderControl.availableHeight / 2 - height / 2
                implicitWidth: 200
                implicitHeight: 4
                width: sliderControl.availableWidth
                height: implicitHeight
                radius: 2
                color: "#1E293B"

                Rectangle {
                    width: sliderControl.visualPosition * parent.width
                    height: parent.height
                    color: sld.activeColor
                    radius: 2
                }
            }

            handle: Rectangle {
                x: sliderControl.leftPadding + sliderControl.visualPosition * (sliderControl.availableWidth - width)
                y: sliderControl.topPadding + sliderControl.availableHeight / 2 - height / 2
                implicitWidth: 16
                implicitHeight: 16
                radius: 8
                color: sliderControl.pressed ? Qt.lighter(sld.activeColor, 1.2) : sld.activeColor
                border.color: "#0A0F1D"
                border.width: 2
            }
        }
    }
}
