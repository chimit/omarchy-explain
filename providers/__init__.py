"""Agent providers. Each public module here is one provider with the same interface:

LABEL                           the name shown before its models, such as "Codex"
available() -> bool             whether its CLI is installed
models() -> list[dict]          {id, name, efforts, optional resolvedModel}; an "id" of
                                "default" means the agent's own default model; [] when signed out
run(model, effort, prompt, cwd) -> str
                                the answer; raises ValueError for a model or effort it does not accept

Modules whose names start with "_" are helpers, not providers.
"""
