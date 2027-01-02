"""« Nouveaux » : première venue au centre dans la période, dans le périmètre affiché.

Deux erreurs corrigées : la page Statistiques annonçait à un secteur les
nouveaux de tout le centre, et l'analyse complémentaire comptait tout le monde
comme nouveau.
"""
import uuid
from datetime import date

import pytest

PERIODE = {"date_from": "2003-01-01", "date_to": "2003-12-31"}


@pytest.fixture(scope="module")
def jeu(app):
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, SessionActivite
    tag = uuid.uuid4().hex[:6]
    a, b = "Secteur-A-" + tag, "Secteur-B-" + tag
    with app.app_context():
        ateliers = {s: AtelierActivite(nom="Atelier " + s, secteur=s) for s in (a, b)}
        gens = {n: Participant(nom=f"{n}{tag}", prenom="P", created_secteur=a)
                for n in ("ancien", "nouveau", "ailleurs", "partout", "excuse", "transfuge")}
        db.session.add_all([*ateliers.values(), *gens.values()])
        db.session.flush()

        def venue(qui, secteur, jour, presence="present", statut="realisee"):
            s = SessionActivite(atelier_id=ateliers[secteur].id, secteur=secteur, date_session=jour,
                                session_type="COLLECTIF", statut=statut)
            db.session.add(s)
            db.session.flush()
            db.session.add(PresenceActivite(session_id=s.id, participant_id=gens[qui].id, presence_type=presence))

        venue("ancien", a, date(2002, 5, 1))
        venue("ancien", a, date(2003, 5, 1))
        venue("nouveau", a, date(2003, 5, 1))
        venue("nouveau", a, date(2003, 6, 1))
        venue("ailleurs", b, date(2003, 5, 1))
        venue("partout", a, date(2003, 5, 1))
        venue("partout", b, date(2003, 6, 1))
        # Venait déjà au centre, dans l'autre secteur : pas une nouvelle personne.
        venue("transfuge", b, date(2002, 5, 1))
        venue("transfuge", a, date(2003, 5, 1))
        # Excusé, puis séance annulée : jamais venu.
        venue("excuse", a, date(2003, 5, 1), presence="excuse")
        venue("excuse", a, date(2003, 6, 1), statut="annulee")
        db.session.commit()
        ids = {s: at.id for s, at in ateliers.items()}
    return {"a": a, "b": b, "ateliers": ids}


def _calculs(app, **filtres):
    from flask_login import login_user
    from app.models import User
    from app.statsimpact.engine import compute_magatomatique, compute_volume_activity_stats, normalize_filters
    from app.rbac import can
    with app.test_request_context():
        login_user(next(u for u in User.query.filter_by(actif=True).order_by(User.id)
                        if u.has_perm("scope:all_secteurs")))
        assert can("scope:all_secteurs")
        flt = normalize_filters(**filtres)
        return (compute_volume_activity_stats(flt)["kpi"],
                compute_magatomatique(flt, view="participants")["macro"]["kpis"])


def test_un_secteur_ne_compte_que_ses_nouveaux(app, jeu):
    for secteur, uniques, nouveaux in (("a", 4, 2), ("b", 2, 2)):
        kpi, analyse = _calculs(app, secteur=jeu[secteur], **PERIODE)
        assert (kpi["uniques"], kpi["new_participants"]) == (uniques, nouveaux), secteur
        # Les deux onglets disent la même chose.
        assert analyse["new_participants"] == nouveaux, secteur
        # « transfuge » venait déjà dans l'autre secteur : le centre le connaît, pas celui-ci.
        assert kpi["new_participants_secteur"] == analyse["new_participants_secteur"] == {"a": 3, "b": 2}[secteur]


def test_un_atelier_ne_compte_que_ses_nouveaux(app, jeu):
    kpi, analyse = _calculs(app, atelier_ids=[jeu["ateliers"][jeu["b"]]], **PERIODE)
    assert kpi["new_participants"] == analyse["new_participants"] == 2


def test_tout_le_centre_compte_chaque_personne_une_fois(app, jeu):
    """« partout » est nouveau dans les deux secteurs, mais une seule personne."""
    kpi, analyse = _calculs(app, **PERIODE)
    assert kpi["new_participants"] == analyse["new_participants"] == 3
    assert kpi["new_participants"] <= kpi["uniques"]
    assert kpi["new_participants_secteur"] is None


def test_l_annee_suivante_il_n_y_a_plus_de_nouveaux(app, jeu):
    kpi, _ = _calculs(app, secteur=jeu["a"], date_from="2003-05-15", date_to="2003-12-31")
    # « nouveau » revient en juin, mais il était déjà venu en mai.
    assert (kpi["uniques"], kpi["new_participants"]) == (1, 0)


def test_le_chiffre_affiche(admin_client, jeu):
    page = admin_client.get("/stats-impact/dashboard", query_string={"tab": "base", "secteur": jeu["a"], **PERIODE})
    assert "Nouveaux au centre : 2<br>Nouveaux dans le secteur : 3" in page.get_data(as_text=True)
