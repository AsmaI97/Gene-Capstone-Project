from pathlib import Path

import yaml
from jinja2 import BaseLoader, Environment


class PromptTemplate:
    def __init__(self, name: str, system: str, user: str):
        self.name = name
        self._env = Environment(loader=BaseLoader(), keep_trailing_newline=True)
        self._system = system
        self._user = user

    def render_system(self, **kwargs) -> str:
        return self._env.from_string(self._system).render(**kwargs).strip()

    def render_user(self, **kwargs) -> str:
        return self._env.from_string(self._user).render(**kwargs).strip()


def load_prompt(template_name: str, prompts_dir: Path) -> PromptTemplate:
    path = prompts_dir / f"{template_name}.yaml"
    data = yaml.safe_load(path.read_text())
    return PromptTemplate(
        name=data["name"],
        system=data["system"],
        user=data["user"],
    )
