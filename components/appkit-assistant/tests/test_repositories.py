"""Tests for core repository classes."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession


class TestMCPServerRepository:
    """Test suite for MCPServerRepository."""

    @pytest.mark.asyncio
    async def test_find_all_ordered_by_name(
        self, async_session: AsyncSession, mcp_server_factory, mcp_server_repo
    ) -> None:
        """find_all_ordered_by_name returns all servers sorted by name."""
        server_b = await mcp_server_factory(name="B Server")
        server_a = await mcp_server_factory(name="A Server")
        server_c = await mcp_server_factory(name="C Server")

        results = await mcp_server_repo.find_all_ordered_by_name(async_session)

        assert len(results) == 3
        assert results[0].id == server_a.id
        assert results[1].id == server_b.id
        assert results[2].id == server_c.id

    @pytest.mark.asyncio
    async def test_find_all_ordered_by_name_includes_inactive(
        self, async_session: AsyncSession, mcp_server_factory, mcp_server_repo
    ) -> None:
        """find_all_ordered_by_name includes inactive servers."""
        active = await mcp_server_factory(active=True)
        inactive = await mcp_server_factory(active=False)

        results = await mcp_server_repo.find_all_ordered_by_name(async_session)

        assert len(results) == 2
        server_ids = {s.id for s in results}
        assert active.id in server_ids
        assert inactive.id in server_ids

    @pytest.mark.asyncio
    async def test_find_all_active_ordered_by_name(
        self, async_session: AsyncSession, mcp_server_factory, mcp_server_repo
    ) -> None:
        """find_all_active_ordered_by_name returns only active servers."""
        active1 = await mcp_server_factory(name="Active 1", active=True)
        active2 = await mcp_server_factory(name="Active 2", active=True)
        inactive = await mcp_server_factory(name="Inactive", active=False)

        results = await mcp_server_repo.find_all_active_ordered_by_name(async_session)

        assert len(results) == 2
        server_ids = {s.id for s in results}
        assert active1.id in server_ids
        assert active2.id in server_ids
        assert inactive.id not in server_ids

    @pytest.mark.asyncio
    async def test_find_all_active_ordered_alphabetically(
        self, async_session: AsyncSession, mcp_server_factory, mcp_server_repo
    ) -> None:
        """find_all_active_ordered_by_name sorts alphabetically."""
        server_z = await mcp_server_factory(name="Z Server", active=True)
        server_a = await mcp_server_factory(name="A Server", active=True)

        results = await mcp_server_repo.find_all_active_ordered_by_name(async_session)

        assert results[0].id == server_a.id
        assert results[1].id == server_z.id


class TestSystemPromptRepository:
    """Test suite for SystemPromptRepository."""

    @pytest.mark.asyncio
    async def test_find_all_ordered_by_version_desc(
        self, async_session: AsyncSession, system_prompt_factory, system_prompt_repo
    ) -> None:
        """find_all_ordered_by_version_desc returns prompts newest first."""
        v1 = await system_prompt_factory(version=1)
        v3 = await system_prompt_factory(version=3)
        v2 = await system_prompt_factory(version=2)

        results = await system_prompt_repo.find_all_ordered_by_version_desc(
            async_session
        )

        assert len(results) == 3
        assert results[0].id == v3.id  # Version 3 first
        assert results[1].id == v2.id
        assert results[2].id == v1.id

    @pytest.mark.asyncio
    async def test_find_latest(
        self, async_session: AsyncSession, system_prompt_factory, system_prompt_repo
    ) -> None:
        """find_latest returns highest version number."""
        await system_prompt_factory(version=1)
        await system_prompt_factory(version=2)
        v3 = await system_prompt_factory(version=3)

        result = await system_prompt_repo.find_latest(async_session)

        assert result is not None
        assert result.id == v3.id
        assert result.version == 3

    @pytest.mark.asyncio
    async def test_find_latest_no_prompts(
        self, async_session: AsyncSession, system_prompt_repo
    ) -> None:
        """find_latest returns None when no prompts exist."""
        result = await system_prompt_repo.find_latest(async_session)

        assert result is None

    @pytest.mark.asyncio
    async def test_create_next_version_first_version(
        self, async_session: AsyncSession, system_prompt_repo
    ) -> None:
        """create_next_version creates version 1 when no prompts exist."""
        prompt = await system_prompt_repo.create_next_version(
            async_session, prompt="First version", user_id=1
        )

        assert prompt.version == 1
        assert prompt.prompt == "First version"
        assert prompt.name == "Version 1"

    @pytest.mark.asyncio
    async def test_create_next_version_increments(
        self, async_session: AsyncSession, system_prompt_factory, system_prompt_repo
    ) -> None:
        """create_next_version increments version number."""
        await system_prompt_factory(version=1)
        await system_prompt_factory(version=2)

        new_prompt = await system_prompt_repo.create_next_version(
            async_session, prompt="Third version", user_id=1
        )

        assert new_prompt.version == 3
        assert new_prompt.name == "Version 3"
        assert new_prompt.prompt == "Third version"
