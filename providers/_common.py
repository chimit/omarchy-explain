import os, subprocess

EFFORT_ORDER = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra')
MAX_RESPONSE = 16000

def account_env(agent, home_var):
    # The account selected in Omarchy for this agent, as its config home.
    env = os.environ.copy()
    env.pop(home_var, None)
    env.pop('OMARCHY_AGENT_' + agent.upper() + '_HOME', None)
    try:
        home = subprocess.run(['omarchy-agent-account-home', agent], env=env, capture_output=True,
                              text=True, timeout=5, check=True).stdout.strip()
        if home: env[home_var] = home
    except (OSError, subprocess.SubprocessError):
        pass
    return env
