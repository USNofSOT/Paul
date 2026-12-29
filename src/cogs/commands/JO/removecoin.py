import json
from logging import getLogger

import discord
from discord import app_commands
from discord.ext import commands

from src.data.repository.coin_repository import CoinRepository
from src.data.repository.coin_repository import Coins
from src.security import require_any_role, audit_interaction, Role
from src.security.repository import SecurityInteractionRepository

log = getLogger(__name__)

class ConfirmationViewRemCoin(discord.ui.View):
    def __init__(self, issuer: discord.Member, target: discord.Member, coin_type: str, found_coin: Coins):
        super().__init__(timeout=60)
        self.issuer = issuer
        self.target = target
        self.coin_type = coin_type
        self.found_coin = found_coin

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    @audit_interaction
    async def confirm_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        coin_repo = CoinRepository()
        try:
            coin_repo.remove_coin(self.found_coin)
            await interaction.response.send_message(
                f"Removed {self.coin_type} from {self.target.display_name or self.target.name}",
                ephemeral=True)
        except Exception as e:
            await interaction.response.send_message("An error occurred while removing the coin. Please try again later.",
                                                    ephemeral=True)
            log.error(f"Failed to remove coin transaction: {e}")
            return
        finally:
            coin_repo.close_session()
        self.stop()

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message("Action cancelled.", ephemeral=True)
        self.stop()


def _coin_date(coin: Coins) -> str:
    return coin.coin_time.strftime("%Y-%m-%d") if coin.coin_time else "Unknown date"


class RemoveAnyCoinView(discord.ui.View):
    def __init__(self, original: discord.Interaction, target: discord.Member):
        super().__init__(timeout=60)
        self.original = original
        self.target = target

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.original.user.id:
            await interaction.response.send_message(
                "Only the person who started this command can use it.", ephemeral=True
            )
            return False
        if interaction.is_expired():
            return False
        if self.is_finished():
            await interaction.response.send_message(
                "This prompt is no longer active.", ephemeral=True
            )
            return False
        return True

    async def on_timeout(self):
        self.stop()
        try:
            await self.original.edit_original_response(
                content=f"Coin removal expired. Run /{self.original.command.name} again.", view=None
            )
        except discord.HTTPException:
            log.info("Could not update expired coin removal for %s", self.target.id)


class CoinSelectionView(RemoveAnyCoinView):
    PAGE_SIZE = 25

    def __init__(
        self,
        original: discord.Interaction,
        target: discord.Member,
        coins: list[Coins],
        page: int = 0,
    ):
        super().__init__(original, target)
        self.coins = coins
        self.page = page
        name = discord.utils.escape_markdown(target.display_name)
        self.prompt = f"Choose a coin to remove from {name}."
        self.pages = (len(coins) + self.PAGE_SIZE - 1) // self.PAGE_SIZE
        if self.pages == 1:
            self.remove_item(self.previous_page)
            self.remove_item(self.next_page)
        self.update_options()

    def update_options(self):
        start = self.page * self.PAGE_SIZE
        self.page_coins = {
            str(coin.coin_id): coin
            for coin in self.coins[start : start + self.PAGE_SIZE]
        }
        self.select_coin.placeholder = (
            "Select a coin"
            if self.pages == 1
            else f"Select a coin (page {self.page + 1}/{self.pages})"
        )
        self.select_coin.options = [
            discord.SelectOption(
                label=(coin.old_name or "Unknown issuer")[:100],
                description=(
                    f"{_coin_date(coin)} · {coin.coin_type or 'Unknown type'}"
                )[:100],
                value=key,
            )
            for key, coin in self.page_coins.items()
        ]
        self.previous_page.disabled = self.page == 0
        self.next_page.disabled = self.page == self.pages - 1

    @discord.ui.button(label="Previous", row=1)
    async def previous_page(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.page = max(0, self.page - 1)
        self.update_options()
        await interaction.response.edit_message(view=self)

    @discord.ui.button(label="Next", row=1)
    async def next_page(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.page = min(self.pages - 1, self.page + 1)
        self.update_options()
        await interaction.response.edit_message(view=self)

    @discord.ui.select(row=0)
    async def select_coin(
        self, interaction: discord.Interaction, select: discord.ui.Select
    ):
        coin = self.page_coins.get(select.values[0])
        if coin is None:
            await interaction.response.send_message(
                "That selection is no longer available. Select a coin again.",
                ephemeral=True,
            )
            return

        self.stop()
        view = ConfirmAnyCoinView(self, coin)
        await interaction.response.edit_message(
            content=f"Remove this coin from {view.sailor}?\n{view.details}", view=view
        )


class ConfirmAnyCoinView(RemoveAnyCoinView):
    def __init__(self, selection: CoinSelectionView, coin: Coins):
        super().__init__(selection.original, selection.target)
        self.coins = selection.coins
        self.page = selection.page
        self.coin_id = coin.coin_id
        self.audit_args = json.dumps(
            {
                "target_id": self.target.id,
                "coin_id": coin.coin_id,
                "old_name": coin.old_name,
                "coin_type": coin.coin_type,
                "coin_time": coin.coin_time.isoformat() if coin.coin_time else None,
            }
        )
        self.sailor = discord.utils.escape_markdown(self.target.display_name)
        self.details = (
            f"{discord.utils.escape_markdown(coin.old_name or 'Unknown issuer')} · "
            f"{discord.utils.escape_markdown(coin.coin_type or 'Unknown type')} · "
            f"{_coin_date(coin)}"
        )

    def _audit_removal(self, user_id: int, removed: bool, details: str):
        try:
            with SecurityInteractionRepository() as audit:
                audit.log_interaction(
                    discord_id=user_id,
                    command_name=self.original.command.name,
                    event_type="SUCCESS" if removed else "FAILURE",
                    details=details,
                    args=self.audit_args,
                )
        except Exception:
            log.exception(
                "Could not audit removal of coin %s by %s", self.coin_id, user_id
            )

    @discord.ui.button(label="Confirm", style=discord.ButtonStyle.danger)
    async def confirm_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        # Claim the prompt before yielding so queued clicks cannot submit it twice.
        self.stop()
        await interaction.response.defer()
        try:
            with CoinRepository() as repo:
                removed = repo.remove_coin_by_id(self.coin_id, self.target.id)
        except Exception:
            self._audit_removal(
                interaction.user.id, False, "Database error during removal"
            )
            raise

        # Record the database outcome before attempting to update Discord.
        self._audit_removal(
            interaction.user.id,
            removed,
            "Coin removed" if removed else "Coin missing or no longer held by target",
        )
        if removed:
            content = f"Removed the coin from {self.sailor}.\n{self.details}"
        else:
            log.info(
                "Coin %s no longer held by sailor %s", self.coin_id, self.target.id
            )
            content = "This sailor no longer has that coin. Nothing was removed."
        await interaction.edit_original_response(content=content, view=None)

    async def on_error(self, interaction, error, item):
        log.error("Failed to confirm coin removal for %s", self.coin_id, exc_info=error)
        if interaction.response.is_done() and not interaction.is_expired():
            await interaction.edit_original_response(
                content="Could not confirm removal. Please check the sailor's coins.",
                view=None,
            )

    @discord.ui.button(label="Back", style=discord.ButtonStyle.secondary)
    async def back_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.stop()
        view = CoinSelectionView(self.original, self.target, self.coins, self.page)
        await interaction.response.edit_message(content=view.prompt, view=view)

    @discord.ui.button(label="Cancel", style=discord.ButtonStyle.secondary)
    async def cancel_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        self.stop()
        await interaction.response.edit_message(
            content="Coin removal cancelled.", view=None
        )


class RemoveCoin(commands.Cog):
    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot



    @app_commands.command(name="removecoin", description="Remove coin from a user")
    @app_commands.describe(target="Select the user you want to remove coins from")
    @app_commands.choices(coin_type=[
        discord.app_commands.Choice(name="Regular Challenge Coin", value="Regular Challenge Coin"),
        discord.app_commands.Choice(name="Commanders Challenge Coin", value="Commanders Challenge Coin")
    ])
    @require_any_role(Role.JO)
    async def removecoin(self, interaction: discord.Interaction, target: discord.Member = None, coin_type: str = None):
        # Set the target to the user running the command if not provided
        if target is None:
            target = interaction.user

        coin_repo = CoinRepository()

        try:
            filters = {"target_id": target.id, "issuer_id": interaction.user.id}
            if coin_type:
                filters["coin_type"] = coin_type
            coins = coin_repo.find(filters=filters)
            if not coins:
                log.info(
                    f"Attempted to remove non-existent coin from {target.display_name or target.name} by {interaction.user.display_name or interaction.user.name}"
                )
                await interaction.response.send_message(
                    f"{target.display_name or target.name} does not have a coin from {interaction.user.display_name or interaction.user.name}",
                    ephemeral=True)
                return

            if len(coins) > 1:
                coins.sort(key=lambda coin: coin.coin_id, reverse=True)
                view = CoinSelectionView(interaction, target, coins)
                await interaction.response.send_message(
                    view.prompt, view=view, ephemeral=True
                )
                return

            coin = coins[0]
            view = ConfirmationViewRemCoin(interaction.user, target, coin.coin_type, coin)
            await interaction.response.send_message(
                f"Remove {coin.coin_type} issued under "
                f"{discord.utils.escape_markdown(coin.old_name)} from {target.display_name}?",
                view=view,
                ephemeral=True,
            )

        except Exception as e:
            await interaction.response.send_message("An error occurred while removing the coin. Please try again later.", ephemeral=True)
            log.error(f"Failed to remove coin transaction: {e}")
            return
        finally:
            coin_repo.close_session()

    @app_commands.command(
        name="removeanycoin", description="Select a coin to remove from a sailor"
    )
    @app_commands.describe(target="Select the sailor whose coin you want to remove")
    @require_any_role(Role.BOA, Role.NSC_ADMINISTRATOR)
    async def removeanycoin(
        self, interaction: discord.Interaction, target: discord.Member
    ):
        await interaction.response.defer(ephemeral=True)
        try:
            with CoinRepository() as repo:
                coins = repo.find(filters={"target_id": target.id})
        except Exception:
            log.exception("Failed to retrieve coins for sailor %s", target.id)
            await interaction.edit_original_response(
                content="Could not load this sailor's coins. Please try again later."
            )
            return

        if not coins:
            name = discord.utils.escape_markdown(target.display_name)
            log.info(
                "No coins for sailor %s requested by %s", target.id, interaction.user.id
            )
            await interaction.edit_original_response(
                content=f"{name} doesn't have any coins yet."
            )
            return

        coins.sort(key=lambda coin: coin.coin_id, reverse=True)
        view = CoinSelectionView(interaction, target, coins)
        await interaction.edit_original_response(content=view.prompt, view=view)


async def setup(bot: commands.Bot):
    await bot.add_cog(RemoveCoin(bot))
