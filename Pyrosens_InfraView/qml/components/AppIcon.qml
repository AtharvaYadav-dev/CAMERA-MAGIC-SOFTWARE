import QtQuick

Text {
    property string name: "sensors"
    property int size: 18
    text: name
    font.family: "Material Icons"
    font.pixelSize: size
    verticalAlignment: Text.AlignVCenter
    horizontalAlignment: Text.AlignHCenter
}
