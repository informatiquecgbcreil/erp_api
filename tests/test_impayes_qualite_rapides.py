"""Impayés et qualité des données restent rapides quand le centre grossit.

Les impayés relisaient chaque famille une par une (4 200 questions à la base
pour 600 foyers, jusqu'à 4 secondes) ; la qualité des données chargeait toutes
les présences d'une séance pour savoir s'il y en avait une.
"""
import uuid
from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from sqlalchemy import event

ANNEE = 2009  # année scolaire qu'aucune autre suite n'utilise


@contextmanager
def _questions(app):
    from app.extensions import db

    compte = []

    def noter(*args):
        compte.append(args[2])

    with app.app_context():
        moteur = db.engine
    event.listen(moteur, "before_cursor_execute", noter)
    try:
        yield compte
    finally:
        event.remove(moteur, "before_cursor_execute", noter)


def _familles(app, nombre, secteur):
    """Un couple par foyer : Zoé d'abord créée, Ana représentative par l'alphabet."""
    from app.extensions import db
    from app.models import Cotisation, Foyer, Participant

    with app.app_context():
        foyers = [Foyer(nom=f"Foyer {secteur} {n}") for n in range(nombre)]
        db.session.add_all(foyers)
        db.session.flush()
        for n, f in enumerate(foyers):
            db.session.add_all([
                Participant(nom=f"Zoe{n}-{secteur}", prenom="Z", foyer_id=f.id, created_secteur=secteur),
                Participant(nom=f"Ana{n}-{secteur}", prenom="A", foyer_id=f.id, created_secteur="Autre-" + secteur),
                Cotisation(annee_scolaire=ANNEE, type_cotisation="adhesion_familiale", foyer_id=f.id, montant_du=10 + n,
                           date_reference=date(ANNEE, 9, 10))])
        seul = Participant(nom="Seul-" + secteur, prenom="S", created_secteur=secteur)
        db.session.add(seul)
        db.session.flush()
        db.session.add(Cotisation(annee_scolaire=ANNEE, type_cotisation="participation", participant_id=seul.id,
                                  montant_du=5, date_reference=date(ANNEE, 9, 10)))
        db.session.commit()


def _nettoyer(app):
    from app.extensions import db
    from app.models import Cotisation

    with app.app_context():
        for c in Cotisation.query.filter_by(annee_scolaire=ANNEE):
            db.session.delete(c)
        db.session.commit()


def test_impayes_memes_familles_sans_question_par_famille(app, admin_client):
    _nettoyer(app)
    petit, grand = "Imp-" + uuid.uuid4().hex[:8], "Imp-" + uuid.uuid4().hex[:8]
    adresse = f"/impayes?annee={ANNEE}&vue=complete"
    _familles(app, 3, petit)
    admin_client.get(adresse)
    with _questions(app) as peu:
        assert admin_client.get(adresse).status_code == 200
    _familles(app, 40, grand)
    with _questions(app) as beaucoup:
        page = admin_client.get(adresse).get_data(as_text=True)
    assert len(beaucoup) <= len(peu) + 3, (len(peu), len(beaucoup))
    # La famille est représentée par son premier nom, dans l'ordre alphabétique.
    assert f"Ana39-{grand}" in page and f"Zoe39-{grand}" not in page
    # Le filtre par secteur regarde tous les membres de la famille.
    page = admin_client.get(f"{adresse}&secteur={grand}").get_data(as_text=True)
    assert f"Ana0-{grand}" in page and "Seul-" + grand in page and petit not in page
    _nettoyer(app)


def _centre(app, nombre, tag):
    """De quoi faire parler tous les contrôles, ``nombre`` fois."""
    from app.extensions import db
    from app.models import (AtelierActivite, ChargeProjet, Depense, LigneBudget, OrientationAccesDroit, Participant,
                            PresenceActivite, Projet, Quartier, SessionActivite, Subvention)

    hier = date.today() - timedelta(days=1)
    with app.app_context():
        for n in range(nombre):
            nom = f"{tag}-{n}"
            p = Participant(nom="Q" + nom, prenom="Ana", quartier=Quartier(nom="Q" + nom, ville="V" + tag))
            projet = Projet(nom="Projet " + nom, secteur=tag)
            charge = ChargeProjet(projet=projet, libelle="Charge " + nom, montant_previsionnel=10)
            sub = Subvention(nom="Sub " + nom, secteur=tag, annee_exercice=ANNEE)
            db.session.add_all([p, projet, charge, sub])
            db.session.flush()
            ligne = LigneBudget(subvention_id=sub.id, nature="charge", compte="60", libelle="L", montant_base=1, montant_reel=1)
            ateliers = [AtelierActivite(nom=f"{genre} {nom}", secteur=tag) for genre in ("Vide", "Pleine")]
            db.session.add_all([ligne, *ateliers])
            db.session.flush()
            vide, pleine = (SessionActivite(atelier_id=a.id, secteur=tag, session_type="COLLECTIF", statut="realisee",
                                            date_session=hier) for a in ateliers)
            db.session.add_all([vide, pleine])
            db.session.flush()
            db.session.add_all([
                PresenceActivite(session_id=pleine.id, participant_id=p.id),
                OrientationAccesDroit(participant_id=p.id, domaine="autre", demande="Aide", date_orientation=hier, secteur=tag, statut="a_rappeler"),
                Depense(libelle="Ligne " + nom, montant=5, ligne_budget_id=ligne.id, statut="valide"),
                Depense(libelle="Projet " + nom, montant=5, charge_projet_id=charge.id, statut="valide")])
        db.session.commit()


def _controles(client, **filtres):
    import csv
    from io import StringIO

    texte = client.get("/qualite-donnees/export.csv", query_string=filtres).get_data().decode("utf-8-sig")
    lignes = {}
    for ligne in csv.DictReader(StringIO(texte), delimiter=";"):
        lignes.setdefault(ligne["Controle"], []).append(ligne["Element"])
    return lignes


@pytest.mark.parametrize("adresse", ["/qualite-donnees", "/qualite-donnees/export.csv"])
def test_qualite_sans_question_par_ligne(app, admin_client, adresse):
    _centre(app, 3, "Qual" + uuid.uuid4().hex[:8])
    admin_client.get(adresse)
    with _questions(app) as peu:
        assert admin_client.get(adresse).status_code == 200
    _centre(app, 30, "Qual" + uuid.uuid4().hex[:8])
    with _questions(app) as beaucoup:
        assert admin_client.get(adresse).status_code == 200
    # Les chargements groupés se font par lots de 500 : un centre plus gros en demande un peu plus.
    assert len(beaucoup) <= len(peu) + 8, (len(peu), len(beaucoup))


def test_qualite_dit_toujours_la_meme_chose(app, admin_client):
    tag = "Qual" + uuid.uuid4().hex[:8]
    _centre(app, 2, tag)
    lus = _controles(admin_client, q=tag)
    attendus = {
        "Participants sans contact": {f"Q{tag}-0 Ana", f"Q{tag}-1 Ana"},
        "Séances réalisées sans présence": {f"Vide {tag}-0", f"Vide {tag}-1"},
        "Dépenses sans justificatif": {f"Ligne {tag}-0", f"Ligne {tag}-1", f"Projet {tag}-0", f"Projet {tag}-1"},
        "Projets sans atelier lié": {f"Projet {tag}-0", f"Projet {tag}-1"},
        "À rappeler sans date": {f"Q{tag}-0 Ana", f"Q{tag}-1 Ana"},
    }
    for controle, elements in attendus.items():
        assert set(lus.get(controle, ())) == elements, controle
    # Le secteur d'une dépense vient de sa subvention ou de son projet.
    assert len(_controles(admin_client, secteur=tag)["Dépenses sans justificatif"]) == 4
