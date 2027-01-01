"""Le dossier des moins de 18 ans : qui prévenir, comment il repart, l'accord des parents.

Deux tables neuves, vides : aucune donnée existante n'est touchée ni recopiée.
Rejouable : une table déjà là n'est pas recréée.
"""
import sqlalchemy as sa
from alembic import op

revision = "d4a7c2e9b6f1"
down_revision = "c8d2f5a7e1b4"
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    if not insp.has_table("participant"):
        return
    if not insp.has_table("proche_mineur"):
        op.create_table(
            "proche_mineur",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("participant_id", sa.Integer(), sa.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False),
            sa.Column("rang", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("nom", sa.String(160), nullable=False),
            sa.Column("lien", sa.String(80), nullable=True),
            sa.Column("telephone", sa.String(60), nullable=False),
            sa.Column("precision", sa.String(120), nullable=True),
            sa.Column("vient_chercher", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_proche_mineur_participant_id", "proche_mineur", ["participant_id"])
    if not insp.has_table("dossier_mineur"):
        op.create_table(
            "dossier_mineur",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("participant_id", sa.Integer(), sa.ForeignKey("participant.id", ondelete="CASCADE"), nullable=False),
            sa.Column("annee_scolaire", sa.Integer(), nullable=False),
            sa.Column("depart", sa.String(20), nullable=True),
            sa.Column("accord_le", sa.Date(), nullable=True),
            sa.Column("accord_par", sa.String(160), nullable=True),
            sa.Column("accord_sur", sa.String(20), nullable=True),
            sa.Column("accord_activites", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("accord_sortie", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("accord_photos", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("signature_path", sa.String(255), nullable=True),
            sa.Column("papier_revenu_le", sa.Date(), nullable=True),
            sa.Column("sante", sa.String(20), nullable=True),
            sa.Column("consigne", sa.String(160), nullable=True),
            sa.Column("consigne_accord_le", sa.Date(), nullable=True),
            sa.Column("pai", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("pai_lieu", sa.String(160), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.UniqueConstraint("participant_id", "annee_scolaire", name="uq_dossier_mineur_annee"),
        )
        op.create_index("ix_dossier_mineur_participant_id", "dossier_mineur", ["participant_id"])
        op.create_index("ix_dossier_mineur_annee_scolaire", "dossier_mineur", ["annee_scolaire"])


def downgrade():
    insp = sa.inspect(op.get_bind())
    for table in ("dossier_mineur", "proche_mineur"):
        if insp.has_table(table):
            op.drop_table(table)
