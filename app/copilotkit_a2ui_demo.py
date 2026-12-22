# ruff: noqa: E501
"""A2UI agent for the CopilotKit examples page.

The agent draws surfaces with the ``render_a2ui`` tool of
``appkit_copilotkit.a2ui_tools``; the UI appears while the model still writes
the spec (A2UI Express, streamed as tool-argument deltas). Without a real
LLM a scripted ``FunctionModel`` writes the same specs a model would:
"dashboard", "map", "form", "compare" or "basic" (English or German). Clicks
come back as a hidden user message; the agent answers with ``update_a2ui_data``.

With a real LLM, configure the agent (it then replaces the scripted one)::

    app:
      copilotkit:
        agents:
          a2ui_designer:
            model: openai:gpt-5-mini
            api_key: secret:openai-api-key
            a2ui: true
"""

import asyncio
import json
import logging
import re
import uuid
from collections.abc import AsyncIterator
from typing import Any

from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from appkit_a2ui.constants import (
    A2UI_ACTION_MESSAGE_PREFIX,
    APPKIT_MANTINE_CATALOG_ID,
    BASIC_CATALOG_ID,
)
from appkit_copilotkit.a2ui_surfaces import RENDER_TOOL, UPDATE_TOOL
from appkit_copilotkit.a2ui_tools import a2ui_toolset
from appkit_copilotkit.backend.runtime import AgentRegistration, AgentRegistry
from appkit_copilotkit.configuration import CopilotKitConfig

from app.copilotkit_demo import last_request, stream_words

logger = logging.getLogger(__name__)

A2UI_AGENT_ID = "a2ui_designer"
CHUNK_CHARS = 14
CHUNK_DELAY_S = 0.025

DASHBOARD_SPEC = """root = Stack([hdr, kpis, charts, trend, deals])
$/revenue = [{month: "Jan", revenue: 320, cost: 210}, {month: "Feb", revenue: 365, cost: 230}, {month: "Mar", revenue: 410, cost: 255}, {month: "Apr", revenue: 398, cost: 250}, {month: "May", revenue: 452, cost: 280}, {month: "Jun", revenue: 520, cost: 310}]
$/visits = [{week: "W1", visits: 1200}, {week: "W2", visits: 1450}, {week: "W3", visits: 1380}, {week: "W4", visits: 1710}, {week: "W5", visits: 1925}, {week: "W6", visits: 2100}]
$/channels = [{name: "Direct", value: 42, color: "blue"}, {name: "Partners", value: 28, color: "teal"}, {name: "Online", value: 22, color: "violet"}, {name: "Other", value: 8, color: "gray"}]
$/deals = [{company: "Nordwind GmbH", owner: "A. Keller", amount: "$182,000", stage: "Won"}, {company: "Helio Systems", owner: "M. Rossi", amount: "$146,500", stage: "Negotiation"}, {company: "Brandt & Sohn", owner: "L. Meyer", amount: "$98,200", stage: "Proposal"}, {company: "Atlas Retail", owner: "S. Novak", amount: "$74,900", stage: "Won"}]
hdr = Group([title, badge], "md", "space-between", "center")
title = Title("Sales dashboard, first half-year", 2)
badge = Badge("Live demo", "teal", "light")
kpis = SimpleGrid([k1, k2, k3, k4], 4)
k1 = Stat("Revenue", "$4.2M", "+12.4%", "up", "dollar-sign")
k2 = Stat("Orders", "1,204", "+5.1%", "up", "shopping-cart")
k3 = Stat("Customers", "386", "+2.3%", "up", "users")
k4 = Stat("Churn", "2.1%", "-0.4%", "down", "percent")
charts = SimpleGrid([c1, c2], 2)
c1 = Card(bar)
bar = BarChart($/revenue, "month", [{name: "revenue", label: "Revenue (k$)", color: "blue"}, {name: "cost", label: "Cost (k$)", color: "gray"}], _, _, 240, "Revenue vs. cost")
c2 = Card(donut)
donut = DonutChart($/channels, 240, "Revenue by channel", "Channels")
trend = Card(line)
line = LineChart($/visits, "week", [{name: "visits", label: "Visits", color: "teal"}], "natural", 220, "Weekly visits")
deals = Card(tbl)
tbl = Table([{key: "company", label: "Company"}, {key: "owner", label: "Owner"}, {key: "amount", label: "Amount", align: "right"}, {key: "stage", label: "Stage"}], $/deals, "Top deals")
"""

MAP_SPEC = """root = Stack([title, hint, map, detail, places])
$/places = [{id: "gate", lat: 52.5163, lng: 13.3777, label: "Brandenburg Gate", popup: "Berlin's best-known landmark", color: "red"}, {id: "reichstag", lat: 52.5186, lng: 13.3762, label: "Reichstag", popup: "Seat of the Bundestag, glass dome", color: "blue"}, {id: "museum", lat: 52.5169, lng: 13.4019, label: "Museum Island", popup: "Five museums, UNESCO site", color: "violet"}, {id: "eastside", lat: 52.5050, lng: 13.4397, label: "East Side Gallery", popup: "1.3 km of the Berlin Wall", color: "orange"}, {id: "tempelhof", lat: 52.4731, lng: 13.4039, label: "Tempelhofer Feld", popup: "Former airport, now a park", color: "teal"}]
$/route = [{lat: 52.5186, lng: 13.3762}, {lat: 52.5163, lng: 13.3777}, {lat: 52.5169, lng: 13.4019}, {lat: 52.5050, lng: 13.4397}, {lat: 52.4731, lng: 13.4039}]
$/selected = ""
$/detail = "Click a marker or a button to see details."
title = Title("Berlin in a day", 2)
hint = Text("Five stops along one route. Pick a place to zoom in.", "sm", "dimmed")
map = Map($/places, $/route, _, _, $/selected, 380, Event("select_place", {id: $/selected}))
detail = Alert($/detail, "Selected place", "blue", "map-pin")
places = Group([p1, p2, p3, p4, p5], "xs")
p1 = Button("Brandenburg Gate", Event("select_place", {id: "gate"}), "light")
p2 = Button("Reichstag", Event("select_place", {id: "reichstag"}), "light")
p3 = Button("Museum Island", Event("select_place", {id: "museum"}), "light")
p4 = Button("East Side Gallery", Event("select_place", {id: "eastside"}), "light")
p5 = Button("Tempelhofer Feld", Event("select_place", {id: "tempelhof"}), "light")
"""

FORM_SPEC = """root = Stack([card], _, _, 520)
card = Card(body)
$/form = {name: "", email: "", plan: "pro", seats: 5, newsletter: true}
$/errors = {name: "", email: ""}
$/status = "Fill in the form and press Sign up."
body = Stack([title, name, email, plan, seats, news, submit, status])
title = Title("Create your workspace", 3)
name = TextInput("Name", $/form/name, "Ada Lovelace", _, true, $/errors/name)
email = TextInput("Work email", $/form/email, "ada@example.com", _, true, $/errors/email)
plan = SegmentedControl($/form/plan, [{label: "Free", value: "free"}, {label: "Pro", value: "pro"}, {label: "Team", value: "team"}])
seats = Slider($/form/seats, "Seats", 1, 50, 1)
news = Switch("Send me product news", $/form/newsletter)
submit = Button("Sign up", Event("submit_signup", {form: $/form}))
status = Alert($/status, "Status", "blue", "info")
"""

COMPARE_SPEC = """root = Stack([title, grid, tbl])
$/specs = [{feature: "Noise cancelling", sonic: "Adaptive ANC", aria: "Hybrid ANC", pulse: "Passive"}, {feature: "Battery", sonic: "30 h", aria: "24 h", pulse: "40 h"}, {feature: "Weight", sonic: "254 g", aria: "238 g", pulse: "210 g"}, {feature: "Codec", sonic: "LDAC, aptX", aria: "AAC, SBC", pulse: "SBC"}, {feature: "Price", sonic: "$349", aria: "$279", pulse: "$129"}]
title = Title("Headphones compared", 2)
grid = SimpleGrid([c1, c2, c3], 3)
c1 = Card(s1)
s1 = Stack([n1, b1, r1])
n1 = Title("Sonic X", 4)
b1 = Badge("Best sound", "blue", "filled")
r1 = Progress(92, "Overall score", "blue")
c2 = Card(s2)
s2 = Stack([n2, b2, r2])
n2 = Title("Aria Pro", 4)
b2 = Badge("Best value", "teal", "filled")
r2 = Progress(84, "Overall score", "teal")
c3 = Card(s3)
s3 = Stack([n3, b3, r3])
n3 = Title("Pulse Go", 4)
b3 = Badge("Budget pick", "gray", "filled")
r3 = Progress(71, "Overall score", "gray")
tbl = Table([{key: "feature", label: "Feature"}, {key: "sonic", label: "Sonic X"}, {key: "aria", label: "Aria Pro"}, {key: "pulse", label: "Pulse Go"}], $/specs, "Specifications")
"""

BASIC_SPEC = """root = Card(col)
$/note = "Nothing clicked yet."
col = Column([title, note, divider, button])
title = Text("Hello from the A2UI basic catalog")
note = Text($/note, "caption")
divider = Divider()
label = Text("Say hello")
button = Button(label, _, Event("basic_hello", {}))
"""

SCENARIOS: tuple[tuple[re.Pattern[str], str, str, str, str], ...] = (
    (
        re.compile(r"dashboard|sales|umsatz|chart|diagram"),
        "sales",
        APPKIT_MANTINE_CATALOG_ID,
        DASHBOARD_SPEC,
        "Here is the sales dashboard.",
    ),
    (
        re.compile(r"\bmap\b|karte|berlin|route|places|orte"),
        "berlin",
        APPKIT_MANTINE_CATALOG_ID,
        MAP_SPEC,
        "Here is a one-day route through Berlin. Click a place.",
    ),
    (
        re.compile(r"form|sign.?up|anmeld|regist"),
        "signup",
        APPKIT_MANTINE_CATALOG_ID,
        FORM_SPEC,
        "Fill in the form and press Sign up.",
    ),
    (
        re.compile(r"compar|vergleich|headphone|kopfh"),
        "compare",
        APPKIT_MANTINE_CATALOG_ID,
        COMPARE_SPEC,
        "Here are the three headphones side by side.",
    ),
    (
        re.compile(r"basic"),
        "basic",
        BASIC_CATALOG_ID,
        BASIC_SPEC,
        "This surface uses the standard A2UI basic catalog.",
    ),
)

HELP_TEXT = (
    "I can draw: a sales dashboard, a Berlin map, a signup form, "
    "a headphone comparison or a basic catalog example."
)


def _chunks(text: str, size: int) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)]


async def stream_tool_call(
    name: str, args: dict[str, Any]
) -> AsyncIterator[dict[int, DeltaToolCall]]:
    """The tool call as small argument deltas, so the UI builds up while it streams."""
    call_id = f"{name}-{uuid.uuid4().hex[:8]}"
    yield {0: DeltaToolCall(name=name, json_args="", tool_call_id=call_id)}
    for piece in _chunks(json.dumps(args), CHUNK_CHARS):
        await asyncio.sleep(CHUNK_DELAY_S)
        yield {0: DeltaToolCall(json_args=piece)}


def parse_action(text: str) -> dict[str, Any] | None:
    """The renderer action inside a "A2UI user action:" message."""
    if not text.startswith(A2UI_ACTION_MESSAGE_PREFIX):
        return None
    try:
        action = json.loads(text.removeprefix(A2UI_ACTION_MESSAGE_PREFIX))
    except ValueError:
        return None
    return action if isinstance(action, dict) else None


def _calls_in_turn(messages: list[ModelMessage]) -> list[ToolCallPart]:
    """Tool calls of the model since the last user message."""
    calls: list[ToolCallPart] = []
    for message in reversed(messages):
        if isinstance(message, ModelResponse):
            calls.extend(p for p in message.parts if isinstance(p, ToolCallPart))
        elif isinstance(message, ModelRequest) and any(
            isinstance(p, UserPromptPart) for p in message.parts
        ):
            break
    return calls


def _update(surface_id: str, path: str, value: Any) -> dict[str, Any]:
    return {"surface_id": surface_id, "path": path, "value": value}


def plan_action(action: dict[str, Any], done: int) -> tuple[dict[str, Any], str] | str:
    """Step ``done`` of the answer to a click: an update call, or the final text."""
    name = action.get("name")
    surface = str(action.get("surfaceId", ""))
    context = action.get("context") or {}
    if name == "select_place":
        place = str(context.get("id") or "")
        details = {
            "gate": "Brandenburg Gate: built 1791, the symbol of the divided and reunited city.",
            "reichstag": "Reichstag: free entry to the glass dome with a booking.",
            "museum": "Museum Island: plan half a day for the Pergamon and the Neues Museum.",
            "eastside": "East Side Gallery: 105 murals on the longest surviving piece of the Wall.",
            "tempelhof": "Tempelhofer Feld: bring a kite, the runways are open to everyone.",
        }
        steps = [
            _update(surface, "/selected", place),
            _update(surface, "/detail", details.get(place, "Unknown place.")),
        ]
        return (steps[done], UPDATE_TOOL) if done < len(steps) else "Zoomed in."
    if name == "submit_signup":
        form = context.get("form") or {}
        who = str(form.get("name") or "").strip()
        mail = str(form.get("email") or "").strip()
        errors = {
            "name": "" if who else "Please enter your name.",
            "email": (
                ""
                if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", mail)
                else "Please enter a valid work email."
            ),
        }
        invalid = any(errors.values())
        text = (
            "Please fix the highlighted fields."
            if invalid
            else (
                f"Welcome, {who}! Your {form.get('plan', 'pro')} workspace for "
                f"{form.get('seats', 1)} seats is ready."
            )
        )
        steps = [
            _update(surface, "/errors", errors),
            _update(surface, "/status", text),
        ]
        if done < len(steps):
            return steps[done], UPDATE_TOOL
        return (
            "Please fix the form."
            if invalid
            else "Done, the form shows the confirmation."
        )
    if name == "basic_hello":
        if done < 1:
            return _update(
                surface, "/note", "Hello! The button click reached the agent."
            ), UPDATE_TOOL
        return "Thanks for the click."
    return "I do not know that action."


async def _emit(
    step: tuple[dict[str, Any], str] | str,
) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
    """A planned step: final words, or a tool call streamed in small deltas."""
    if isinstance(step, str):
        async for chunk in stream_words(step, 0.02):
            yield chunk
    else:
        async for delta in stream_tool_call(step[1], step[0]):
            yield delta


async def scripted_a2ui_stream(
    messages: list[ModelMessage], _info: AgentInfo
) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
    """Draw a surface for a request, answer a click with data updates."""
    request = last_request(messages)
    if request is None:
        return
    returns = [p for p in request.parts if isinstance(p, ToolReturnPart)]
    text = _turn_prompt(messages)
    action = parse_action(text)
    done = len([c for c in _calls_in_turn(messages) if c.tool_name == UPDATE_TOOL])

    if action is not None:
        async for item in _emit(plan_action(action, done)):
            yield item
        return
    if returns:
        ok = all("rendered" in r.model_response_str() for r in returns)
        reply = next((s[4] for s in SCENARIOS if s[1] in _surface_ids(messages)), "")
        async for chunk in stream_words(reply if ok else "Rendering failed.", 0.02):
            yield chunk
        return
    lowered = text.lower()
    for pattern, surface_id, catalog_id, spec, _reply in SCENARIOS:
        if pattern.search(lowered):
            args = {"surface_id": surface_id, "catalog_id": catalog_id, "spec": spec}
            async for delta in stream_tool_call(RENDER_TOOL, args):
                yield delta
            return
    async for chunk in stream_words(HELP_TEXT, 0.02):
        yield chunk


def _turn_prompt(messages: list[ModelMessage]) -> str:
    """The user message that started this turn (a request or a click)."""
    for message in reversed(messages):
        if isinstance(message, ModelRequest):
            for part in message.parts:
                if isinstance(part, UserPromptPart) and isinstance(part.content, str):
                    return part.content
    return ""


def _surface_ids(messages: list[ModelMessage]) -> set[str]:
    ids: set[str] = set()
    for call in _calls_in_turn(messages):
        if call.tool_name == RENDER_TOOL:
            ids.add(str(call.args_as_dict().get("surface_id", "")))
    return ids


def a2ui_agent() -> Agent[None, str]:
    return Agent(
        FunctionModel(stream_function=scripted_a2ui_stream),
        name=A2UI_AGENT_ID,
        toolsets=[a2ui_toolset()],
    )


def register_a2ui_agent(registry: AgentRegistry, config: CopilotKitConfig) -> bool:
    """Register the scripted agent unless the config defines a real one."""
    if A2UI_AGENT_ID in config.agents:
        logger.info("A2UI tab uses the configured agent %s", A2UI_AGENT_ID)
        return False
    registry.register(
        AgentRegistration(
            agent_id=A2UI_AGENT_ID,
            agent=a2ui_agent(),
            description="Draws dashboards, maps and forms as A2UI surfaces.",
            display_name="A2UI designer",
            expose_errors=True,
            a2ui=True,
        )
    )
    return True
