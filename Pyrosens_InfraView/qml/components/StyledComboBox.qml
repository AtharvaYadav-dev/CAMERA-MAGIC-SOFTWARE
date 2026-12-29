import QtQuick
import QtQuick.Controls
import ".."

ComboBox {
    id: control
    implicitWidth: 112
    implicitHeight: 26

    delegate: ItemDelegate {
        width: parent ? parent.width : (control.width - 4)
        height: 28
        contentItem: Text {
            text: control.textRole ? modelData[control.textRole] : modelData
            color: highlighted ? "#FFFFFF" : Theme.textPrimary
            font.pixelSize: 11
            font.weight: highlighted ? Font.Bold : Font.Normal
            elide: Text.ElideRight
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            color: highlighted ? (Theme.isDark ? "#1D4ED8" : "#2563EB") : (Theme.isDark ? "#0F172A" : "#FFFFFF")
        }
        highlighted: control.highlightedIndex === index
    }

    indicator: Text {
        x: control.width - width - 6
        y: (control.height - height) / 2
        text: "▾"
        color: Theme.accentCyan
        font.pixelSize: 11
    }

    contentItem: Text {
        leftPadding: 8
        rightPadding: 20
        text: control.displayText
        font.pixelSize: 10
        font.weight: Font.DemiBold
        color: Theme.textPrimary
        verticalAlignment: Text.AlignVCenter
        elide: Text.ElideRight
    }

    background: Rectangle {
        implicitWidth: 112
        implicitHeight: 26
        color: Theme.bgInput
        border.color: control.pressed || control.popup.visible ? Theme.accentCyan : Theme.borderInput
        border.width: 1
        radius: 5
    }

    popup: Popup {
        y: control.height + 2
        width: control.width
        implicitHeight: contentItem.implicitHeight + 4
        padding: 2
        contentItem: ListView {
            clip: true
            implicitHeight: Math.min(260, contentHeight)
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
        }
        background: Rectangle {
            color: Theme.bgCard
            border.color: Theme.borderActive
            border.width: 1
            radius: 6
        }
    }
}
