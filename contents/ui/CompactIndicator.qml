import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents3
import org.kde.kirigami as Kirigami

import "labels.js" as Labels

// Panel icon: a pull request whose last node is the needs-me count, the changed
// dot and a one-shot pulse. Left click toggles the popup, middle click
// forces a refresh. The tooltip (main.qml) explains every signal in words.
MouseArea {
    id: indicator

    property bool loaded: false
    property bool hasData: false
    property var counts: ({})
    property bool hasError: false
    property bool expanded: false

    signal toggleRequested(bool wasExpanded)
    signal refreshRequested()

    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
    readonly property bool horizontal: Plasmoid.formFactor === PlasmaCore.Types.Horizontal
    readonly property bool planar: !vertical && !horizontal
    readonly property int needsMe: counts && counts.needs_me ? counts.needs_me : 0
    readonly property bool showDot: hasData && counts && counts.anyChanged > 0
    readonly property bool showBadge: hasData && needsMe > 0
    property bool wasExpanded: false

    function pulse() {
        // Instant animations mean no pulse at all (US-003.EC-1). Kirigami reports
        // 1 ms, not 0, when System Settings → Animation speed is "Instant".
        if (Kirigami.Units.longDuration > 1)
            pulseAnimation.restart();
    }

    Layout.minimumWidth: horizontal ? height : (vertical ? 0 : Kirigami.Units.iconSizes.huge)
    Layout.minimumHeight: vertical ? width : (horizontal ? 0 : Kirigami.Units.iconSizes.huge)
    Layout.preferredWidth: Layout.minimumWidth
    Layout.preferredHeight: Layout.minimumHeight

    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.MiddleButton
    activeFocusOnTab: true
    Accessible.name: Plasmoid.title
    Accessible.description: indicator.hasData ? Labels.tooltipCounts(indicator.counts)
        : (indicator.hasError ? i18n("Error") : i18n("Checking GitHub…"))
    Accessible.role: Accessible.Button

    onPressed: mouse => {
        if (mouse.button === Qt.LeftButton)
            wasExpanded = expanded;
    }
    onClicked: mouse => {
        if (mouse.button === Qt.MiddleButton)
            refreshRequested();
        else
            toggleRequested(wasExpanded);
    }
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Space || event.key === Qt.Key_Enter || event.key === Qt.Key_Return
                || event.key === Qt.Key_Select) {
            toggleRequested(expanded);
            event.accepted = true;
        }
    }

    // Square area centered in the panel slot; everything is drawn inside it so
    // nothing overflows onto the next applet (US-001.EC-2).
    Item {
        id: canvas
        readonly property real side: Math.min(indicator.width, indicator.height)
        width: side
        height: side
        anchors.centerIn: parent
        transformOrigin: Item.Center

        Kirigami.Icon {
            id: icon
            anchors.fill: parent
            // With a count, the drawing leaves its corner free for the badge.
            source: Qt.resolvedUrl(indicator.showBadge ? "../images/pull-request-count.svg" : "../images/pull-request.svg")
            isMask: true
            color: Kirigami.Theme.textColor
            active: indicator.containsMouse
            // Loading: 50 %; error (with or without cache): 60 % (US-001.EC-3).
            opacity: !indicator.loaded ? 0.5 : (indicator.hasError ? 0.6 : 1)
        }

        PlasmaComponents3.BusyIndicator {
            anchors.centerIn: parent
            width: Math.min(parent.width, Kirigami.Units.iconSizes.small)
            height: width
            visible: !indicator.loaded && !indicator.hasError
            running: visible
        }

        // Error with no cache: a small warning emblem.
        Kirigami.Icon {
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            width: Math.round(parent.width / 2)
            height: width
            source: "dialog-warning"
            visible: indicator.hasError && !indicator.hasData
        }

        // Changed dot: top-right, clear of the drawing and the badge (US-002.EC-1).
        Rectangle {
            objectName: "dot"
            width: Math.round(canvas.side / 4)
            height: width
            radius: width / 2
            color: Kirigami.Theme.neutralTextColor
            visible: indicator.showDot
            anchors.top: parent.top
            anchors.right: parent.right
        }

        // Needs-me count in place of the drawing's last node: over half of the icon's
        // height, and up to two digits leave the rest of the drawing visible: in a wide
        // font the digits shrink to fit.
        Rectangle {
            id: badge
            objectName: "badge"
            visible: indicator.showBadge
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: Math.round(canvas.side * 0.55)
            readonly property real padding: height * 0.2
            readonly property real maxWidth: canvas.side * (count.text.length > 2 ? 1 : 0.75)
            width: Math.min(maxWidth, Math.max(height, Math.ceil(digits.implicitWidth + padding)))
            radius: height / 2
            color: Kirigami.Theme.negativeTextColor

            // Never shown: the width of the count at full size, in the font of the theme.
            PlasmaComponents3.Label {
                id: digits
                visible: false
                text: count.text
                textFormat: Text.PlainText
                font.bold: true
                font.pixelSize: Math.max(1, Math.round(canvas.side * (text.length > 2 ? 0.38 : 0.5)))
            }

            PlasmaComponents3.Label {
                id: count
                objectName: "count"
                anchors.centerIn: parent
                text: Labels.badgeText(indicator.needsMe)
                textFormat: Text.PlainText
                font.bold: true
                font.pixelSize: Math.max(1, Math.floor(digits.font.pixelSize
                    * Math.min(1, (badge.maxWidth - badge.padding) / Math.max(1, digits.implicitWidth))))
                // The theme's red can be dark or light.
                color: Kirigami.ColorUtils.brightnessForColor(badge.color) === Kirigami.ColorUtils.Light ? "black" : "white"
            }
        }

        SequentialAnimation {
            id: pulseAnimation
            loops: 3
            NumberAnimation {
                target: canvas
                property: "scale"
                from: 1
                to: 1.15
                duration: Kirigami.Units.longDuration / 2
                easing.type: Easing.OutQuad
            }
            NumberAnimation {
                target: canvas
                property: "scale"
                from: 1.15
                to: 1
                duration: Kirigami.Units.longDuration / 2
                easing.type: Easing.InQuad
            }
            onStopped: canvas.scale = 1
        }
    }
}
