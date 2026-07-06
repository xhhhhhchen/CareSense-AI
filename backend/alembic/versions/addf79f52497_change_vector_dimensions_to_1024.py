"""change_vector_dimensions_to_1024

Revision ID: addf79f52497
Revises: d06fe9ff672e
Create Date: 2026-07-06 00:05:31.142170

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'addf79f52497'
down_revision: Union[str, Sequence[str], None] = 'd06fe9ff672e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    from pgvector.sqlalchemy import Vector
    op.alter_column('interview_chunks', 'embedding', type_=Vector(1024), existing_type=Vector(1536))
    op.alter_column('embeddings', 'vector', type_=Vector(1024), existing_type=Vector(1536))


def downgrade() -> None:
    """Downgrade schema."""
    from pgvector.sqlalchemy import Vector
    op.alter_column('interview_chunks', 'embedding', type_=Vector(1536), existing_type=Vector(1024))
    op.alter_column('embeddings', 'vector', type_=Vector(1536), existing_type=Vector(1024))
