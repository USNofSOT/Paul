import asyncio
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

from src.cogs.commands.SNCO.addinfo import AddInfo, timezone_autocomplete
from src.security import Role
from src.security.decorators import InsufficientLevelError


@pytest.fixture
def command(mocker):
    interaction = MagicMock(spec=discord.Interaction)
    interaction.user.id = 42
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    repo = mocker.patch("src.cogs.commands.SNCO.addinfo.SailorRepository")
    audit = mocker.patch("src.security.decorators.SecurityInteractionRepository")
    roles = mocker.patch(
        "src.security.decorators.resolve_effective_roles", return_value={Role.SNCO}
    )
    cog = AddInfo(MagicMock())

    def invoke(**kwargs):
        asyncio.run(cog.addinfo.callback(cog, interaction, **kwargs))

    return invoke, interaction, repo, audit, roles


@pytest.mark.parametrize("value", ["CST", "Mountian", "UTC+99:99 (ABC)", ""])
def test_invalid_input_never_opens_sailor_repository(command, value):
    invoke, interaction, repo, _, _ = command
    invoke(timezone=value, gamertag="Should not save")
    repo.assert_not_called()
    interaction.response.defer.assert_awaited_once_with(ephemeral=True)
    embed = interaction.followup.send.await_args.kwargs["embed"]
    assert "timezone" in embed.title


def test_select_china_for_another_member(command):
    invoke, interaction, repo, audit, roles = command
    roles.return_value = {Role.NRC}
    session = repo.return_value.__enter__.return_value.session
    session.get.return_value = None
    choices = asyncio.run(timezone_autocomplete(interaction, "cst"))
    assert "Central Standard Time" in choices[0].name
    assert "China Standard Time" in choices[1].name
    invoke(target=MagicMock(id=99), timezone=choices[1].value, gamertag="Sailor")
    sailor = session.add.call_args.args[0]
    assert sailor.discord_id == 99
    assert sailor.timezone == "UTC+08:00 (CST)"
    assert sailor.gamertag == "Sailor"
    session.commit.assert_called_once()
    audit.return_value.__enter__.return_value.log_interaction.assert_called_once()


def test_gamertag_only_keeps_existing_timezone(command):
    invoke, _, repo, _, _ = command
    session = repo.return_value.__enter__.return_value.session
    sailor = session.get.return_value
    sailor.timezone = "UTC+11:00 (VLAT)"
    invoke(gamertag="Captain")
    assert session.get.call_args.args[1] == 42
    assert sailor.gamertag == "Captain"
    assert sailor.timezone == "UTC+11:00 (VLAT)"
    session.commit.assert_called_once()


def test_no_fields(command):
    invoke, interaction, repo, _, _ = command
    invoke()
    repo.assert_not_called()
    interaction.followup.send.assert_awaited_once_with(
        "You didn't add any information."
    )


def test_role_required(command):
    invoke, _, repo, _, roles = command
    roles.return_value = set()
    with pytest.raises(InsufficientLevelError):
        invoke(timezone="UTC-07:00 (MST)")
    repo.assert_not_called()
