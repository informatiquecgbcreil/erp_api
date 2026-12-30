"""Le mot du jour : une phrase sur l'accueil de toute l'équipe.

Trois colonnes vides sur les réglages du centre. Rien ne change tant que
personne n'écrit de mot. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "f2d8a5c1e7b3"
down_revision = "e1b7c4d9a2f6"
branch_labels = None
depends_on = None

TABLE = "instance_settings"
COLONNES = (("mot_du_jour", sa.String(200)), ("mot_du_jour_fin", sa.Date()), ("mot_du_jour_auteur", sa.String(120)))


def _colonnes():
    insp = sa.inspect(op.get_bind())
    return {c["name"] for c in insp.get_columns(TABLE)} if insp.has_table(TABLE) else None


def upgrade():
    presentes = _colonnes()
    if presentes is None:
        return
    for nom, genre in COLONNES:
        if nom not in presentes:
            op.add_column(TABLE, sa.Column(nom, genre, nullable=True))


def downgrade():
    presentes = _colonnes() or ()
    en_trop = [nom for nom, _genre in COLONNES if nom in presentes]
    if en_trop:
        with op.batch_alter_table(TABLE) as lot:
            for nom in en_trop:
                lot.drop_column(nom)
