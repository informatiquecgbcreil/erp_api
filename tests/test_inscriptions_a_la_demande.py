"""Lire une personne ne va plus chercher ses inscriptions annuelles pour rien.

Chaque écran qui affichait des personnes ou des familles lisait aussi tous
leurs bulletins, sans s'en servir. Ils se lisent maintenant à la demande, et
une fiche supprimée laisse toujours les bulletins des autres en place.
"""
import uuid
from datetime import date

import pytest
from test_impayes_qualite_rapides import _questions

ANNEE = 2006  # année scolaire qu'aucune autre suite n'utilise


@pytest.fixture
def famille(app):
    """Une mère et sa fille, inscrites ensemble par un seul bulletin."""
    from app.extensions import db
    from app.models import Foyer, InscriptionAnnuelle, InscriptionAnnuelleMembre, Participant

    tag = "Dem" + uuid.uuid4().hex[:8]
    with app.app_context():
        foyer = Foyer(nom="Foyer " + tag)
        db.session.add(foyer)
        db.session.flush()
        mere = Participant(nom=tag, prenom="Ana", foyer_id=foyer.id, created_secteur=tag)
        fille = Participant(nom=tag, prenom="Lou", foyer_id=foyer.id, created_secteur=tag)
        db.session.add_all([mere, fille])
        db.session.flush()
        b = InscriptionAnnuelle(annee_scolaire=ANNEE, prenom="Ana", nom=tag, date_inscription=date.today(), type_inscription="familiale",
                                participant_id=mere.id, foyer_id=foyer.id, created_secteur=tag, secteur_orienteur=tag)
        b.membres.append(InscriptionAnnuelleMembre(prenom="Lou", nom=tag, ordre=0, participant_id=fille.id))
        db.session.add(b)
        db.session.commit()
        return {"tag": tag, "foyer": foyer.id, "mere": mere.id, "fille": fille.id, "bulletin": b.id}


def test_les_inscriptions_ne_se_lisent_que_si_on_les_demande(app, famille):
    from app.extensions import db
    from app.models import Foyer, Participant

    with app.app_context():
        with _questions(app) as lues:
            gens = Participant.query.filter_by(nom=famille["tag"]).order_by(Participant.prenom).all()
            foyer = db.session.get(Foyer, famille["foyer"])
        assert len(gens) == 2 and not [q for q in lues if "inscription_annuelle" in q], lues
        # Et les liens fonctionnent toujours pour qui en a besoin.
        mere, fille = gens
        assert [b.id for b in mere.inscriptions_annuelles] == [famille["bulletin"]]
        assert [m.inscription_id for m in fille.inscriptions_annuelles_membre] == [famille["bulletin"]]
        assert [b.id for b in foyer.inscriptions_annuelles] == [famille["bulletin"]]


def test_supprimer_la_fiche_d_un_enfant_garde_le_bulletin_de_la_famille(app, famille):
    from app.extensions import db
    from app.models import InscriptionAnnuelle, Participant
    from app.services.participant_suppression import supprimer_definitivement

    with app.app_context():
        supprimer_definitivement(db.session.get(Participant, famille["fille"]))
        db.session.commit()
    with app.app_context():
        assert db.session.get(Participant, famille["fille"]) is None
        bulletin = db.session.get(InscriptionAnnuelle, famille["bulletin"])
        assert bulletin.participant_id == famille["mere"]
        # La place reste comptée dans la famille, sans lien ni prénom.
        [place] = bulletin.membres
        assert place.participant_id is None and place.prenom != "Lou"


def test_supprimer_la_fiche_de_la_mere_emporte_son_bulletin(app, famille):
    from app.extensions import db
    from app.models import InscriptionAnnuelle, Participant
    from app.services.participant_suppression import supprimer_definitivement

    with app.app_context():
        supprimer_definitivement(db.session.get(Participant, famille["mere"]))
        db.session.commit()
    with app.app_context():
        assert db.session.get(Participant, famille["mere"]) is None
        assert db.session.get(InscriptionAnnuelle, famille["bulletin"]) is None
        assert db.session.get(Participant, famille["fille"]) is not None


def test_supprimer_une_famille_vide_detache_le_bulletin(app, famille):
    from app.extensions import db
    from app.models import Foyer, InscriptionAnnuelle, Participant
    from app.services.cotisations import detacher_du_foyer

    with app.app_context():
        for qui in ("mere", "fille"):
            detacher_du_foyer(db.session.get(Participant, famille[qui]))
    with app.app_context():
        assert db.session.get(Foyer, famille["foyer"]) is None
        assert db.session.get(InscriptionAnnuelle, famille["bulletin"]).foyer_id is None
