import json
import unittest
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import discord
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.cogs.commands.JO.removecoin import RemoveCoin
from src.data.models import Coins
from src.security import InsufficientLevelError, Role


def interaction(user_id=10):
    event = MagicMock(spec=discord.Interaction)
    event.user = SimpleNamespace(id=user_id)
    event.command = None
    event.response = MagicMock(spec=discord.InteractionResponse)
    event.is_expired.return_value = False
    return event


class TestRemoveAnyCoin(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        # Use SQLite TEXT for MySQL TINYTEXT in the isolated test table.
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE coins (coin_id INTEGER PRIMARY KEY, target_id INTEGER, "
                "moderator_id INTEGER, issuer_id INTEGER, old_name TEXT, coin_type TEXT, "
                "coin_time DATETIME)"
            )
        self.sessions = sessionmaker(bind=engine)
        self.enterContext(
            patch("data.repository.common.base_repository.Session", self.sessions)
        )
        self.roles = self.enterContext(
            patch(
                "src.security.decorators.resolve_effective_roles",
                return_value={Role.BOA},
            )
        )
        self.audit = self.enterContext(
            patch("src.cogs.commands.JO.removecoin.SecurityInteractionRepository")
        ).return_value.__enter__.return_value
        self.target = SimpleNamespace(id=20, display_name="Sailor")
        self.original = interaction()
        self.original.command = RemoveCoin.removeanycoin

    def add(self, coin_id, target=20, moderator=10, name="Former Captain"):
        with self.sessions.begin() as session:
            session.add(
                Coins(
                    coin_id=coin_id,
                    target_id=target,
                    moderator_id=moderator,
                    old_name=name,
                    coin_type="Regular Challenge Coin",
                    coin_time=datetime(2024, 5, 6),
                )
            )

    def remaining(self):
        with self.sessions() as session:
            return {coin.coin_id for coin in session.query(Coins).all()}

    async def start(self):
        self.original.response.defer.reset_mock()
        self.original.edit_original_response.reset_mock()
        await RemoveCoin.removeanycoin.callback(
            RemoveCoin(None), self.original, self.target
        )
        self.original.response.defer.assert_awaited_once_with(ephemeral=True)
        self.original.edit_original_response.assert_awaited_once()
        call = self.original.edit_original_response.await_args
        return call.kwargs.get("view")

    async def choose(self, view, coin_id):
        event = interaction()
        self.assertTrue(await view.interaction_check(event))
        select = SimpleNamespace(values=[str(coin_id)])
        await type(view).select_coin(view, event, select)
        call = event.response.edit_message.await_args
        self.assertTrue(view.is_finished())
        return call.kwargs["view"], call.kwargs["content"]

    async def test_required_target_and_permissions(self):
        params = RemoveCoin.removeanycoin.parameters
        self.assertEqual([p.name for p in params], ["target"])
        self.assertTrue(params[0].required)
        self.roles.return_value = {Role.NSC_ADMINISTRATOR}
        await self.start()
        self.roles.return_value = {Role.JO}
        with self.assertRaises(InsufficientLevelError):
            await self.start()

    async def test_no_coins_for_target(self):
        self.add(1, target=30)
        self.assertIsNone(await self.start())
        self.assertIn(
            "doesn't have any coins",
            self.original.edit_original_response.await_args.kwargs["content"],
        )

    async def test_defers_before_lookup_and_replaces_loading_message_on_error(self):
        def fail_lookup(**kwargs):
            self.original.response.defer.assert_awaited_once_with(ephemeral=True)
            raise RuntimeError("Database unavailable")

        with (
            patch(
                "src.cogs.commands.JO.removecoin.CoinRepository.find",
                side_effect=fail_lookup,
            ),
            self.assertLogs(level="ERROR") as logs,
        ):
            self.assertIsNone(await self.start())
        self.assertIn("Database unavailable", logs.output[0])
        content = self.original.edit_original_response.await_args.kwargs["content"]
        self.assertIn("Could not load", content)

    async def test_legacy_name_and_cancel(self):
        self.add(7, moderator=self.original.user.id, name="Legacy Admiral")
        view = await self.start()
        self.assertEqual(len(view.children), 1)
        self.assertEqual(view.select_coin.placeholder, "Select a coin")
        (option,) = view.select_coin.options
        self.assertEqual(option.label, "Legacy Admiral")
        self.assertEqual(option.value, "7")
        self.assertIn("Regular Challenge Coin", option.description)
        self.assertIn("2024-05-06", option.description)
        prompt, text = await self.choose(view, 7)
        for field in (
            "Sailor",
            "Legacy Admiral",
            "Regular Challenge Coin",
            "2024-05-06",
        ):
            self.assertIn(field, text)
        event = interaction()
        await prompt.cancel_button.callback(event)
        self.assertIsNone(event.response.edit_message.await_args.kwargs["view"])
        self.assertFalse(await prompt.interaction_check(interaction()))
        self.assertEqual(self.remaining(), {7})
        self.audit.log_interaction.assert_not_called()

    async def test_former_member_duplicate_only_selected_removed(self):
        self.add(1, moderator=999)
        self.add(2, moderator=999)
        self.add(3, target=30)
        view = await self.start()
        self.original.guild.get_member.assert_not_called()
        options = view.select_coin.options
        self.assertEqual([o.value for o in options], ["2", "1"])
        for option in options:
            self.assertEqual(option.label, "Former Captain")
            self.assertEqual(option.description, "2024-05-06 · Regular Challenge Coin")
        prompt, text = await self.choose(view, 1)
        self.assertIn("Former Captain", text)
        self.assertNotIn("#1", text)
        event = interaction()
        await prompt.confirm_button.callback(event)
        self.assertIn(
            "Removed", event.edit_original_response.await_args.kwargs["content"]
        )
        self.assertNotIn("#1", event.edit_original_response.await_args.kwargs["content"])
        self.assertEqual(self.remaining(), {2, 3})
        self.assertFalse(await prompt.interaction_check(interaction()))
        self.audit.log_interaction.assert_called_once()
        record = self.audit.log_interaction.call_args.kwargs
        self.assertEqual(record["discord_id"], event.user.id)
        self.assertEqual(record["command_name"], "removeanycoin")
        self.assertEqual(record["event_type"], "SUCCESS")
        self.assertEqual(
            json.loads(record["args"]),
            {
                "target_id": self.target.id,
                "coin_id": 1,
                "old_name": "Former Captain",
                "coin_type": "Regular Challenge Coin",
                "coin_time": "2024-05-06T00:00:00",
            },
        )

    async def test_discord_edit_failure_does_not_change_removal_audit(self):
        self.add(1)
        prompt, _ = await self.choose(await self.start(), 1)
        event = interaction()
        event.edit_original_response.side_effect = RuntimeError("Discord unavailable")
        with self.assertRaisesRegex(RuntimeError, "Discord unavailable"):
            await prompt.confirm_button.callback(event)
        self.assertEqual(self.remaining(), set())
        self.audit.log_interaction.assert_called_once()
        self.assertEqual(
            self.audit.log_interaction.call_args.kwargs["event_type"], "SUCCESS"
        )

    async def test_back_restores_page_and_allows_a_different_selection(self):
        for i in range(1, 28):
            self.add(i)
        view = await self.start()
        await view.next_page.callback(interaction())
        prompt, _ = await self.choose(view, 2)
        event = interaction()
        await prompt.back_button.callback(event)
        self.assertFalse(await prompt.interaction_check(interaction()))
        self.assertEqual(self.remaining(), set(range(1, 28)))
        self.audit.log_interaction.assert_not_called()

        edit = event.response.edit_message.await_args.kwargs
        self.assertEqual(edit["content"], "Choose a coin to remove from Sailor.")
        restored = edit["view"]
        self.assertEqual([o.value for o in restored.select_coin.options], ["2", "1"])
        self.assertTrue(restored.next_page.disabled)
        self.assertFalse(restored.previous_page.disabled)
        new_prompt, _ = await self.choose(restored, 1)
        await new_prompt.confirm_button.callback(interaction())
        self.assertEqual(self.remaining(), set(range(2, 28)))
        self.audit.log_interaction.assert_called_once()

    async def test_back_preserves_owner_and_timeout_on_single_page(self):
        self.add(1)
        prompt, _ = await self.choose(await self.start(), 1)
        event = interaction()
        await prompt.back_button.callback(event)
        restored = event.response.edit_message.await_args.kwargs["view"]
        self.assertEqual(len(restored.children), 1)
        self.assertFalse(await restored.interaction_check(interaction(50)))
        self.assertTrue(await restored.interaction_check(interaction()))
        self.assertEqual(restored.timeout, 60)
        await restored.on_timeout()
        self.assertTrue(restored.is_finished())
        self.assertEqual(self.remaining(), {1})
        self.audit.log_interaction.assert_not_called()

    async def test_pagination(self):
        for i in range(1, 27):
            self.add(i)
        view = await self.start()
        self.assertEqual(len(view.select_coin.options), 25)
        self.assertTrue(view.previous_page.disabled)
        self.assertEqual(view.select_coin.placeholder, "Select a coin (page 1/2)")
        await view.next_page.callback(interaction())
        self.assertEqual(view.select_coin.placeholder, "Select a coin (page 2/2)")
        self.assertEqual([o.value for o in view.select_coin.options], ["1"])
        self.assertTrue(view.next_page.disabled)
        await view.previous_page.callback(interaction())
        self.assertEqual(len(view.select_coin.options), 25)
        await view.next_page.callback(interaction())
        prompt, _ = await self.choose(view, 1)
        await prompt.confirm_button.callback(interaction())
        self.assertEqual(self.remaining(), set(range(2, 27)))

    async def test_unauthorized_and_timeout(self):
        self.add(1)
        view = await self.start()
        self.assertFalse(await view.interaction_check(interaction(50)))
        prompt, _ = await self.choose(view, 1)
        other = interaction(50)
        self.assertFalse(await prompt.interaction_check(other))
        self.assertTrue(other.response.send_message.await_args.kwargs["ephemeral"])
        expired = interaction()
        expired.is_expired.return_value = True
        self.assertFalse(await prompt.interaction_check(expired))
        await prompt.on_timeout()
        self.original.edit_original_response.assert_awaited_with(
            content="Coin removal expired. Run /removeanycoin again.", view=None
        )
        self.assertFalse(await prompt.interaction_check(interaction()))
        self.assertEqual(self.remaining(), {1})
        self.audit.log_interaction.assert_not_called()

    async def test_commit_failure_rolls_back_and_reports_failure(self):
        self.add(1)
        prompt, _ = await self.choose(await self.start(), 1)
        event = interaction()
        event.response.is_done.return_value = True
        with (
            patch.object(
                self.sessions.class_, "commit", side_effect=RuntimeError("db")
            ),
            self.assertLogs(level="ERROR"),
        ):
            try:
                await prompt.confirm_button.callback(event)
            except RuntimeError as error:
                await prompt.on_error(event, error, prompt.confirm_button)
        self.assertEqual(self.remaining(), {1})
        self.audit.log_interaction.assert_called_once()
        self.assertIn(
            "Database error", self.audit.log_interaction.call_args.kwargs["details"]
        )
        self.assertEqual(
            self.audit.log_interaction.call_args.kwargs["event_type"], "FAILURE"
        )
        content = event.edit_original_response.await_args.kwargs["content"]
        self.assertIn("Could not confirm", content)

    async def test_deleted_or_reassigned_before_confirmation(self):
        for reassigned in (True, False):
            with self.subTest(reassigned=reassigned):
                self.audit.reset_mock()
                self.add(1)
                prompt, _ = await self.choose(await self.start(), 1)
                with self.sessions.begin() as session:
                    coin = session.get(Coins, 1)
                    if reassigned:
                        coin.target_id = 30
                    else:
                        session.delete(coin)
                event = interaction()
                await prompt.confirm_button.callback(event)
                content = event.edit_original_response.await_args.kwargs["content"]
                self.assertIn("Nothing was removed", content)
                self.audit.log_interaction.assert_called_once()
                record = self.audit.log_interaction.call_args.kwargs
                self.assertEqual(record["event_type"], "FAILURE")
                self.assertIn("missing or no longer held", record["details"])
                self.assertEqual(
                    json.loads(record["args"])["target_id"], self.target.id
                )
                self.assertEqual(self.remaining(), {1} if reassigned else set())
                with self.sessions.begin() as session:
                    session.query(Coins).delete()
