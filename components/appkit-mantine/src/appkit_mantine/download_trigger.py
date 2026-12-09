"""Mantine DownloadTrigger as a ready-made download button (Mantine 9.9).

Mantine's ``DownloadTrigger`` renders a function child ``({download,
loading}) => ReactNode``; Reflex cannot pass functions as children, so a
local JSX wrapper renders a Mantine ``Button`` that starts the download.

https://mantine.dev/core/download-trigger/
"""

from __future__ import annotations

from typing import Any, Literal

import reflex as rx
from reflex.event import EventHandler
from reflex.vars.base import Var

from appkit_mantine.base import MANTINE_VERSION, MantineLayoutComponentBase

# importable_path omits the ?v= content hash, which Vite would treat as an
# optimized-dep URL and cache immutably, pinning a stale React instance.
_JSX_IMPORT = rx.asset("download_trigger.jsx", shared=True).importable_path


class DownloadButton(MantineLayoutComponentBase):
    """Button that downloads ``data`` as a file on the client.

    Example:
        ```python
        mn.download_trigger(
            "Export CSV",
            data=State.csv_text,
            file_name="report.csv",
            mime_type="text/csv",
            variant="light",
        )
        ```
    """

    library = _JSX_IMPORT
    tag = "DownloadButton"
    lib_dependencies: list[str] = [f"@mantine/core@{MANTINE_VERSION}"]

    data: Var[str | Any] = None
    """File content: a string, or a JS ``Blob``/``File``/async producer."""

    file_name: Var[str] = None
    mime_type: Var[str] = None
    """MIME type of the Blob built from string data, e.g. ``text/csv``."""

    # Button props
    variant: Var[
        Literal[
            "default",
            "filled",
            "light",
            "outline",
            "subtle",
            "transparent",
            "white",
            "gradient",
        ]
    ] = None
    color: Var[str] = None
    size: Var[str] = None
    radius: Var[str | int] = None
    gradient: Var[dict[str, Any]] = None
    left_section: Var[Any] = None
    right_section: Var[Any] = None
    full_width: Var[bool] = None
    disabled: Var[bool] = None
    loading: Var[bool] = None

    on_download_complete: EventHandler[rx.event.no_args_event_spec] = None
    on_error: EventHandler[lambda message: [message]] = None
    """Called with the error message when producing the file fails."""


download_trigger = DownloadButton.create
