"""Server-owned conversations and maximum cart ETA."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("carts", sa.Column("max_eta", sa.Integer()))
    op.create_check_constraint("ck_cart_eta", "carts", "max_eta >= 0")
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("context", sa.JSON(), nullable=False),
        sa.Column("pending", sa.LargeBinary()),
        sa.Column("metrics", sa.JSON(), nullable=False),
        sa.Column("lease", sa.Uuid()),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_conversations_user_id", "conversations", ["user_id"])


def downgrade():
    conn = op.get_bind()
    conn.exec_driver_sql("LOCK TABLE conversations, carts IN ACCESS EXCLUSIVE MODE NOWAIT")
    if conn.exec_driver_sql("SELECT EXISTS (SELECT FROM conversations) OR "
                            "EXISTS (SELECT FROM carts WHERE max_eta IS NOT NULL)").scalar_one():
        raise RuntimeError("Refusing to discard conversation or ETA data")
    op.drop_table("conversations")
    op.drop_constraint("ck_cart_eta", "carts", type_="check")
    op.drop_column("carts", "max_eta")
