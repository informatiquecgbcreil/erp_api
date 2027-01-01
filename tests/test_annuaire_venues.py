"""La colonne « Venues » de l'annuaire dit combien de fois la personne est venue.

Elle affichait « — » pour tout le monde, et le résumé « Avec historique : 0 »
même quand les gens venaient chaque semaine. Elle donne désormais le même
nombre que la fiche, avec la règle des bilans.
"""
import re
import uuid
from datetime import date, timedelta

import pytest

HIER, DEMAIN = date.today() - timedelta(days=1), date.today() + timedelta(days=1)


@pytest.fixture()
def gens(app):
    from app.extensions import db
    from app.models import AtelierActivite, Participant, PresenceActivite, SessionActivite

    tag = uuid.uuid4().hex[:10]
    ici, ailleurs = "Ici-" + tag, "Ailleurs-" + tag
    with app.app_context():
        fiches = {nom: Participant(nom=nom + tag, prenom="Ana", ville=tag, genre="Femme", date_naissance=date(1980, 1, 1),
                                   created_secteur=ici) for nom in ("Assidue", "Excusee", "Jamais")}
        ateliers = {s: AtelierActivite(nom="Atelier " + s, secteur=s) for s in (ici, ailleurs)}
        corbeille = AtelierActivite(nom="Corbeille " + tag, secteur=ici, is_deleted=True)
        db.session.add_all([*fiches.values(), *ateliers.values(), corbeille])
        db.session.flush()

        def seance(personne, atelier, etat="present", jour=HIER, **champs):
            s = SessionActivite(atelier_id=atelier.id, secteur=atelier.secteur, session_type="COLLECTIF",
                                date_session=jour, **{"statut": "realisee", **champs})
            db.session.add(s)
            db.session.flush()
            db.session.add(PresenceActivite(session_id=s.id, participant_id=fiches[personne].id, presence_type=etat))

        seance("Assidue", ateliers[ici])
        seance("Assidue", ateliers[ici], "retard")
        seance("Assidue", ateliers[ailleurs])
        # Rien de ce qui suit n'est une venue.
        seance("Assidue", ateliers[ici], "excuse")
        seance("Assidue", ateliers[ici], statut="annulee")
        seance("Assidue", ateliers[ici], jour=DEMAIN)
        seance("Assidue", ateliers[ici], is_deleted=True)
        seance("Assidue", corbeille)
        seance("Excusee", ateliers[ici], "excuse")
        db.session.commit()
        return {"tag": tag, "ici": ici, "ids": {nom: p.id for nom, p in fiches.items()}}


def _lire(client, gens, **args):
    r = client.get("/participants/", query_string={"ville": gens["tag"], **args})
    assert r.status_code == 200
    texte = r.get_data(as_text=True)
    lignes = dict(re.findall(rf"<td><strong>(\w+){gens['tag']}</strong>.*?<td><strong>(\d+)</strong><span class=\"muted\"> venues?<",
                             texte, re.S))
    resume = dict(re.findall(r'metric-label">([^<]+)</div><div class="metric-value">(\d+)', texte))
    return texte, lignes, resume


def _sur_la_fiche(client, numero):
    texte = client.get(f"/participants/{numero}/synthese").get_data(as_text=True)
    return re.search(r'Présences</div><div class="value">(\d+)<', texte).group(1)


@pytest.mark.parametrize("filtre", [{}, {"genre_group": "femmes"}])
def test_seules_les_venues_comptent_comme_sur_la_fiche(admin_client, gens, filtre):
    texte, lignes, resume = _lire(admin_client, gens, **filtre)
    assert lignes == {"Assidue": "3", "Excusee": "0", "Jamais": "0"}
    assert resume["Déjà venues"] == "1" and resume["Personnes trouvées"] == "3"
    for nom, nombre in lignes.items():
        assert _sur_la_fiche(admin_client, gens["ids"][nom]) == nombre, nom
    # Même nombre sur les cartes du téléphone.
    cartes = re.findall(r"<dt>Venues</dt><dd><strong>(\d+)</strong> (venues?)<", texte)
    assert sorted(cartes) == [("0", "venue"), ("0", "venue"), ("3", "venues")]


def test_qui_ne_voit_quun_secteur_ne_lit_que_ses_venues(app, gens):
    from app.extensions import db
    from app.models import Permission, Role, User

    tag = gens["tag"]
    with app.app_context():
        role = Role(code="borne-" + tag, label="Borné", permissions=[Permission.query.filter_by(code="participants:view").one()])
        u = User(email=f"{tag}@ex.org", nom="Borné", secteur_assigne=gens["ici"], roles=[role])
        u.set_password("pw-test-123")
        db.session.add_all([role, u])
        db.session.commit()
    c = app.test_client()
    c.post("/", data={"email": f"{tag}@ex.org", "password": "pw-test-123"})
    texte, lignes, _ = _lire(c, gens)
    assert lignes["Assidue"] == "2" == _sur_la_fiche(c, gens["ids"]["Assidue"])
    assert f"dans votre secteur ({gens['ici']})" in texte
