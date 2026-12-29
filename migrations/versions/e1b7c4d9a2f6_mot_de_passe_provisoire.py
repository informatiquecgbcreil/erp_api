"""Mot de passe provisoire à changer, et zone de vacances du centre.

Deux colonnes. Aucun compte existant n'est marqué provisoire : personne n'a
à changer son mot de passe à cause de la mise à jour. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "e1b7c4d9a2f6"
down_revision = "d8e3a6b1f4c7"
branch_labels = None
depends_on = None


def _colonnes(table):
    insp = sa.inspect(op.get_bind())
    return {c["name"] for c in insp.get_columns(table)} if insp.has_table(table) else None


def upgrade():
    comptes = _colonnes("user")
    if comptes is not None and "mdp_provisoire" not in comptes:
        op.add_column("user", sa.Column("mdp_provisoire", sa.Boolean(), nullable=False, server_default=sa.false()))
    reglages = _colonnes("instance_settings")
    if reglages is not None and "vacances_zone" not in reglages:
        op.add_column("instance_settings", sa.Column("vacances_zone", sa.String(40), nullable=True))


def downgrade():
    if "vacances_zone" in (_colonnes("instance_settings") or ()):
        with op.batch_alter_table("instance_settings") as lot:
            lot.drop_column("vacances_zone")
    if "mdp_provisoire" in (_colonnes("user") or ()):
        with op.batch_alter_table("user") as lot:
            lot.drop_column("mdp_provisoire")
