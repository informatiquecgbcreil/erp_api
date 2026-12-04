"""Types de public déclarés par atelier (bilans de financeurs).

Une table neuve et vide : aucun type n'est deviné pour les ateliers
existants (c'est une déclaration de l'équipe ; l'écran de l'atelier et le
dossier bilan proposent une suggestion calculée). La table
atelier_activite n'est pas touchée. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "e4b8d2a6c1f3"
down_revision = "d7a3c5e9f1b2"
branch_labels = None
depends_on = None

TABLE = "atelier_type_public"


def upgrade():
    if TABLE not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            TABLE,
            sa.Column("atelier_id", sa.Integer(), nullable=False),
            sa.Column("type_public", sa.String(length=30), nullable=False),
            sa.ForeignKeyConstraint(["atelier_id"], ["atelier_activite.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("atelier_id", "type_public"),
        )


def downgrade():
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table(TABLE)
