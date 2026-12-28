import logging

import discord
from discord import app_commands
from discord.ext import commands
from sqlalchemy.orm import Session

from src.data import Sailor
from src.data.repository.sailor_repository import SailorRepository
from src.security import Role, audit_interaction, require_any_role
from src.utils.embeds import default_embed, error_embed
from src.utils.timezone_utils import TIMEZONE_VALUES, search_timezones

log = logging.getLogger(__name__)


async def timezone_autocomplete(
    interaction: discord.Interaction, current: str
) -> list[app_commands.Choice[str]]:
    return [
        app_commands.Choice(name=zone.label, value=zone.value)
        for zone in search_timezones(current)
    ]


class AddInfo(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    def get_sailor_attached(self, session: Session, sailor_or_id):
        """Look up a session-bound Sailor by sailor or Discord ID."""
        sailor_id = getattr(sailor_or_id, "discord_id", sailor_or_id)
        return session.get(Sailor, sailor_id)

    @app_commands.command(
        name="addinfo",
        description="Add Gamertag or Timezone to yourself or another user",
    )
    @app_commands.describe(target="Select the user to add information to")
    @app_commands.describe(gamertag="Enter the user's in-game username")
    @require_any_role(Role.SNCO, Role.NRC)
    @audit_interaction
    @app_commands.autocomplete(timezone=timezone_autocomplete)
    @app_commands.describe(
        timezone="Search by name, abbreviation or UTC offset (fixed, no automatic DST)"
    )
    async def addinfo(
        self,
        interaction: discord.Interaction,
        target: discord.Member = None,
        gamertag: str = None,
        timezone: str = None,
    ):
        await interaction.response.defer(ephemeral=True)

        # Quick exit if no gamertag or timezone is provided
        if gamertag is None and timezone is None:
            await interaction.followup.send("You didn't add any information.")
            return

        if timezone is not None and timezone not in TIMEZONE_VALUES:
            await interaction.followup.send(
                embed=error_embed(
                    title="Couldn't find that timezone",
                    description=(
                        "Select a suggestion by name, abbreviation, or UTC offset."
                    ),
                )
            )
            return

        # Set the target to the user if not provided
        if target is None:
            target = interaction.user

        try:
            with SailorRepository() as repo:
                # Use the repository's session
                session = repo.session
                sailor = self.get_sailor_attached(session, target.id)

                if not sailor:
                    # Create a new sailor if one doesn't exist
                    sailor = Sailor(discord_id=target.id)
                    session.add(sailor)

                if gamertag:
                    sailor.gamertag = gamertag
                if timezone:
                    sailor.timezone = timezone

                session.commit()

                # Capture values while session is active
                current_gamertag = sailor.gamertag
                current_timezone = sailor.timezone

            sailor_embed = default_embed(
                title="Information Added",
                description=f"Displaying current information for {target.mention}",
            )
            sailor_embed.add_field(
                name="Gamertag",
                value=current_gamertag if current_gamertag else "Not Set",
            )
            sailor_embed.add_field(
                name="Timezone",
                value=current_timezone if current_timezone else "Not Set",
            )
            await interaction.followup.send(embed=sailor_embed)

        except Exception as e:
            log.error(f"Error in addinfo command: {e}", exc_info=True)
            await interaction.followup.send(
                embed=error_embed(
                    "Failed to add information. Please try again.", exception=e
                )
            )


async def setup(bot: commands.Bot):
    await bot.add_cog(AddInfo(bot))
