"""import_job_clip_fields

Revision ID: 463912cb1632
Revises: d7fc5b6f454e
Create Date: 2026-12-06 18:54:41.478153

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '463912cb1632'
down_revision: Union[str, Sequence[str], None] = 'd7fc5b6f454e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# NOTE: autogenerate also proposed dropping the language-learning tables,
# because both apps share the `slep` database. Only the import job columns
# belong to this migration.


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('import_video_jobs', sa.Column('gesture_class_id', sa.Integer(), nullable=True))
    op.add_column('import_video_jobs', sa.Column('gesture_type_id', sa.Integer(), nullable=True))
    op.add_column('import_video_jobs', sa.Column('clip_start_seconds', sa.Double(), nullable=True))
    op.add_column('import_video_jobs', sa.Column('clip_end_seconds', sa.Double(), nullable=True))
    op.add_column('import_video_jobs', sa.Column('duration_seconds', sa.Double(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('import_video_jobs', 'duration_seconds')
    op.drop_column('import_video_jobs', 'clip_end_seconds')
    op.drop_column('import_video_jobs', 'clip_start_seconds')
    op.drop_column('import_video_jobs', 'gesture_type_id')
    op.drop_column('import_video_jobs', 'gesture_class_id')
