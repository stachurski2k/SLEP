"""exercise instructions

Revision ID: 5e2a8c4b9d17
Revises: 3b7c9d1e2f40
Create Date: 2026-12-30 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5e2a8c4b9d17'
down_revision: Union[str, Sequence[str], None] = '3b7c9d1e2f40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Opis wykonania znaku w ćwiczeniu; istniejące ćwiczenia dostają pusty opis."""
    op.add_column('exercises', sa.Column('instructions', sa.Text(), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('exercises', 'instructions')
