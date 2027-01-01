"""La conversion Word → PDF par LibreOffice.

Une option mal écrite (« --env » au lieu de « -env ») faisait échouer TOUTES
les conversions, et aucun test ne lançait la commande. Ici, un faux LibreOffice
aussi strict que le vrai refuse toute option qu'il ne connaît pas ; quand le
vrai est installé, il est essayé aussi.
"""
import logging
import os
import sys
import uuid
from datetime import date

import pytest
from docx import Document

from app.activite.services import docx_utils

FAUX = '''#!{python}
import pathlib, sys, time
args = sys.argv[1:]
connues = {{"--headless", "--nologo", "--nolockcheck", "--norestore", "--convert-to", "--outdir"}}
for a in args:
    if a.startswith("-") and a not in connues and not a.startswith("-env:UserInstallation=file:///"):
        print("Error in option:", a, args[-1]); sys.exit(1)
mode = {mode!r}
if mode == "bloque":
    time.sleep(60)
if mode == "muet":
    sys.exit(0)
if mode == "panne":
    print("convert failed", args[-1]); sys.exit(1)
dossier = pathlib.Path(args[args.index("--outdir") + 1])
(dossier / (pathlib.Path(args[-1]).stem + ".pdf")).write_bytes(b"%PDF-faux")
'''


@pytest.fixture()
def faux_libreoffice(tmp_path, monkeypatch):
    if os.name == "nt":
        pytest.skip("le faux programme est un script Unix")

    def poser(mode="normal"):
        chemin = tmp_path / f"soffice-{mode}"
        chemin.write_text(FAUX.format(python=sys.executable, mode=mode))
        chemin.chmod(0o755)
        monkeypatch.setenv("LIBREOFFICE_PATH", str(chemin))

    return poser


def _word(dossier, nom="Émargement été n° 1.docx"):
    dossier.mkdir(exist_ok=True)
    doc = Document()
    doc.add_paragraph("Feuille de présence")
    doc.save(str(dossier / nom))
    return dossier / nom


def test_le_pdf_arrive_a_cote_du_word(app, tmp_path, faux_libreoffice):
    faux_libreoffice()
    source = _word(tmp_path / "Accès aux droits")
    pdf = docx_utils._try_docx_to_pdf(app, str(source))
    assert pdf == str(source.with_suffix(".pdf"))
    assert open(pdf, "rb").read().startswith(b"%PDF")
    # Aucun réglage de LibreOffice ne traîne dans les archives.
    assert sorted(p.name for p in source.parent.iterdir()) == sorted([source.name, source.with_suffix(".pdf").name])


@pytest.mark.parametrize("mode", ["panne", "muet"])
def test_un_ancien_pdf_ne_passe_pas_pour_le_nouveau(app, tmp_path, faux_libreoffice, mode):
    faux_libreoffice(mode)
    source = _word(tmp_path / "archives")
    source.with_suffix(".pdf").write_bytes(b"%PDF-hier")
    assert docx_utils._try_docx_to_pdf(app, str(source)) is None


def test_un_libreoffice_bloque_ne_bloque_pas_la_page(app, tmp_path, faux_libreoffice, monkeypatch):
    faux_libreoffice("bloque")
    monkeypatch.setattr(docx_utils, "DELAI_CONVERSION_PDF_S", 1)
    assert docx_utils._try_docx_to_pdf(app, str(_word(tmp_path / "archives"))) is None


def test_le_nom_de_la_personne_ne_part_pas_dans_le_journal(app, tmp_path, faux_libreoffice, caplog):
    faux_libreoffice("panne")
    source = _word(tmp_path / "bilans", "bilan_7_Zorglub_Zoe.docx")
    with caplog.at_level(logging.DEBUG, logger=app.logger.name):
        app.logger.addHandler(caplog.handler)
        try:
            docx_utils._try_docx_to_pdf(app, str(source))
        finally:
            app.logger.removeHandler(caplog.handler)
    assert "code 1" in caplog.text
    assert "Zorglub" not in caplog.text


@pytest.mark.skipif(docx_utils._find_soffice() is None, reason="LibreOffice absent")
def test_avec_le_vrai_libreoffice(app, tmp_path):
    source = _word(tmp_path / "Accès aux droits")
    pdf = docx_utils._try_docx_to_pdf(app, str(source))
    assert pdf and open(pdf, "rb").read(5) == b"%PDF-"


def _seance(db):
    from app.models import AtelierActivite, Participant, PresenceActivite, SessionActivite

    s = uuid.uuid4().hex[:6]
    atelier = AtelierActivite(nom=f"PDF {s}", secteur="Numérique", type_atelier="COLLECTIF")
    db.session.add(atelier)
    db.session.flush()
    seance = SessionActivite(atelier_id=atelier.id, secteur="Numérique", session_type="COLLECTIF",
                             date_session=date(2026, 3, 4), heure_debut="10:00", heure_fin="12:00")
    personne = Participant(nom=f"Pdf{s}", prenom="Ada", created_secteur="Numérique")
    db.session.add_all([seance, personne])
    db.session.flush()
    db.session.add(PresenceActivite(session_id=seance.id, participant_id=personne.id))
    db.session.commit()
    return seance.id, personne.id


def test_la_feuille_et_le_bilan_sortent_en_pdf(app, admin_client, faux_libreoffice):
    faux_libreoffice()
    from app.extensions import db

    with app.app_context():
        seance, personne = _seance(db)
    for adresse in (f"/activite/session/{seance}/archive/pdf", f"/stats/pedagogie/participant/{personne}/bilan"):
        r = admin_client.get(adresse)
        assert r.status_code == 200, adresse
        assert r.data.startswith(b"%PDF"), adresse


def test_sans_libreoffice_le_message_dit_quoi_faire(app, admin_client, monkeypatch):
    from app.extensions import db

    monkeypatch.setattr(docx_utils, "_find_soffice", lambda: None)
    with app.app_context():
        seance, personne = _seance(db)
    page = admin_client.get(f"/activite/session/{seance}/archive/pdf", follow_redirects=True).get_data(as_text=True)
    assert "LibreOffice, un logiciel gratuit" in page
    assert "prenez la version Word" in page
    # Le bilan n'a pas d'autre bouton : il sort en Word.
    r = admin_client.get(f"/stats/pedagogie/participant/{personne}/bilan")
    assert r.status_code == 200
    assert r.data.startswith(b"PK")
    assert ".docx" in r.headers["Content-Disposition"]


def test_un_contrat_de_salle_passe_par_la_meme_conversion(app, tmp_path, faux_libreoffice):
    from app.services.documents_salles import ecrire

    faux_libreoffice()
    with app.app_context():
        _word_, pdf = ecrire(Document(), str(tmp_path / "salles"), "contrat_LOC-2026-0001")
    assert pdf and os.path.exists(pdf)
