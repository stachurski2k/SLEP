"""dataset import jobs and unique dataset names

Revision ID: 3d8d06e10690
Revises: 7bb6f2220caa
Create Date: 2026-12-16 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3d8d06e10690'
down_revision: Union[str, Sequence[str], None] = '7bb6f2220caa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

status_enum = sa.Enum('in_queue', 'processing', 'done', 'error', name='importdatasetjobstatusenum')


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'import_dataset_jobs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('status', status_enum, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('archive_filepath', sa.String(), nullable=False),
        sa.Column('archive_name', sa.String(), nullable=False),
        sa.Column('dataset_name', sa.String(), nullable=False),
        sa.Column('dataset_description', sa.String(), server_default='', nullable=False),
        sa.Column('dataset_id', sa.Integer(), nullable=True),
        sa.Column('video_count', sa.Integer(), nullable=True),
        sa.Column('created_class_count', sa.Integer(), nullable=True),
        sa.Column('error_message', sa.String(), nullable=True),
        sa.Column('created_by_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['created_by_id'], ['dc_users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['dataset_id'], ['datasets.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_import_dataset_jobs_created_by_id'), 'import_dataset_jobs', ['created_by_id'], unique=False
    )
    op.add_column('import_video_jobs', sa.Column('import_dataset_job_id', sa.Integer(), nullable=True))
    op.create_index(
        op.f('ix_import_video_jobs_import_dataset_job_id'), 'import_video_jobs',
        ['import_dataset_job_id'], unique=False,
    )
    op.create_foreign_key(
        'import_video_jobs_import_dataset_job_id_fkey', 'import_video_jobs', 'import_dataset_jobs',
        ['import_dataset_job_id'], ['id'], ondelete='CASCADE',
    )

    # Dataset names become unique (ignoring case and surrounding spaces): later duplicates get
    # " (2)", " (3)", ... appended.
    op.execute(
        """
        UPDATE datasets SET name = trim(datasets.name) || ' (' || duplicates.position || ')'
        FROM (
            SELECT id, row_number() OVER (PARTITION BY lower(trim(name)) ORDER BY id) AS position
            FROM datasets
        ) AS duplicates
        WHERE datasets.id = duplicates.id AND duplicates.position > 1
        """
    )
    op.create_index('uq_datasets_name', 'datasets', [sa.text('lower(trim(name))')], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('uq_datasets_name', table_name='datasets')
    op.drop_constraint('import_video_jobs_import_dataset_job_id_fkey', 'import_video_jobs', type_='foreignkey')
    op.drop_index(op.f('ix_import_video_jobs_import_dataset_job_id'), table_name='import_video_jobs')
    op.drop_column('import_video_jobs', 'import_dataset_job_id')
    op.drop_index(op.f('ix_import_dataset_jobs_created_by_id'), table_name='import_dataset_jobs')
    op.drop_table('import_dataset_jobs')
    status_enum.drop(op.get_bind(), checkfirst=True)
