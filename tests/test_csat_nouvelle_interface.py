"""« Envoyer à CSAT » dans la nouvelle interface : ce qui est compté part,
une seule fois, et l'écran complet reste joignable."""
import csv
import datetime as dt
import io
import re
import uuid

import pytest

from tests.test_export_contacts_emailing import _login_role


@pytest.fixture()
def jeu(app):
    """Un atelier de cette année scolaire (deux venus, un excusé) et une
    personne venue l'an dernier seulement."""
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, SessionActivite
    from app.services.cotisations import annee_scolaire_courante
    t = uuid.uuid4().hex[:6]
    an = annee_scolaire_courante()
    recent = max(dt.date(an, 9, 1), dt.date.today() - dt.timedelta(days=1))
    with app.app_context():
        a = AtelierActivite(nom=f"Jardin {t}", secteur=f"Csat{t}")
        db.session.add(a)
        db.session.flush()

        def seance(jour):
            s = SessionActivite(atelier_id=a.id, secteur=a.secteur, session_type="COLLECTIF", date_session=jour,
                                heure_debut="14:00", heure_fin="16:00")
            db.session.add(s)
            db.session.flush()
            return s
        ici, avant, apres = seance(recent), seance(dt.date(an, 3, 2)), seance(dt.date.today() + dt.timedelta(days=5))

        def personne(nom, s, genre=None, sorte="present"):
            p = Participant(nom=f"{nom}{t}", prenom="Léa", genre=genre, created_secteur=a.secteur)
            db.session.add(p)
            db.session.flush()
            db.session.add(PresenceActivite(session_id=s.id, participant_id=p.id, presence_type=sorte))
            return p.id
        personne("Une", ici, "F"), personne("Deux", ici, "H")
        personne("Excusee", ici, "F", "absent_excuse"), personne("Ancienne", avant)
        db.session.commit()
        return {"t": t, "a": a.id, "secteur": a.secteur, "ici": ici.id, "avant": avant.id, "apres": apres.id}


def _compte(app, mail, secteur):
    """Un compte borné à son secteur, sur la nouvelle interface."""
    from app.extensions import db
    from app.models import Permission, Role, User, UserDashboardPreference
    with app.app_context():
        # Les métiers livrés voient tous les secteurs : il faut un rôle qui ne les voit pas.
        if Role.query.filter_by(code="csat_son_secteur").first() is None:
            role = Role(code="csat_son_secteur", label="CSAT, son secteur")
            role.permissions = Permission.query.filter(Permission.code.in_(
                ["dashboard:view", "participants:view", "emargement:view"])).all()
            db.session.add(role)
            db.session.commit()
    c = _login_role(app, mail, "csat_son_secteur", secteur=secteur)
    with app.app_context():
        u = User.query.filter_by(email=mail).one()
        pref = UserDashboardPreference.query.filter_by(user_id=u.id).first() or UserDashboardPreference(user_id=u.id)
        pref.interface = "nouvelle"
        db.session.add(pref)
        db.session.commit()
    return c


@pytest.fixture()
def anim(app, jeu):
    return _compte(app, f"csat-ni-{jeu['t']}@example.org", jeu["secteur"])


def _page(c, **args):
    r = c.get("/participants/export-csat", query_string=args)
    assert r.status_code == 200
    return r.get_data(as_text=True)


def _champs(page, action):
    """Les champs cachés du formulaire : ce que le bouton envoie vraiment."""
    bloc = next(b for b in re.findall(r"<form.*?</form>", page, re.S) if action in b)
    return [(n, v) for n, v in re.findall(r'type="hidden" name="(\w+)" value="([^"]*)"', bloc)]


def _poster(c, url, champs):
    donnees = {}
    for n, v in champs:
        donnees.setdefault(n, []).append(v)
    return c.post(url, data=donnees)


def test_ce_qui_est_compte_part_une_seule_fois(anim, jeu):
    page = _page(anim)
    assert "2 personnes à envoyer" in page and "2 sans date de naissance" in page
    envoi = _champs(page, 'name="nouveaux" value="1"')
    r = _poster(anim, "/participants/export-csat.csv", envoi)
    lignes = list(csv.reader(io.StringIO(r.data.decode("utf-8-sig")), delimiter=";"))[1:]
    assert sorted((l[0], l[3]) for l in lignes) == [(f"Deux{jeu['t']}", "M"), (f"Une{jeu['t']}", "F")]

    page = _page(anim)
    assert "Tout le monde est déjà parti" in page and 'name="nouveaux" value="1"' not in page
    # Un second clic revient à l'écran simple et le dit.
    r = _poster(anim, "/participants/export-csat.csv", envoi)
    assert r.status_code == 302
    assert "déjà parties à CSAT" in anim.get(r.headers["Location"]).get_data(as_text=True)
    # L'import a échoué là-bas : tout le monde se reprend.
    r = _poster(anim, "/participants/export-csat.csv", _champs(page, 'name="nouveaux" value="0"'))
    assert r.data.decode("utf-8-sig").count(jeu["t"]) == 2


def test_periode_et_ateliers(anim, jeu):
    from app.services.cotisations import annee_scolaire_courante
    an = annee_scolaire_courante()
    page = _page(anim, du=f"{an - 1}-09-01", au=f"{an}-08-31")
    assert "1 personne à envoyer" in page and f"Ancienne{jeu['t']}" in page
    assert "3 personnes à envoyer" in _page(anim, du="2000-01-01")
    assert f"Jardin {jeu['t']}" in _page(anim, atelier_id=jeu["a"])
    page = _page(anim, du="1990-01-01", au="1990-12-31")
    assert "Personne à envoyer" in page and "Du 1er janvier 1990 au 31 décembre 1990" in page


def test_les_seances_a_venir_attendent(app, anim, jeu):
    """Une séance à venir peut encore bouger : elle ne part pas d'ici."""
    from app.extensions import db
    from app.models import SessionActivite
    page = _page(anim)
    assert "1 nouvelle séance" in page
    url = f"/activite/atelier/{jeu['a']}/sessions/actions"
    r = _poster(anim, url, _champs(page, url))
    assert r.status_code == 200 and "spreadsheetml" in r.headers["Content-Type"]
    with app.app_context():
        envoyees = {i for i in (jeu["ici"], jeu["avant"], jeu["apres"]) if db.session.get(SessionActivite, i).exported_csat_at}
    assert envoyees == {jeu["ici"]}
    assert "nouvelle séance" not in _page(anim)


def test_reconnaitre_les_personnes_deja_dans_csat(anim, jeu):
    contenu = f"Nom;Prénom\nUNE{jeu['t']};Lea\nInconnue{jeu['t']};Zoé\n".encode()
    r = anim.post("/participants/export-csat", data={"fichier": (io.BytesIO(contenu), "x.csv")},
                  content_type="multipart/form-data")
    page = r.get_data(as_text=True)
    assert "1 personne de CSAT retrouvée ici" in page and "1 personne de CSAT sans fiche ici" in page
    assert "1 personne à envoyer" in page


def test_l_ecran_complet_reste_complet(anim, jeu):
    page = _page(anim, vue="complete")
    assert "1. Période et ateliers" in page and page.count('name="vue" value="complete"') == 3
    r = anim.post("/participants/export-csat", data={"vue": "complete"})
    assert "vue=complete" in r.headers["Location"]


def test_on_le_trouve(app, anim, jeu):
    with app.test_request_context():
        from flask import url_for
        pages = url_for("nouvelle.toutes_les_pages")
    assert "Envoyer à CSAT" in anim.get(pages).get_data(as_text=True)
    assert f"/participants/export-csat?atelier_id={jeu['a']}" in anim.get(f"/activite/atelier/{jeu['a']}/sessions").get_data(as_text=True)


def test_un_autre_secteur_ne_voit_rien(app, jeu):
    page = _page(_compte(app, f"csat-autre-{uuid.uuid4().hex[:6]}@example.org", f"Autre{uuid.uuid4().hex[:6]}"),
                 du="2000-01-01", atelier_id=jeu["a"])
    assert "Personne à envoyer" in page and jeu["t"] not in page
