"""Images of the app. ``rx.asset`` finds files next to the module that asks."""

from pathlib import Path

import reflex as rx

from appkit_auth.public_path import public_path


def logo() -> str:
    return public_path(rx.asset("assets/img/appkit_logo.svg", shared=True))


def logo_dark() -> str:
    return public_path(rx.asset("assets/img/appkit_logo_dark.svg", shared=True))


def style_previews() -> str:
    """The folder with the previews of the image styles, without ``frontend_path``."""
    files = sorted(Path(__file__).with_name("assets").glob("styles/*.webp"))
    addresses = [rx.asset(f"assets/styles/{file.name}", shared=True) for file in files]
    return addresses[0].rpartition("/")[0]
