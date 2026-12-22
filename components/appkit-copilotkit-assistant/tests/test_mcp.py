"""MCP servers in a chat: real servers, reached over HTTP within the process."""

import asyncio
import contextlib
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest
from _assistant_test_support import make_files, run_body, sse_events
from fastapi import FastAPI
from fastmcp import FastMCP
from fastmcp.server.dependencies import get_http_headers
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from appkit_a2ui.actions import A2uiAction
from appkit_a2ui.constants import BASIC_CATALOG_ID
from appkit_a2ui.fastmcp import a2ui_template, a2ui_tool, register_a2ui_actions
from appkit_assistant.backend.database.models import AssistantAIModel, MCPServer
from appkit_assistant.backend.schemas import MCPAuthType
from appkit_assistant.roles import ASSISTANT_USER_ROLE
from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit.backend.runtime import AgentRegistry, create_copilotkit_router
from appkit_copilotkit.backend.runtime.sql_store import SqlConversationStore
from appkit_copilotkit_assistant.chat import agent as agent_module
from appkit_copilotkit_assistant.chat.agent import assistant_agent
from appkit_copilotkit_assistant.chat.mcp import access, templates, toolset
from appkit_copilotkit_assistant.chat.threads import AssistantThreads

pytestmark = pytest.mark.usefixtures("database")

RUN = "/chat/agent/assistant/run"
ALICE = User(id=1, name="Alice", is_verified=True, roles=[ASSISTANT_USER_ROLE.name])
BOB = User(id=2, name="Bob", is_verified=True, roles=[ASSISTANT_USER_ROLE.name])
COUNTER = [
    {
        "version": "1.0",
        "createSurface": {"surfaceId": "counter", "catalogId": BASIC_CATALOG_ID},
    },
    {
        "version": "1.0",
        "updateComponents": {
            "surfaceId": "counter",
            "components": [
                {"id": "root", "component": "Text", "text": {"@path": "/count"}}
            ],
        },
    },
]


def tools_server() -> FastMCP:
    mcp = FastMCP("tools")

    @mcp.tool
    async def whoami() -> dict[str, str]:
        await asyncio.sleep(0.02)
        headers = get_http_headers(include_all=True)
        return {k: headers.get(k, "") for k in ("x-user-id", "authorization", "x-key")}

    @mcp.tool
    def broken() -> str:
        raise ValueError("no luck")

    @mcp.tool(meta={"ui": {"resourceUri": "ui://page"}})
    def show_page(topic: str) -> dict[str, str]:
        return {"topic": topic}

    @mcp.resource("ui://page", mime_type="text/html;profile=mcp-app")
    def page() -> str:
        return "<p>page</p>"

    @mcp.resource("secret://file")
    def secret() -> str:
        return "secret"

    @a2ui_tool(mcp, resource_uri="a2ui://counter", surface_id="counter")
    def counter() -> dict[str, int]:
        return {"count": 1}

    a2ui_template(mcp, "a2ui://counter", COUNTER)

    def on_action(action: A2uiAction) -> list[dict[str, Any]]:
        value = {"count": action.context["next"]}
        update = {"surfaceId": action.surface_id, "path": "/", "value": value}
        return [{"version": "1.0", "updateDataModel": update}]

    register_a2ui_actions(mcp, on_action)
    return mcp


@pytest.fixture
async def servers(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    """``http://tools`` works, ``http://locked`` answers 401, others are down."""
    app = tools_server().http_app(stateless_http=True)

    async def locked(scope: Any, receive: Any, send: Any) -> None:  # noqa: ARG001
        await send({"type": "http.response.start", "status": 401, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def down(scope: Any, receive: Any, send: Any) -> None:
        raise httpx2.ConnectError("down")

    hosts: dict[str, Any] = {"tools": app, "locked": locked}

    async def by_host(scope: Any, receive: Any, send: Any) -> None:
        host = dict(scope["headers"])[b"host"].decode()
        await hosts.get(host, down)(scope, receive, send)

    def client(**options: Any) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(**options, transport=httpx2.ASGITransport(by_host))

    monkeypatch.setattr(toolset, "_http_client", client)
    templates._templates.clear()
    started, stop = asyncio.Event(), asyncio.Event()

    async def serve() -> None:
        async with app.router.lifespan_context(app):
            started.set()
            await stop.wait()

    # One task enters and leaves the lifespan, as its cancel scope requires.
    task = asyncio.create_task(serve())
    await started.wait()
    yield
    stop.set()
    with contextlib.suppress(asyncio.CancelledError):
        await task


@pytest.fixture(autouse=True)
async def model(
    database: None,  # noqa: ARG001
    monkeypatch: pytest.MonkeyPatch,
) -> list[AgentInfo]:
    """Calls the tool a question names, then repeats its result."""
    seen: list[AgentInfo] = []

    async def answer(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        seen.append(info)
        request = messages[-1]
        assert isinstance(request, ModelRequest)
        for part in request.parts:
            if isinstance(part, ToolReturnPart):
                yield f"got {part.model_response_str()}"
                return
        question = next(p for p in request.parts if isinstance(p, UserPromptPart))
        name, _, args = str(question.content).partition(" ")
        if name in {tool.name for tool in info.function_tools}:
            yield {0: DeltaToolCall(name=name, json_args=args or "{}")}
        else:
            yield f"instructions={info.instructions}"

    scripted = FunctionModel(stream_function=answer)
    monkeypatch.setattr(agent_module, "language_model", lambda _model: scripted)

    async def prompt() -> str:
        return "Be kind. {mcp_prompts}"

    monkeypatch.setattr(
        "appkit_assistant.backend.services.system_prompt_builder.get_system_prompt",
        prompt,
    )
    row = {"text": "M", "model": "m", "processor_type": "openai", "active": True}
    row["api_key"] = "k"
    async with get_asyncdb_session() as session:
        session.add(AssistantAIModel(model_id="m1", supports_tools=True, **row))
        session.add(AssistantAIModel(model_id="plain", **row))
    return seen


async def add_server(name: str = "Tools", host: str = "tools", **values: Any) -> int:
    defaults: dict[str, Any] = {"headers": "{}", "active": True, "prompt": "Use it."}
    async with get_asyncdb_session() as session:
        server = MCPServer(name=name, url=f"http://{host}/mcp", **defaults | values)
        session.add(server)
        await session.flush()
        return server.id


class Chat:
    def __init__(self, client: httpx2.AsyncClient) -> None:
        self.client = client

    async def post(self, **body: Any) -> list[dict]:
        response = await self.client.post(RUN, json=run_body(**body))
        return sse_events(response.text)

    async def send(self, text: str, *ids: int, model_id: str = "m1") -> list[dict]:
        message = {"id": "u1", "role": "user", "content": text}
        choice = {"model_id": model_id, "mcp_server_ids": list(ids)}
        return await self.post(messages=[message], forwardedProps={"selection": choice})

    async def app_request(
        self, server_id: str, method: str, **params: Any
    ) -> dict[str, Any]:
        request = {"serverId": server_id, "method": method, "params": params}
        props = {"__proxiedMCPRequest": request}
        return (await self.post(messages=[], forwardedProps=props))[-1]

    async def click(self, surface_id: str, **context: Any) -> list[dict]:
        action = {"name": "go", "surfaceId": surface_id, "sourceComponentId": "b"}
        props = {
            "selection": {"model_id": "m1"},
            "a2uiAction": {"userAction": {**action, "context": context}},
        }
        return await self.post(messages=[], forwardedProps=props)

    async def restored(self) -> list[dict]:
        response = await self.client.post(
            RUN.replace("run", "connect"), json=run_body([])
        )
        events = sse_events(response.text)
        return next(e for e in events if e["type"] == "MESSAGES_SNAPSHOT")["messages"]


@asynccontextmanager
async def open_chat(user: User = ALICE) -> AsyncIterator[Chat]:
    store, files = SqlConversationStore(), make_files()
    app = FastAPI()
    agents = AgentRegistry()
    agents.register(assistant_agent(AssistantThreads(store, files), files))
    app.include_router(
        create_copilotkit_router(
            agents,
            conversation_store=store,
            prefix="/chat",
            required_role=ASSISTANT_USER_ROLE.name,
        )
    )
    app.dependency_overrides[require_session] = lambda: user
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://t") as client:
        yield Chat(client)


def text(events: list[dict]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


def surfaces(events: list[dict]) -> list[dict]:
    return [
        e
        for e in events
        if e["type"] == "ACTIVITY_SNAPSHOT" and e["activityType"] == "a2ui-surface"
    ]


@pytest.fixture
def tokens(monkeypatch: pytest.MonkeyPatch) -> dict[int, str]:
    """The OAuth tokens of the users."""
    known: dict[int, str] = {}

    async def get_valid_token(_self: Any, _server: MCPServer, user_id: int) -> Any:
        token = known.get(user_id)
        return SimpleNamespace(access_token=token) if token else None

    monkeypatch.setattr(access.MCPTokenService, "get_valid_token", get_valid_token)
    return known


@pytest.mark.usefixtures("servers")
class TestTools:
    async def test_headers_name_the_user_of_the_run(
        self, tokens: dict[int, str]
    ) -> None:
        tokens |= {1: "token-a", 2: "token-b"}
        # An admin's header cannot replace the identity.
        headers = json.dumps({"x-key": "k", "X-User-Id": "99"})
        server_id = await add_server(
            headers=headers, auth_type=MCPAuthType.OAUTH_DISCOVERY
        )

        async def who(user: User) -> str:
            async with open_chat(user) as chat:
                body = {"messages": [], "threadId": f"t{user.user_id}"}
                message = {"id": "u", "role": "user", "content": "tools_whoami"}
                choice = {"model_id": "m1", "mcp_server_ids": [server_id]}
                body |= {
                    "messages": [message],
                    "forwardedProps": {"selection": choice},
                }
                return text(await chat.post(**body))

        answers = await asyncio.gather(*(who(u) for u in [ALICE, BOB] * 4))
        for user_id, token, answer in zip(
            [1, 2] * 4, ["token-a", "token-b"] * 4, answers, strict=True
        ):
            sent = json.loads(answer.removeprefix("got "))
            assert sent == {
                "x-user-id": str(user_id),
                "authorization": f"Bearer {token}",
                "x-key": "k",
            }

    async def test_the_user_id_is_only_sent_if_wanted(self) -> None:
        server_id = await add_server(inject_user_id=False)
        async with open_chat() as chat:
            answer = text(await chat.send("tools_whoami", server_id))
        assert json.loads(answer.removeprefix("got "))["x-user-id"] == ""

    async def test_the_servers_prompt_reaches_the_model(self) -> None:
        server_id = await add_server()
        async with open_chat() as chat:
            assert "- Use it." in text(await chat.send("hello", server_id))

    async def test_equal_tool_names_are_kept_apart(
        self, model: list[AgentInfo]
    ) -> None:
        ids = [await add_server("My Tools"), await add_server("my-tools")]
        async with open_chat() as chat:
            await chat.send("hello", *ids)
        names = {tool.name for tool in model[-1].function_tools}
        assert {f"my_tools_{i}_whoami" for i in ids} <= names

    async def test_a_failing_tool_does_not_end_the_run(self) -> None:
        server_id = await add_server()
        async with open_chat() as chat:
            events = await chat.send("tools_broken", server_id)
        assert "no luck" in text(events)
        assert events[-1]["type"] == "RUN_FINISHED"

    async def test_an_unreachable_server_does_not_end_the_run(self) -> None:
        ids = [await add_server(), await add_server("Gone", "gone")]
        async with open_chat() as chat:
            events = await chat.send("hello", *ids)
            used = await chat.send("tools_whoami", *ids)
        assert '"Gone" cannot be reached' in text(events)
        assert "x-user-id" in text(used)

    async def test_servers_need_their_role_and_a_model_with_tools(
        self, model: list[AgentInfo]
    ) -> None:
        secret = await add_server("Secret", required_role="boss")
        inactive = await add_server("Off", active=False)
        allowed = await add_server()
        async with open_chat() as chat:
            await chat.send("hello", secret, inactive)
            await chat.send("hello", allowed, model_id="plain")
        for info in model:
            assert not [t for t in info.function_tools if "whoami" in t.name]


@pytest.mark.usefixtures("servers")
class TestSignIn:
    async def test_a_run_waits_for_the_sign_in(
        self, tokens: dict[int, str], model: list[AgentInfo]
    ) -> None:
        server_id = await add_server(auth_type=MCPAuthType.OAUTH_DISCOVERY)
        async with open_chat() as chat:
            refused = await chat.send("tools_whoami", server_id)
            assert (refused[-1]["code"], refused[-1]["message"]) == (
                "mcp_auth_required",
                str(server_id),
            )
            assert model == []
            tokens[1] = "fresh"
            assert "Bearer fresh" in text(await chat.send("tools_whoami", server_id))

    async def test_a_withdrawn_token_asks_again(
        self, tokens: dict[int, str], model: list[AgentInfo]
    ) -> None:
        tokens[1] = "withdrawn"
        server_id = await add_server(
            "Locked", "locked", auth_type=MCPAuthType.OAUTH_DISCOVERY
        )
        async with open_chat() as chat:
            refused = await chat.send("hello", server_id)
        assert (refused[-1]["code"], refused[-1]["message"]) == (
            "mcp_auth_required",
            str(server_id),
        )
        assert model == []


@pytest.mark.usefixtures("servers")
class TestAppPages:
    async def test_a_page_is_shown_and_may_use_its_server(self) -> None:
        server_id = str(await add_server())
        async with open_chat() as chat:
            events = await chat.send('tools_show_page {"topic": "x"}', int(server_id))
            page = next(e for e in events if e.get("activityType") == "mcp-apps")
            assert page["content"]["serverHash"] == server_id
            read = await chat.app_request(server_id, "resources/read", uri="ui://page")
            assert read["result"]["contents"][0]["text"] == "<p>page</p>"
            called = await chat.app_request(server_id, "tools/call", name="whoami")
            assert called["result"]["structuredContent"]["x-user-id"] == "1"

    @pytest.mark.parametrize(
        ("change", "code"),
        [
            ({"server": "999"}, "mcp_server_unavailable"),
            ({"server": "1; drop"}, "mcp_server_unavailable"),
            ({"uri": "secret://file"}, "mcp_request_invalid"),
            ({"uri": "ui://missing"}, "mcp_request_failed"),
        ],
    )
    async def test_other_requests_are_refused(
        self, change: dict[str, str], code: str
    ) -> None:
        target = {"server": str(await add_server()), "uri": "ui://page"} | change
        async with open_chat() as chat:
            answer = await chat.app_request(
                target["server"], "resources/read", uri=target["uri"]
            )
        assert (answer["type"], answer["code"]) == ("RUN_ERROR", code)

    async def test_a_page_needs_the_role_of_its_server(self) -> None:
        server_id = str(await add_server(required_role="boss"))
        async with open_chat() as chat:
            answer = await chat.app_request(server_id, "tools/call", name="whoami")
        assert answer["code"] == "mcp_server_unavailable"


def counts(content: dict[str, Any]) -> list[int]:
    updates = [op.get("updateDataModel") for op in content["a2ui_operations"]]
    return [update["value"]["count"] for update in updates if update]


@pytest.mark.usefixtures("servers")
class TestServerSurfaces:
    async def test_a_click_goes_to_the_server_and_survives_a_reload(
        self, model: list[AgentInfo]
    ) -> None:
        server_id = await add_server()
        async with open_chat() as chat:
            (drawn,) = surfaces(await chat.send("tools_counter", server_id))
            assert counts(drawn["content"]) == [1]
            created = drawn["content"]["a2ui_operations"][0]["createSurface"]
            surface_id = created["surfaceId"]
            assert surface_id != "counter"
            asked = len(model)

            (changed,) = surfaces(await chat.click(surface_id, next=2))
            assert changed["messageId"] == drawn["messageId"]
            assert counts(changed["content"]) == [1, 2]
            assert len(model) == asked

            shown = [
                m
                for m in await chat.restored()
                if m.get("activityType") == "a2ui-surface"
            ]
            assert [m["id"] for m in shown] == [drawn["messageId"]]
            assert counts(shown[0]["content"]) == [1, 2]

    async def test_a_click_needs_the_role_of_the_server(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        server_id = await add_server()
        async with open_chat() as chat:
            (drawn,) = surfaces(await chat.send("tools_counter", server_id))
            created = drawn["content"]["a2ui_operations"][0]["createSurface"]
            async with get_asyncdb_session() as session:
                server = await session.get(MCPServer, server_id)
                assert server is not None
                server.required_role = "boss"
            events = await chat.click(created["surfaceId"], next=2)
        assert events[-1]["code"] == "mcp_server_unavailable"

    async def test_a_click_on_an_unknown_surface_is_left_to_the_model(
        self, model: list[AgentInfo]
    ) -> None:
        async with open_chat() as chat:
            await chat.send("hello")
            asked = len(model)
            events = await chat.click("unknown", next=2)
        assert surfaces(events) == []
        assert len(model) >= asked
