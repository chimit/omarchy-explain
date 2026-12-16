import json, os, re, shutil, subprocess
from ._common import MAX_RESPONSE

LABEL = 'OpenCode'
MODEL = re.compile(r'[a-zA-Z0-9._-]{1,80}/[a-zA-Z0-9._:/-]{1,150}')

def available():
    return bool(shutil.which('opencode'))

def models():
    try:
        proc = subprocess.run(['opencode', 'models', '--standalone'], cwd='/', capture_output=True, text=True, timeout=25)
        if proc.returncode or len(proc.stdout) > 1024 * 1024: return []
        found = []
        for line in proc.stdout.splitlines()[:500]:
            ident = line.strip()
            if not MODEL.fullmatch(ident): continue
            found.append({'id': ident, 'name': ident, 'efforts': ['default']})
            if len(found) >= 100: break
        # OpenCode does not report its default model, so the default stays a separate option.
        return [{'id': 'default', 'name': 'Default', 'efforts': ['default']}] + found if found else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return []

def env():
    # Deny every tool on top of the user's inline configuration.
    environment = os.environ.copy()
    config = json.loads(environment.get('OPENCODE_CONFIG_CONTENT') or '{}')
    if not isinstance(config, dict): raise ValueError('Invalid OpenCode inline configuration')
    policies = config.get('policies', [])
    if not isinstance(policies, list): raise ValueError('Invalid OpenCode policies')
    config['policies'] = policies + [{'action': 'tool.use', 'resource': '*', 'effect': 'deny'}]
    config['permissions'] = [{'action': '*', 'resource': '*', 'effect': 'deny'}]
    environment['OPENCODE_CONFIG_CONTENT'] = json.dumps(config)
    return environment

def run(model, effort, prompt, cwd):
    if model != 'default' and not MODEL.fullmatch(model): raise ValueError('Invalid OpenCode model')
    if effort != 'default': raise ValueError('Invalid OpenCode effort')
    cmd = ['opencode', 'run', '--standalone', '--archived', '--title', 'Explain', '--format', 'json']
    if model != 'default': cmd += ['--model', model]
    proc = subprocess.run(cmd, input=prompt, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, timeout=120, cwd=cwd, env=env())
    if proc.returncode or len(proc.stdout) > 1024 * 1024: raise RuntimeError('OpenCode failed')
    parts = []
    for line in proc.stdout.splitlines():
        event = json.loads(line)
        if event.get('type') == 'error': raise RuntimeError('OpenCode failed')
        part = event.get('part', {})
        if event.get('type') == 'text' and isinstance(part, dict) and isinstance(part.get('text'), str): parts.append(part['text'])
    return '\n'.join(parts)[:MAX_RESPONSE]
