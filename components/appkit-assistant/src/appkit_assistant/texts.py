"""German texts of the assistant page. The backend only sends codes."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

UNTITLED: Final = "Neuer Chat"
SHARED_PROMPTS: Final = "Geteilte Prompts"

CHAT_LABELS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "chatInputPlaceholder": "Frage etwas... (oder nutze einen / Befehl)",
        "chatInputToolbarAddButtonLabel": "Dateien hinzufügen",
        "chatInputToolbarSendButtonLabel": "Absenden",
        "chatInputToolbarStopButtonLabel": "Stoppen",
        "assistantMessageToolbarCopyCodeLabel": "Kopieren",
        "assistantMessageToolbarCopyCodeCopiedLabel": "Kopiert",
        "assistantMessageToolbarCopyMessageLabel": "Kopieren",
        "assistantMessageToolbarRegenerateLabel": "Neu erstellen",
        "userMessageToolbarCopyMessageLabel": "Kopieren",
        "userMessageToolbarEditMessageLabel": "Bearbeiten",
        "reasoningMessageThinkingLabel": "Denkt nach …",
        "chatConnectingLabel": "Chat wird geladen",
        "chatScrollToBottomLabel": "Nach unten",
        "attachmentRemoveButtonLabel": "Anhang entfernen",
        "attachmentPreviewCloseButtonLabel": "Vorschau schließen",
        "chatDisclaimerText": "KI kann Fehler machen. Bitte prüfe wichtige Angaben.",
        "welcomeMessageText": "",
    }
)
EDIT_LABELS: Final[Mapping[str, str]] = MappingProxyType(
    {"cancel": "Abbrechen", "submit": "Senden"}
)
TOOL_LABELS: Final[Mapping[str, str]] = MappingProxyType(
    {"tool": "Werkzeug", "input": "Eingabe", "result": "Ergebnis"}
)
COMMAND_LABELS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "create": "Neuer Prompt...",
        "edit": "Prompt bearbeiten",
        "empty": "Keine Befehle gefunden",
    }
)

_FILE_ERRORS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "file_too_large": "Die Datei ist zu groß.",
        "file_type_unsupported": "Dieser Dateityp wird nicht unterstützt.",
        "file_content_mismatch": "Der Inhalt passt nicht zur Dateiendung.",
        "file_unreadable": "Die Datei ist beschädigt oder nicht lesbar.",
        "file_password_protected": "Die Datei ist mit einem Passwort geschützt.",
        "file_too_complex": "Die Datei ist zu umfangreich.",
        "too_many_files": "Dieser Chat enthält bereits zu viele Dateien.",
    }
)
_NOTICES: Final[Mapping[str, str]] = MappingProxyType(
    {
        "files_text_cut": (
            "Das Modell sieht nur den Anfang der Dateien, da es keine Werkzeuge nutzt."
        ),
        "files_images_left_out": "Das Modell kann nicht alle Bilder sehen.",
        "files_without_text": "Mindestens eine Datei enthält keinen lesbaren Text.",
    }
)
DELETING_MESSAGE: Final = "Nachricht wird gelöscht …"
SIGN_IN_STARTS: Final = "Anmeldung wird vorbereitet …"
SIGN_IN_FAILED: Final = "Die Anmeldung konnte nicht gestartet werden."

_RUN_ERRORS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "invalid_selection": "Bitte wähle ein Modell aus.",
        "model_unavailable": "Dieses Modell ist nicht mehr verfügbar.",
        "skills_too_large": "Die gewählten Skills sind zusammen zu groß.",
        "mcp_server_unavailable": "Dieser Tool-Server ist nicht mehr verfügbar.",
        "mcp_action_failed": "Die Aktion konnte nicht ausgeführt werden.",
        "file_not_allowed": "Diese Datei kann nicht gesendet werden.",
        "too_many_files": _FILE_ERRORS["too_many_files"],
        "model_overloaded": (
            "Das Modell ist gerade überlastet. Bitte versuche es in Kürze erneut."
        ),
        "model_rate_limited": (
            "Das Anfragelimit des Modells ist erreicht. "
            "Bitte versuche es in Kürze erneut."
        ),
    }
)
_UNKNOWN_ERROR: Final = "Die Antwort konnte nicht erstellt werden."


def run_error_text(code: str) -> str:
    return _RUN_ERRORS.get(code, _UNKNOWN_ERROR)


def upload_error_text(code: str, name: str) -> str:
    text = _FILE_ERRORS.get(code, "Der Upload ist fehlgeschlagen.")
    return f"{name}: {text}" if name else text


def notice_text(code: str) -> str:
    """Empty for an unknown code."""
    return _NOTICES.get(code, "")
