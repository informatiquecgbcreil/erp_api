"""Dépenses des factures : écrire quel financement les paie.

Valider une facture créait des dépenses sans leur part « 100 % sur cette
ligne ». Le budget les comptait quand même, mais le justificatif du financeur
et le pilotage annuel les ignoraient. Cette migration écrit la part que le
budget compte déjà (même règle que ``LigneBudget.engage``, et même geste que
``33e4f5a6b7c8``) : aucun total de budget ne change. Une dépense qui a déjà une
part, même incomplète, n'est pas touchée. Rejouable.
"""
import sqlalchemy as sa
from alembic import op

revision = "c7d2f5a9e1b6"
down_revision = "b4e9a2d7f3c8"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if not all(insp.has_table(t) for t in ("depense", "ligne_budget", "depense_affectation")):
        return
    bind.execute(sa.text("""
        INSERT INTO depense_affectation (depense_id, source_type, subvention_id, ligne_budget_id, montant, created_at)
        SELECT d.id, 'subvention', l.subvention_id, l.id, COALESCE(d.montant, 0), d.created_at
        FROM depense d JOIN ligne_budget l ON l.id = d.ligne_budget_id
        WHERE COALESCE(l.nature, 'charge') = 'charge'
          AND NOT EXISTS (SELECT 1 FROM depense_affectation a WHERE a.depense_id = d.id)
    """))


def downgrade():
    # Les parts écrites ici ne se distinguent plus de celles saisies à la main.
    pass
