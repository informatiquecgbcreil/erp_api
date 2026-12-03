"""Exports pseudonymisés : table de correspondance fiche ↔ code aléatoire.

Une table neuve, vide : aucun code n'est attribué ici (l'export en donne un
aux seules personnes exportées) et la table participant n'est pas touchée,
ce qui laisse les bases existantes telles quelles au démarrage. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "d7a3c5e9f1b2"
down_revision = "c669e139683c"
branch_labels = None
depends_on = None

TABLE = "participant_code_pseudonyme"
INDEX = "uq_participant_code_pseudonyme_code"


def upgrade():
    if TABLE not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            TABLE,
            sa.Column("participant_id", sa.Integer(), nullable=False),
            sa.Column("code", sa.String(length=12), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["participant_id"], ["participant.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("participant_id"),
        )
    if INDEX not in {i["name"] for i in sa.inspect(op.get_bind()).get_indexes(TABLE)}:
        op.create_index(INDEX, TABLE, ["code"], unique=True)


def downgrade():
    if TABLE in sa.inspect(op.get_bind()).get_table_names():
        op.drop_table(TABLE)
