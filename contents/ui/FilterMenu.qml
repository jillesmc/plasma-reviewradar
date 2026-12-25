import QtQuick
import QtQuick.Controls as QQC2
import org.kde.plasma.components as PlasmaComponents3

import "labels.js" as Labels
import "filters.js" as Filters

// Popup filter menu (_uiux S7): one checkable submenu per view-filter group
// (values OR-ed inside a group, groups AND-ed), then Clear filters and the
// Scope settings shortcut. Reason and repository values come from the current
// data; a saved value with no item stays listed, greyed, with "(no items)"
// (US-023.EC-1), so it can still be unchecked. Filters only narrow the list.
PlasmaComponents3.Menu {
    id: filterMenu

    // Snapshot items (unfiltered) and the persisted filter set.
    property var items: []
    property var filters: Filters.normalize({})

    signal toggleRequested(string group, string value)
    signal clearRequested()
    signal scopeSettingsRequested()

    readonly property bool active: Filters.isActive(filters)

    // Modal, with a transparent dimmer, for the reason given in ViewPanel.qml: the
    // click that closes the menu must not reach the row or the button below it.
    modal: true
    dim: true
    QQC2.Overlay.modal: Item {}

    // The entry a submenu (GroupMenu) gets in this menu. Same as the Plasma
    // Menu's default delegate (whose `MenuItem` resolves to the QtQuick.Controls
    // one, so the rows look the same), except that its width binding copes with
    // no parent: QQuickMenu completes the delegate before inserting it, so the
    // default `width: parent.width` logs "TypeError: Cannot read property
    // 'width' of null" from Menu.qml once per submenu (Plasma 6; Plasma 5.27
    // has the same binding but logs nothing).
    //
    // The sizes are the style's own formulas, but read from the control: the
    // Plasma 5.27 desktop style reads them from contentItem, a layout that on
    // Qt 5.15 can change while it is read. That is a binding loop on
    // implicitHeight or implicitWidth as soon as the menu opens.
    delegate: QQC2.MenuItem {
        width: parent ? parent.width : implicitWidth
        implicitWidth: Math.max(implicitBackgroundWidth + leftInset + rightInset,
                                implicitContentWidth + leftPadding + rightPadding + (arrow ? arrow.implicitWidth : 0))
        implicitHeight: Math.max(implicitBackgroundHeight + topInset + bottomInset,
                                 implicitContentHeight + topPadding + bottomPadding,
                                 implicitIndicatorHeight + topPadding + bottomPadding)
        onImplicitWidthChanged: filterMenu.contentItem.contentItem.childrenChanged()
    }

    // [{value, text, present}]. The checked state is not part of the entries:
    // each item binds it to `filters`, so a toggle does not rebuild the items.
    function options(group, values) {
        return values.map(o => ({
            value: o.value,
            text: o.text !== undefined ? o.text : o.value,
            present: o.present !== false
        }));
    }

    function groupTitle(text, group) {
        const n = (filters[group] || []).length;
        return n > 0 ? i18nc("filter group with selection count", "%1 (%2)", text, n) : text;
    }

    component GroupMenu: PlasmaComponents3.Menu {
        id: groupMenu
        property string group
        property var model: []
        // What the Instantiator shows: replaced only when the entries really
        // change (new data, a stale value dropped), and never inside a
        // triggered handler. Replacing it destroys the items, and a menu whose
        // triggered item is destroyed before its close handler runs stays open.
        property var entries: []

        function syncEntries() {
            if (JSON.stringify(model) !== JSON.stringify(entries))
                entries = model;
        }

        onModelChanged: Qt.callLater(syncEntries)
        Component.onCompleted: syncEntries()

        Instantiator {
            model: groupMenu.entries
            delegate: PlasmaComponents3.MenuItem {
                required property var modelData
                checkable: true
                checked: (filterMenu.filters[groupMenu.group] || []).indexOf(modelData.value) >= 0
                // A stale saved value is greyed but stays enabled so it can be unchecked.
                opacity: modelData.present ? 1 : 0.6
                text: modelData.present ? modelData.text : i18n("%1 (no items)", modelData.text)
                onTriggered: filterMenu.toggleRequested(groupMenu.group, modelData.value)
            }
            onObjectAdded: (index, object) => groupMenu.insertItem(index, object)
            onObjectRemoved: (index, object) => groupMenu.removeItem(object)
        }
    }

    GroupMenu {
        group: "types"
        title: filterMenu.groupTitle(i18n("Type"), group)
        model: filterMenu.options(group, [
            { value: "pr", text: i18n("PRs") },
            { value: "issue", text: i18n("Issues") }
        ])
    }

    GroupMenu {
        group: "relations"
        title: filterMenu.groupTitle(i18n("Relation"), group)
        model: filterMenu.options(group, [
            { value: "authored", text: i18n("Authored") },
            { value: "review_requested", text: i18n("Review requested") },
            { value: "reviewed", text: i18n("Reviewed") },
            { value: "assigned", text: i18n("Assigned") },
            { value: "team_requested", text: i18n("Team") }
        ])
    }

    GroupMenu {
        group: "sections"
        title: filterMenu.groupTitle(i18n("Status"), group)
        model: filterMenu.options(group, [
            { value: "needs_me", text: Labels.sectionText("needs_me") },
            { value: "changed", text: Labels.sectionText("changed") },
            { value: "waiting", text: Labels.sectionText("waiting") }
        ])
    }

    GroupMenu {
        group: "reasons"
        title: filterMenu.groupTitle(i18n("Reason"), group)
        model: filterMenu.options(group, Filters.reasonOptions(filterMenu.items, filterMenu.filters.reasons)
            .map(o => ({ value: o.value, text: Labels.reasonText({ code: o.value }), present: o.present })))
    }

    GroupMenu {
        group: "repos"
        title: filterMenu.groupTitle(i18n("Repository"), group)
        model: filterMenu.options(group, Filters.repoOptions(filterMenu.items, filterMenu.filters.repos))
    }

    PlasmaComponents3.MenuSeparator {}

    PlasmaComponents3.MenuItem {
        icon.name: "edit-clear-all"
        text: i18n("Clear filters")
        enabled: filterMenu.active
        onTriggered: filterMenu.clearRequested()
    }

    PlasmaComponents3.MenuItem {
        icon.name: "configure"
        text: i18n("Scope settings…")
        onTriggered: filterMenu.scopeSettingsRequested()
    }
}
