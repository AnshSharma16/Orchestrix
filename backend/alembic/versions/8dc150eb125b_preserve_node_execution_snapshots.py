"""preserve node execution snapshots

Revision ID: 8dc150eb125b
Revises: ffb5f4edd288
Create Date: 2026-11-26 00:21:41.898065

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8dc150eb125b'
down_revision: Union[str, Sequence[str], None] = 'ffb5f4edd288'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "node_executions",
        sa.Column("node_name", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "node_executions",
        sa.Column("node_type", sa.String(length=50), nullable=True),
    )
    op.add_column(
        "node_executions",
        sa.Column("node_config", sa.JSON(), nullable=True),
    )
    op.add_column(
    "node_executions",
    sa.Column("node_snapshot_id", sa.UUID(), nullable=True),    
    )
    op.execute("""
        UPDATE node_executions
        SET node_snapshot_id = node_id
    """)

    op.alter_column(
        "node_executions",
        "node_snapshot_id",
        existing_type=sa.UUID(),
        nullable=False,
    )

    op.create_index(
        "ix_node_executions_node_snapshot_id",
        "node_executions",
        ["node_snapshot_id"],
    )

    # Backfill metadata from existing workflow nodes.
    op.execute("""
        UPDATE node_executions AS ne
        SET
            node_name = wn.name,
            node_type = wn.node_type,
            node_config = wn.config
        FROM workflow_nodes AS wn
        WHERE ne.node_id = wn.id
    """)

    op.drop_constraint(
        "node_executions_node_id_fkey",
        "node_executions",
        type_="foreignkey",
    )

    op.alter_column(
        "node_executions",
        "node_id",
        existing_type=sa.UUID(),
        nullable=True,
    )

    op.create_foreign_key(
        "fk_node_executions_node_id_workflow_nodes",
        "node_executions",
        "workflow_nodes",
        ["node_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    connection = op.get_bind()

    null_count = connection.execute(
        sa.text(
            "SELECT COUNT(*) FROM node_executions WHERE node_id IS NULL"
        )
    ).scalar_one()

    if null_count:
        raise RuntimeError(
            "Cannot downgrade: node_executions contains NULL node_id values."
        )

    op.drop_constraint(
        "fk_node_executions_node_id_workflow_nodes",
        "node_executions",
        type_="foreignkey",
    )

    op.alter_column(
        "node_executions",
        "node_id",
        existing_type=sa.UUID(),
        nullable=False,
    )

    op.create_foreign_key(
        "node_executions_node_id_fkey",
        "node_executions",
        "workflow_nodes",
        ["node_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.drop_column("node_executions", "node_config")
    op.drop_column("node_executions", "node_type")
    op.drop_column("node_executions", "node_name")

    op.drop_index(
    "ix_node_executions_node_snapshot_id",
    table_name="node_executions",
    )
    op.drop_column("node_executions", "node_snapshot_id")