"""Mantine ScrollArea components wrapper for Reflex.

Provides ScrollArea and ScrollArea.Autosize components with custom scrollbars,
scroll position tracking, and overflow detection capabilities.
See `scroll_area()` and `scroll_area_autosize()` functions for detailed usage
and examples.

Documentation: https://mantine.dev/core/scroll-area/
"""

from __future__ import annotations

import dataclasses
import json
import secrets
from typing import Any, Literal

import reflex as rx
from reflex.constants.compiler import MemoizationDisposition, MemoizationMode
from reflex.event import EventHandler, EventSpec
from reflex.vars.base import Var, get_unique_variable_name

from appkit_mantine.base import MANTINE_LIBARY, MANTINE_VERSION


def _local_storage_scroll_position_var(persist_key: str) -> Var[dict]:
    """Build a client-side initial scroll position from localStorage."""
    key = json.dumps(persist_key)
    return Var(
        _js_expr=(
            "(() => {"
            "try {"
            "if (typeof window === 'undefined') return ({ x: 0, y: 0 });"
            f"const value = window.localStorage.getItem({key});"
            "const y = Number.parseInt(value ?? '0', 10);"
            "return ({ x: 0, y: Number.isFinite(y) ? y : 0 });"
            "} catch (_e) {"
            "return ({ x: 0, y: 0 });"
            "}"
            "})()"
        ),
        _var_type=dict,
    )


class ScrollArea(rx.Component):
    """Mantine ScrollArea component wrapper for Reflex.

    Based on: https://mantine.dev/core/scroll-area/

    Provides custom scrollbars with various behavior modes and scroll position
    tracking capabilities. Supports different scrollbar visibility modes and
    programmatic scroll control.

    Example:
        ```python
        import reflex as rx
        import appkit_mantine as mn


        def my_component():
            return mn.scroll_area(
                rx.text("Long content that will scroll..."),
                # More content...
                height="200px",
                type="hover",
                scrollbars="y",
                on_scroll_position_change=lambda pos: print(f"Scrolled to: {pos}"),
            )
        ```
    """

    library = f"{MANTINE_LIBARY}@{MANTINE_VERSION}"

    tag = "ScrollArea"

    def _get_custom_code(self) -> str:
        return """import '@mantine/core/styles.css';"""

    # Scrollbar behavior control
    type: Var[Literal["auto", "scroll", "always", "hover", "never"]] = "auto"
    """Defines scrollbars behavior: hover (visible on hover), scroll (visible on
    scroll), always (always visible), never (always hidden), auto (overflow auto)."""

    offset_scrollbars: Var[bool | Literal["x", "y", "present"]] = True
    """Adds padding to offset scrollbars: x (horizontal only), y (vertical only),
    xy (both), present (only when scrollbars are visible)."""

    start_scroll_position: Var[dict] = None
    """Initial scroll position as {x: number, y: number} (default: {x: 0, y: 0})."""

    scrollbars: Var[Literal[False, "x", "y", "xy"]] = "xy"
    """Axis at which scrollbars are rendered: x (horizontal), y (vertical),
    xy (both), false (none)."""

    vertical_scrollbar_position: Var[Literal["left", "right"]] = None
    """Pins the vertical scrollbar to a physical side regardless of text
    direction. Defaults to right in LTR and left in RTL; useful for RTL
    applications where the scrollbar should stay on the right."""

    # Styling and sizing
    scrollbar_size: Var[str | int] = "9px"
    """Scrollbar size, any valid CSS value for width/height, numbers converted
    to rem."""

    scroll_hide_delay: Var[int] = 300
    """Delay in ms to hide scrollbars, applicable only when type is hover or scroll."""

    scroll_fade: Var[bool | Literal["x", "y"]] = None
    """Fade the edges that have hidden content; ``"x"``/``"y"`` limit the fade
    to one axis (Mantine 9.9)."""

    scroll_fade_size: Var[str | int] = None
    """Length of the edge fade, any CSS value (Mantine 9.9)."""

    # Behavior
    overscroll_behavior: Var[Literal["contain", "auto", "none"]] = None
    """Controls overscroll-behavior of the viewport (contain, none, auto)."""

    # Viewport control
    viewport_ref: Var[Any] = None
    """Assigns viewport element ref for programmatic scrolling."""

    viewport_props: Var[dict] = None
    """Props passed down to the viewport element."""

    # Mantine styles prop for targeting internal sub-components
    styles: Var[dict] = None

    # Event handlers
    on_scroll_position_change: EventHandler[lambda position: [position]] = None
    """Called with current position (x and y coordinates) when viewport is scrolled."""

    on_top_reached: EventHandler[rx.event.no_args_event_spec] = None
    """Called when scrollarea is scrolled all the way to the top."""

    on_bottom_reached: EventHandler[rx.event.no_args_event_spec] = None
    """Called when scrollarea is scrolled all the way to the bottom."""


class ScrollAreaAutosize(ScrollArea):
    """Mantine ScrollArea.Autosize component wrapper for Reflex.

    Based on: https://mantine.dev/core/scroll-area/#scrollareaautosize

    Creates scrollable containers that only show scrollbars when content exceeds
    the specified max-height. Supports overflow change detection for dynamic layouts.

    Example:
        ```python
        import reflex as rx
        import appkit_mantine as mn


        def my_component():
            return mn.scroll_area_autosize(
                rx.text("Content that may exceed max height..."),
                # Dynamic content...
                max_height="300px",
                max_width="400px",
                on_overflow_change=lambda overflow: print(
                    f"Overflow changed: {overflow}"
                ),
            )
        ```
    """

    tag = "ScrollArea.Autosize"

    # Size constraints
    mah: Var[str | int] = None
    """Maximum height - container becomes scrollable when content exceeds this
    height."""

    maw: Var[str | int] = None
    """Maximum width - container becomes scrollable when content exceeds this width."""

    # Overflow detection
    on_overflow_change: EventHandler[lambda overflow: [overflow]] = None


class ScrollAreaAutoscroll(ScrollArea):
    """Mantine ScrollArea with automatic scroll-to-bottom on content changes.

    Implements the pattern where the viewport automatically scrolls to the bottom
    when new content is added, similar to a streaming chat interface.

    Uses a useEffect hook to detect content changes and smooth-scroll to the bottom,
    following the pattern:
    - Watch for content changes (children mutation)
    - Auto-scroll with smooth behavior when new content arrives

    Example:
        ```python
        import reflex as rx
        import appkit_mantine as mn


        class ChatState(rx.State):
            messages: list[str] = []

            def add_message(self, msg: str) -> None:
                self.messages.append(msg)


        def chat_component():
            return mn.scroll_area.auto_scroll(
                rx.foreach(
                    ChatState.messages,
                    lambda msg: rx.text(msg),
                ),
                height="400px",
            )
        ```
    """

    _memoization_mode = MemoizationMode(
        disposition=MemoizationDisposition.ALWAYS, recursive=False
    )

    @classmethod
    def create(cls, *children: Any, **props: Any) -> rx.Component:
        """Create an AutoScroll component.

        Args:
            *children: The children of the component.
            **props: The props of the component.

        Returns:
            An AutoScroll component.
        """
        # props.setdefault("overflow", "auto")
        props.setdefault("id", get_unique_variable_name())
        component = super().create(*children, **props)
        if "key" in props:
            component._memoization_mode = dataclasses.replace(  # noqa: SLF001
                component._memoization_mode,  # noqa: SLF001
                recursive=True,
            )
        return component

    def add_imports(self) -> rx.ImportDict | list[rx.ImportDict]:
        """Add imports required for the component.

        Returns:
            The imports required for the component.
        """
        return {"react": ["useEffect", "useRef"]}

    def add_hooks(self) -> list[str | Var]:
        """Add hooks required for the component.

        Returns:
            The hooks required for the component.
        """
        ref_name = self.get_ref()
        return [
            f"""
useEffect(() => {{
    const container = {ref_name}?.current;
    if (!container) return;

    // Function to setup the auto-scroll behavior
    const setupAutoScroll = () => {{
        // Get the actual scrollable viewport element
        let viewport = container.querySelector(
            '[data-radix-scroll-area-viewport]'
        );

        // Fallback: find first child div with overflow styling
        if (!viewport) {{
            const children = container.querySelectorAll('div');
            for (let child of children) {{
                const overflow = window.getComputedStyle(child).overflow;
                if (overflow === 'auto' || overflow === 'scroll' ||
                    overflow === 'hidden') {{
                    viewport = child;
                    break;
                }}
            }}
        }}

        if (!viewport) return null;

        // Get the content element (first child of viewport)
        const content = viewport.firstElementChild;
        if (!content) return null;

        // Track if user is near bottom
        let isNearBottom = true;
        const threshold = 50; // pixels from bottom

        const checkIfNearBottom = () => {{
            if (!viewport) return;
            const distanceFromBottom = viewport.scrollHeight -
                viewport.scrollTop - viewport.clientHeight;
            isNearBottom = distanceFromBottom <= threshold;
        }};

        const scrollToBottom = () => {{
            if (viewport && isNearBottom) {{
                viewport.scrollTop = viewport.scrollHeight;
            }}
        }};

        // Track scroll position - debounce to avoid excessive checking
        let scrollTimeout;
        const handleScroll = () => {{
            clearTimeout(scrollTimeout);
            scrollTimeout = setTimeout(checkIfNearBottom, 50);
        }};

        viewport.addEventListener('scroll', handleScroll);

        // Initial scroll
        scrollToBottom();

        // Watch for content changes
        const observer = new MutationObserver(() => {{
            setTimeout(scrollToBottom, 0);
        }});

        observer.observe(content, {{
            childList: true,
            subtree: true
        }});

        // Return cleanup function
        return () => {{
            clearTimeout(scrollTimeout);
            viewport?.removeEventListener('scroll', handleScroll);
            observer.disconnect();
        }};
    }};

    // Try to setup immediately
    let cleanup = setupAutoScroll();

    // If viewport not ready, retry after a short delay
    if (!cleanup) {{
        const retryTimer = setTimeout(() => {{
            cleanup = setupAutoScroll();
        }}, 100);

        return () => {{
            clearTimeout(retryTimer);
            cleanup?.();
        }};
    }}

    return cleanup;
}}, []); // Empty dependency array - run only on mount
"""
        ]


class ScrollAreaWithState(rx.ComponentState):
    """ScrollArea + controls with optional browser-side scroll persistence.

    Provides a ScrollArea with:
    - Initial scroll restoration via Mantine startScrollPosition
    - Scroll position persistence via localStorage (with persist_key)
    - Top/bottom navigation buttons using IntersectionObserver
    - Optional autoscroll to bottom on content changes

    Args:
        autoscroll: If True, automatically scrolls to bottom when content changes
                   (similar to streaming chat interfaces). Maintains button controls.
                   Default: False.
        persist_key: Optional key for localStorage persistence of scroll position.
                    When provided, scroll position survives page reloads.
        show_controls: Whether to display top/bottom navigation buttons.
        start_scroll_position: Optional initial scroll position. If omitted and
                    persist_key is set, it is read from localStorage in the browser.
        controls: Which buttons to show ("top", "bottom", "top-bottom", "both").
        top_buffer: Pixels from top before top button appears.
        bottom_buffer: Pixels from bottom before bottom button appears.
        height: ScrollArea height (CSS value).
        viewport_id: Custom DOM ID for the viewport element.

    Example:
        ```python
        import reflex as rx
        import appkit_mantine as mn


        class ChatState(rx.State):
            messages: list[str] = []

            def add_message(self, msg: str) -> None:
                self.messages.append(msg)


        def chat_with_controls():
            return mn.scroll_area.stateful(
                rx.foreach(ChatState.messages, lambda msg: rx.text(msg)),
                autoscroll=True,  # Auto-scroll to bottom on new messages
                persist_key="chat-scroll",  # Persist scroll position
                height="400px",
                show_controls=True,
                controls="both",
            )
        ```
    """

    @rx.event
    def setup_controls(
        self,
        viewport_id: str,
        wrapper_id: str,
        top_buf: int,
        bottom_buf: int,
        persist_key: str | None = None,
        autoscroll: bool = False,
    ) -> list[EventSpec]:
        """Set DOM ids, initialize controls, and attach browser persistence."""
        # Persist key: if provided, expose it on the wrapper for other handlers
        persist_assignment = (
            f"wrapper.dataset.mnkScrollPersistKey={json.dumps(persist_key)};"
            if persist_key
            else ""
        )

        io_js = (
            "(function(){"
            f"const wrapper=document.getElementById('{wrapper_id}');"
            "if(!wrapper||wrapper.dataset.mnkScrollInit==='1')return;"
            "wrapper.dataset.mnkScrollInit='1';"
            f"{persist_assignment}"
            # Find viewport with Mantine or Radix selector
            "let vp=wrapper.querySelector('[data-radix-scroll-area-viewport]')||"
            "wrapper.querySelector('.mantine-ScrollArea-viewport');"
            "if(!vp){"
            f"const sa=document.getElementById('{viewport_id}');"
            "if(sa){"
            "vp=sa.querySelector('[data-radix-scroll-area-viewport]')||"
            "sa.querySelector('.mantine-ScrollArea-viewport');"
            "}"
            "}"
            "if(!vp)return;"
            # Prevent scroll chaining to parent when reaching boundaries
            "vp.style.overscrollBehavior='contain';"
            f"const btnTop=document.getElementById('{viewport_id}-btn-top');"
            f"const btnBottom=document.getElementById('{viewport_id}-btn-bottom');"
            "const content=vp.firstElementChild||vp;"
            "function sentinel(id,pos){"
            "let s=content.querySelector('#'+id);"
            "if(!s){s=document.createElement('div');s.id=id;"
            "s.style.cssText='width:1px;height:1px;pointer-events:none;';"
            "(pos==='top')?content.prepend(s):content.append(s);}"
            "return s;"
            "}"
            f"const sTop=sentinel('{viewport_id}-sentinel-top','top');"
            f"const sBot=sentinel('{viewport_id}-sentinel-bottom','bottom');"
            "function setVis(el,show){if(!el)return;el.style.opacity=show?'1':'0';el.style.visibility=show?'visible':'hidden';}"  # noqa: E501
            "if(btnTop){"
            "new IntersectionObserver(([e])=>setVis(btnTop,!e.isIntersecting),"
            "{ root:vp, rootMargin:'-"
            f"{top_buf}"
            "px 0px 0px 0px', threshold:0 }).observe(sTop);}"
            "if(btnBottom){"
            "new IntersectionObserver(([e])=>setVis(btnBottom,!e.isIntersecting),"
            "{ root:vp, rootMargin:'0px 0px -"
            f"{bottom_buf}"
            "px 0px', threshold:0 }).observe(sBot);}"
        )

        # Only add localStorage persistence if NOT autoscroll
        if not autoscroll and persist_key:
            io_js += (
                # Attach scroll listener to persist position client-side
                "(function(){const key=wrapper?.dataset?.mnkScrollPersistKey; if(!key) return;"  # noqa: E501
                "const save=function(){ try{ localStorage.setItem(key, String(vp.scrollTop)); }catch(_e){} };"  # noqa: E501
                "vp.addEventListener('scroll', save, { passive: true });"
                "window.addEventListener('beforeunload', save);"
                "})();"
            )

        io_js += "})();"

        return [rx.call_script(io_js)]

    # ---------- Factory: UI ----------

    @classmethod
    def get_component(
        cls,
        *children: Any,
        # ScrollArea-Props
        autoscroll: bool = False,
        bottom_buffer: int = 0,
        bottom_button_text: str = "↓ Bottom",
        button_align: Literal["center", "left", "right"] = "center",
        button_props: dict | None = None,
        controls: Literal["top", "bottom", "top-bottom", "both"] = "top-bottom",
        height: str = "300px",
        offset_scrollbars: bool | Literal["x", "y", "present"] = True,
        overscroll_behavior: Literal["contain", "auto", "none"] | None = None,
        persist_key: str | None = None,
        scroll_hide_delay: int = 300,
        scrollbar_size: str | int = "0.75rem",
        scrollbars: Literal[False, "x", "y", "xy"] = "xy",
        show_controls: bool = True,
        start_scroll_position: dict | Var | None = None,
        top_buffer: int = 0,
        top_button_text: str = "↑ Top",
        type: Literal["auto", "scroll", "always", "hover", "never"] = "auto",  # noqa: A002
        vertical_scrollbar_position: Literal["left", "right"] | None = None,
        viewport_id: str | None = None,
        viewport_props: dict | None = None,
        on_bottom_reached: EventHandler[rx.event.no_args_event_spec] = None,
        on_top_reached: EventHandler[rx.event.no_args_event_spec] = None,
        **props: Any,
    ) -> rx.Component:
        if viewport_id is None:
            viewport_id = f"scroll-vp-{secrets.token_hex(4)}"
        wrapper_id = f"{viewport_id}-wrapper"
        btn_top_id = f"{viewport_id}-btn-top"
        btn_bottom_id = f"{viewport_id}-btn-bottom"

        # Choose base component based on autoscroll setting
        base_component_class = ScrollAreaAutoscroll if autoscroll else ScrollArea

        # Prepare viewport props - autoscroll uses id directly, not in viewport_props
        vp_props: dict[str, Any]
        if autoscroll:
            vp_props = {
                "style": {"overscrollBehavior": "auto"},
            }
        else:
            vp_props = {
                "id": viewport_id,
                "style": {"overscrollBehavior": "auto"},
            }

        if viewport_props is not None:
            vp_props.update(viewport_props)

        if start_scroll_position is None and persist_key and not autoscroll:
            start_scroll_position = _local_storage_scroll_position_var(persist_key)

        # Build component props
        sa_props = {
            "height": height,
            "type": type,
            "scrollbars": scrollbars,
            "scrollbar_size": scrollbar_size,
            "offset_scrollbars": offset_scrollbars,
            "overscroll_behavior": overscroll_behavior,
            "scroll_hide_delay": scroll_hide_delay,
            "vertical_scrollbar_position": vertical_scrollbar_position,
            "viewport_props": vp_props,
            "on_top_reached": on_top_reached,
            "on_bottom_reached": on_bottom_reached,
        }

        if start_scroll_position is not None:
            sa_props["start_scroll_position"] = start_scroll_position

        # For autoscroll, pass id directly;
        # for regular ScrollArea, id goes in viewport_props
        if autoscroll:
            sa_props["id"] = viewport_id

        # Base ScrollArea with viewport id and optional initial scroll position.
        sa = base_component_class.create(
            *children,
            **sa_props,
        )

        # Without controls: initialize persistence and return the ScrollArea wrapper.
        if not show_controls:
            return rx.box(
                sa,
                id=wrapper_id,
                style={"position": "relative", "width": "100%"},
                on_mount=cls.setup_controls(
                    viewport_id,
                    wrapper_id,
                    top_buffer,
                    bottom_buffer,
                    persist_key,
                    autoscroll,
                ),
                data_mnk_scroll_persist_key=persist_key,
                **props,
            )

        show_top = controls in ("top", "top-bottom", "both")
        show_bottom = controls in ("bottom", "top-bottom", "both")

        base_style = {
            "transition": "opacity 0.2s ease, visibility 0.2s ease",
            "opacity": "0",
            "visibility": "hidden",
            "color": rx.color("gray", 9),
            "background_color": rx.color("gray", 1),
            "border_radius": "9999px",
            "box_shadow": rx.color_mode_cond(
                light="0 1px 10px -0.5px rgba(0,0,0,0.1)",
                dark="0 1px 10px -0.5px rgba(204,204,204,0.1)",
            ),
            "border": f"1px solid {rx.color('gray', 5)}",
            "padding": "6px",
            "min_width": "40px",
            "height": "40px",
            "display": "inline-flex",
            "align_items": "center",
            "justify_content": "center",
        }

        extra = {}
        user_style: dict[str, Any] = {}
        user_class = ""
        if button_props:
            extra = {
                k: v
                for k, v in button_props.items()
                if k not in ("style", "class_name", "className")
            }
            user_style = button_props.get("style") or {}
            user_class = (
                button_props.get("class_name") or button_props.get("className") or ""
            )

        def make_btn(label: str, elem_id: str, to_top: bool) -> rx.Component:
            style = {**base_style, **user_style}
            cls_name = (user_class + " appkit-scroll-btn").strip()
            js = (
                "(function(){"
                f"const w=document.getElementById('{wrapper_id}');"
                "if(!w)return;"
                # Try both Radix and Mantine viewport selectors
                "let vp=w.querySelector('[data-radix-scroll-area-viewport]')||"
                "w.querySelector('.mantine-ScrollArea-viewport');"
                "if(!vp){"
                f"const sa=document.getElementById('{viewport_id}');"
                "if(sa){"
                "vp=sa.querySelector('[data-radix-scroll-area-viewport]')||"
                "sa.querySelector('.mantine-ScrollArea-viewport');"
                "}"
                "}"
                "if(!vp)return;"
                "vp.scrollTo({ top:"
                f"{0 if to_top else 'vp.scrollHeight'}"
                ", behavior:'smooth' });"
                "})();"
            )
            return rx.button(
                label,
                id=elem_id,
                on_click=rx.call_script(js),
                size="2",
                style=style,
                class_name=cls_name,
                **extra,
            )

        def hpos(aln: str) -> dict:
            if aln == "left":
                return {"left": "12px"}
            if aln == "right":
                return {"right": "12px"}
            return {"left": "50%", "transform": "translateX(-50%)"}

        overlay_items = []
        if show_top:
            overlay_items.append(
                rx.box(
                    make_btn(top_button_text, btn_top_id, to_top=True),
                    style={
                        "position": "absolute",
                        "top": "8px",
                        "z_index": "20",
                        "pointer_events": "auto",
                        **hpos(button_align),
                    },
                )
            )
        if show_bottom:
            overlay_items.append(
                rx.box(
                    make_btn(bottom_button_text, btn_bottom_id, to_top=False),
                    style={
                        "position": "absolute",
                        "bottom": "8px",
                        "z_index": "20",
                        "pointer_events": "auto",
                        **hpos(button_align),
                    },
                )
            )

        overlay = rx.box(
            *overlay_items,
            style={"position": "absolute", "inset": "0", "pointer_events": "none"},
        )

        return rx.box(
            sa,
            overlay,
            id=wrapper_id,
            style={"position": "relative", "width": "100%"},
            on_mount=cls.setup_controls(
                viewport_id,
                wrapper_id,
                top_buffer,
                bottom_buffer,
                persist_key,
                autoscroll,
            ),
            data_mnk_scroll_persist_key=persist_key,
            **props,
        )


# ============================================================================
# Convenience Functions
# ============================================================================


class ScrollAreaNamespace(rx.ComponentNamespace):
    """Namespace factory for ScrollArea to match other component patterns."""

    __call__ = staticmethod(ScrollArea.create)
    autosize = staticmethod(ScrollAreaAutosize.create)
    autoscroll = staticmethod(ScrollAreaAutoscroll.create)
    stateful = staticmethod(ScrollAreaWithState.create)


scroll_area = ScrollAreaNamespace()
