"""Add employee setup flag and token requests."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_token_requests"
down_revision: Union[str, None] = "0001_initial_auth"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("setup_required", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("users", sa.Column("invite_hash", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("invite_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_invite_hash", "users", ["invite_hash"], unique=True)
    op.create_table(
        "token_requests",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("requester_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(length=200), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        # Never reuse ids: the id is part of the Redis key.
        sqlite_autoincrement=True,
    )
    op.create_index("ix_token_requests_requester_id", "token_requests", ["requester_id"])
    op.create_index("ix_token_requests_owner_id", "token_requests", ["owner_id"])


def downgrade() -> None:
    op.drop_table("token_requests")
    op.drop_index("ix_users_invite_hash", table_name="users")
    op.drop_column("users", "invite_expires_at")
    op.drop_column("users", "invite_hash")
    op.drop_column("users", "setup_required")
