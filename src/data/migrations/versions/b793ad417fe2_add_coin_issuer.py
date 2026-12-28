"""Track verified coin issuers separately from entering moderators."""

import sqlalchemy as sa
from alembic import op

revision = "b793ad417fe2"
down_revision = "c2f8a14e9b73"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Neither moderator_id nor old_name reliably identifies a historical issuer.
    # NULLs keep even duplicate legacy rows outside the uniqueness check.
    op.add_column("coins", sa.Column("issuer_id", sa.BigInteger(), nullable=True))
    op.create_index(
        "uq_coins_target_issuer_type",
        "coins",
        ["target_id", "issuer_id", "coin_type"],
        unique=True,
        # MySQL requires a prefix for TINYTEXT. Both fixed choices fit in 64.
        mysql_length={"coin_type": 64},
    )


def downgrade() -> None:
    op.drop_index("uq_coins_target_issuer_type", table_name="coins")
    op.drop_column("coins", "issuer_id")
