"""Vacances scolaires du centre, et assurance exigée ou non avant de confirmer.

Deux colonnes de réglage, vides au départ : sans dates saisies, rien n'est
sauté ; sans exigence cochée, l'attestation d'assurance d'un locataire se
réclame mais n'empêche plus de confirmer. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "a3d8f1c6e2b7"
down_revision = "f2c7a9e4b6d1"
branch_labels = None
depends_on = None

COLONNES = (
    ("vacances_scolaires_json", sa.Text()),
    ("location_assurance_exigee", sa.Boolean()),
)


def _colonnes():
    inspecteur = sa.inspect(op.get_bind())
    return {c["name"] for c in inspecteur.get_columns("instance_settings")} if inspecteur.has_table("instance_settings") else None


def upgrade():
    existantes = _colonnes()
    if existantes is None:
        return
    for nom, type_ in COLONNES:
        if nom not in existantes:
            op.add_column("instance_settings", sa.Column(nom, type_, nullable=True))


def downgrade():
    existantes = _colonnes() or set()
    for nom, _type in reversed(COLONNES):
        if nom in existantes:
            with op.batch_alter_table("instance_settings") as batch:
                batch.drop_column(nom)
