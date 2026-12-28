import discord
from discord import app_commands
from discord.ext import commands

from src.cogs.commands.JO.addcoin import award_coin
from src.security import Role, require_any_role


class AddAnyCoin(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    @app_commands.command(name="addanycoin", description="Add coins to a user")
    @app_commands.describe(
        target="Select the user receiving the coin",
        issuer="Select the officer whose coin you are awarding",
    )
    @app_commands.choices(
        coin_type=[
            app_commands.Choice(
                name="Regular Challenge Coin", value="Regular Challenge Coin"
            ),
            app_commands.Choice(
                name="Commanders Challenge Coin", value="Commanders Challenge Coin"
            ),
        ]
    )
    @require_any_role(Role.BOA, Role.NSC_ADMINISTRATOR)
    async def addanycoin(
        self,
        interaction: discord.Interaction,
        target: discord.Member,
        issuer: discord.Member,
        coin_type: str,
    ):
        await award_coin(interaction, target, issuer, coin_type)


async def setup(bot: commands.Bot):
    await bot.add_cog(AddAnyCoin(bot))
