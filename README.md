# Explain

Explain translates text from the Omarchy bar. Select a word or phrase in any app and press a shortcut: a panel opens with the translation, pronunciation and usage examples, and closes with Escape.

<img src="preview.png" alt="Explain panel translating the Latin phrase “Sapienti sat” into English" width="400">

It's meant for quick lookups while you read or write in another language, without switching to a separate app. Translations come from an AI agent you already use, Codex, Claude Code or OpenCode, so there's no separate translation service or API key. The prompt is editable, so you can change what the answer contains.

Explain is inspired by [EasyDict](https://github.com/tisfeng/Easydict) for macOS.

## Requirements

- Omarchy.
- Python 3 and `wl-clipboard`.
- At least one signed-in agent: Codex, Claude Code or OpenCode. Explain uses the account selected in Omarchy, so no API key is needed.

The text you translate is sent to the selected agent's provider. Explain sends nothing in the background.

## Install

```sh
omarchy plugin add https://github.com/chimit/omarchy-explain --enable
```

To translate a selection with a shortcut, add this line to `~/.config/hypr/bindings.lua` (the panel settings show it with a copy button):

```lua
o.bind("SUPER + SHIFT + CTRL + T", "Translate selection", "omarchy-shell chimit.explain selection")
```

## Use

- Select text in any app and press the shortcut, or click the bar icon and type. Enter translates, Shift+Enter adds a new line, Escape closes.
- Pick the translation language in the list above the answer. It remembers your choice, and recent languages stay at the top.
- The gear opens settings: the agent model, reasoning effort and the prompt. In the prompt, `{target_language}` becomes the chosen language and `{system_language}` the Omarchy interface language. Default restores the built-in prompt from `Prompt.js`.

## Agents

Each agent is a module in `providers/` with the same small interface, described in `providers/__init__.py`. To support another agent, add a module there; `explain.py` itself knows no agent.

## Remove

```sh
omarchy plugin remove chimit.explain
```

Remove the shortcut line from `~/.config/hypr/bindings.lua` if you added it.

## Development

```sh
omarchy plugin validate .
python3 -m unittest discover -s tests
node tests/test_markdown.js
```
