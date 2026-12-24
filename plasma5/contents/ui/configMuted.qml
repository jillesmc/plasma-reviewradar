import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.plasma.plasmoid
import org.kde.plasma.core as PlasmaCore

import "labels.js" as Labels
import "command.js" as Command

// Muted page (_uiux S14, US-027.AC-2): the muted items of this widget instance
// (`repo#number · title`), each with Unmute. The list comes from `radar.py state`
// when the page opens; Unmute runs `act unmute` and the row disappears once the
// backend confirms. The popup shows the item again on its next tick.
//
// Plasma 5.27 variant (plasma5/overlay.json): the executable engine is
// PlasmaCore.DataSource (Plasma5Support does not exist on Plasma 5).
KCM.ScrollViewKCM {
    id: page

    readonly property string scriptPath: decodeURIComponent(
        Qt.resolvedUrl("../code/radar.py").toString().replace(/^file:\/\//, ""))
    readonly property string host: String(Plasmoid.configuration.ghHost || "").trim() || "github.com"
    readonly property string instanceId: String(Plasmoid.id)
    // "loading", "ready" or "error"
    property string status: "loading"
    property string errorDetail: ""
    property var pending: ({})
    property string loadSource: ""

    function reload() {
        status = "loading";
        loadSource = Command.stateCommand(scriptPath, host, instanceId);
        executable.connectSource(loadSource);
    }

    function unmute(itemId) {
        const busy = Object.assign({}, pending);
        busy[itemId] = true;
        pending = busy;
        executable.connectSource(Command.actCommand(scriptPath, host, instanceId,
                                                    Command.settingsObject(Plasmoid.configuration), "unmute", [itemId]));
    }

    function applyState(data) {
        let doc = null;
        try {
            doc = data["exit code"] === 0 ? JSON.parse(data["stdout"]) : null;
        } catch (e) {
            doc = null;
        }
        if (!doc || doc.error) {
            status = "error";
            errorDetail = doc && doc.error ? Labels.errorText(doc.error, host) : String(data["stderr"] || "").trim();
            return;
        }
        mutedModel.clear();
        for (const entry of Command.mutedEntries(doc))
            mutedModel.append({ itemId: entry.id, repo: entry.repo, number: entry.number, title: entry.title });
        pending = {};
        status = "ready";
    }

    Component.onCompleted: {
        Labels.install(i18n, i18nc, i18np, page);
        reload();
    }
    // labels.js: the dialog destroys the page it leaves; take its i18n functions back.
    Component.onDestruction: Labels.uninstall(page)

    ListModel {
        id: mutedModel
    }

    PlasmaCore.DataSource {
        id: executable
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName); // one-shot
            if (sourceName === page.loadSource)
                page.applyState(data);
            else
                page.reload(); // after an unmute: re-read the list
        }
    }

    view: ListView {
        id: list
        model: mutedModel
        clip: true
        reuseItems: true

        delegate: QQC2.ItemDelegate {
            id: entry
            required property string itemId
            required property string repo
            required property int number
            required property string title

            width: ListView.view.width
            down: false
            highlighted: false
            hoverEnabled: false
            Accessible.name: Labels.mutedText({ repo: entry.repo, number: entry.number, title: entry.title })

            contentItem: RowLayout {
                spacing: Kirigami.Units.smallSpacing

                QQC2.Label {
                    Layout.fillWidth: true
                    text: Labels.mutedText({ repo: entry.repo, number: entry.number, title: entry.title })
                    elide: Text.ElideRight
                    textFormat: Text.PlainText
                }

                QQC2.Button {
                    text: i18n("Unmute")
                    icon.name: "notifications"
                    enabled: !page.pending[entry.itemId]
                    onClicked: page.unmute(entry.itemId)
                }
            }
        }

        Kirigami.PlaceholderMessage {
            anchors.centerIn: parent
            // Never 0 or less: Qt 5.15 layouts warn \"Detected recursive rearrange\" while the view is 0 wide.
            width: Math.max(Kirigami.Units.gridUnit, parent.width - Kirigami.Units.gridUnit * 4)
            visible: page.status !== "loading" && (page.status === "error" || mutedModel.count === 0)
            icon.name: page.status === "error" ? "dialog-warning" : "notifications"
            text: page.status === "error" ? i18n("Could not read the muted items") : i18n("No muted items")
            explanation: page.status === "error" ? page.errorDetail : i18n("Mute an item from its menu in the popup")
        }

        QQC2.BusyIndicator {
            anchors.centerIn: parent
            visible: page.status === "loading" && mutedModel.count === 0
            running: visible
        }
    }
}
