import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.kquickcontrolsaddons as KQuickControlsAddons
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore

import "labels.js" as Labels
import "configpages.js" as ConfigPages

// Settings › General (_uiux.md S11): host, intervals with the API-usage hint,
// and the fast-check status.
//
// Snapshot data on a config page: the page has no access to the widget's
// in-memory snapshot, so it runs `radar.py state` once for this instance
// (saved host + Plasmoid.id, exactly what main.qml passes) through its own
// executable DataSource. The state file holds what the hint needs: rate.lastCost
// of the last full run and notifications.unavailable (the persisted
// notifications_unavailable warning). `state` is read-only and takes no lock.
//
// Every `cfg_<name>` alias maps to <entry name="<name>"> in contents/config/main.xml.
// The `cfg_<name>Default` properties are filled in by Plasma; declaring them keeps the log clean.
//
// Plasma 5.27 variant (plasma5/overlay.json): the executable engine is
// PlasmaCore.DataSource (Plasma5Support does not exist on Plasma 5).
// labels.js gets the dialog's i18n functions themselves, not closures over this
// page: the Plasma 5 dialog destroys the page it leaves, and closures over a
// destroyed page throw ("i18nc is not defined") when the next page's bindings call them.
KCM.SimpleKCM {
    id: page

    property alias cfg_ghHost: hostField.text
    property string cfg_ghHostDefault
    property alias cfg_notificationsInterval: fastSpin.value
    property int cfg_notificationsIntervalDefault
    property alias cfg_fullInterval: fullSpin.value
    property int cfg_fullIntervalDefault

    // Raw state of this instance from `radar.py state` (null until it answers).
    property var radarState: null
    readonly property string savedHost: String(Plasmoid.configuration.ghHost || "").trim() || "github.com"
    readonly property string scriptPath: decodeURIComponent(
        Qt.resolvedUrl("../code/radar.py").toString().replace(/^file:\/\//, ""))
    readonly property bool fastChecksUnavailable: ConfigPages.fastChecksUnavailable(radarState)

    Component.onCompleted: {
        Labels.install(i18n, i18nc, i18np);
        stateSource.connectSource(ConfigPages.stateCommand(scriptPath, savedHost, String(Plasmoid.id)));
    }

    PlasmaCore.DataSource {
        id: stateSource
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName); // one-shot
            page.radarState = ConfigPages.parseJson(data);
        }
    }

    KQuickControlsAddons.Clipboard {
        id: clipboard
    }

    Kirigami.FormLayout {
        QQC2.TextField {
            id: hostField
            Kirigami.FormData.label: i18n("GitHub host:")
            placeholderText: "github.com"
        }

        Item {
            Kirigami.FormData.isSection: true
        }

        RowLayout {
            Kirigami.FormData.label: i18n("Fast check every:")
            spacing: Kirigami.Units.smallSpacing

            QQC2.SpinBox {
                id: fastSpin
                from: 60
                to: 600
                stepSize: 30
                editable: true
                Accessible.name: i18n("Fast check interval in seconds")
            }
            QQC2.Label {
                text: i18nc("unit after an interval spin box", "seconds")
            }
        }

        QQC2.Label {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
            text: i18n("Asks GitHub whether anything changed; free when nothing did")
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            wrapMode: Text.Wrap
        }

        Kirigami.InlineMessage {
            id: fastCheckMessage
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
            visible: page.fastChecksUnavailable
            type: Kirigami.MessageType.Warning
            text: i18n("%1. To enable them, run: %2", Labels.fastChecksUnavailableText(fullSpin.value),
                       ConfigPages.refreshScopeCommand(page.savedHost))
            actions: [
                Kirigami.Action {
                    text: i18n("Copy command")
                    icon.name: "edit-copy"
                    onTriggered: clipboard.content = ConfigPages.refreshScopeCommand(page.savedHost)
                }
            ]
        }

        RowLayout {
            Kirigami.FormData.label: i18n("Full refresh every:")
            spacing: Kirigami.Units.smallSpacing

            QQC2.SpinBox {
                id: fullSpin
                from: 120
                to: 3600
                stepSize: 60
                editable: true
                Accessible.name: i18n("Full refresh interval in seconds")
            }
            QQC2.Label {
                text: i18nc("unit after an interval spin box", "seconds")
            }
        }

        QQC2.Label {
            id: apiHint
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
            text: Labels.apiHintText(ConfigPages.pointsPerHour(ConfigPages.lastCost(page.radarState), fullSpin.value))
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            wrapMode: Text.Wrap
        }
    }
}
