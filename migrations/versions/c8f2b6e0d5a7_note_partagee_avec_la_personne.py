"""Notes du passeport : dire lesquelles figurent sur la feuille de la personne.

Toutes les notes existantes ont été écrites pour l'équipe : elles restent
internes. Rien de ce qui a été noté avant cette version ne peut donc se
retrouver imprimé par surprise. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "c8f2b6e0d5a7"
down_revision = "b7e1a5d9c4f6"
branch_labels = None
depends_on = None

TABLE, COLONNE = "passeport_note", "partage_personne"


def _presente():
    insp = sa.inspect(op.get_bind())
    if not insp.has_table(TABLE):
        return None
    return COLONNE in {c["name"] for c in insp.get_columns(TABLE)}


def upgrade():
    if _presente() is False:
        op.add_column(TABLE, sa.Column(COLONNE, sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    if _presente():
        with op.batch_alter_table(TABLE) as batch:
            batch.drop_column(COLONNE)
