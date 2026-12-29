import asyncio
from importlib import import_module
from inspect import unwrap
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.cogs.commands.BOA.addanycoin import AddAnyCoin
from src.cogs.commands.JO.addcoin import AddCoin
from src.cogs.commands.JO.removecoin import RemoveCoin
from src.data.models import Coins


@pytest.fixture
def coin_sessions(monkeypatch, request):
    engine = create_engine("sqlite://")
    # SQLite doesn't support the model's MySQL TINYTEXT columns.
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE coins (coin_id INTEGER PRIMARY KEY, target_id INTEGER, "
            "moderator_id INTEGER, coin_type TEXT, old_name TEXT, coin_time DATETIME)"
        )
        for name in getattr(request, "param", ()):
            connection.exec_driver_sql(
                "INSERT INTO coins (target_id, moderator_id, coin_type, old_name) "
                "VALUES (2, 3, 'Commanders Challenge Coin', ?)",
                (name,),
            )
        migration = import_module(
            "src.data.migrations.versions.b793ad417fe2_add_coin_issuer"
        )
        with Operations.context(MigrationContext.configure(connection)):
            migration.upgrade()
            import_module(
                "src.data.migrations.versions.cf137d6c82e4_allow_named_coins"
            ).upgrade()
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr("data.repository.common.base_repository.Session", sessions)
    yield sessions
    engine.dispose()


def award(issuer_id=1, nickname="CAPT Rav", target_id=2, senior=True):
    roles = [SimpleNamespace(name="Senior Officer")] if senior else []
    officer = SimpleNamespace(id=issuer_id, display_name=nickname, roles=roles)
    interaction = SimpleNamespace(user=officer, response=AsyncMock())
    target = SimpleNamespace(id=target_id, display_name="Sailor")
    asyncio.run(unwrap(AddCoin.addcoin.callback)(AddCoin(None), interaction, target))
    return interaction.response.send_message


def prompt(response):
    call = response.await_args
    assert call.kwargs["ephemeral"]
    assert "**Rav**" in call.args[0]
    assert "**Ravenous**" in call.args[0]
    return call.kwargs["view"]


def click(user_id=1):
    return SimpleNamespace(
        user=SimpleNamespace(id=user_id), response=AsyncMock(),
        edit_original_response=AsyncMock(),
    )


def test_nickname_change_requires_confirmation(coin_sessions):
    award()
    view = prompt(award(nickname="CAPT Ravenous"))
    assert not asyncio.run(view.interaction_check(click(2)))
    with coin_sessions() as session:
        assert session.query(Coins).one().old_name == "Rav"
    other = prompt(award(nickname="CAPT Ravenous"))
    event = click()
    assert asyncio.run(view.interaction_check(event))
    asyncio.run(view.confirm.callback(event))
    assert not asyncio.run(view.interaction_check(click()))
    asyncio.run(other.confirm.callback(click()))
    for name in ("CAPT Ravenous", "ADM Rav", "CAPT RAV"):
        response = award(nickname=name)
        assert "already has" in response.await_args.args[0]
        assert "view" not in response.await_args.kwargs
    with coin_sessions() as session:
        assert sorted(c.old_name for c in session.query(Coins)) == ["Rav", "Ravenous"]


def test_cancel_and_timeout_do_not_save(coin_sessions):
    award()
    view = prompt(award(nickname="CAPT Ravenous"))
    asyncio.run(view.cancel.callback(click()))
    asyncio.run(view.confirm.callback(click()))
    view = prompt(award(nickname="CAPT Ravenous"))
    view.original.edit_original_response = AsyncMock()
    asyncio.run(view.on_timeout())
    view.original.edit_original_response.assert_awaited_once()
    with coin_sessions() as session:
        assert session.query(Coins).one().old_name == "Rav"


@pytest.mark.parametrize(
    "first", [{"issuer_id": 3}, {"target_id": 4}, {"senior": False}]
)
def test_distinct_awards_can_share_a_nickname(coin_sessions, first):
    award(**first)
    response = award()
    response.assert_awaited_once_with(
        "Added Commanders Challenge Coin to Sailor", ephemeral=True
    )
    with coin_sessions() as session:
        assert session.query(Coins).count() == 2


def manual_award(admin_id=3, issuer_id=1, nickname="CAPT Rav"):
    interaction = SimpleNamespace(
        user=SimpleNamespace(id=admin_id), response=AsyncMock()
    )
    target = SimpleNamespace(id=2, display_name="Brad")
    issuer = SimpleNamespace(id=issuer_id, display_name=nickname)
    asyncio.run(
        unwrap(AddAnyCoin.addanycoin.callback)(
            AddAnyCoin(None), interaction, target, issuer, "Commanders Challenge Coin"
        )
    )
    return interaction.response.send_message


def test_manual_award_belongs_to_issuer_after_rename(coin_sessions):
    manual_award()
    with coin_sessions() as session:
        coin = session.query(Coins).one()
        assert (coin.target_id, coin.issuer_id, coin.moderator_id, coin.old_name) == (
            2,
            1,
            3,
            "Rav",
        )

    award(issuer_id=3, nickname="CAPT Xana").assert_awaited_once_with(
        "Added Commanders Challenge Coin to Sailor", ephemeral=True
    )
    prompt(award(nickname="CAPT Ravenous"))
    award(senior=False).assert_awaited_once_with(
        "Added Regular Challenge Coin to Sailor", ephemeral=True
    )
    with coin_sessions() as session:
        assert session.query(Coins).count() == 3


@pytest.mark.parametrize("first", [award, manual_award])
def test_manual_retry_checks_issuer_across_admins(coin_sessions, first):
    first()
    view = prompt(manual_award(admin_id=4, nickname="CAPT Ravenous"))
    asyncio.run(view.confirm.callback(click(4)))
    with coin_sessions() as session:
        additional = session.query(Coins).filter_by(old_name="Ravenous").one()
        assert (additional.moderator_id, additional.issuer_id) == (4, 1)
    manual_award(issuer_id=5).assert_awaited_once_with(
        "Added Commanders Challenge Coin to Brad", ephemeral=True
    )
    with coin_sessions() as session:
        assert {coin.issuer_id for coin in session.query(Coins)} == {1, 5}


@pytest.mark.parametrize(
    "coin_sessions", [("Former Captain", "Rav", "Rav")], indirect=True
)
def test_unverified_legacy_awards_do_not_claim_moderator_or_name(coin_sessions):
    response = award(issuer_id=3, nickname="CAPT Xana")
    assert "unverified" in response.await_args.args[0]
    view = response.await_args.kwargs["view"]
    assert removal(3) is None
    asyncio.run(view.confirm.callback(click(3)))
    award()
    with coin_sessions() as session:
        legacy = session.query(Coins).filter_by(issuer_id=None).all()
        assert sorted(c.old_name for c in legacy) == ["Former Captain", "Rav", "Rav"]
        assert session.query(Coins).count() == 5


def removal(user_id):
    event = click(user_id)
    event.user.display_name = "Officer"
    event.command = RemoveCoin.removecoin
    target = SimpleNamespace(id=2, display_name="Sailor")
    asyncio.run(unwrap(RemoveCoin.removecoin.callback)(RemoveCoin(None), event, target))
    return event.response.send_message.await_args.kwargs.get("view")


def test_only_actual_issuer_can_select_their_coins(coin_sessions, mocker):
    manual_award()
    assert removal(3) is None
    assert removal(1).found_coin.moderator_id == 3
    view = prompt(award(nickname="CAPT Ravenous"))
    asyncio.run(view.confirm.callback(click()))
    award(issuer_id=5)
    picker = removal(1)
    assert [coin.old_name for coin in picker.coins] == ["Ravenous", "Rav"]
    event = click()
    select = SimpleNamespace(values=[str(picker.coins[0].coin_id)])
    asyncio.run(type(picker).select_coin(picker, event, select))
    confirm = event.response.edit_message.await_args.kwargs["view"]
    audit = mocker.patch("src.cogs.commands.JO.removecoin.SecurityInteractionRepository")
    asyncio.run(confirm.confirm_button.callback(click()))
    logged = audit.return_value.__enter__.return_value.log_interaction.call_args
    assert logged.kwargs["command_name"] == "removecoin"
    with coin_sessions() as session:
        assert sorted((c.issuer_id, c.old_name) for c in session.query(Coins)) == [
            (1, "Rav"),
            (5, "Rav"),
        ]
