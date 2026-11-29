"""Add citizen submissions, canonical cases and field assignments without rewriting source data."""
from alembic import op
from app.db.database import Base
import app.models

revision = "20261128_dispatch"
down_revision = "20261122_operations"
branch_labels = None
depends_on = None
TABLES = ("rescue_case", "case_submission", "rescue_team", "rescue_team_member", "rescue_assignment")


def upgrade():
    for name in TABLES:
        Base.metadata.tables[name].create(op.get_bind(), checkfirst=True)


def downgrade():
    for name in reversed(TABLES):
        Base.metadata.tables[name].drop(op.get_bind(), checkfirst=True)
