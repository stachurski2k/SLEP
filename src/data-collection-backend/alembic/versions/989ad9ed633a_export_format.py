"""export format

Revision ID: 989ad9ed633a
Revises: e514db105536
Create Date: 2026-12-09

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '989ad9ed633a'
down_revision: Union[str, Sequence[str], None] = 'e514db105536'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

export_format = sa.Enum('raw', 'training', name='exportformatenum')


def upgrade() -> None:
    """Exports so far are raw ones."""
    export_format.create(op.get_bind(), checkfirst=True)
    op.add_column(
        'export_dataset_jobs',
        sa.Column('format', export_format, server_default='raw', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('export_dataset_jobs', 'format')
    export_format.drop(op.get_bind(), checkfirst=True)
