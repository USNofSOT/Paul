"""Allow confirmed additional awards under a different name."""

from alembic import op

revision = "cf137d6c82e4"
down_revision = "b793ad417fe2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "uq_coins_target_issuer_type_name",
        "coins",
        ["target_id", "issuer_id", "coin_type", "old_name"],
        unique=True,
        mysql_length={"coin_type": 64, "old_name": 64},
    )
    op.drop_index("uq_coins_target_issuer_type", table_name="coins")


def downgrade() -> None:
    # Create first so incompatible additional awards fail without dropping protection.
    op.create_index(
        "uq_coins_target_issuer_type",
        "coins",
        ["target_id", "issuer_id", "coin_type"],
        unique=True,
        mysql_length={"coin_type": 64},
    )
    op.drop_index("uq_coins_target_issuer_type_name", table_name="coins")
