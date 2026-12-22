"""The table of all files, for the administration page."""

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit_assistant.state.files_admin import FileRow, FilesAdminState

_COLUMNS = (
    "Datei",
    "Benutzer",
    "Chat",
    "Größe",
    "Suche nach",
    "Hochgeladen",
    "Läuft ab",
)


def _cell(content: rx.Var[str]) -> rx.Component:
    return mn.table.td(mn.text(content, size="sm"), style={"whiteSpace": "nowrap"})


def _row(file: FileRow) -> rx.Component:
    return mn.table.tr(
        mn.table.td(
            mn.text(file.name, size="sm", truncate="end", title=file.name),
            style={"maxWidth": 0, "width": "100%"},
        ),
        _cell(file.user),
        _cell(file.thread),
        _cell(file.size),
        _cell(rx.cond(file.searchable_by_meaning, "Wort und Sinn", "Wort")),
        _cell(file.uploaded),
        _cell(file.expires),
        mn.table.td(
            mn.delete_dialog(
                title="Datei löschen",
                content=file.name,
                on_click=FilesAdminState.delete_file(file.file_id),
                icon_button=True,
                variant="subtle",
                color="red",
                size="sm",
            )
        ),
        key=file.file_id,
    )


def files_admin_table() -> rx.Component:
    """All uploaded files with search, deletion and cleanup.

    Fire ``FilesAdminState.load`` when it is shown.
    """
    return mn.stack(
        mn.group(
            mn.text_input(
                placeholder="Datei, Benutzer oder Chat suchen",
                value=FilesAdminState.search,
                on_change=FilesAdminState.set_search,
                left_section=rx.icon("search", size=14),
                w="320px",
            ),
            mn.text(FilesAdminState.summary, size="sm", c="dimmed"),
            mn.button(
                "Abgelaufene löschen",
                left_section=rx.icon("trash-2", size=14),
                variant="light",
                color="red",
                size="sm",
                ml="auto",
                on_click=FilesAdminState.delete_expired,
            ),
            w="100%",
        ),
        mn.table.scroll_container(
            mn.table(
                mn.table.thead(
                    mn.table.tr(
                        *(mn.table.th(name) for name in _COLUMNS), mn.table.th()
                    )
                ),
                mn.table.tbody(rx.foreach(FilesAdminState.shown_files, _row)),
                highlight_on_hover=True,
            ),
            custom_attrs={"minWidth": 800},
        ),
        rx.cond(
            FilesAdminState.loading,
            mn.center(mn.loader(size="sm"), w="100%"),
            rx.cond(
                FilesAdminState.shown_files.length() == 0,
                mn.text("Keine Dateien vorhanden.", c="dimmed", ta="center", w="100%"),
            ),
        ),
        w="100%",
    )
