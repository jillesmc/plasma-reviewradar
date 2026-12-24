import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Dialogs as QtDialogs
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.plasma.core as PlasmaCore

import "labels.js" as Labels
import "command.js" as Command
import "configpages.js" as ConfigPages

// Settings › Notifications (_uiux.md S13; US-017–US-020): per class a KDE popup
// switch, a sound switch, a sound source (theme sound or custom file) and Test.
//
// `radar.py list-sounds` runs once on open: the picker lists every sound of the
// system sound themes (the KDE theme first, then ocean and freedesktop), and
// "Custom file…" opens the file dialog in that theme's folder.
//
// `radar.py check-sound` runs from this page through its own executable
// DataSource: once on open (is canberra-gtk-play installed?) and for every
// custom file (on open, when picked and before each Test), so a missing player
// disables the sound controls with a reason and a missing file says
// "File not found". Test plays through the same canberra-gtk-play command line
// as the widget (command.js soundCommand: a missing file falls back to the
// class's default theme sound) and ignores Do Not Disturb (ADR-004).
//
// Every `cfg_<name>` property maps to <entry name="<name>"> in contents/config/main.xml.
//
// Plasma 5.27 variant (plasma5/overlay.json): the executable engine is
// PlasmaCore.DataSource (Plasma5Support does not exist on Plasma 5), and the
// file dialog is QtQuick.Dialogs 1.3 (`folder`/`fileUrl`, `selectExisting`
// instead of Qt 6 `currentFolder`/`selectedFile`, `fileMode`). It has no way to
// preselect a file, so it opens in the current file's folder (set again after
// open(): the first open ignores a folder set before it). Qt 5.15 fails to
// compile a `const` local in SoundGroup's onActivated handler ("Identifier
// option has already been declared"; inline component used three times), so
// that local is a `var`. Qt 5.15 inline components do not see the file's JS
// imports (they are null there), so SoundGroup reaches ConfigPages and Labels
// through the page's configPages/labels properties.
// labels.js gets the dialog's i18n functions themselves, not closures over this
// page: the Plasma 5 dialog destroys the page it leaves, and closures over a
// destroyed page throw ("i18nc is not defined") when the next page's bindings call them.
KCM.SimpleKCM {
    id: page

    property bool cfg_notifyNeedsMe
    property bool cfg_notifyNeedsMeDefault
    property bool cfg_notifyChanged
    property bool cfg_notifyChangedDefault
    property bool cfg_notifyWaiting
    property bool cfg_notifyWaitingDefault
    property bool cfg_soundNeedsMe
    property bool cfg_soundNeedsMeDefault
    property bool cfg_soundChanged
    property bool cfg_soundChangedDefault
    property bool cfg_soundWaiting
    property bool cfg_soundWaitingDefault
    property string cfg_soundNeedsMeSource
    property string cfg_soundNeedsMeSourceDefault
    property string cfg_soundChangedSource
    property string cfg_soundChangedSourceDefault
    property string cfg_soundWaitingSource
    property string cfg_soundWaitingSourceDefault

    readonly property string scriptPath: decodeURIComponent(
        Qt.resolvedUrl("../code/radar.py").toString().replace(/^file:\/\//, ""))
    // Last check-sound answer: null until the first one arrives (controls stay enabled).
    property var soundCheck: null
    readonly property bool soundAvailable: soundCheck === null || soundCheck.available === true
    // fileOk per absolute path, from check-sound --file.
    property var fileChecks: ({})
    // list-sounds answer: [{id, theme, file, source}] and the theme folder (empty until it arrives).
    property var themeSounds: []
    property string soundFolder: ""
    // The JS imports, for SoundGroup (Qt 5.15 inline components cannot see them).
    readonly property var configPages: ConfigPages
    readonly property var labels: Labels

    function check(source, cls) {
        checker.connectSource(ConfigPages.checkSoundCommand(scriptPath, source, cls));
    }

    function checkFile(source, cls) {
        if (ConfigPages.parseSource(source, cls).kind === "file")
            check(source, cls);
    }

    function test(source, cls) {
        checkFile(source, cls);
        player.connectSource(Command.soundCommand(source, cls));
    }

    function setSource(cls, source) {
        if (cls === "needs_me")
            cfg_soundNeedsMeSource = source;
        else if (cls === "changed")
            cfg_soundChangedSource = source;
        else
            cfg_soundWaitingSource = source;
        checkFile(source, cls);
    }

    function chooseFile(cls) {
        fileDialog.cls = cls;
        const folder = ConfigPages.dialogFolder(cls === "needs_me" ? cfg_soundNeedsMeSource
            : (cls === "changed" ? cfg_soundChangedSource : cfg_soundWaitingSource), cls, soundFolder);
        fileDialog.folder = folder;
        fileDialog.open();
        // The Qt 5 widget dialog is created by the first open() and ignores a folder set before it.
        fileDialog.folder = folder;
    }

    Component.onCompleted: {
        Labels.install(i18n, i18nc, i18np);
        check("", "needs_me"); // player availability
        lister.connectSource(ConfigPages.listSoundsCommand(scriptPath));
        checkFile(cfg_soundNeedsMeSource, "needs_me");
        checkFile(cfg_soundChangedSource, "changed");
        checkFile(cfg_soundWaitingSource, "waiting");
    }

    PlasmaCore.DataSource {
        id: checker
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName); // one-shot
            const result = ConfigPages.parseJson(data);
            if (!result)
                return;
            page.soundCheck = result;
            if (result.file !== undefined) {
                const checks = Object.assign({}, page.fileChecks);
                checks[result.file] = result.fileOk === true;
                page.fileChecks = checks;
            }
        }
    }

    PlasmaCore.DataSource {
        id: lister
        engine: "executable"
        connectedSources: []
        onNewData: (sourceName, data) => {
            disconnectSource(sourceName); // one-shot
            const result = ConfigPages.parseJson(data);
            if (!result)
                return; // keep the built-in theme sound list
            page.themeSounds = Array.isArray(result.sounds) ? result.sounds : [];
            page.soundFolder = result.folder ? String(result.folder) : "";
        }
    }

    PlasmaCore.DataSource {
        id: player
        engine: "executable"
        connectedSources: []
        onNewData: sourceName => disconnectSource(sourceName) // one-shot; the player runs detached
    }

    QtDialogs.FileDialog {
        id: fileDialog
        property string cls: "needs_me"
        title: i18n("Choose a sound file")
        selectExisting: true
        selectMultiple: false
        selectFolder: false
        nameFilters: [i18n("Sound files (*.oga *.ogg *.wav *.flac)"), i18n("All files (*)")]
        onAccepted: page.setSource(cls, ConfigPages.fileSource(ConfigPages.localPath(fileUrl)))
    }

    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            visible: !page.soundAvailable
            type: Kirigami.MessageType.Warning
            text: i18n("Install libcanberra to enable sounds")
        }

        SoundGroup {
            id: needsMeGroup
            twinFormLayouts: [changedGroup, waitingGroup]
            cls: "needs_me"
            title: Labels.sectionText("needs_me")
            notifyOn: page.cfg_notifyNeedsMe
            soundOn: page.cfg_soundNeedsMe
            source: page.cfg_soundNeedsMeSource
            onNotifyToggled: on => page.cfg_notifyNeedsMe = on
            onSoundToggled: on => page.cfg_soundNeedsMe = on
            available: page.soundAvailable
            fileChecks: page.fileChecks
            themeSounds: page.themeSounds
            onSourcePicked: picked => page.setSource(cls, picked)
            onCustomFileRequested: page.chooseFile(cls)
            onTestRequested: page.test(source, cls)
        }

        SoundGroup {
            id: changedGroup
            twinFormLayouts: [needsMeGroup, waitingGroup]
            cls: "changed"
            title: Labels.sectionText("changed")
            notifyOn: page.cfg_notifyChanged
            soundOn: page.cfg_soundChanged
            source: page.cfg_soundChangedSource
            onNotifyToggled: on => page.cfg_notifyChanged = on
            onSoundToggled: on => page.cfg_soundChanged = on
            available: page.soundAvailable
            fileChecks: page.fileChecks
            themeSounds: page.themeSounds
            onSourcePicked: picked => page.setSource(cls, picked)
            onCustomFileRequested: page.chooseFile(cls)
            onTestRequested: page.test(source, cls)
        }

        SoundGroup {
            id: waitingGroup
            twinFormLayouts: [needsMeGroup, changedGroup]
            cls: "waiting"
            title: Labels.sectionText("waiting")
            notifyOn: page.cfg_notifyWaiting
            soundOn: page.cfg_soundWaiting
            source: page.cfg_soundWaitingSource
            onNotifyToggled: on => page.cfg_notifyWaiting = on
            onSoundToggled: on => page.cfg_soundWaiting = on
            available: page.soundAvailable
            fileChecks: page.fileChecks
            themeSounds: page.themeSounds
            onSourcePicked: picked => page.setSource(cls, picked)
            onCustomFileRequested: page.chooseFile(cls)
            onTestRequested: page.test(source, cls)
        }

        QQC2.Label {
            Layout.fillWidth: true
            text: i18n("Sounds are muted while Do Not Disturb is on")
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            wrapMode: Text.Wrap
        }
    }

    // One status class: popup switch, sound switch, source picker and Test.
    component SoundGroup: Kirigami.FormLayout {
        id: group

        property string cls
        property string title
        property bool notifyOn
        property bool soundOn
        property string source
        property bool available: true      // canberra-gtk-play is installed
        property var fileChecks: ({})      // fileOk per absolute path
        property var themeSounds: []       // list-sounds entries

        signal notifyToggled(bool on)
        signal soundToggled(bool on)
        signal sourcePicked(string source)
        signal customFileRequested()
        signal testRequested()

        readonly property var options: page.configPages.soundOptions(source, cls, themeSounds)
        readonly property var parsed: page.configPages.parseSource(source, cls)
        // true/false once check-sound answered for a custom file, else undefined.
        readonly property var fileOk: parsed.kind === "file" ? fileChecks[parsed.value] : undefined

        function optionText(option) {
            if (option.kind === page.configPages.CUSTOM)
                return i18n("Custom file…");
            if (option.id)
                return page.labels.soundEventText(option.id);
            if (option.kind === "file")
                return i18nc("sound source: a custom file name", "File: %1", page.configPages.baseName(option.value));
            return page.labels.soundEventText(option.value);
        }

        function selectCurrent() {
            combo.currentIndex = Qt.binding(() => page.configPages.optionIndex(group.options, group.source, group.cls));
        }

        Layout.fillWidth: true

        Item {
            Kirigami.FormData.isSection: true
            Kirigami.FormData.label: group.title
        }

        QQC2.Switch {
            Kirigami.FormData.label: i18n("Popup:")
            text: i18n("Show notification")
            checked: group.notifyOn
            onToggled: group.notifyToggled(checked)
        }

        QQC2.Switch {
            Kirigami.FormData.label: i18n("Sound:")
            text: i18n("Play sound")
            enabled: group.available
            checked: group.soundOn
            onToggled: group.soundToggled(checked)
        }

        RowLayout {
            Kirigami.FormData.label: i18n("Sound source:")
            spacing: Kirigami.Units.smallSpacing

            QQC2.ComboBox {
                id: combo
                Layout.minimumWidth: Kirigami.Units.gridUnit * 12
                enabled: group.available && group.soundOn
                model: group.options.map(option => group.optionText(option))
                currentIndex: page.configPages.optionIndex(group.options, group.source, group.cls)
                Accessible.name: i18n("%1 sound source", group.title)
                onActivated: index => {
                    var option = group.options[index];
                    if (option.kind === page.configPages.CUSTOM) {
                        group.selectCurrent();
                        group.customFileRequested();
                    } else {
                        group.sourcePicked(page.configPages.optionSource(option));
                        group.selectCurrent();
                    }
                }
            }

            QQC2.Button {
                text: i18n("Test")
                icon.name: "media-playback-start"
                enabled: group.available
                onClicked: group.testRequested()
                QQC2.ToolTip.text: i18n("Plays the selected sound now, even while Do Not Disturb is on")
                QQC2.ToolTip.visible: hovered
                QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
            }
        }

        QQC2.Label {
            visible: group.parsed.kind === "file" && group.fileOk !== false
            Layout.maximumWidth: Kirigami.Units.gridUnit * 20
            text: group.parsed.kind === "file" ? group.parsed.value : ""
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            elide: Text.ElideMiddle
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 20
            visible: group.fileOk === false
            type: Kirigami.MessageType.Error
            text: i18n("File not found: %1. The default sound plays instead", group.parsed.value)
        }
    }
}
