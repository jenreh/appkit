"""Gemini processor on the Interactions API.

Stateless: the full history is sent on every turn with ``store=False``.
Supports streaming, client-side MCP tools, attachments, Google Search and
skills (mounted inline into a remote code execution environment).
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncGenerator
from typing import Any, Final

from google import genai
from google.genai import interactions

from appkit_assistant.backend.database.models import MCPServer, Skill
from appkit_assistant.backend.database.repositories import skill_repo
from appkit_assistant.backend.processors.gemini.event_mapper import (
    FunctionCall,
    InteractionMapper,
)
from appkit_assistant.backend.processors.gemini.input_builder import (
    build_attachment_blocks,
    build_conversation,
    build_system_instruction,
    drop_empty_text,
    prepend_to_last_user_step,
)
from appkit_assistant.backend.processors.gemini.mcp_tools import (
    TOOL_RESULT_PREVIEW_LENGTH,
    GeminiMCPMixin,
    MCPToolContext,
)
from appkit_assistant.backend.processors.gemini.skills_environment import (
    SkillsEnvironment,
    SkillsTooLargeError,
    build_skills_environment,
)
from appkit_assistant.backend.processors.mcp_mixin import MCPCapabilities
from appkit_assistant.backend.processors.processor_base import mcp_oauth_redirect_uri
from appkit_assistant.backend.processors.streaming_base import StreamingProcessorBase
from appkit_assistant.backend.schemas import AIModel, Chunk, Message
from appkit_assistant.backend.services.file_validation import FileValidationService
from appkit_assistant.backend.services.system_prompt_builder import SystemPromptBuilder
from appkit_commons.database.session import get_asyncdb_session

logger = logging.getLogger(__name__)
default_oauth_redirect_uri: Final[str] = mcp_oauth_redirect_uri()

MAX_TOOL_ROUNDS: Final[int] = 10
# No SDK retries: a 503 "high demand" carries Retry-After: 30, which the SDK
# honours on every attempt, so the chat would hang for minutes before failing.
HTTP_OPTIONS: Final[dict[str, Any]] = {
    "api_version": "v1beta",
    "retry_options": {"attempts": 1},
}

# Payload keys that are internal and never reach the API
INTERNAL_PAYLOAD_KEYS: Final[frozenset[str]] = frozenset(
    {
        "thread_uuid",
        "user_id",
        "thinking_level",
        "web_search_enabled",
        "skill_openai_ids",
    }
)
GENERATION_CONFIG_FIELDS: Final[frozenset[str]] = frozenset(
    interactions.GenerationConfig.model_fields
)
_ERROR_PREFIXES: Final[tuple[str, ...]] = ("Error executing tool", "Tool ")
# HTTP status -> (error_type, user-facing message) for expected overload errors
_STATUS_ERRORS: Final[dict[int, tuple[str, str]]] = {
    503: (
        "service_unavailable",
        "Gemini ist gerade überlastet. Bitte versuche es in ein paar Minuten "
        "erneut oder wähle ein anderes Modell.",
    ),
    429: (
        "rate_limited",
        "Das Anfragelimit für Gemini ist erreicht. Bitte warte einen Moment "
        "und versuche es dann erneut.",
    ),
}


class GeminiResponsesProcessor(StreamingProcessorBase, MCPCapabilities, GeminiMCPMixin):
    """Gemini processor using the Interactions API with client-side MCP tools."""

    # Flip to True if a live check shows ``environment`` needs ``store=True``.
    store_for_skills: bool = False

    def __init__(
        self,
        models: dict[str, AIModel],
        api_key: str | None = None,
        oauth_redirect_uri: str = default_oauth_redirect_uri,
    ) -> None:
        StreamingProcessorBase.__init__(self, models, "gemini_responses")
        MCPCapabilities.__init__(self, oauth_redirect_uri, "gemini_responses")
        self.client: genai.Client | None = None
        self._system_prompt_builder = SystemPromptBuilder()
        self._file_validator = FileValidationService()

        if api_key:
            try:
                self.client = genai.Client(api_key=api_key, http_options=HTTP_OPTIONS)
            except Exception as e:
                logger.error("Failed to initialize Gemini client: %s", e)
        else:
            logger.warning("Gemini API key not found. Processor disabled.")

        logger.debug("Using redirect URI for MCP OAuth: %s", oauth_redirect_uri)

    def _get_event_handlers(self) -> dict[str, Any]:
        """Get event handlers (empty for Gemini - uses the interaction mapper)."""
        return {}

    def _require_client(self) -> genai.Client:
        if not self.client:
            raise ValueError("Gemini Client not initialized.")
        return self.client

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    async def process(
        self,
        messages: list[Message],
        model_id: str,
        files: list[str] | None = None,
        mcp_servers: list[MCPServer] | None = None,
        payload: dict[str, Any] | None = None,
        user_id: int | None = None,
        cancellation_token: asyncio.Event | None = None,
    ) -> AsyncGenerator[Chunk, None]:
        """Process messages using the Gemini Interactions API."""
        if not self.client:
            raise ValueError("Gemini Client not initialized.")

        if model_id not in self.models:
            msg = f"Model {model_id} not supported by Gemini processor"
            raise ValueError(msg)

        model = self.models[model_id]
        payload = payload or {}
        self.current_user_id = user_id
        self.clear_pending_auth_servers()
        self._reset_statistics(model.model)

        try:
            mcp_sessions: list[Any] = []
            mcp_prompt = ""
            if mcp_servers:
                mcp_sessions, auth_required = await self._create_mcp_sessions(
                    mcp_servers, user_id
                )
                for server in auth_required:
                    self.add_pending_auth_server(server)
                mcp_prompt = self._build_mcp_prompt(mcp_servers)
                logger.info("Connected to %d MCP servers", len(mcp_sessions))

            conversation = build_conversation(messages)
            system_instruction = build_system_instruction(
                await self._system_prompt_builder.build(mcp_prompt),
                conversation.system_messages,
            )

            async for chunk in self._prepare_attachments(
                model, files, conversation.steps
            ):
                yield chunk

            skills = await self._resolve_skills(model, payload)
            try:
                skills_env = build_skills_environment(skills) if skills else None
            except SkillsTooLargeError as e:
                yield self.chunk_factory.error(str(e), error_type="skills_too_large")
                return
            if skills_env:
                system_instruction = build_system_instruction(
                    system_instruction, [skills_env.prompt]
                )

            request = self._base_request(model, payload, system_instruction, skills_env)

            async for chunk in self._run_with_tools(
                request,
                conversation.steps,
                mcp_sessions,
                bool(model.stream),
                cancellation_token,
            ):
                yield chunk

            stats = self._get_statistics()
            logger.debug("Completion statistics: %s", stats)
            yield self.chunk_factory.completion(
                status="response_complete", statistics=stats
            )

            async for auth_chunk in self.yield_pending_auth_chunks():
                yield auth_chunk

        except Exception as e:
            status_error = _STATUS_ERRORS.get(getattr(e, "status_code", None))
            if status_error:
                error_type, message = status_error
                logger.warning("Gemini request failed: %s", e)
                yield self.chunk_factory.error(message, error_type=error_type)
            else:
                logger.exception("Error in Gemini processor: %s", str(e))
                yield self.chunk_factory.error(f"Error: {e!s}")

    # ------------------------------------------------------------------
    # Request construction
    # ------------------------------------------------------------------

    async def _prepare_attachments(
        self,
        model: AIModel,
        files: list[str] | None,
        steps: list[dict[str, Any]],
    ) -> AsyncGenerator[Chunk, None]:
        """Attach files to the last user step; report unreadable ones."""
        if not (files and model.supports_attachments):
            return
        result = build_attachment_blocks(files, self._file_validator)
        prepend_to_last_user_step(steps, result.blocks)
        for name in result.unsupported:
            yield self.chunk_factory.error(
                f"Die Datei '{name}' wird von Gemini nicht unterstützt "
                "(Word, Excel und PowerPoint werden nicht gelesen).",
                error_type="unsupported_attachment",
            )

    async def _resolve_skills(
        self, model: AIModel, payload: dict[str, Any]
    ) -> list[Skill]:
        """Load the selected, active Gemini skills including their bundles."""
        keys = payload.get("skill_openai_ids") or []
        if not (model.supports_skills and keys):
            return []
        async with get_asyncdb_session() as session:
            skills = await skill_repo.find_active_with_bundle(session, keys, "gemini")
            session.expunge_all()
        return skills

    def _base_request(
        self,
        model: AIModel,
        payload: dict[str, Any],
        system_instruction: str,
        skills_env: SkillsEnvironment | None,
    ) -> dict[str, Any]:
        """Arguments that are resent on every ``interactions.create`` call."""
        request: dict[str, Any] = {
            "model": model.model,
            "generation_config": self._create_generation_config(model, payload),
            "store": bool(skills_env and self.store_for_skills),
        }
        if system_instruction:
            request["system_instruction"] = system_instruction

        tools: list[dict[str, Any]] = []
        if model.supports_search and payload.get("web_search_enabled"):
            tools.extend([{"type": "google_search"}, {"type": "url_context"}])
        if skills_env:
            tools.append(skills_env.tool)
            request["environment"] = skills_env.environment
            if request["store"]:
                logger.info("Using store=True for a request with skills")
        request["tools"] = tools
        return request

    def _create_generation_config(
        self, model: AIModel, payload: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Create the Interactions ``generation_config`` from model and payload."""
        payload = payload or {}
        thinking_level = payload.get(
            "thinking_level",
            "medium" if "flash" in model.model.lower() else "high",
        )
        config: dict[str, Any] = {
            "temperature": model.temperature,
            "thinking_level": thinking_level,
            "thinking_summaries": "auto",
        }
        for key, value in payload.items():
            if key in INTERNAL_PAYLOAD_KEYS:
                continue
            if key in GENERATION_CONFIG_FIELDS:
                config[key] = value
            else:
                logger.debug("Dropping unknown payload key: %s", key)
        return config

    # ------------------------------------------------------------------
    # Model calls and tool loop
    # ------------------------------------------------------------------

    async def _run_with_tools(
        self,
        request: dict[str, Any],
        steps: list[dict[str, Any]],
        mcp_sessions: list[Any],
        stream: bool,
        cancellation_token: asyncio.Event | None,
    ) -> AsyncGenerator[Chunk, None]:
        """Run the request, connecting MCP servers when there are any."""
        if not mcp_sessions:
            async for chunk in self._tool_loop(
                request, steps, [], stream, cancellation_token
            ):
                yield chunk
            return

        async with self._mcp_context_manager(mcp_sessions) as tool_contexts:
            functions = self._function_tools(tool_contexts)
            if functions:
                request["tools"] = [*request["tools"], *functions]
                logger.info("Configured %d tools for Gemini from MCP", len(functions))
            async for chunk in self._tool_loop(
                request, steps, tool_contexts, stream, cancellation_token
            ):
                yield chunk

    def _function_tools(
        self, tool_contexts: list[MCPToolContext]
    ) -> list[dict[str, Any]]:
        functions: list[dict[str, Any]] = []
        for ctx in tool_contexts:
            for tool_name, tool_def in ctx.tools.items():
                function = self._mcp_tool_to_gemini_function(
                    f"{ctx.server_name}__{tool_name}",
                    tool_def,
                    original_name=tool_name,
                )
                if function:
                    functions.append(function)
        return functions

    def _new_mapper(self) -> InteractionMapper:
        return InteractionMapper(
            self.chunk_factory,
            on_usage=self._on_usage,
            on_web_search=lambda name: self._update_statistics(tool_use=(name, None)),
        )

    def _on_usage(self, input_tokens: int | None, output_tokens: int | None) -> None:
        """Accumulate token usage across the rounds of one request."""
        stats = self._get_statistics()
        if not stats:
            return
        self._update_statistics(
            input_tokens=(stats.input_tokens or 0) + (input_tokens or 0),
            output_tokens=(stats.output_tokens or 0) + (output_tokens or 0),
        )

    async def _tool_loop(
        self,
        request: dict[str, Any],
        steps: list[dict[str, Any]],
        tool_contexts: list[MCPToolContext],
        stream: bool,
        cancellation_token: asyncio.Event | None,
    ) -> AsyncGenerator[Chunk, None]:
        """Call the model until it stops asking for function calls."""
        input_steps = list(steps)
        for _round in range(MAX_TOOL_ROUNDS):
            if self._cancelled(cancellation_token):
                return

            mapper = self._new_mapper()
            async for chunk in self._call_model(
                request, input_steps, stream, mapper, cancellation_token
            ):
                yield chunk
            if self._cancelled(cancellation_token) or mapper.error:
                return
            if mapper.status == "failed":
                yield self.chunk_factory.error(
                    "Die Anfrage an Gemini ist fehlgeschlagen.",
                    error_type="interaction_failed",
                )
                return
            if not mapper.requires_action:
                return

            input_steps.extend(mapper.model_steps)
            for call in mapper.function_calls:
                async for chunk in self._execute_call(call, tool_contexts, input_steps):
                    yield chunk

        logger.warning("Max tool rounds (%d) exceeded", MAX_TOOL_ROUNDS)

    async def _call_model(
        self,
        request: dict[str, Any],
        input_steps: list[dict[str, Any]],
        stream: bool,
        mapper: InteractionMapper,
        cancellation_token: asyncio.Event | None,
    ) -> AsyncGenerator[Chunk, None]:
        """One ``interactions.create`` call mapped to chunks."""
        client = self._require_client()
        kwargs = {**request, "input": drop_empty_text(input_steps)}
        if not kwargs.get("tools"):
            kwargs.pop("tools", None)

        if not stream:
            interaction = await client.aio.interactions.create(**kwargs, stream=False)
            for chunk in mapper.handle_interaction(interaction):
                yield chunk
            return

        events = await client.aio.interactions.create(**kwargs, stream=True)
        async for event in events:
            if self._cancelled(cancellation_token):
                return
            for chunk in mapper.handle_event(event):
                yield chunk

    async def _execute_call(
        self,
        call: FunctionCall,
        tool_contexts: list[MCPToolContext],
        input_steps: list[dict[str, Any]],
    ) -> AsyncGenerator[Chunk, None]:
        """Run one MCP function call and append its ``function_result`` step."""
        server_name, tool_name = self._parse_unique_tool_name(call.name)
        tool_call_id = f"mcp_{uuid.uuid4().hex[:32]}"

        yield self.chunk_factory.tool_call(
            f"Benutze Werkzeug: {server_name}.{tool_name}",
            tool_name=tool_name,
            tool_id=tool_call_id,
            server_label=server_name,
            status="starting",
        )

        result = await self._execute_mcp_tool(call.name, call.arguments, tool_contexts)
        is_error = result.startswith(_ERROR_PREFIXES) and (
            result.startswith("Error executing tool") or "not found on server" in result
        )

        yield self.chunk_factory.tool_result(
            result[:TOOL_RESULT_PREVIEW_LENGTH],
            tool_id=tool_call_id,
            status="completed",
            is_error=is_error,
        )
        input_steps.append(
            {
                "type": "function_result",
                "call_id": call.id,
                "name": call.name,
                "result": result,
                "is_error": is_error,
            }
        )
        logger.debug("Tool %s executed, result length: %d", call.name, len(result))

    @staticmethod
    def _cancelled(cancellation_token: asyncio.Event | None) -> bool:
        if cancellation_token and cancellation_token.is_set():
            logger.info("Processing cancelled by user")
            return True
        return False
