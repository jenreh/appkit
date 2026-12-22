"""The sidebar with the user's threads."""

from typing import Any, Final

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit.backend.runtime import ThreadStatus
from appkit_copilotkit_assistant.bridge import OPENING
from appkit_copilotkit_assistant.state.chat import ChatState, ThreadItem
from appkit_copilotkit_assistant.ui.chat import shown_thread

_OPEN_COLOR: Final = (
    "light-dark(var(--mantine-primary-color-1), var(--mantine-color-dark-5))"
)
_HOVER_COLOR: Final = (
    "light-dark(var(--mantine-primary-color-0), var(--mantine-color-dark-6))"
)
_SEARCH_DELAY_MS: Final = 200

_ROW_STYLE: Final = {
    "borderRadius": "var(--mantine-radius-md)",
    "&:hover": {"backgroundColor": _HOVER_COLOR},
}
# Long titles fade out, short ones do not reach the end of the box.
_TITLE_STYLE: Final = {
    "overflow": "hidden",
    "whiteSpace": "nowrap",
    "maskImage": "linear-gradient(to right, black calc(100% - 16px), transparent)",
}
_DOT_STYLE: Final = {
    "borderRadius": "50%",
    "@keyframes appkit-thread-pulse": {
        "50%": {"opacity": 0.25, "transform": "scale(0.7)"}
    },
    "&[data-status=running]": {
        "backgroundColor": "var(--mantine-color-gray-5)",
        "animation": "appkit-thread-pulse 1.4s ease-in-out infinite",
    },
    "&[data-status=done]": {"backgroundColor": "var(--mantine-color-blue-6)"},
    "&[data-status=failed]": {"backgroundColor": "var(--mantine-color-red-6)"},
    "@media (prefers-reduced-motion: reduce)": {"animation": "none !important"},
}
# The place at the end of a row shows the status, or the bin under the pointer.
# Touch screens have no pointer, so there an idle thread always shows its bin.
_END_STYLE: Final = {
    "position": "relative",
    "[data-thread-delete]": {"position": "absolute", "opacity": 0},
    "[data-group]:hover > & , [data-group]:focus-within > &": {
        "[data-thread-delete]": {"opacity": 1},
        "[data-status=done], [data-status=failed]": {"opacity": 0},
    },
    "@media (hover: none)": {"[data-status=''] + [data-thread-delete]": {"opacity": 1}},
}


def _status_dot(thread: ThreadItem) -> rx.Component:
    label = rx.match(
        thread.status,
        (ThreadStatus.RUNNING.value, "Antwortet gerade"),
        (ThreadStatus.DONE.value, "Neue Antwort"),
        (ThreadStatus.FAILED.value, "Fehlgeschlagen"),
        "",
    )
    return mn.box(
        w="8px",
        h="8px",
        title=label,
        role="img",
        aria_label=label,
        aria_hidden=thread.status == "",
        data_status=thread.status,
        style=_DOT_STYLE,
    )


def _delete_button(thread: ThreadItem) -> rx.Component:
    return mn.action_icon(
        rx.icon("trash", size=14),
        on_click=ChatState.delete_thread(thread.thread_id).stop_propagation,
        loading=ChatState.deleting_id == thread.thread_id,
        variant="subtle",
        color="gray",
        size="sm",
        title="Chat löschen",
        aria_label="Chat löschen",
        data_thread_delete=True,
    )


def _thread(thread: ThreadItem) -> rx.Component:
    is_open = shown_thread() == thread.thread_id
    return mn.group(
        mn.text(
            thread.title,
            size="sm",
            title=thread.title,
            flex="1",
            miw=0,
            style=_TITLE_STYLE,
        ),
        mn.center(
            _status_dot(thread),
            rx.cond(
                thread.status != ThreadStatus.RUNNING.value, _delete_button(thread)
            ),
            w="22px",
            h="22px",
            style=_END_STYLE,
        ),
        on_click=[
            OPENING.set(thread.thread_id),
            ChatState.open_thread(thread.thread_id),
        ],
        data_active=is_open,
        data_group=True,
        data_preload_thread=thread.thread_id,
        wrap="nowrap",
        gap="xs",
        p="6px 8px",
        mb="2px",
        style=_ROW_STYLE
        | {
            "cursor": "pointer",
            "backgroundColor": rx.cond(is_open, _OPEN_COLOR, "transparent"),
        },
    )


def _placeholder() -> rx.Component:
    return rx.cond(
        ChatState.loading,
        mn.stack(*(mn.skeleton(h="34px") for _ in range(3)), gap="xs"),
        mn.text(
            rx.cond(
                ChatState.query != "",
                "Keine Chats gefunden.",
                "Noch keine Chats vorhanden.",
            ),
            size="sm",
            c="dimmed",
            p="6px 8px",
        ),
    )


def _new_button() -> rx.Component:
    return mn.unstyled_button(
        mn.group(
            rx.icon("plus", size=16),
            mn.text("Neuer Chat", size="sm"),
            gap="sm",
            wrap="nowrap",
        ),
        on_click=[OPENING.set(ChatState.next_thread_id), ChatState.new_thread],
        w="100%",
        p="6px 8px",
        style=_ROW_STYLE,
    )


def _search_field() -> rx.Component:
    # The browser's own search field clears itself with Escape or its button.
    return mn.text_input(
        type="search",
        placeholder="Suchen",
        aria_label="Chats suchen",
        left_section=rx.icon("search", size=16),
        left_section_width=32,
        on_change=ChatState.search.debounce(_SEARCH_DELAY_MS),
        variant="unstyled",
        size="sm",
        style=_ROW_STYLE
        | {
            "&:focus-within": {"backgroundColor": _HOVER_COLOR},
            "input": {"paddingInlineStart": "34px", "paddingInlineEnd": "8px"},
            "input::placeholder": {"color": "inherit", "opacity": 1},
        },
    )


def thread_list(**props: Any) -> rx.Component:
    """The user's threads, last used first, below a new chat and the search."""
    props.setdefault("h", "100%")
    return mn.stack(
        mn.stack(_new_button(), _search_field(), gap="2px", style={"flexShrink": 0}),
        mn.scroll_area(
            rx.cond(
                ChatState.found_threads.length() > 0,
                rx.foreach(ChatState.found_threads, _thread),
                _placeholder(),
            ),
            scrollbars="y",
            type="auto",
            offset_scrollbars=True,
            flex="1",
            mih=0,
        ),
        gap="md",
        **props,
    )
