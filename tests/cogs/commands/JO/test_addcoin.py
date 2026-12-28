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
from src.data.models import Coins
from src.data.repository.coin_repository import CoinRepository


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


def test_nickname_change_does_not_allow_second_coin(coin_sessions):
    award()
    response = award(nickname="CAPT Ravenous")
    response.assert_awaited_once_with(
        "Sailor already has a Commanders Challenge Coin from CAPT Ravenous",
        ephemeral=True,
    )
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
    award(nickname="CAPT Ravenous").assert_awaited_once_with(
        "Sailor already has a Commanders Challenge Coin from CAPT Ravenous",
        ephemeral=True,
    )
    award(senior=False).assert_awaited_once_with(
        "Added Regular Challenge Coin to Sailor", ephemeral=True
    )
    with coin_sessions() as session:
        assert session.query(Coins).count() == 3


@pytest.mark.parametrize("first", [award, manual_award])
def test_manual_retry_checks_issuer_across_admins(coin_sessions, first):
    first()
    manual_award(admin_id=4, nickname="CAPT Ravenous").assert_awaited_once_with(
        "Brad already has a Commanders Challenge Coin from CAPT Ravenous",
        ephemeral=True,
    )
    manual_award(issuer_id=5).assert_awaited_once_with(
        "Added Commanders Challenge Coin to Brad", ephemeral=True
    )
    with coin_sessions() as session:
        assert {coin.issuer_id for coin in session.query(Coins)} == {1, 5}


@pytest.mark.parametrize(
    "coin_sessions", [("Former Captain", "Rav", "Rav")], indirect=True
)
def test_unverified_legacy_awards_do_not_claim_moderator_or_name(coin_sessions):
    award(issuer_id=3, nickname="CAPT Xana")
    award()
    with coin_sessions() as session:
        legacy = session.query(Coins).filter_by(issuer_id=None).all()
        assert sorted(c.old_name for c in legacy) == ["Former Captain", "Rav", "Rav"]
        assert session.query(Coins).count() == 5


def test_only_actual_issuer_can_find_manual_coin_for_removal(coin_sessions):
    manual_award()
    with CoinRepository() as repo:
        find = repo.find_coin_by_target_and_issuer_and_type
        assert find(2, 3, "Commanders Challenge Coin") is None
        assert find(2, 1, "Commanders Challenge Coin").moderator_id == 3
