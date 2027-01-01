"""« Aucun quartier prioritaire chez nous » : la réponse du centre.

Une colonne vide sur les réglages. Tant que personne n'a répondu et qu'aucun
quartier prioritaire n'est déclaré, les bilans demandent de vérifier. Aucun
chiffre ne change. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "b6e3f1a8c4d2"
down_revision = "a4c7e2b9d1f5"
branch_labels = None
depends_on = None

TABLE, COLONNE = "instance_settings", "territoire_sans_qpv"


def _presente():
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(TABLE):
        return None
    return COLONNE in {c["name"] for c in insp.get_columns(TABLE)}


def upgrade():
    if _presente() is False:
        op.add_column(TABLE, sa.Column(COLONNE, sa.Boolean(), nullable=True))


def downgrade():
    if _presente():
        with op.batch_alter_table(TABLE) as lot:
            lot.drop_column(COLONNE)
