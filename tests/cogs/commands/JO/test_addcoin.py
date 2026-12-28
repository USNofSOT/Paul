import asyncio
from inspect import unwrap
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.cogs.commands.JO.addcoin import AddCoin
from src.data.models import Coins


@pytest.fixture
def coin_sessions(monkeypatch):
    engine = create_engine("sqlite://")
    # SQLite doesn't support the model's MySQL TINYTEXT columns.
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE coins (coin_id INTEGER PRIMARY KEY, target_id INTEGER, "
            "moderator_id INTEGER, coin_type TEXT, old_name TEXT, coin_time DATETIME)"
        )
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


@pytest.mark.parametrize("first", [{"issuer_id": 3}, {"target_id": 4}, {"senior": False}])
def test_distinct_awards_can_share_a_nickname(coin_sessions, first):
    award(**first)
    response = award()
    response.assert_awaited_once_with(
        "Added Commanders Challenge Coin to Sailor", ephemeral=True
    )
    with coin_sessions() as session:
        assert session.query(Coins).count() == 2
