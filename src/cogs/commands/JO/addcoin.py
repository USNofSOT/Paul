from logging import getLogger

import discord
from discord import app_commands
from discord.ext import commands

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


async def award_coin(
    interaction: discord.Interaction,
    target: discord.Member,
    issuer: discord.Member,
    coin_type: str,
) -> None:
    try:
        with CoinRepository() as repo:
            coin = repo.save_coin(
                target_id=target.id,
                coin_type=coin_type,
                moderator_id=interaction.user.id,
                issuer_id=issuer.id,
                old_name=issuer.display_name.split()[-1],
            )
    except Exception:
        log.exception("Failed to save coin transaction")
        message = "An error occurred while adding the coin. Please try again later."
    else:
        if coin is None:
            message = (
                f"{target.display_name} already has a {coin_type} "
                f"from {issuer.display_name}"
            )
        else:
            message = f"Added {coin_type} to {target.display_name}"
    await interaction.response.send_message(message, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(AddCoin(bot))
