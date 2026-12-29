import re
from copy import copy
from pathlib import Path
from typing import Generator, Iterator, Optional, Union

from ruamel.yaml import YAML
from ruamel.yaml.comments import TaggedScalar
from ruamel.yaml.constructor import RoundTripConstructor
from ruamel.yaml.nodes import ScalarNode

from souschef import mixins
from souschef.config import RecipeConfiguration


def _inline_selector(key, value):
    if not isinstance(value, ScalarNode) or not value.comment:
        return None
    comment = value.comment[0]
    if not comment or comment.start_mark.line != key.start_mark.line:
        return None
    # Include nested lists, stopping before a trailing comment or another line.
    match = re.match(r"#[ \t]*\[([^#\n]+)\]", comment.value)
    if match:
        return match.group(1).strip() or None
    return None


class _RecipeConstructor(RoundTripConstructor):
    def construct_mapping(self, node, maptyp, deep=False):
        seen = {}
        for key, value in node.value:
            if key.tag != "tag:yaml.org,2002:str" or key.anchor:
                continue
            selector = _inline_selector(key, value)
            previous = seen.setdefault(key.value, set())
            if (
                previous
                and selector
                and None not in previous
                and selector not in previous
            ):
                # Keep the first entry accessible by name. A TaggedScalar gives
                # later variants distinct identities but emits the original key.
                self.constructed_objects[key] = TaggedScalar(
                    value=key.value, style=key.style, tag=key.tag
                )
            previous.add(selector)
        super().construct_mapping(node, maptyp, deep=deep)


yaml = YAML(typ="jinja2")
yaml.Constructor = _RecipeConstructor
yaml.indent(mapping=2, sequence=4, offset=2)
yaml.width = 600


class Recipe(mixins.GetSetItemMixin, mixins.InlineCommentMixin, mixins.AddSection):
    SECTION_ORDER = (
        "package",
        "source",
        "build",
        "requirements",
        "test",
        "outputs",
        "about",
        "extra",
    )

    def __init__(
        self,
        name: Optional[str] = None,
        version: Optional[str] = None,
        load_file: Union[str, Path, None] = None,
        show_comments: bool = True,
    ):
        if load_file:
            self._yaml = self.__load_recipe(Path(load_file))
        else:
            self._yaml = self.__create_yaml(name, version)
        self._path_recipe = load_file
        self.__config = RecipeConfiguration(show_comments=show_comments)

        if not load_file:
            for section in Recipe.SECTION_ORDER:
                if section in self:
                    continue
                self[section] = {}

    def _config(self):
        return self.__config

    @property
    def show_comments(self) -> bool:
        return self._config.show_comments

    @show_comments.setter
    def show_comments(self, val: bool):
        self.__config.show_comments = val

    def __repr__(self) -> str:
        return f"{[s for s in self]}"

    def items(self) -> Iterator:
        yield from zip(self.keys(), self.values())

    def __contains__(self, item: str) -> bool:
        return item in list(self.keys())

    def keys(self) -> Generator:
        yield from self.yaml.keys()

    def values(self) -> Generator:
        for section in self.keys():
            yield self[section]

    def __create_yaml(self, name: str, version: Optional[str] = None):
        content = ""
        if version:
            content += f'{{% set version = "{version}" %}}\n'
        content += f'package:\n    name: "{(name or "").lower()}"\n'
        if version:
            content += f'    version: "{version}"\n'
        return yaml.load(content)

    def __load_recipe(self, path_recipe: Path):
        with open(path_recipe, "r") as yaml_file:
            return yaml.load(yaml_file)

    def save(self, path_file=None):
        path_file = path_file or self._path_recipe
        if path_file is None:
            raise ValueError("Please inform a valid path to export the recipe.")
        for section, val in copy(self.yaml).items():
            if not val:
                del self.yaml[section]
        with open(path_file, "w") as recipe:
            yaml.dump(self.yaml, recipe)

    @property
    def yaml(self):
        return self._yaml
