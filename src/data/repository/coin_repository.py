import logging
from datetime import datetime

from data.repository.common.base_repository import BaseRepository
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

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
        *,
        issuer_id: int,
        confirmed: bool = False,
        coin_time: datetime | None = None,
    ) -> Coins | None:
        """Return the existing coin that stopped issuance, or None on success."""
        awards = self.session.query(Coins).filter_by(
            target_id=target_id, issuer_id=issuer_id, coin_type=coin_type
        )
        existing = awards.order_by(Coins.coin_id.desc()).with_for_update().all()
        for award in existing:
            if award.old_name and award.old_name.casefold() == old_name.casefold():
                return award
        if not confirmed:
            if existing:
                return existing[0]
            # A historical moderator may have entered someone else's coin.
            # Ask before issuing, without granting ownership of the old award.
            legacy = (
                self.session.query(Coins)
                .filter_by(
                    target_id=target_id, coin_type=coin_type,
                    issuer_id=None, moderator_id=issuer_id,
                )
                .order_by(Coins.coin_id.desc())
                .first()
            )
            if legacy:
                return legacy

        coin = Coins(
            target_id=target_id,
            coin_type=coin_type,
            moderator_id=moderator_id,
            issuer_id=issuer_id,
            old_name=old_name,
            coin_time=coin_time or datetime.now(),
        )
        try:
            self.session.add(coin)
            self.session.commit()
            return None
        except IntegrityError:
            self.session.rollback()
            # Another prompt may have committed this name concurrently.
            duplicate = awards.filter_by(old_name=old_name).first()
            if duplicate:
                return duplicate
            raise
        except Exception:
            self.session.rollback()
            raise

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
