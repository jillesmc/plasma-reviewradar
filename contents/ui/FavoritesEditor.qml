import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

import "configpages.js" as ConfigPages
import "filters.js" as Filters

// The favorites list of the settings page (US-505): a field that suggests tracked
// repositories, Add, and the list with Remove. It asks for changes through edited().
ColumnLayout {
    id: editor

    // Favorites (normalized) and tracked repositories.
    property var values: []
    property var tracked: []

    signal edited(var list)

    readonly property string entry: field.text.trim()
    readonly property bool valid: Filters.FAVORITE_PATTERN.test(entry)
    readonly property var offered: ConfigPages.suggestions(tracked, values, entry)

    // A repository that already is a favorite only leaves the field.
    function add(repo) {
        if (!Filters.FAVORITE_PATTERN.test(repo))
            return;
        popup.close();
        if (!Filters.isFavorite(repo, values))
            edited(Filters.toggleFavorite(values, repo));
        field.clear();
    }

    spacing: Kirigami.Units.smallSpacing

    RowLayout {
        Layout.fillWidth: true

        QQC2.TextField {
            id: field
            objectName: "field"
            Layout.fillWidth: true
            placeholderText: "owner/repo"
            Accessible.name: i18n("Repository")
            onTextEdited: popup.offer()
            onActiveFocusChanged: {
                if (!activeFocus)
                    popup.close();
            }
            onPressed: popup.offer()
            onAccepted: {
                if (popup.visible && suggestionList.currentIndex >= 0)
                    editor.add(editor.offered[suggestionList.currentIndex]);
                else
                    editor.add(editor.entry);
            }
            Keys.onDownPressed: {
                if (popup.visible)
                    suggestionList.incrementCurrentIndex();
                else
                    popup.offer();
            }
            Keys.onUpPressed: suggestionList.decrementCurrentIndex()
            // Escape closes the suggestions, not the dialog.
            Keys.onShortcutOverride: event => event.accepted = popup.visible && event.key === Qt.Key_Escape
            Keys.onEscapePressed: event => {
                event.accepted = popup.visible;
                popup.close();
            }

            QQC2.Popup {
                id: popup
                objectName: "suggestions"

                function offer() {
                    suggestionList.currentIndex = -1;
                    // Not `offered`: textEdited comes before it follows the text.
                    if (ConfigPages.suggestions(editor.tracked, editor.values, field.text).length > 0)
                        open();
                    else
                        close();
                }

                // Below the message, which says what a half typed name lacks.
                y: field.height + (invalidMessage.visible ? editor.spacing + invalidMessage.height : 0)
                width: field.width
                height: Math.min(suggestionList.contentHeight, Kirigami.Units.gridUnit * 10) + topPadding + bottomPadding
                padding: 1
                closePolicy: QQC2.Popup.CloseOnPressOutsideParent

                contentItem: ListView {
                    id: suggestionList
                    objectName: "suggestionList"
                    clip: true
                    model: editor.offered
                    currentIndex: -1
                    onModelChanged: currentIndex = -1
                    delegate: QQC2.ItemDelegate {
                        required property string modelData
                        required property int index
                        width: ListView.view ? ListView.view.width : implicitWidth
                        text: modelData // matches FAVORITE_PATTERN: never markup
                        highlighted: ListView.isCurrentItem
                        focusPolicy: Qt.NoFocus
                        onClicked: editor.add(modelData)
                    }
                }
            }
        }

        QQC2.Button {
            objectName: "addButton"
            icon.name: "list-add"
            text: i18n("Add")
            enabled: editor.valid
            onClicked: editor.add(editor.entry)
        }
    }

    Kirigami.InlineMessage {
        id: invalidMessage
        objectName: "invalidMessage"
        Layout.fillWidth: true
        visible: editor.entry !== "" && !editor.valid
        type: Kirigami.MessageType.Error
        text: i18n("Use owner/repo")
    }

    Repeater {
        model: editor.values
        delegate: RowLayout {
            required property string modelData
            Layout.fillWidth: true

            QQC2.Label {
                Layout.fillWidth: true
                text: modelData
                elide: Text.ElideMiddle
                textFormat: Text.PlainText
            }

            QQC2.ToolButton {
                objectName: "remove " + modelData
                icon.name: "list-remove"
                text: i18n("Remove")
                display: QQC2.AbstractButton.IconOnly
                QQC2.ToolTip.text: i18n("Remove %1", modelData)
                QQC2.ToolTip.visible: hovered
                Accessible.name: QQC2.ToolTip.text
                onClicked: editor.edited(Filters.toggleFavorite(editor.values, modelData))
            }
        }
    }

    QQC2.Label {
        objectName: "none"
        visible: editor.values.length === 0
        text: i18n("None")
        enabled: false
    }
}
