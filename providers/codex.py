import json, os, re, select, shutil, subprocess, time
from ._common import EFFORT_ORDER, MAX_RESPONSE, account_env

LABEL = 'Codex'
MODEL = re.compile(r'[a-zA-Z0-9._-]{1,100}')

def env():
    return account_env('codex', 'CODEX_HOME')

def available():
    return bool(shutil.which('codex'))

def models():
    environment = env()
    try:
        if subprocess.run(['codex', 'login', 'status'], env=environment, capture_output=True, timeout=8).returncode: return []
    except (OSError, subprocess.SubprocessError):
        return []
    return catalog(environment) or [{'id': 'default', 'name': 'Default', 'efforts': ['default']}]

def catalog(environment):
    process = None
    buffer = b''
    deadline = time.monotonic() + 12
    try:
        process = subprocess.Popen(['codex', 'app-server', '-c', 'mcp_servers={}'], env=environment,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd='/')
        def send(message):
            process.stdin.write((json.dumps(message) + '\n').encode('utf-8'))
            process.stdin.flush()
        def response(request_id):
            nonlocal buffer
            while time.monotonic() < deadline:
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    message = json.loads(line)
                    if message.get('id') == request_id:
                        if 'error' in message or not isinstance(message.get('result'), dict): raise ValueError('Codex request failed')
                        return message['result']
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([process.stdout], [], [], remaining)[0]: break
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk: break
                buffer += chunk
                if len(buffer) > 1024 * 1024: raise ValueError('Codex response too large')
            raise TimeoutError('Codex response timed out')
        send({'id': 1, 'method': 'initialize', 'params': {'clientInfo': {'name': 'omarchy-explain', 'title': 'Explain', 'version': '1.0'}}})
        response(1)
        send({'method': 'initialized', 'params': {}})
        rows, cursor = [], None
        for page in range(10):
            params = {'limit': 100, 'includeHidden': False}
            if cursor: params['cursor'] = cursor
            send({'id': page + 2, 'method': 'model/list', 'params': params})
            result = response(page + 2)
            data = result.get('data')
            if not isinstance(data, list): raise ValueError('Invalid Codex model list')
            rows.extend(data[:100])
            cursor = result.get('nextCursor')
            if not cursor or len(rows) >= 100: break
            if not isinstance(cursor, str) or len(cursor) > 1024: raise ValueError('Invalid Codex cursor')
        found = []
        for model in rows[:100]:
            if not isinstance(model, dict) or model.get('hidden') is True: continue
            slug, name = model.get('model'), model.get('displayName')
            if not isinstance(slug, str) or not MODEL.fullmatch(slug): continue
            if not isinstance(name, str) or not name.strip(): name = slug
            efforts = model.get('supportedReasoningEfforts', [])
            if not isinstance(efforts, list): efforts = []
            supported = {item.get('reasoningEffort') for item in efforts if isinstance(item, dict)}
            levels = [level for level in EFFORT_ORDER if level in supported]
            found.append({'id': slug, 'name': name[:100], 'efforts': levels or ['default']})
        # Without -m, codex exec uses the model from its effective config, not model/list's isDefault.
        default = {'id': 'default', 'name': 'Default', 'efforts': ['default']}
        send({'id': 20, 'method': 'config/read', 'params': {}})
        resolved = response(20).get('config', {}).get('model')
        if isinstance(resolved, str) and MODEL.fullmatch(resolved): default['resolvedModel'] = resolved
        return found + [default]
    except (OSError, ValueError, TypeError, TimeoutError, subprocess.SubprocessError):
        return []
    finally:
        if process:
            if process.poll() is None: process.terminate()
            try: process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            if process.stdin: process.stdin.close()
            if process.stdout: process.stdout.close()

def run(model, effort, prompt, cwd):
    if not MODEL.fullmatch(model): raise ValueError('Invalid Codex model')
    if effort not in (*EFFORT_ORDER, 'default'): raise ValueError('Invalid Codex effort')
    result = os.path.join(cwd, 'result')
    cmd = ['codex', 'exec', '--ephemeral', '--skip-git-repo-check', '--sandbox', 'read-only',
           '--disable', 'shell_tool', '--disable', 'apps', '--disable', 'standalone_web_search',
           '-c', 'mcp_servers={}']
    if effort != 'default': cmd += ['-c', f'model_reasoning_effort="{effort}"']
    if model != 'default': cmd += ['-m', model]
    cmd += ['-o', result, '-']
    proc = subprocess.run(cmd, input=prompt, text=True, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=120, cwd=cwd, env=env())
    if proc.returncode: raise RuntimeError('Codex failed')
    with open(result, encoding='utf-8') as f: return f.read(MAX_RESPONSE)
