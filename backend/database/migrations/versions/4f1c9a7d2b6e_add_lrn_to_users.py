"""add lrn to users

Revision ID: 4f1c9a7d2b6e
Revises: cee128d031c6
Create Date: 2026-12-28 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = '4f1c9a7d2b6e'
down_revision: Union[str, Sequence[str], None] = 'cee128d031c6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('users', sa.Column('lrn', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
    op.create_index(op.f('ix_users_lrn'), 'users', ['lrn'], unique=True)
    # Alembic's autogenerate does not detect CHECK constraints, so this one is
    # written by hand. It must match the one in app/models/user.py.
    op.create_check_constraint('ck_users_lrn_format', 'users', "lrn ~ '^[0-9]{12}$'")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('ck_users_lrn_format', 'users', type_='check')
    op.drop_index(op.f('ix_users_lrn'), table_name='users')
    op.drop_column('users', 'lrn')
