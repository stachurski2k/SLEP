"""unit language

Revision ID: 3b7c9d1e2f40
Revises: 99f2ecd119fd
Create Date: 2026-12-28 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3b7c9d1e2f40'
down_revision: Union[str, Sequence[str], None] = '99f2ecd119fd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Język migowy działu; istniejące działy dostają asl (lekcje sprzed zmiany używają znaków ASL)."""
    op.add_column('units', sa.Column('language', sa.String(length=10), server_default='asl', nullable=False))


def downgrade() -> None:
    op.drop_column('units', 'language')
