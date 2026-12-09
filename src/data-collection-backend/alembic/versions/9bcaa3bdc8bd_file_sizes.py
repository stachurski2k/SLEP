"""file sizes: bytes of videos, landmark files and export zips in S3 (NULL until measured)

Revision ID: 9bcaa3bdc8bd
Revises: 989ad9ed633a
Create Date: 2026-12-09 20:46:24.935408

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9bcaa3bdc8bd'
down_revision: Union[str, Sequence[str], None] = '989ad9ed633a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('exported_datasets', sa.Column('size_bytes', sa.BigInteger(), nullable=True))
    op.add_column('landmarks', sa.Column('size_bytes', sa.BigInteger(), nullable=True))
    op.add_column('videos', sa.Column('size_bytes', sa.BigInteger(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('videos', 'size_bytes')
    op.drop_column('landmarks', 'size_bytes')
    op.drop_column('exported_datasets', 'size_bytes')
