import QtQuick
import QtQuick.Controls as Controls
import Quickshell
import Quickshell.Io
import qs.Commons
import qs.Commons as Commons
import qs.Ui
import qs.Ui as Ui
import "Markdown.js" as Markdown
import "Prompt.js" as Prompt

Panel {
  id: root
  moduleName: "chimit.explain"
  ipcTarget: moduleName
  manageIpc: false
  implicitWidth: icon.implicitWidth
  implicitHeight: icon.implicitHeight
  property string sourceText: ""
  // Secondary text: halfway to the background, so it reads as muted on light and dark themes alike.
  readonly property color muted: Qt.tint(Commons.Color.popups.text, Qt.alpha(Commons.Color.popups.background, 0.45))
  property string answer: ""
  // An i18n key, translated in a binding so it follows a language switch.
  property string status: ""
  readonly property string shownText: status === "tooLong" ? strings.t(status).arg(Commons.I18n.formatNumber(Prompt.maxTextLength))
    : status ? strings.t(status) : answer
  function show(key) { status = key; answer = "" }
  // Translation language: the last one chosen, until then the interface language.
  property string chosenTarget: setting("target", "")
  readonly property string target: chosenTarget in languageCatalog ? chosenTarget : Commons.I18n.language
  // The prompt gets English names: a name in its own script pulls the answer toward that language.
  function promptName(code) { var l = languageCatalog[code]; return l && l.englishName || code }
  // Omarchy's own language list; a name is its English name and its own name, which tells variants apart.
  Commons.WatchedFile { id: localesFile; path: Commons.I18n.omarchyPath + "/default/i18n/locales.json" }
  readonly property var languageCatalog: Commons.I18n.parseCatalog(localesFile.text)
  function languageName(code) {
    var l = languageCatalog[code]
    if (!l) return code
    return l.name && l.name !== l.englishName ? l.englishName + " · " + l.name : l.englishName
  }
  readonly property var allLanguages: Object.keys(languageCatalog).map(function(code) { return {value: code, label: languageName(code)} })
    .sort(function(a, b) { return a.label.localeCompare(b.label) })
  property string modelId: setting("model", "")
  property string effort: setting("effort", "default")
  property var modelOptions: []
  // Until a model is chosen, the Omarchy default agent's default model answers.
  readonly property string activeModel: modelId || (modelOptions.filter(function(o) { return o.omarchyDefault })[0] || {value: ""}).value
  function modelEfforts(id) {
    for (var i = 0; i < modelOptions.length; i++) if (modelOptions[i].value === id) return modelOptions[i].efforts
    return ["default"]
  }
  // An agent's default that resolves to a listed model is a mark on that model; one that does not stays an option.
  function modelName(o) {
    if (o.agent) return o.agent + " · " + strings.t("agentDefault") + (o.resolvedModel ? " (" + o.resolvedModel + ")" : "")
    return o.labelKey ? strings.t(o.labelKey) : o.label
  }
  function modelLabel(o) { return modelName(o) + (o.isDefault ? " (" + strings.t("defaultMark") + ")" : "") }
  // The header shows the active model and effort, as other panels show their key state.
  readonly property string modelSummary: {
    var o = modelOptions.filter(function(item) { return item.value === activeModel })[0]
    return o ? modelName(o) + (effort !== "default" ? " · " + effort : "") : ""
  }
  function effortChoices() {
    var levels = modelEfforts(activeModel), out = []
    for (var i = 0; i < levels.length; i++) out.push({value: levels[i], label: levels[i] === "default" ? strings.t("agentDefault") : levels[i]})  // agents name their own levels
    return out
  }
  property string lastKey: ""
  property string lastAnswer: ""
  // Recently chosen languages, newest first; they lead the language list.
  property var recent: setting("recent", [])
  property string requestKey: ""
  property bool busy: false
  property bool pending: false
  property bool showModels: false
  property string customPrompt: setting("promptTemplate", "")
  readonly property string effectivePrompt: customPrompt || Prompt.defaultPrompt
  property string promptDraft: ""
  property bool promptInvalid: false
  property bool promptDraftInitialized: false
  property bool shortcutCopied: false
  readonly property string shortcutKeys: "SUPER + SHIFT + CTRL + T"
  readonly property string shortcutLabel: shortcutKeys.toLowerCase().replace(/\b\w/g, function(c) { return c.toUpperCase() })
  // JSON string escaping is also a valid Lua string literal.
  readonly property string shortcutCommand: 'o.bind(' + JSON.stringify(shortcutKeys) + ', ' + JSON.stringify(strings.t("shortcutDescription")) + ', "omarchy-shell chimit.explain selection")'
  readonly property var choices: buildChoices()
  // resolvedUrl percent-encodes spaces and non-ASCII characters in the path.
  readonly property string script: decodeURIComponent(Qt.resolvedUrl("explain.py").toString().replace(/^file:\/\//, ""))
  Commons.Translations { id: strings; directory: Qt.resolvedUrl("i18n") }
  function save() {
    var entry = {id: moduleName, target: chosenTarget, model: modelId, effort: effort, recent: recent, promptTemplate: customPrompt}
    for (var key in root.settings) if (!(key in entry)) entry[key] = root.settings[key]
    root.settings = entry
    if (bar && bar.shell && typeof bar.shell.updateEntryInline === "function") bar.shell.updateEntryInline(moduleName, entry)
  }
  function commitPromptDraft() {
    var draft = promptDraft
    if (!draft.trim() || draft.length > Prompt.maxPromptLength || draft.indexOf("{target_language}") < 0) { promptInvalid = true; return }
    promptInvalid = false
    var next = draft === Prompt.defaultPrompt ? "" : draft
    if (customPrompt !== next) { customPrompt = next; save() }
  }
  function buildChoices() {
    var top = [target].concat(recent).filter(function(v, i, list) { return list.indexOf(v) === i })
    var first = top.map(function(code) { return allLanguages.find(function(l) { return l.value === code }) }).filter(Boolean)
    return first.concat(allLanguages.filter(function(l) { return top.indexOf(l.value) < 0 }))
  }
  function selectLanguage(value) {
    if (!value) return
    recent = [value].concat(recent.filter(function(v) { return v !== value })).slice(0, 5)
    var changed = value !== target
    chosenTarget = value
    save()
    if (changed && sourceText.trim()) translate()
  }
  function translate() {
    if (!sourceText.trim()) { show("empty"); return }
    // Until the model list loads, the saved model is trusted.
    if (modelOptions.length && !modelOptions.some(function(o) { return o.value === activeModel && o.available !== false })) { show("noAgent"); return }
    if (sourceText.length > Prompt.maxTextLength) { show("tooLong"); return }
    var model = activeModel || "auto"
    var prompt = effectivePrompt.split("{target_language}").join(promptName(target))
      .split("{system_language}").join(promptName(Commons.I18n.language))
    var key = JSON.stringify([sourceText, model, effort, prompt])
    if (busy) {
      if (key === requestKey) return
      // Stop the outdated request; onExited starts this one.
      pending = true; show("waiting"); explainProc.running = false; return
    }
    if (key === lastKey && lastAnswer) { status = ""; answer = lastAnswer; return }
    requestKey = key
    pending = false; show("waiting"); busy = true
    explainProc.command = ["python3", root.script, model, activeModel ? effort : "default"]
    explainProc.payload = JSON.stringify({text: sourceText, prompt: prompt})
    explainProc.stdinEnabled = true
    explainProc.running = true
  }
  function toggleSettings() {
    showModels = !showModels
    if (showModels) {
      if (!modelsProc.running) modelsProc.running = true
      if (!promptDraftInitialized) { promptDraft = effectivePrompt; promptDraftInitialized = true }
    } else if (promptSaveTimer.running) {
      promptSaveTimer.stop(); commitPromptDraft()
    }
    Qt.callLater(function() {
      var content = popup.loadedContent
      if (content) (showModels ? content.settingsView : content.editor).forceActiveFocus()
    })
  }
  function selection() { root.showModels = false; root.open(); if (!selectionProc.running) selectionProc.running = true }
  ShellIpc {
    target: "chimit.explain"
    function open() { root.open() }
    function close() { root.close() }
    function toggle() { root.toggle() }
    function selection() { root.selection() }
  }
  Connections {
    target: Commons.I18n
    function onLanguageChanged() { if (root.sourceText.trim()) root.translate() }
  }
  // Nothing runs while the panel is idle: models load on first open.
  onOpenedChanged: if (opened && !modelOptions.length && !modelsProc.running) modelsProc.running = true
  Timer { id: promptSaveTimer; interval: 800; onTriggered: root.commitPromptDraft() }
  Process {
    id: modelsProc
    command: ["python3", root.script, "--models"]
    stdout: StdioCollector { onStreamFinished: {
      try {
        var options = JSON.parse(text).map(function(item) {
          var o = {value: item.id, label: item.name, efforts: item.efforts || ["default"], isDefault: !!item.isDefault, omarchyDefault: !!item.omarchyDefault}
          if (item.id.endsWith("::default")) { o.agent = item.agent || ""; o.resolvedModel = item.resolvedModel || "" }
          return o
        })
        if (root.modelId && !options.some(function(o) { return o.value === root.modelId }))
          options.unshift({value: root.modelId, labelKey: "modelUnavailable", efforts: [root.effort], available: false})
        root.modelOptions = options
        var levels = root.modelEfforts(root.activeModel)
        if (levels.indexOf(root.effort) < 0) root.effort = levels[0]
      } catch (e) { console.warn("Explain model list unavailable") }
    } }
  }
  Process {
    id: shortcutCopyProc
    command: ["wl-copy", "--type", "text/plain;charset=utf-8"]
    onStarted: { write(root.shortcutCommand); stdinEnabled = false }
    onExited: function(code) { if (code === 0) { root.shortcutCopied = true; shortcutCopyTimer.restart() } }
  }
  Timer { id: shortcutCopyTimer; interval: 2500; onTriggered: root.shortcutCopied = false }
  Process {
    id: selectionProc
    command: ["wl-paste", "--primary", "--no-newline", "--type", "text/plain"]
    stdout: StdioCollector { onStreamFinished: {
      var value = String(text || "")
      if (!value.trim()) { root.show("empty"); return }
      root.sourceText = value; root.translate()
    } }
    onExited: function(code) { if (code !== 0) root.show("empty") }
  }
  Process {
    id: explainProc
    property string output: ""
    property string payload: ""
    stdout: StdioCollector { onStreamFinished: explainProc.output = String(text || "") }
    onStarted: {
      output = ""
      write(payload)
      payload = ""
      stdinEnabled = false
    }
    onExited: function(code) {
      root.busy = false
      if (root.pending) { Qt.callLater(root.translate); return }
      if (code !== 0 || !output.trim()) { root.show("failure"); return }
      root.status = ""; root.answer = output
      root.lastKey = root.requestKey; root.lastAnswer = output
    }
  }
  BarIconButton {
    id: icon
    anchors.fill: parent
    bar: root.bar
    text: "󰊿"
    slotSize: Style.bar.statusSlot
    tooltipText: strings.t("title")
    onPressed: function(button) { root.toggle() }
  }
  KeyboardPanel {
    id: popup
    anchorItem: icon
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: popup.loadedContent ? (root.showModels ? popup.loadedContent.settingsView : popup.loadedContent.editor) : null
    contentWidth: popup.fittedContentWidth(Style.space(380))
    contentHeight: popup.fittedContentHeight(popup.loadedContentHeight)
    content: Item {
      id: body
      property alias editor: input
      property alias settingsView: settingsContent
      implicitHeight: column.implicitHeight
      Column {
        id: column
        width: parent.width
        spacing: Style.space(14)
        Ui.PanelHero {
          id: settingsHeader
          width: parent.width
          title: root.showModels ? strings.t("settings") : strings.t("title")
          meta: root.showModels ? "" : root.modelSummary
          foreground: Commons.Color.popups.text
          iconComponent: Component {
            Text { textFormat: Text.PlainText; text: root.showModels ? "󰒓" : "󰊿"; color: Commons.Color.popups.text; font.family: Style.font.family; font.pixelSize: Style.font.display }
          }
          trailingControl: Component {
            Ui.HeroButton {
              glyph: root.showModels ? "󰅖" : "󰒓"
              tooltip: root.showModels ? strings.t("back") : strings.t("settings")
              activeFocusOnTab: true
              hasCursor: activeFocus
              Keys.onReturnPressed: clicked()
              Keys.onSpacePressed: clicked()
              onClicked: root.toggleSettings()
            }
          }
        }
        Column {
          id: settingsContent
          visible: root.showModels
          Keys.onEscapePressed: root.toggleSettings()
          width: parent.width
          spacing: Style.space(14)
        Ui.Dropdown {
          id: modelField
          width: parent.width
          showLabel: true
          label: strings.t("model").toUpperCase()
          value: root.activeModel
          // Labels are translated here so they follow a language switch.
          options: root.modelOptions.map(function(o) {
            return {value: o.value, label: root.modelLabel(o)}
          })
          onChanged: function(v) { root.modelId = v; root.effort = root.modelEfforts(v)[0]; root.save() }
        }
        Ui.Dropdown {
          id: effortField
          width: parent.width
          showLabel: true
          label: strings.t("reasoning").toUpperCase()
          value: root.effort
          options: root.effortChoices()
          onChanged: function(v) { root.effort = v; root.save() }
        }
        Column {
          id: promptSection
          width: parent.width
          spacing: Style.space(10)
          Ui.PanelSeparator { id: promptSeparator; foreground: Commons.Color.popups.text }
          Ui.PanelSectionHeader { id: promptHeading; text: strings.t("promptTitle").toUpperCase(); foreground: Commons.Color.popups.text }
          Text {
            id: promptInfo
            textFormat: Text.PlainText
            width: parent.width
            wrapMode: Text.Wrap
            text: strings.t("promptVariables")
            color: root.muted
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }
          Ui.BorderSurface {
            width: parent.width
            height: {
              if (popup.availableCardHeight <= 0) return Style.space(200)
              var other = popup.verticalContentInset + settingsHeader.height + column.spacing
                + modelField.implicitHeight + effortField.implicitHeight + shortcutSection.implicitHeight
                + settingsContent.spacing * 3 + promptSeparator.implicitHeight + promptHeading.implicitHeight
                + promptInfo.implicitHeight + promptActions.implicitHeight
                + (promptError.visible ? promptError.implicitHeight : 0)
                + promptSection.spacing * (promptError.visible ? 5 : 4)
              return Math.max(Style.space(40), Math.min(Style.space(200), popup.availableCardHeight - other))
            }
            color: Style.normalFillFor(Commons.Color.popups.text)
            borderSpec: Border.controlSpec(promptInput.activeFocus ? "focus" : "normal", Commons.Color.popups.text, Commons.Color.accent)
            radius: Style.cornerRadius
            Controls.ScrollView {
              id: promptScroll
              anchors.fill: parent
              clip: true
              contentWidth: availableWidth
              Component.onCompleted: contentItem.boundsBehavior = Flickable.StopAtBounds
              Controls.ScrollBar.vertical.policy: Controls.ScrollBar.AsNeeded
              Controls.ScrollBar.horizontal.policy: Controls.ScrollBar.AlwaysOff
              Controls.TextArea {
                id: promptInput
                width: promptScroll.availableWidth
                text: root.promptDraft
                onTextChanged: { if (root.promptDraft !== text) { root.promptDraft = text; root.promptInvalid = false; promptSaveTimer.restart() } }
                wrapMode: TextEdit.Wrap
                selectByMouse: true
                color: Commons.Color.popups.text
                font.family: Style.font.family
                font.pixelSize: Style.font.bodySmall
                background: null
              }
            }
          }
          Text {
            id: promptError
            visible: root.promptInvalid
            width: parent.width
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            text: strings.t("promptInvalid").arg(Commons.I18n.formatNumber(Prompt.maxPromptLength))
            color: root.bar ? root.bar.urgent : Commons.Color.accent
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }
          Row {
            id: promptActions
            spacing: Style.space(8)
            Ui.Button { text: strings.t("restorePrompt"); bordered: true; focusable: true; onClicked: { promptSaveTimer.stop(); root.promptDraft = Prompt.defaultPrompt; root.commitPromptDraft() } }
          }
        }
        Column {
          id: shortcutSection
          width: parent.width
          spacing: Style.space(6)
          Ui.PanelSeparator { foreground: Commons.Color.popups.text }
          Ui.PanelSectionHeader { text: strings.t("shortcutHeading").toUpperCase(); foreground: Commons.Color.popups.text }
          Text {
            width: parent.width
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            text: strings.t("shortcutInstructions")
            color: root.muted
            font.family: Style.font.family
            font.pixelSize: Style.font.bodySmall
          }
          Ui.BorderSurface {
            id: shortcutBox
            width: parent.width
            implicitHeight: Math.max(shortcutCode.implicitHeight + Style.space(16), copyShortcut.implicitHeight)
            height: implicitHeight
            color: Style.normalFillFor(Commons.Color.popups.text)
            borderSpec: Border.controlSpec("normal", Commons.Color.popups.text, Commons.Color.accent)
            radius: Style.cornerRadius
            TextEdit {
              id: shortcutCode
              anchors.left: parent.left
              anchors.right: copyShortcut.left
              anchors.verticalCenter: parent.verticalCenter
              anchors.leftMargin: Style.space(8)
              anchors.rightMargin: Style.space(5)
              textFormat: TextEdit.PlainText
              wrapMode: TextEdit.Wrap
              readOnly: true
              selectByMouse: true
              text: root.shortcutCommand
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.bodySmall
            }
            Ui.PanelActionButton {
              id: copyShortcut
              anchors.right: parent.right
              anchors.rightMargin: Style.space(4)
              anchors.verticalCenter: parent.verticalCenter
              iconText: root.shortcutCopied ? "󰄬" : "󰆏"
              tooltipText: root.shortcutCopied ? strings.t("shortcutCopied") : strings.t("copyShortcut")
              foreground: Commons.Color.popups.text
              focusable: true
              onClicked: if (!shortcutCopyProc.running) { shortcutCopyProc.stdinEnabled = true; shortcutCopyProc.running = true }
            }
          }
        }
        }
        Column {
          id: mainContent
          width: parent.width
          visible: !root.showModels
          spacing: Style.space(14)
        Ui.PanelSeparator { foreground: Commons.Color.popups.text }
        Ui.PanelSectionHeader { text: strings.t("source").toUpperCase(); foreground: Commons.Color.popups.text }
        Ui.BorderSurface {
          width: parent.width
          height: Style.space(85)
          color: Style.normalFillFor(Commons.Color.popups.text)
          borderSpec: Border.controlSpec(input.activeFocus ? "focus" : "normal", Commons.Color.popups.text, Commons.Color.accent)
          radius: Style.cornerRadius
          Controls.ScrollView {
            id: inputScroll
            Component.onCompleted: contentItem.boundsBehavior = Flickable.StopAtBounds
            anchors.fill: parent
            clip: true
            contentWidth: availableWidth
            Controls.ScrollBar.vertical.policy: Controls.ScrollBar.AsNeeded
            Controls.ScrollBar.horizontal.policy: Controls.ScrollBar.AlwaysOff
            Controls.TextArea {
              id: input
              width: inputScroll.availableWidth
              wrapMode: TextEdit.Wrap
              selectByMouse: true
              color: Commons.Color.popups.text
              font.family: Style.font.family
              font.pixelSize: Style.font.body
              placeholderText: strings.t("placeholder").arg(root.shortcutLabel)
              text: root.sourceText
              onTextChanged: if (root.sourceText !== text) root.sourceText = text
              background: null
              Keys.onPressed: function(event) {
                if (!(event.modifiers & Qt.ShiftModifier) && (event.key === Qt.Key_Return || event.key === Qt.Key_Enter)) { root.translate(); event.accepted = true }
                else if (event.key === Qt.Key_Escape) { root.close(); event.accepted = true }
              }
            }
          }
        }
        Ui.PanelSeparator { foreground: Commons.Color.popups.text }
        // The translation language belongs to the result, so it sits in the result's header.
        Item {
          width: parent.width
          height: targetField.implicitHeight
          Ui.PanelSectionHeader { id: resultHeader; anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; text: strings.t("result").toUpperCase(); foreground: Commons.Color.popups.text }
          Ui.SearchableDropdown {
            id: targetField
            anchors.left: resultHeader.right
            anchors.leftMargin: Style.space(14)
            anchors.right: parent.right
            showLabel: false
            options: root.choices
            value: root.target
            placeholderText: strings.t("searchLanguages")
            emptyText: strings.t("noLanguages")
            // The dropdown assigns its own value on selection, which breaks this binding.
            onChanged: function(v) { targetField.value = Qt.binding(function() { return root.target }); root.selectLanguage(v) }
          }
        }
        Text {
          visible: root.shownText === ""
          width: parent.width
          textFormat: Text.PlainText
          wrapMode: Text.Wrap
          text: strings.t("emptyResult")
          color: root.muted
          font.family: Style.font.family
          font.pixelSize: Style.font.body
        }
        Flickable {
          id: resultScroll
          visible: root.shownText !== ""
          width: parent.width
          height: {
            var desired = Math.max(Style.space(45), result.implicitHeight + Style.space(12))
            if (popup.availableCardHeight <= 0) return desired
            var other = popup.verticalContentInset + settingsHeader.height + column.spacing
            var count = 0
            for (var i = 0; i < mainContent.children.length; i++) {
              var child = mainContent.children[i]
              if (child === resultScroll || !child.visible) continue
              other += child.height
              count++
            }
            other += mainContent.spacing * count
            return Math.min(desired, Math.max(1, popup.availableCardHeight - other))
          }
          contentWidth: width
          contentHeight: result.implicitHeight
          clip: true
          boundsBehavior: Flickable.StopAtBounds
          Controls.ScrollBar.vertical: Controls.ScrollBar { }
          TextEdit {
            id: result; width: resultScroll.width; readOnly: true; selectByMouse: true; textFormat: TextEdit.MarkdownText; wrapMode: TextEdit.Wrap
            text: Markdown.sanitize(root.shownText); color: Commons.Color.popups.text; font.family: Style.font.family
            // Same size in points: Qt 6.12 derives Markdown paragraph spacing from the point size,
            // which is -1 for a pixel-sized font, so paragraphs would touch (qtextmarkdownimporter.cpp).
            font.pointSize: Qt.font({pixelSize: Style.font.body}).pointSize
          }
        }
        }
      }
    }
  }
}
