"""Validation and parsing of skill zip bundles.

A skill bundle is a zip with exactly one ``SKILL.md`` whose YAML front matter
declares ``name`` and ``description``. The skill root is the directory that
holds ``SKILL.md`` (the zip root or one top-level folder).
"""

import hashlib
import io
import logging
import posixpath
import re
import stat
import zipfile
from dataclasses import dataclass
from typing import Final

import yaml

logger = logging.getLogger(__name__)

MAX_BUNDLE_BYTES: Final[int] = 10 * 1024 * 1024
MAX_BUNDLE_ENTRIES: Final[int] = 200
MAX_UNCOMPRESSED_BYTES: Final[int] = 50 * 1024 * 1024
SKILL_FILE: Final[str] = "SKILL.md"
_NAME_PATTERN: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
_FRONT_MATTER: Final[re.Pattern[str]] = re.compile(
    r"\A﻿?---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n|\Z)", re.DOTALL
)


class SkillBundleError(ValueError):
    """Raised when a skill zip is invalid."""


@dataclass(frozen=True)
class SkillBundleInfo:
    """Parsed metadata of a skill bundle."""

    name: str
    description: str
    sha256: str


def bundle_sha256(data: bytes) -> str:
    """Return the SHA-256 hex digest of a bundle."""
    return hashlib.sha256(data).hexdigest()


def _open(data: bytes) -> zipfile.ZipFile:
    if len(data) > MAX_BUNDLE_BYTES:
        raise SkillBundleError("Skill-ZIP ist größer als 10 MB.")
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as e:
        raise SkillBundleError("Ungültige ZIP-Datei.") from e


def _check_entry(info: zipfile.ZipInfo) -> None:
    name = info.filename
    if name.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", name):
        raise SkillBundleError(f"Absoluter Pfad im ZIP: {name}")
    if ".." in name.replace("\\", "/").split("/"):
        raise SkillBundleError(f"Unzulässiger Pfad im ZIP: {name}")
    mode = info.external_attr >> 16
    if mode and stat.S_ISLNK(mode):
        raise SkillBundleError(f"Symlinks sind nicht erlaubt: {name}")


def _validated_entries(archive: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    infos = archive.infolist()
    if len(infos) > MAX_BUNDLE_ENTRIES:
        raise SkillBundleError(f"Mehr als {MAX_BUNDLE_ENTRIES} Einträge im ZIP.")
    if sum(i.file_size for i in infos) > MAX_UNCOMPRESSED_BYTES:
        raise SkillBundleError("Entpackte Größe des ZIPs ist zu groß.")
    for info in infos:
        _check_entry(info)
    return [i for i in infos if not i.is_dir()]


def _skill_root(files: list[zipfile.ZipInfo]) -> str:
    candidates = [
        i.filename
        for i in files
        if posixpath.basename(i.filename) == SKILL_FILE
        and not i.filename.startswith("__MACOSX/")
    ]
    if len(candidates) != 1:
        raise SkillBundleError(
            f"Das ZIP muss genau eine {SKILL_FILE} enthalten "
            f"({len(candidates)} gefunden)."
        )
    return posixpath.dirname(candidates[0])


def _parse_front_matter(text: str) -> tuple[str, str]:
    match = _FRONT_MATTER.match(text)
    if not match:
        raise SkillBundleError(f"{SKILL_FILE} braucht einen YAML-Front-Matter-Block.")
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as e:
        raise SkillBundleError("Front Matter ist kein gültiges YAML.") from e
    if not isinstance(meta, dict):
        raise SkillBundleError("Front Matter ist kein gültiges YAML-Objekt.")
    name = str(meta.get("name") or "").strip()
    description = str(meta.get("description") or "").strip()
    if not name or not description:
        raise SkillBundleError("Front Matter braucht 'name' und 'description'.")
    if not _NAME_PATTERN.match(name):
        raise SkillBundleError(f"Ungültiger Skill-Name: {name}")
    return name, description


def parse_skill_bundle(data: bytes) -> SkillBundleInfo:
    """Validate a skill zip and return its metadata.

    Raises:
        SkillBundleError: If the zip violates any of the bundle rules.
    """
    with _open(data) as archive:
        files = _validated_entries(archive)
        root = _skill_root(files)
        skill_md = posixpath.join(root, SKILL_FILE) if root else SKILL_FILE
        try:
            text = archive.read(skill_md).decode("utf-8")
        except UnicodeDecodeError as e:
            raise SkillBundleError(f"{SKILL_FILE} ist nicht UTF-8-kodiert.") from e
    name, description = _parse_front_matter(text)
    return SkillBundleInfo(
        name=name, description=description, sha256=bundle_sha256(data)
    )


def read_bundle_files(data: bytes) -> list[tuple[str, bytes]]:
    """Return ``(relative_path, content)`` for each file below the skill root."""
    with _open(data) as archive:
        files = _validated_entries(archive)
        root = _skill_root(files)
        prefix = f"{root}/" if root else ""
        result: list[tuple[str, bytes]] = []
        for info in files:
            if info.filename.startswith("__MACOSX/"):
                continue
            if prefix and not info.filename.startswith(prefix):
                continue
            result.append((info.filename[len(prefix) :], archive.read(info)))
        return result
