import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

// Settings → Scope (_uiux S12, US-022): what the widget tracks at all. An
// out-of-scope item never shows, counts, notifies or plays a sound; the change
// applies on the next poll, and items newly in scope enter silently.
// Every `cfg_<name>` maps to <entry name="<name>"> in contents/config/main.xml.
KCM.SimpleKCM {
    id: page

    property alias cfg_includeTeamRequests: teamSwitch.checked
    property bool cfg_includeTeamRequestsDefault
    property alias cfg_includeDrafts: draftSwitch.checked
    property bool cfg_includeDraftsDefault
    property alias cfg_includeAssigned: assignedSwitch.checked
    property bool cfg_includeAssignedDefault
    property var cfg_excludedRepos: []
    property var cfg_excludedReposDefault: []
    property var cfg_botsAsHumans: []
    property var cfg_botsAsHumansDefault: []

    // Same rule as the backend (radar/settings.py EXCLUSION_RE).
    readonly property var exclusionPattern: /^[A-Za-z0-9-]+(\/[A-Za-z0-9._-]+)?$/
    readonly property var loginPattern: /^[A-Za-z0-9-]+(\[bot\])?$/

    function listOf(value) {
        return value ? Array.prototype.slice.call(value).map(v => String(v)) : [];
    }

    component StringListEditor: ColumnLayout {
        id: editor

        property var values: []
        property var pattern
        property string placeholder
        property string invalidText
        property string addLabel

        signal edited(var list)

        readonly property string entry: field.text.trim()
        readonly property bool invalid: entry !== "" && !pattern.test(entry)
        readonly property bool duplicate: page.listOf(values).some(v => v.toLowerCase() === entry.toLowerCase())

        function add() {
            if (entry === "" || invalid)
                return;
            if (!duplicate)
                edited(page.listOf(values).concat([entry]));
            field.clear();
        }

        spacing: Kirigami.Units.smallSpacing

        RowLayout {
            Layout.fillWidth: true

            QQC2.TextField {
                id: field
                Layout.fillWidth: true
                placeholderText: editor.placeholder
                onAccepted: editor.add()
            }

            QQC2.Button {
                icon.name: "list-add"
                text: editor.addLabel
                enabled: editor.entry !== "" && !editor.invalid
                onClicked: editor.add()
            }
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: editor.invalid
            type: Kirigami.MessageType.Error
            text: editor.invalidText
        }

        Repeater {
            model: page.listOf(editor.values)
            delegate: RowLayout {
                required property string modelData
                required property int index
                Layout.fillWidth: true

                QQC2.Label {
                    Layout.fillWidth: true
                    text: modelData
                    elide: Text.ElideMiddle
                    textFormat: Text.PlainText
                }

                QQC2.ToolButton {
                    icon.name: "list-remove"
                    text: i18n("Remove")
                    display: QQC2.AbstractButton.IconOnly
                    QQC2.ToolTip.text: i18n("Remove %1", modelData)
                    QQC2.ToolTip.visible: hovered
                    Accessible.name: QQC2.ToolTip.text
                    onClicked: {
                        const list = page.listOf(editor.values);
                        list.splice(index, 1);
                        editor.edited(list);
                    }
                }
            }
        }

        QQC2.Label {
            visible: page.listOf(editor.values).length === 0
            text: i18n("None")
            enabled: false
        }
    }

    Kirigami.FormLayout {
        QQC2.Switch {
            id: teamSwitch
            Kirigami.FormData.label: i18n("Track:")
            text: i18n("Team review requests")
        }

        QQC2.Switch {
            id: draftSwitch
            text: i18n("Draft PRs")
        }

        QQC2.Switch {
            id: assignedSwitch
            text: i18n("Items assigned to me")
        }

        Item {
            Kirigami.FormData.isSection: true
        }

        StringListEditor {
            Kirigami.FormData.label: i18n("Excluded repos and orgs:")
            Layout.fillWidth: true
            values: page.cfg_excludedRepos
            pattern: page.exclusionPattern
            placeholder: i18n("owner or owner/repo")
            invalidText: i18n("Use owner or owner/repo")
            addLabel: i18n("Add")
            onEdited: list => page.cfg_excludedRepos = list
        }

        Item {
            Kirigami.FormData.isSection: true
        }

        StringListEditor {
            Kirigami.FormData.label: i18n("Bots treated as humans:")
            Layout.fillWidth: true
            values: page.cfg_botsAsHumans
            pattern: page.loginPattern
            placeholder: "renovate[bot]"
            invalidText: i18n("Use a login such as renovate[bot]")
            addLabel: i18n("Add")
            onEdited: list => page.cfg_botsAsHumans = list
        }

        QQC2.Label {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 24
            text: i18n("Comments and reviews by these bots count as new comments that need you.")
            wrapMode: Text.Wrap
            font: Kirigami.Theme.smallFont
            enabled: false
        }
    }
}
