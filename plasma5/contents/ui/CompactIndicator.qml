import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.workspace.components as WorkspaceComponents
import org.kde.kirigami as Kirigami

import "labels.js" as Labels

// Panel icon: vcs-merge with the needs-me badge, the changed dot, the waiting
// ring and a one-shot pulse. Left click toggles the popup, middle click
// forces a refresh. The tooltip (main.qml) explains every signal in words.
//
// Plasma 5.27 variant (plasma5/overlay.json): Qt 5.15 Shape has no
// preferredRendererType (CurveRenderer is Qt 6.6+); the ring is antialiased
// with a multisampled layer instead. KF5's BadgeOverlay sizes its text from
// its `icon` item (null -> TypeError); KF6 ignores that property.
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
    readonly property bool showRing: hasData && counts && counts.waiting > 0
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
        readonly property real stroke: Math.max(1, Math.round(Kirigami.Units.smallSpacing / 2))
        width: side
        height: side
        anchors.centerIn: parent
        transformOrigin: Item.Center

        // Waiting ring: thin full-circle stroke around the icon (US-002.AC-2).
        Shape {
            id: ring
            anchors.fill: parent
            visible: indicator.showRing
            layer.enabled: true
            layer.samples: 4
            ShapePath {
                strokeColor: Kirigami.Theme.disabledTextColor
                strokeWidth: canvas.stroke
                fillColor: "transparent"
                PathAngleArc {
                    centerX: canvas.width / 2
                    centerY: canvas.height / 2
                    radiusX: canvas.width / 2 - canvas.stroke
                    radiusY: canvas.height / 2 - canvas.stroke
                    startAngle: 0
                    sweepAngle: 360
                }
            }
        }

        Kirigami.Icon {
            id: icon
            anchors.fill: parent
            anchors.margins: indicator.showRing ? canvas.stroke * 3 : 0
            source: Plasmoid.icon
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

        // Changed dot: top-right, or top-left when the badge takes that corner (US-002.EC-1).
        Rectangle {
            id: dot
            objectName: "dot"
            readonly property real size: Math.min(Kirigami.Units.smallSpacing * 2, Math.round(canvas.side / 4))
            width: size
            height: size
            radius: width / 2
            color: Kirigami.Theme.neutralTextColor
            visible: indicator.showDot
            anchors.top: parent.top
            // One anchor only: switching between left and right holds both for a moment,
            // which stretches the dot to the full width and leaves it so.
            anchors.right: parent.right
            anchors.rightMargin: indicator.showBadge ? parent.width - width : 0
        }

        // Needs-me badge, scaled down to at most half the icon width and 40 % of its
        // height so the icon stays visible. KF5's BadgeOverlay sets width/height (its
        // implicit size is 0); KF6's sets implicitWidth/implicitHeight: take the larger.
        WorkspaceComponents.BadgeOverlay {
            id: badge
            icon: icon
            text: Labels.badgeText(indicator.needsMe)
            visible: indicator.showBadge
            anchors.top: parent.top
            anchors.right: parent.right
            transformOrigin: Item.TopRight
            readonly property real fullWidth: Math.max(width, implicitWidth)
            readonly property real fullHeight: Math.max(height, implicitHeight)
            scale: fullWidth > 0 && fullHeight > 0
                ? Math.min(1, canvas.side * 0.5 / fullWidth, canvas.side * 0.4 / fullHeight) : 1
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
