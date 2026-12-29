from dataclasses import dataclass
from logging import getLogger

import discord
from discord import app_commands
from discord.ext import commands

from src.data.models import Coins
from src.data.repository.coin_repository import CoinRepository
from src.security import Role, audit_interaction, require_any_role

log = getLogger(__name__)


class AddCoin(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="addcoin", description="Add coins to a user")
    @app_commands.describe(target="Select the user you want to add coins to")
    @require_any_role(Role.JO)
    @audit_interaction
    async def addcoin(self, interaction: discord.Interaction, target: discord.Member):
        # If target is None, set target to the author of the interaction
        if target is None:
            target = interaction.user

        # Get the coin type from the interaction
        if any(role.name in ["Senior Officer"] for role in interaction.user.roles):
            coin_type = "Commanders Challenge Coin"
        else:
            coin_type = "Regular Challenge Coin"

        await award_coin(interaction, target, interaction.user, coin_type)


@dataclass(frozen=True)
class Award:
    target: discord.Member
    issuer: discord.Member
    coin_type: str
    name: str

    def issue(self, moderator_id: int, *, confirmed: bool = False) -> Coins | None:
        with CoinRepository() as repo:
            return repo.save_coin(
                target_id=self.target.id,
                coin_type=self.coin_type,
                moderator_id=moderator_id,
                issuer_id=self.issuer.id,
                old_name=self.name,
                confirmed=confirmed,
            )

    def result(self, previous: Coins | None) -> str:
        if previous is None:
            return f"Added {self.coin_type} to {self.target.display_name}"
        return (
            f"{self.target.display_name} already has a {self.coin_type} "
            f"from {self.issuer.display_name}"
        )


SAVE_ERROR = "An error occurred while adding the coin. Please try again later."


class AdditionalCoinView(discord.ui.View):
    def __init__(self, original: discord.Interaction, award: Award):
        super().__init__(timeout=60)
        self.original = original
        self.award = award

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.original.user.id or self.is_finished():
            await interaction.response.send_message(
                "This prompt is unavailable to you.", ephemeral=True
            )
            return False
        return True

    async def on_timeout(self):
        self.stop()
        try:
            await self.original.edit_original_response(
                content="Coin confirmation expired. No coin was added.", view=None
            )
        except discord.HTTPException:
            log.info("Could not update expired coin prompt")

    @discord.ui.button(label="Issue Additional Coin", style=discord.ButtonStyle.primary)
    @audit_interaction
    async def confirm(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.is_finished():
            return
        self.stop()
        await interaction.response.defer()
        try:
            previous = self.award.issue(interaction.user.id, confirmed=True)
            message = self.award.result(previous)
        except Exception:
            log.exception("Failed to issue additional coin")
            message = SAVE_ERROR
        await interaction.edit_original_response(content=message, view=None)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction: discord.Interaction, button: discord.ui.Button):
        if self.is_finished():
            return
        self.stop()
        await interaction.response.edit_message(content="Coin cancelled.", view=None)


async def award_coin(
    interaction: discord.Interaction,
    target: discord.Member,
    issuer: discord.Member,
    coin_type: str,
) -> None:
    award = Award(target, issuer, coin_type, issuer.display_name.split()[-1])
    try:
        previous = award.issue(interaction.user.id)
    except Exception:
        log.exception("Failed to save coin transaction")
        await interaction.response.send_message(SAVE_ERROR, ephemeral=True)
        return

    if previous is None:
        await interaction.response.send_message(award.result(None), ephemeral=True)
        return
    if previous.issuer_id is None:
        reason = "The original issuer is unverified."
    elif (previous.old_name or "").casefold() != award.name.casefold():
        reason = "The issuer’s name has changed."
    else:
        await interaction.response.send_message(award.result(previous), ephemeral=True)
        return

    escape = discord.utils.escape_markdown
    await interaction.response.send_message(
        f"{escape(target.display_name)} already has a {coin_type} "
        f"issued under **{escape(previous.old_name or 'Unknown')}**. {reason}\n"
        f"Issue an additional coin under **{escape(award.name)}**?",
        view=AdditionalCoinView(interaction, award),
        ephemeral=True,
    )


async def setup(bot: commands.Bot):
    await bot.add_cog(AddCoin(bot))
