import logging
from datetime import datetime

from data.repository.common.base_repository import BaseRepository
from sqlalchemy import func

from src.data.models import Coins

log = logging.getLogger(__name__)


class CoinRepository(BaseRepository):
    def __init__(self):
        super().__init__(Coins)

    def save_coin(
        self,
        target_id: int,
        coin_type: str,
        moderator_id: int,
        old_name: str,
        coin_time: datetime = None,
    ) -> Coins:
        """
        Save a coin transaction to the database.

        Args:
            target_id (int): The Discord ID of the user.
            coin_type (str): The type of coin transaction.
            moderator_id (int): The Discord ID of the moderator.
            old_name (str): The old name of the user.
            coin_time (datetime): The time of the transaction.
        Returns:
            Coins: The Coins object
        """
        coin_time = coin_time or datetime.now()

        try:
            coin = Coins(
                target_id=target_id,
                coin_type=coin_type,
                moderator_id=moderator_id,
                old_name=old_name,
                coin_time=coin_time,
            )
            self.session.add(coin)
            self.session.commit()
            return coin
        except Exception as e:
            log.error("Error adding coin: %s", e)
            self.session.rollback()
            raise e

    def remove_coin(self, coin: Coins) -> None:
        """
        Remove a coin transaction from the database.

        Args:
            coin: The Coins object
        Returns:
            None
        """

        try:
            self.session.delete(coin)
            self.session.commit()
        except Exception as e:
            log.error("Error removing coin: %s", e)
            self.session.rollback()
            raise e

    def remove_coin_by_id(self, coin_id: int, target_id: int) -> bool:
        """Delete only if the sailor still holds this coin at confirmation time."""
        try:
            removed = (
                self.session.query(Coins)
                .filter_by(coin_id=coin_id, target_id=target_id)
                .delete(synchronize_session=False)
            )
            self.session.commit()
            return removed == 1
        except Exception:
            self.session.rollback()
            log.exception("Failed to remove coin %s from sailor %s", coin_id, target_id)
            raise

    def find_coin_by_target_and_moderator_and_type(
        self, target_id: int, moderator_id: int, coin_type: str
    ) -> Coins or None:
        """
        Find a coin transaction by target and moderator IDs.

        Args:
            target_id (int): The Discord ID of the user.
            moderator_id (int): The Discord ID of the moderator.
            coin_type (str): The type of coin.
        Returns:
            Coins: The Coins object
        """

        try:
            coin = (
                self.session.query(Coins)
                .filter_by(
                    target_id=target_id, moderator_id=moderator_id, coin_type=coin_type
                )
                .first()
            )
            return coin
        except Exception as e:
            log.error("Error finding coin: %s", e)
            raise e

    def find_coin_by_target_and_OldName_and_type(  # noqa
        self, target_id: int, old_name: str, coin_type: str
    ) -> Coins or None:
        """
        Find a coin transaction by target and moderator IDs.

        Args:
            target_id (int): The Discord ID of the user.
            old_name (str): The old name of the user.
            coin_type (str): The type of coin.
        Returns:
            Coins: The Coins object
        """

        try:
            coin = (
                self.session.query(Coins)
                .filter_by(target_id=target_id, old_name=old_name, coin_type=coin_type)
                .first()
            )
            return coin
        except Exception as e:
            log.error("Error finding coin: %s", e)
            raise e

    def get_coins_by_target(self, target_id: int):
        """
        Fetches and categorizes coins for a target.

        Args:
            target_id: The ID of the target.

        Returns:
            A tuple containing two lists: regular_coins and commander_coins.
        """

        try:
            regular_coins = []
            commander_coins = []

            coins = self.session.query(Coins).filter(Coins.target_id == target_id).all()
            for coin in coins:
                if coin.coin_type == "Regular Challenge Coin":
                    regular_coins.append(coin)
                elif coin.coin_type == "Commanders Challenge Coin":
                    commander_coins.append(coin)

            return regular_coins, commander_coins
        except Exception as e:
            log.error("Error retrieving coins by user: %s", e)
            raise e

    def get_top_coin_holders(self, limit: int, member_list: list[int]):
        """
        Gets the top coin holders.

        Args:
           limit: The maximum number of coin holders to return.
           member_list: The list of members to check.

        Returns:
           A list of tuples, where each tuple contains the target_id and their total coin count.
        """
        if limit is None:
            limit = 3
        try:
            results = (
                self.session.query(
                    Coins.target_id, func.count(Coins.target_id).label("total_coins")
                )
                .group_by(Coins.target_id)
                .filter(Coins.target_id.in_(member_list))
                .order_by(func.count(Coins.target_id).desc())
                .limit(limit)
                .all()
            )
            return results

        except Exception as e:
            log.error("Error getting top coin holders: %s", e)
            raise e
