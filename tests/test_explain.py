import contextlib
import importlib.util
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

PATH = Path(__file__).resolve().parents[1] / "explain.py"
sys.path.insert(0, str(PATH.parent))
REQUEST = {"text": "hello", "prompt": "Translate into German."}
spec = importlib.util.spec_from_file_location("explain_translate", PATH)
backend = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backend)
codex, claude, opencode = (backend.PROVIDERS[k] for k in ("codex", "claude", "opencode"))


class TranslationTests(unittest.TestCase):
    def test_text_is_sent_via_stdin_not_process_arguments(self):
        text = "Sensitive sample <img src='https://example.invalid'>"
        output = io.StringIO()
        def run(command, **kwargs):
            self.assertNotIn(text, command)
            self.assertIn(text, kwargs["input"])
            self.assertIn("Translate into German.", kwargs["input"])
            self.assertIn("--ephemeral", command)
            self.assertIn("shell_tool", command)
            self.assertIn('model_reasoning_effort="none"', command)
            Path(command[command.index("-o") + 1]).write_text("translation", encoding="utf-8")
            return type("Result", (), {"returncode": 0})()
        with patch.object(sys, "argv", [str(PATH), "codex::gpt-6-luna", "none"]), \
             patch.object(sys, "stdin", io.StringIO(json.dumps(dict(REQUEST, text=text)))), \
             patch.object(codex, "env", return_value={}), \
             patch.object(subprocess, "run", side_effect=run), contextlib.redirect_stdout(output):
            backend.main()
        self.assertEqual(output.getvalue().strip(), "translation")

    def test_claude_request_disables_tools_and_sends_text_on_stdin(self):
        output = io.StringIO()
        def run(command, **kwargs):
            self.assertEqual(command[0], "claude")
            self.assertIn("--no-session-persistence", command)
            self.assertEqual(command[command.index("--tools") + 1], "")
            self.assertNotIn("private text", command)
            self.assertIn("private text", kwargs["input"])
            return type("Result", (), {"returncode": 0, "stdout": "answer"})()
        request = dict(REQUEST, text="private text")
        with patch.object(sys, "argv", [str(PATH), "claude::default", "default"]), \
             patch.object(sys, "stdin", io.StringIO(json.dumps(request))), \
             patch.object(claude, "env", return_value={}), \
             patch.object(subprocess, "run", side_effect=run), contextlib.redirect_stdout(output):
            backend.main()
        self.assertEqual(output.getvalue().strip(), "answer")

    def test_agent_default_marks_the_model_it_resolves_to(self):
        options = [{'id': 'codex::a'}, {'id': 'codex::b'}, {'id': 'codex::default', 'resolvedModel': 'b'},
                   {'id': 'claude::opus', 'resolvedModel': 'claude-opus'}, {'id': 'claude::default', 'resolvedModel': 'claude-opus'},
                   {'id': 'opencode::default'}]
        marked = backend.mark_defaults(options, 'claude')
        self.assertEqual([o['id'] for o in marked], ['codex::a', 'codex::b', 'claude::opus', 'opencode::default'])
        self.assertEqual([o['id'] for o in marked if o.get('isDefault')], ['codex::b', 'claude::opus'])
        self.assertEqual([o['id'] for o in marked if o.get('omarchyDefault')], ['claude::opus'])

    def test_model_list_is_built_from_the_provider_interface(self):
        fake = type("Provider", (), {"LABEL": "Fake", "available": staticmethod(lambda: True),
                                     "models": staticmethod(lambda: [{"id": "default", "name": "Default", "efforts": ["default"]}])})
        with patch.dict(backend.PROVIDERS, {"fake": fake}, clear=True), \
             patch.object(backend, "omarchy_default_agent", return_value="fake"):
            self.assertEqual(backend.configured_models(),
                             [{"id": "fake::default", "name": "Fake · Default", "efforts": ["default"], "agent": "Fake", "omarchyDefault": True}])

    def test_codex_catalog_uses_app_server_protocol(self):
        script = """
import json, sys
for line in sys.stdin:
    request = json.loads(line)
    if request.get('method') == 'initialize':
        print(json.dumps({'id': request['id'], 'result': {}}), flush=True)
    if request.get('method') == 'model/list':
        assert request['params']['includeHidden'] is False
        data = [{'model': 'test-model', 'displayName': 'Test', 'hidden': False, 'supportedReasoningEfforts': [{'reasoningEffort': 'low'}, {'reasoningEffort': 'high'}]}, {'model': 'not;valid', 'displayName': 'Bad'}]
        print(json.dumps({'id': request['id'], 'result': {'data': data, 'nextCursor': None}}), flush=True)
    if request.get('method') == 'config/read':
        print(json.dumps({'id': request['id'], 'result': {'config': {'model': 'test-model'}}}), flush=True)
"""
        real_popen = subprocess.Popen
        def start(command, **kwargs):
            self.assertEqual(command[:2], ['codex', 'app-server'])
            return real_popen([sys.executable, '-u', '-c', script], **kwargs)
        with patch.object(subprocess, 'Popen', side_effect=start):
            models = codex.catalog({})
        self.assertEqual(models, [{'id': 'test-model', 'name': 'Test', 'efforts': ['low', 'high']},
                                  {'id': 'default', 'name': 'Default', 'efforts': ['default'], 'resolvedModel': 'test-model'}])

    def test_opencode_model_catalog_filters_invalid_entries(self):
        result = type('Result', (), {'returncode': 0, 'stdout': 'fixture/example:small\nnot;valid\n'})()
        with patch.object(subprocess, 'run', return_value=result):
            models = opencode.models()
        self.assertEqual([m['id'] for m in models], ['default', 'fixture/example:small'])

    def test_opencode_translation_disables_tools_and_passes_stdin(self):
        request = dict(REQUEST, text='private-fixture')
        def run(command, **kwargs):
            self.assertEqual(command[0], 'opencode')
            self.assertIn('--standalone', command)
            self.assertIn('--archived', command)
            self.assertEqual(command[command.index('--model') + 1], 'fixture/example')
            self.assertNotIn('private-fixture', command)
            self.assertIn('private-fixture', kwargs['input'])
            config = json.loads(kwargs['env']['OPENCODE_CONFIG_CONTENT'])
            self.assertIn({'action': '*', 'resource': '*', 'effect': 'deny'}, config['permissions'])
            event = {'type': 'text', 'part': {'type': 'text', 'text': 'answer'}}
            return type('Result', (), {'returncode': 0, 'stdout': json.dumps(event)})()
        with patch.object(sys, 'argv', [str(PATH), 'opencode::fixture/example', 'default']), \
             patch.object(sys, 'stdin', io.StringIO(json.dumps(request))), \
             patch.dict(opencode.os.environ, {'OPENCODE_CONFIG_CONTENT': '{}'}), \
             patch.object(subprocess, 'run', side_effect=run), contextlib.redirect_stdout(io.StringIO()):
            backend.main()

    def test_claude_model_catalog_uses_reported_capabilities(self):
        models = [
            {"value": "haiku", "displayName": "Haiku", "supportedEffortLevels": ["low", "high"], "supportsThinkingOff": False},
            {"value": "old", "displayName": "Old", "supportsThinkingOff": True},
            {"value": "bad;arg", "displayName": "Bad", "supportsThinkingOff": True},
        ]
        reply = {"type": "control_response", "response": {"request_id": "models", "subtype": "success", "response": {"models": models, "account": {"apiProvider": "firstParty"}}}}
        result = type("Result", (), {"returncode": 0, "stdout": json.dumps(reply)})()
        with patch.object(subprocess, "run", return_value=result):
            catalog = claude.catalog({})
        self.assertEqual([item["id"] for item in catalog], ["haiku", "old"])
        self.assertEqual(catalog[0]["efforts"], ["low", "high", "default"])
        self.assertEqual(catalog[1]["efforts"], ["none", "default"])

    def test_claude_selected_model_and_effort_are_forwarded(self):
        request = REQUEST
        def run(command, **kwargs):
            self.assertEqual(command[command.index("--model") + 1], "haiku")
            self.assertEqual(command[command.index("--effort") + 1], "low")
            return type("Result", (), {"returncode": 0, "stdout": "answer"})()
        with patch.object(sys, "argv", [str(PATH), "claude::haiku", "low"]), \
             patch.object(sys, "stdin", io.StringIO(json.dumps(request))), \
             patch.object(claude, "env", return_value={}), \
             patch.object(subprocess, "run", side_effect=run), contextlib.redirect_stdout(io.StringIO()):
            backend.main()

    def test_auto_model_uses_default_agent_without_model_flags(self):
        request = REQUEST
        def run(command, **kwargs):
            self.assertEqual(command[0], "claude")
            self.assertNotIn("--model", command)
            self.assertNotIn("--effort", command)
            return type("Result", (), {"returncode": 0, "stdout": "answer"})()
        with patch.object(sys, "argv", [str(PATH), "auto", "high"]), \
             patch.object(sys, "stdin", io.StringIO(json.dumps(request))), \
             patch.object(backend, "installed", return_value=["claude"]), \
             patch.object(claude, "env", return_value={}), \
             patch.object(subprocess, "run", side_effect=run), contextlib.redirect_stdout(io.StringIO()):
            backend.main()

    def test_sigterm_stops_the_agent_too(self):
        import os, signal, tempfile, time
        with tempfile.TemporaryDirectory() as temp:
            pidfile = Path(temp) / "agent.pid"
            fake = Path(temp) / "claude"
            fake.write_text(f"#!/bin/sh\necho $$ > {pidfile}\nexec sleep 30\n")
            fake.chmod(0o755)
            env = dict(os.environ, PATH=temp + os.pathsep + os.environ["PATH"])
            request = json.dumps(REQUEST)
            proc = subprocess.Popen([sys.executable, str(PATH), "claude::haiku", "default"],
                                    stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, env=env, text=True)
            proc.stdin.write(request); proc.stdin.close()
            deadline = time.monotonic() + 10
            while not pidfile.exists() and time.monotonic() < deadline: time.sleep(0.05)
            agent = int(pidfile.read_text())
            proc.send_signal(signal.SIGTERM)
            self.assertNotEqual(proc.wait(timeout=5), 0)
            with self.assertRaises(ProcessLookupError):
                for _ in range(50):
                    os.kill(agent, 0); time.sleep(0.05)

    def test_rejects_unknown_effort(self):
        with patch.object(sys, "argv", [str(PATH), "codex::gpt-6-luna", "invalid"]), \
             patch.object(sys, "stdin", io.StringIO(json.dumps(REQUEST))), self.assertRaises(ValueError):
            backend.main()

    def test_rejects_invalid_arguments(self):
        for args in (["codex::gpt-6-luna"], ["codex::gpt-6-luna", "none", "extra"], ["model;command", "none"]):
            with self.subTest(args=args), patch.object(sys, "argv", [str(PATH), *args]), self.assertRaises(ValueError):
                backend.main()


if __name__ == "__main__":
    unittest.main()
