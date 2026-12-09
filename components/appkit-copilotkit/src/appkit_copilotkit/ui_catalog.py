"""The ``mn.*`` components a chat card (and a model) may use.

``UICatalog`` maps spec names (``"button"``, ``"card.section"``,
``"bar_chart"``, ``"map.marker"``, ``"icon"``) to their Reflex factories.
The same catalog tells the browser renderer which JS libraries to load
(``ck.card_renderers``) and tells a model which components and props exist
(``ui_tools``).
"""

import ast
import functools
import inspect
import itertools
import logging
import textwrap
import types
import typing
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

import reflex as rx
from reflex_base.components.component import Component, ComponentNamespace

from appkit_copilotkit.cards import library_key

logger = logging.getLogger(__name__)

# Page-level infrastructure that has no place inside a chat message.
DEFAULT_EXCLUDE = frozenset(
    {
        "affix", "alert_dialog", "app_shell", "dropzone", "file_input",
        "floating_window", "focus_trap", "modals_provider", "navigation_progress",
        "notifications", "notifications_provider", "portal",
        "scroll_area.autoscroll", "tour", "typography_styles_provider",
    }
)  # fmt: skip
EXTRA_LIBRARIES = ("react",)
_BASE_CLASSES = frozenset(
    {
        "Component", "MantineComponentBase", "MantineLayoutComponentBase",
        "MantineInputComponentBase", "MantineDateComponentBase",
    }
)  # fmt: skip
_STYLE_PROPS = frozenset(
    {
        "m", "mt", "mb", "ml", "mr", "mx", "my", "p", "pt", "pb", "pl", "pr",
        "px", "py", "w", "h", "maw", "mah", "miw", "mih", "c", "bg", "fz", "fw",
        "ta", "style", "class_name", "id", "custom_attrs", "key",
    }
)  # fmt: skip
COMMON_PROPS = (
    "Every component also takes the Mantine style props m, mt, mb, ml, mr, mx, "
    "my, p, pt, pb, px, py, w, h, maw, mah, miw, mih, c, bg, fz, fw, ta, "
    "radius and a 'style' dict. Inputs also take label, description, "
    "placeholder, required, disabled, name, default_value and error."
)


@dataclass(frozen=True)
class CatalogEntry:
    """One component a spec may name."""

    name: str
    factory: Callable[..., rx.Component]
    component: type[Component]


def _component_class(factory: object) -> type[Component] | None:
    owner = getattr(factory, "__self__", None)
    if inspect.isclass(owner) and issubclass(owner, Component):
        return owner
    return None


def _namespace_members(name: str, namespace: object) -> Iterable[tuple[str, object]]:
    for attr, value in vars(type(namespace)).items():
        if not isinstance(value, staticmethod):
            continue
        if attr == "__call__":
            yield name, value.__func__
        elif not attr.startswith("_"):
            yield f"{name}.{attr}", value.__func__


def _factories(module: types.ModuleType) -> Iterable[tuple[str, object]]:
    for name in getattr(module, "__all__", ()):
        obj = getattr(module, name, None)
        if obj is None or inspect.isclass(obj):
            continue
        if isinstance(obj, ComponentNamespace):
            yield from _namespace_members(name, obj)
        elif callable(obj):
            yield name, obj


@functools.cache
def _prop_docs(cls: type) -> Mapping[str, str]:
    """Attribute docstrings (``prop: Var[int]`` followed by a string)."""
    try:
        source = textwrap.dedent(inspect.getsource(cls))
    except (OSError, TypeError):
        return {}
    body = ast.parse(source).body
    if not body or not isinstance(body[0], ast.ClassDef):
        return {}
    docs: dict[str, str] = {}
    statements = body[0].body
    for stmt, following in itertools.pairwise(statements):
        if (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.target, ast.Name)
            and isinstance(following, ast.Expr)
            and isinstance(following.value, ast.Constant)
            and isinstance(following.value.value, str)
        ):
            docs[stmt.target.id] = " ".join(following.value.value.split())
    return docs


def _type_name(annotation: object) -> str:
    """``Var[Literal['a', 'b']]`` -> ``'a' | 'b'``; ``Var[int | str]`` -> ..."""
    args = typing.get_args(annotation)
    origin = typing.get_origin(annotation)
    if origin is not None and getattr(origin, "__name__", "") == "Var" and args:
        return _type_name(args[0])
    if origin is typing.Literal:
        return " | ".join(repr(arg) for arg in args)
    if origin in (typing.Union, types.UnionType):
        return " | ".join(_type_name(arg) for arg in args if arg is not type(None))
    if origin is not None and args:
        inner = ", ".join(_type_name(arg) for arg in args)
        return f"{getattr(origin, '__name__', str(origin))}[{inner}]"
    return getattr(annotation, "__name__", str(annotation)).replace("typing.", "")


def _own_props(cls: type[Component]) -> list[tuple[str, str, str]]:
    """(name, type, doc) of the props the component adds to its base classes."""
    fields = cls.get_fields()
    props = set(cls.get_props())
    seen: set[str] = set()
    rows: list[tuple[str, str, str]] = []
    for klass in cls.__mro__:
        if klass.__name__ in _BASE_CLASSES or not issubclass(klass, Component):
            break
        docs = _prop_docs(klass)
        for name in inspect.get_annotations(klass):
            if name in seen or name not in props or name in _STYLE_PROPS:
                continue
            seen.add(name)
            field = fields.get(name)
            kind = _type_name(field.annotated_type) if field is not None else "Any"
            # Events and JS functions cannot come from a spec.
            if name.startswith("on_") or kind == "Any" or "EventHandler" in kind:
                continue
            rows.append((name, kind, docs.get(name, "")))
    return rows


class UICatalog:
    """Named ``mn.*`` factories that cards and models may use."""

    def __init__(self, entries: Mapping[str, CatalogEntry]) -> None:
        self._entries = dict(sorted(entries.items()))

    @classmethod
    def from_namespace(
        cls,
        module: types.ModuleType,
        *,
        exclude: Iterable[str] = DEFAULT_EXCLUDE,
        extra: Mapping[str, Callable[..., rx.Component]] | None = None,
    ) -> "UICatalog":
        """Every component factory a module exports (``__all__``).

        Namespaces add their members (``card.section``); plain helper
        functions are skipped because nothing tells which component they
        build. ``extra`` adds more factories, e.g. ``{"icon": rx.icon}``.
        """
        skipped = set(exclude)
        entries: dict[str, CatalogEntry] = {}
        found = [*_factories(module), *(extra or {}).items()]
        for name, factory in found:
            if name in skipped or name.split(".")[0] in skipped:
                continue
            component = _component_class(factory)
            if component is None or not callable(factory):
                continue
            entries[name] = CatalogEntry(name, factory, component)
        return cls(entries)

    def __contains__(self, name: object) -> bool:
        return name in self._entries

    def __len__(self) -> int:
        return len(self._entries)

    def names(self) -> list[str]:
        return list(self._entries)

    def get(self, name: str) -> CatalogEntry | None:
        return self._entries.get(name)

    def components(self) -> list[type[Component]]:
        return list(dict.fromkeys(e.component for e in self._entries.values()))

    def libraries(self) -> list[str]:
        """Full library specifiers (with version) the browser must import."""
        libraries = [c.library for c in self.components() if c.library]
        return list(dict.fromkeys([*libraries, *EXTRA_LIBRARIES]))

    def library_keys(self) -> frozenset[str]:
        return frozenset(library_key(library) for library in self.libraries())

    def lib_dependencies(self) -> list[str]:
        deps: list[str] = []
        for component in self.components():
            field = component.get_fields().get("lib_dependencies")
            default = getattr(field, "default", None)
            deps.extend(default if isinstance(default, list) else [])
        return list(dict.fromkeys(deps))

    def custom_code(self) -> list[str]:
        """Module-level code (CSS imports) the components need on the page."""
        code: dict[str, None] = {}
        for component in self.components():
            try:
                snippet = component._get_custom_code(  # noqa: SLF001
                    object.__new__(component)
                )
            except Exception:  # noqa: BLE001
                logger.debug("No custom code for %s", component.__name__)
                continue
            if snippet:
                code[snippet] = None
        return list(code)

    def overview(self) -> str:
        """Component names grouped by library, for a model's instructions."""
        groups: dict[str, list[str]] = {}
        for name, entry in self._entries.items():
            key = library_key(entry.component.library or "html")
            groups.setdefault(key, []).append(name)
        return "\n".join(
            f"- {key}: {', '.join(names)}" for key, names in sorted(groups.items())
        )

    def describe(self, names: Iterable[str]) -> dict[str, Any]:
        """Props (type and doc) of each named component, for a model."""
        described: dict[str, Any] = {}
        for name in names:
            entry = self._entries.get(name)
            if entry is None:
                described[name] = {"error": f"unknown component '{name}'"}
                continue
            doc = inspect.getdoc(entry.component) or ""
            described[name] = {
                "doc": doc.split("\n\n")[0].replace("\n", " "),
                "props": {
                    prop: f"{kind} - {text}" if text else kind
                    for prop, kind, text in _own_props(entry.component)
                },
            }
        return described


@functools.cache
def default_catalog() -> UICatalog:
    """Every ``mn.*`` component (see ``DEFAULT_EXCLUDE``) plus ``icon``."""
    import appkit_mantine as mn  # noqa: PLC0415

    return UICatalog.from_namespace(mn, extra={"icon": rx.icon})
