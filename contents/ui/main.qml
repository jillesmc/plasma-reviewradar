import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasma5support as P5Support
import org.kde.kirigami as Kirigami

// Theme rules (checked by `pw check`):
//  - colors only from Kirigami.Theme.*; spacing/sizes from Kirigami.Units.*;
//  - fonts from Kirigami.Theme.defaultFont / smallFont or Kirigami.Heading;
//  - icons by freedesktop name via Kirigami.Icon; numbers/dates via Qt.locale().
PlasmoidItem {
    id: root

    // Last successful backend payload and last error (empty when healthy).
    property var payload: null
    property string errorText: ""

    readonly property bool inPanel: Plasmoid.formFactor === PlasmaCore.Types.Horizontal
                                    || Plasmoid.formFactor === PlasmaCore.Types.Vertical
    readonly property string loadText: payload
        ? Number(payload.load[0]).toLocaleString(Qt.locale(), "f", 2)
        : "–"

    // The package is copied by kpackagetool6, so resolve the script next to this file.
    readonly property string backendCommand: "python3 '"
        + decodeURIComponent(Qt.resolvedUrl("../code/backend.py").toString().replace(/^file:\/\//, ""))
        + "'"

    toolTipMainText: Plasmoid.title
    toolTipSubText: errorText !== "" ? errorText : i18n("Load average: %1", loadText)

    function refresh() {
        executable.connectSource(backendCommand);
    }

    P5Support.DataSource {
        id: executable
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName);
            if (data["exit code"] !== 0) {
                root.errorText = (data["stderr"] || i18n("Backend exited with code %1", data["exit code"])).trim();
                return;
            }
            try {
                root.payload = JSON.parse(data["stdout"]);
                root.errorText = "";
            } catch (e) {
                root.errorText = i18n("Invalid backend output: %1", String(e));
            }
        }
    }

    Timer {
        interval: Math.max(1, Plasmoid.configuration.interval) * 1000
        running: true
        repeat: true
        triggeredOnStart: true
        onTriggered: root.refresh()
    }

    compactRepresentation: MouseArea {
        id: compact

        readonly property bool showText: Plasmoid.configuration.showText
                                         && Plasmoid.formFactor !== PlasmaCore.Types.Vertical

        Layout.minimumWidth: Plasmoid.formFactor === PlasmaCore.Types.Vertical ? -1 : compactRow.implicitWidth
        Layout.preferredWidth: Layout.minimumWidth
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton
        onClicked: root.expanded = !root.expanded

        RowLayout {
            id: compactRow
            anchors.fill: parent
            spacing: Kirigami.Units.smallSpacing

            Kirigami.Icon {
                Layout.fillHeight: true
                Layout.preferredWidth: height
                source: root.errorText !== "" ? "dialog-warning" : Plasmoid.icon
                active: compact.containsMouse
            }

            PlasmaComponents3.Label {
                visible: compact.showText
                text: root.loadText
                Layout.fillHeight: true
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    fullRepresentation: PlasmaExtras.Representation {
        Layout.preferredWidth: Kirigami.Units.gridUnit * 16
        Layout.preferredHeight: Kirigami.Units.gridUnit * 10
        Layout.minimumWidth: Kirigami.Units.gridUnit * 10
        Layout.minimumHeight: Kirigami.Units.gridUnit * 6

        header: PlasmaExtras.PlasmoidHeading {
            RowLayout {
                anchors.fill: parent
                Kirigami.Heading {
                    Layout.fillWidth: true
                    level: 2
                    text: Plasmoid.title
                    elide: Text.ElideRight
                }
                PlasmaComponents3.ToolButton {
                    icon.name: "view-refresh"
                    display: PlasmaComponents3.AbstractButton.IconOnly
                    text: i18n("Refresh")
                    onClicked: root.refresh()
                    PlasmaComponents3.ToolTip.text: text
                    PlasmaComponents3.ToolTip.visible: hovered
                }
            }
        }

        ColumnLayout {
            anchors.fill: parent
            anchors.margins: Kirigami.Units.largeSpacing
            spacing: Kirigami.Units.smallSpacing

            PlasmaExtras.PlaceholderMessage {
                visible: root.errorText !== ""
                Layout.fillWidth: true
                Layout.fillHeight: true
                iconName: "dialog-warning"
                text: i18n("Could not read data")
                explanation: root.errorText
            }

            Kirigami.FormLayout {
                visible: root.errorText === "" && root.payload !== null
                Layout.fillWidth: true

                PlasmaComponents3.Label {
                    Kirigami.FormData.label: i18n("Load (1 / 5 / 15 min):")
                    text: root.payload
                        ? root.payload.load.map(v => Number(v).toLocaleString(Qt.locale(), "f", 2)).join(" / ")
                        : ""
                }
                PlasmaComponents3.Label {
                    Kirigami.FormData.label: i18n("CPUs:")
                    text: root.payload ? Number(root.payload.cpus).toLocaleString(Qt.locale(), "f", 0) : ""
                }
                PlasmaComponents3.Label {
                    Kirigami.FormData.label: i18n("Uptime:")
                    text: root.payload
                        ? i18np("%1 hour", "%1 hours", Math.floor(root.payload.uptimeSeconds / 3600))
                        : ""
                }
            }

            Item { Layout.fillHeight: true }
        }
    }
}
