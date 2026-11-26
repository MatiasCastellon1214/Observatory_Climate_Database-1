"""Prevent storing the same source document more than once.

Revision ID: 20261126_02
Revises: 20261126_01
Create Date: 2026-11-26
"""

from typing import Sequence, Union

from alembic import op

revision: str = "20261126_02"
down_revision: Union[str, None] = "20261126_01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_documents_source_sha256",
        "documents",
        ["data_source_id", "sha256"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_documents_source_sha256",
        "documents",
        type_="unique",
    )
