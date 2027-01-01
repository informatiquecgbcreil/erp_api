"""Bilan d'activité et échelle de Hart : rien d'oublié, rien en trop.

Constats 07 et 08 de l'audit fonctionnel, 02 et 03 de la revue de code.
"""
import uuid
from datetime import date, timedelta

import pytest


@pytest.fixture()
def ctx(app):
    with app.app_context():
        yield


def _suf():
    return uuid.uuid4().hex


def _seance(secteur, *, jour=None, rdv=None, statut="realisee", venus=()):
    """``venus`` : (personne, état de la présence)."""
    from app.extensions import db
    from app.models import AtelierActivite, PresenceActivite, SessionActivite

    a = AtelierActivite(nom=f"BH{_suf()}", secteur=secteur, type_atelier="COLLECTIF" if jour else "INDIVIDUEL_MENSUEL")
    db.session.add(a)
    db.session.flush()
    s = SessionActivite(atelier_id=a.id, secteur=secteur, date_session=jour, rdv_date=rdv, statut=statut,
                        session_type="COLLECTIF" if jour else "INDIVIDUEL_MENSUEL")
    db.session.add(s)
    db.session.flush()
    for p, etat in venus:
        db.session.add(PresenceActivite(session_id=s.id, participant_id=p.id, presence_type=etat))
    db.session.commit()
    return s


def _personne():
    from app.extensions import db
    from app.models import Participant

    p = Participant(nom=f"BH{_suf()}", prenom="Ana")
    db.session.add(p)
    db.session.commit()
    return p


# --------------------------------------------------------------- les années

def test_une_annee_de_rendez_vous_individuels_est_proposee(admin_client, ctx):
    from app.bilans.services import BilansScope, list_exercice_years

    secteur = f"Rdv{_suf()}"
    _seance(secteur, rdv=date(2003, 5, 6))
    assert 2003 in list_exercice_years(BilansScope(secteurs=[secteur]))
    assert admin_client.get("/bilans/lourds?year=2003").status_code == 200


@pytest.mark.parametrize("porte", ["/bilans/lourds", "/bilans/lourds/export.docx"])
def test_une_annee_vide_est_annoncee(admin_client, ctx, porte):
    r = admin_client.get(f"{porte}?year=1987", follow_redirects=True)
    page = r.get_data(as_text=True)
    assert r.request.args["year"] == str(date.today().year)
    assert "aucun financement en 1987" in page


# ------------------------------------------------------------- les secteurs

def test_un_secteur_actif_sans_subvention_est_dans_le_detail(admin_client, ctx):
    from app.bilans.services import BilansScope, compute_bilans_lourds, list_secteurs

    actif, a_venir, annule = (f"{x}{_suf()}" for x in ("Actif", "Avenir", "Annule"))
    _seance(actif, jour=date(2004, 3, 4), venus=[(_personne(), "present")])
    _seance(annule, jour=date(2004, 3, 5), statut="annulee")
    _seance(a_venir, jour=date.today() + timedelta(days=3))

    tous = BilansScope(secteurs=None)
    secteurs = list_secteurs(2004, tous)
    assert actif in secteurs and annule not in secteurs
    assert a_venir not in list_secteurs((date.today() + timedelta(days=3)).year, tous)

    bilan = compute_bilans_lourds(2004, tous)
    assert next(x for x in bilan["par_secteur"] if x["secteur"] == actif)["nb_presences"] == 1
    for cle in ("nb_sessions", "nb_presences"):
        assert sum(x[cle] for x in bilan["par_secteur"]) == bilan["activite"][cle], "le détail tombe sur le total"

    page = admin_client.get(f"/bilans/secteur?year=2004&secteur={actif}").get_data(as_text=True)
    assert actif in page


def test_un_responsable_ne_voit_que_son_secteur(ctx):
    from app.bilans.services import BilansScope, list_secteurs

    mien, autre = f"Mien{_suf()}", f"Autre{_suf()}"
    for s in (mien, autre):
        _seance(s, jour=date(2004, 6, 1))
    assert list_secteurs(2004, BilansScope(secteurs=[mien])) == [mien]
    assert list_secteurs(2004, BilansScope(secteurs=[])) == []


# ------------------------------------------------------------------- Hart

@pytest.mark.parametrize("demande, attendu", [
    ("annee=2012&comparer=1", "01/01/2011 au 31/12/2011"),
    ("annee=2012&comparer=1&cmp_from=&cmp_to=", "01/01/2011 au 31/12/2011"),
    ("annee=2012&comparer=1&cmp_from=2010-01-01&cmp_to=", "01/01/2011 au 31/12/2011"),
    ("from=2012-02-29&to=2012-06-30&comparer=1", "28/02/2011 au 30/06/2011"),
    ("annee=2012&comparer=1&cmp_from=2009-01-01&cmp_to=2009-06-30", "01/01/2009 au 30/06/2009"),
    ("annee=2012&comparer=1&cmp_annee=2008", "01/01/2008 au 31/12/2008"),
])
def test_hart_compare_a_lannee_davant(admin_client, demande, attendu):
    page = admin_client.get(f"/hart?{demande}").get_data(as_text=True)
    assert f"Comparé à la période du {attendu}." in page


def test_hart_ne_compte_que_les_venues(ctx):
    from app.extensions import db
    from app.models import HartEvaluation
    from app.services.hart import evaluation_due, nb_seances_depuis, stats_collectives

    secteur, p, excuse = f"Hart{_suf()}", _personne(), _personne()
    db.session.add(HartEvaluation(participant_id=p.id, niveau=4, type_evaluation="initiale",
                                  date_evaluation=date(2012, 1, 1)))
    for jour in range(1, 5):
        _seance(secteur, jour=date(2012, 3, jour), venus=[(p, "present")])
    _seance(secteur, jour=date(2012, 3, 10), venus=[(p, "absent_excuse"), (excuse, "absent_excuse")])
    _seance(secteur, jour=date(2012, 3, 11), statut="annulee", venus=[(p, "present"), (excuse, "present")])
    _seance(secteur, jour=date.today() + timedelta(days=4), venus=[(p, "present")])
    assert nb_seances_depuis(p.id, date(2012, 1, 1)) == 4
    assert evaluation_due(p.id) is None, "quatre venues : pas encore cinq"
    assert stats_collectives(secteur, date(2012, 1, 1), date(2012, 12, 31))["total_actifs"] == 1

    _seance(secteur, jour=date(2012, 3, 12), venus=[(p, "retard")])
    assert evaluation_due(p.id)["motif"] == "suivi"


def test_hart_ne_reclame_rien_pour_les_excuses(ctx):
    from app.services.hart import evaluations_dues_pour_session

    venu, excuse = _personne(), _personne()
    s = _seance(f"Hart{_suf()}", jour=date(2012, 4, 1), venus=[(venu, "present"), (excuse, "absent_excuse")])
    assert [d["participant"].id for d in evaluations_dues_pour_session(s)] == [venu.id]
    annulee = _seance(f"Hart{_suf()}", jour=date(2012, 4, 2), statut="annulee", venus=[(venu, "present")])
    assert evaluations_dues_pour_session(annulee) == []
