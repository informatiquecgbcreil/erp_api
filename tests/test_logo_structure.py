"""Le logo de la structure : visible là où on l'attend, absent s'il n'existe pas."""
import base64
from datetime import date
from uuid import uuid4

import pytest
from test_recu_et_impayes import _cotisation
from test_selecteur_ateliers import _client_role

from app.extensions import db
from app.models import Don, InscriptionAnnuelle, InstanceSettings, Projet, ProjetAction

IMAGE = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
STRUCTURE, APPLICATION = "/media/branding/structure-essai.png", "/media/branding/application-essai.png"


@pytest.fixture()
def logos(app, tmp_path, monkeypatch):
    """Pose un réglage de logos le temps d'un test ; les logos d'avant reviennent."""
    dossier = tmp_path / "branding"
    dossier.mkdir()
    for nom in ("structure-essai.png", "application-essai.png"):
        (dossier / nom).write_bytes(IMAGE)
    monkeypatch.setitem(app.config, "APP_UPLOAD_DIR", str(tmp_path))

    def regler(structure=None, application=None):
        with app.app_context():
            row = InstanceSettings.query.first()
            if row is None:
                row = InstanceSettings()
                db.session.add(row)
            avant = (row.organization_logo_path, row.app_logo_path)
            row.organization_logo_path = structure and structure.removeprefix("/media/")
            row.app_logo_path = application and application.removeprefix("/media/")
            db.session.commit()
            return avant

    avant = regler()
    yield regler
    regler(*("/media/" + a if a else None for a in avant))


@pytest.fixture()
def documents(app):
    """Un exemplaire de chaque document qu'on imprime ou qu'on remet."""
    d = _cotisation(app, montant_du=30.0, regle=30.0)
    jeton = uuid4().hex[:8]
    with app.app_context():
        projet = Projet(nom=f"Projet {jeton}", secteur="Numérique")
        inscription = InscriptionAnnuelle(annee_scolaire=2026, date_inscription=date(2026, 9, 2), nom=f"Logo{jeton}",
                                          prenom="Zoé", statut="en_attente", created_secteur="Numérique")
        db.session.add_all([projet, inscription])
        db.session.flush()
        action = ProjetAction(projet_id=projet.id, titre=f"Action {jeton}")
        # Une année lointaine : la numérotation des reçus n'a pas droit aux trous.
        don = Don(annee=1999, numero=f"1999-{jeton}", date_don=date(1999, 5, 4), montant=20,
                  donateur_nom=f"Don{jeton}")
        db.session.add_all([action, don])
        db.session.commit()
        return {
            "reçu de règlement": f"/participants/{d['pid']}/cotisation/{d['cid']}/recu",
            "reçu de don": f"/dons/{don.id}/recu",
            "fiche d'inscription": f"/inscriptions-annuelles/{inscription.id}/fiche",
            "fiche projet": f"/projets/{projet.id}/fiche",
            "fiche action": f"/projets/{projet.id}/actions/{action.id}/fiche",
            "passeport": f"/pedagogie/participant/{d['pid']}/passeport/feuille",
            "bilan des acquis": "/pedagogie/bilan",
        }


def _page(client, url):
    r = client.get(url)
    assert r.status_code == 200, url
    return r.get_data(as_text=True)


def test_le_logo_est_en_tete_des_documents(admin_client, logos, documents):
    marque = 'class="logo-structure"'
    for nom, url in documents.items():
        assert marque not in _page(admin_client, url), nom        # pas de logo : pas de trou

    logos(structure=STRUCTURE, application=APPLICATION)
    for nom, url in documents.items():
        page = _page(admin_client, url)
        assert page.count(marque) == 1 and f'{marque} src="{STRUCTURE}"' in page, nom

    # Un centre qui n'a déposé que le logo de l'application garde un en-tête.
    logos(application=APPLICATION)
    assert f'{marque} src="{APPLICATION}"' in _page(admin_client, documents["fiche projet"])


def test_le_logo_accueille_des_la_connexion(client, logos):
    assert "logo-structure" not in _page(client, "/")
    logos(structure=STRUCTURE)
    assert f'src="{STRUCTURE}"' in _page(client, "/")
    # Et l'image s'ouvre sans être connecté.
    r = client.get(STRUCTURE)
    assert r.status_code == 200 and r.data == IMAGE
    r.close()


def test_le_logo_dans_le_menu_des_deux_interfaces(app, logos):
    client, _ = _client_role(app, "direction", None)
    logos(structure=STRUCTURE)
    entete = _page(client, "/dashboard").split('<header class="topbar">')[1].split("</header>")[0]
    assert STRUCTURE in entete

    client.post("/nouvelle-interface", data={"choix": "nouvelle"})
    menu = _page(client, "/aujourdhui").split('id="ni-menu"')[1].split("</nav>")[0]
    assert f'class="ni-menu__logo"><img src="{STRUCTURE}"' in menu

    # Le logo de l'application reste où il était, à côté de son nom.
    logos(structure=STRUCTURE, application=APPLICATION)
    menu = _page(client, "/aujourdhui").split('id="ni-menu"')[1].split("</nav>")[0]
    assert STRUCTURE in menu and APPLICATION in menu
    logos()
    assert "ni-menu__logo" not in _page(client, "/aujourdhui")
