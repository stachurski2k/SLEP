"""sequence export: whole recordings with their clips become the only export format

Revision ID: 5c1e7a9b3d20
Revises: 3d8d06e10690
Create Date: 2026-12-29

"""
from typing import Sequence, Union

from alembic import op


revision: str = '5c1e7a9b3d20'
down_revision: Union[str, Sequence[str], None] = '3d8d06e10690'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """The former values stay for finished exports. A new enum value can be used only after
    the transaction that adds it commits, hence the autocommit block."""
    with op.get_context().autocommit_block():
        op.execute("ALTER TYPE exportformatenum ADD VALUE IF NOT EXISTS 'sequences'")
    op.alter_column('export_dataset_jobs', 'format', server_default='sequences')


def downgrade() -> None:
    """Postgres cannot drop an enum value; jobs in the new format are shown as raw ones."""
    op.alter_column('export_dataset_jobs', 'format', server_default='raw')
    op.execute("UPDATE export_dataset_jobs SET format = 'raw' WHERE format = 'sequences'")
