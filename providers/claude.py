import json, re, shutil, subprocess
from ._common import EFFORT_ORDER, MAX_RESPONSE, account_env

LABEL = 'Claude Code'
MODEL = re.compile(r'[a-zA-Z0-9._-]{1,100}')
EFFORTS = ('default', 'none', 'low', 'medium', 'high', 'xhigh', 'max')
# No tools, MCP servers, slash commands or hooks: the agent only answers.
ISOLATION = ['--tools', '', '--strict-mcp-config', '--disable-slash-commands', '--settings', '{"disableAllHooks":true}']

def env():
    return account_env('claude', 'CLAUDE_CONFIG_DIR')

def available():
    return bool(shutil.which('claude'))

def models():
    environment = env()
    try:
        status = subprocess.run(['claude', 'auth', 'status', '--json'], env=environment, capture_output=True, text=True, timeout=8)
        if status.returncode or not json.loads(status.stdout).get('loggedIn'): return []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []
    return catalog(environment) or [{'id': 'default', 'name': 'Default', 'efforts': ['default']}]

def catalog(environment):
    command = ['claude', '--print', '--input-format', 'stream-json', '--output-format', 'stream-json',
               '--verbose', '--no-session-persistence', *ISOLATION]
    request = json.dumps({'type': 'control_request', 'request_id': 'models', 'request': {'subtype': 'initialize'}}) + '\n'
    try:
        proc = subprocess.run(command, input=request, env=environment, capture_output=True, text=True, timeout=12, cwd='/')
        if proc.returncode or len(proc.stdout) > 1024 * 1024: return []
        for line in proc.stdout.splitlines():
            message = json.loads(line)
            response = message.get('response', {})
            if message.get('type') != 'control_response' or response.get('request_id') != 'models' or response.get('subtype') != 'success': continue
            data = response.get('response', {})
            first_party = data.get('account', {}).get('apiProvider') == 'firstParty'
            result = []
            for model in data.get('models', [])[:100]:
                if not isinstance(model, dict): continue
                ident, name = model.get('value'), model.get('displayName')
                if not isinstance(ident, str) or not MODEL.fullmatch(ident): continue
                if not isinstance(name, str) or not name.strip(): name = ident
                levels = model.get('supportedEffortLevels', [])
                if not isinstance(levels, list): levels = []
                allowed = [level for level in EFFORT_ORDER if level in levels and level != 'none']
                if first_party and model.get('supportsThinkingOff') is True: allowed.insert(0, 'none')
                allowed.append('default')
                item = {'id': ident, 'name': name[:100], 'efforts': allowed}
                resolved = model.get('resolvedModel', '')
                if isinstance(resolved, str) and MODEL.fullmatch(resolved): item['resolvedModel'] = resolved
                result.append(item)
            return result
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        pass
    return []

def run(model, effort, prompt, cwd):
    if not MODEL.fullmatch(model): raise ValueError('Invalid Claude model')
    if effort not in EFFORTS: raise ValueError('Invalid Claude effort')
    cmd = ['claude', '--print', '--no-session-persistence', *ISOLATION, '--output-format', 'text']
    if model != 'default': cmd += ['--model', model]
    environment = env()
    if effort == 'none': environment['MAX_THINKING_TOKENS'] = '0'
    elif effort != 'default': cmd += ['--effort', effort]
    proc = subprocess.run(cmd, input=prompt, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=120, cwd=cwd, env=environment)
    if proc.returncode: raise RuntimeError('Claude failed')
    return proc.stdout[:MAX_RESPONSE]
