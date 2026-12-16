"""Add password reset links and TOTP replay protection."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_password_reset"
down_revision: Union[str, None] = "0002_token_requests"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("reset_hash", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("reset_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("last_totp_step", sa.Integer(), nullable=True))
    op.create_index("ix_users_reset_hash", "users", ["reset_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_users_reset_hash", table_name="users")
    op.drop_column("users", "last_totp_step")
    op.drop_column("users", "reset_expires_at")
    op.drop_column("users", "reset_hash")
