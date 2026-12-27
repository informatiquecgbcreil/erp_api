"""Tests de l'aide intégrée : registre contextuel, bandeau, notice."""


def test_chaque_cle_du_registre_correspond_a_une_vraie_page(app):
    """Verrou anti-divergence : si une page est renommée ou supprimée,
    l'aide qui la référence doit être mise à jour (sinon la CI casse)."""
    from app.aide.contenu import AIDE_PAGES

    endpoints = set(app.view_functions.keys())
    inconnus = sorted(set(AIDE_PAGES) - endpoints)
    assert not inconnus, f"Aide référençant des pages inexistantes : {inconnus}"


def test_contenu_aide_complet(app):
    """Chaque entrée d'aide a un titre et un résumé non vides."""
    from app.aide.contenu import AIDE_PAGES, NOTICE

    for endpoint, aide in AIDE_PAGES.items():
        assert aide.get("titre"), f"{endpoint}: titre manquant"
        assert aide.get("resume"), f"{endpoint}: résumé manquant"

    assert len(NOTICE) >= 8, "la notice doit couvrir tous les grands modules"
    for chapitre in NOTICE:
        assert chapitre["id"] and chapitre["titre"] and chapitre["sections"], (
            f"chapitre incomplet : {chapitre.get('titre')}"
        )
        for titre, paragraphes in chapitre["sections"]:
            assert titre and paragraphes, f"section vide dans {chapitre['titre']}"


def test_couverture_phase2(app):
    """La phase 2 couvre largement les modules secondaires et ajoute des chapitres."""
    from app.aide.contenu import AIDE_PAGES, NOTICE

    assert len(AIDE_PAGES) >= 60, "le registre doit couvrir l'essentiel des pages métier"

    # Quelques modules secondaires clés doivent être documentés
    for endpoint in [
        "pedagogie.index", "partenaires.orientations", "quartiers.index",
        "questionnaires.index", "insertion.index", "previsionnel.index",
        "bilans.bilan_secteur", "admin.droits", "admin.instance_settings",
    ]:
        assert endpoint in AIDE_PAGES, f"page secondaire non documentée : {endpoint}"

    ids = {c["id"] for c in NOTICE}
    assert {"pedagogie", "partenaires", "configuration"} <= ids


def test_pas_de_doublon_dans_le_registre():
    """Le fichier source ne doit pas redéfinir deux fois la même clé."""
    import ast

    from app.aide import contenu

    # Le registre est écrit « AIDE_PAGES: dict[...] = {...} » : pour Python,
    # c'est une affectation ANNOTÉE. Ce test ne cherchait que les affectations
    # simples, ne trouvait donc rien, et passait sans rien vérifier.
    arbre = ast.parse(open(contenu.__file__, encoding="utf-8").read())
    registres = [
        noeud.value for noeud in arbre.body
        if isinstance(noeud, ast.AnnAssign) and getattr(noeud.target, "id", None) == "AIDE_PAGES"
    ]
    assert len(registres) == 1, "registre AIDE_PAGES introuvable : ce test ne vérifierait plus rien"
    cles = [k.value for k in registres[0].keys if isinstance(k, ast.Constant)]
    doublons = {c for c in cles if cles.count(c) > 1}
    assert not doublons, f"clés en double dans AIDE_PAGES : {doublons}"


def test_notice_accessible_et_complete(admin_client):
    r = admin_client.get("/aide/")
    assert r.status_code == 200
    page = r.get_data(as_text=True)
    assert "Notice d'utilisation" in page
    for attendu in ["Démarrer", "participants", "émargement", "SENACS", "Purge RGPD", "sauvegarde"]:
        assert attendu.lower() in page.lower(), f"la notice doit parler de : {attendu}"


def test_notice_refusee_aux_anonymes(client):
    assert client.get("/aide/").status_code == 302


def test_bandeau_comprendre_cette_page(admin_client):
    r = admin_client.get("/dashboard")
    page = r.get_data(as_text=True)
    assert '<section class="aide-page' in page
    assert "À quoi sert cette page ?" in page
    assert "Le tableau de bord" in page


def test_bandeau_absent_sur_page_non_referencee(admin_client):
    r = admin_client.get("/rbac-test")
    assert r.status_code == 200
    assert '<section class="aide-page' not in r.get_data(as_text=True)


def test_bouton_aide_dans_entete(admin_client):
    page = admin_client.get("/dashboard").get_data(as_text=True)
    assert "/aide/" in page
    assert "❓ Aide" in page


def test_infobulles_sur_pages_cles(app, admin_client):
    with app.app_context():
        from app.extensions import db
        from app.models import Subvention

        sub = Subvention.query.filter_by(nom="Sub test aide").first()
        if sub is None:
            sub = Subvention(nom="Sub test aide", secteur="Familles", annee_exercice=2026)
            db.session.add(sub)
            db.session.commit()
        sub_id = sub.id

    page = admin_client.get(f"/subvention/{sub_id}/pilotage").get_data(as_text=True)
    assert "sollicité auprès du financeur" in page, "info-bulle du montant demandé attendue"

    page = admin_client.get("/participants/new").get_data(as_text=True)
    assert "statistiques CAF/SENACS" in page, "info-bulle du type de public attendue"

    page = admin_client.get("/quartiers/").get_data(as_text=True)
    assert "Quartier Prioritaire" in page, "info-bulle QPV attendue"


# ---------------------------------------------------------------------------
# Couverture : aucune page de travail sans sa fiche
# ---------------------------------------------------------------------------

#: Pages volontairement sans fiche. Pour en ajouter une ici, il faut une
#: raison qui tienne devant une secrétaire d'accueil, pas un manque de temps.
SANS_FICHE = {
    "aide.notice": "c'est l'aide elle-même",
    "auth.login": "personne n'est connecté : la page porte sa propre aide",
    "auth.password_reset_request": "personne n'est connecté",
    "auth.password_reset_token": "personne n'est connecté",
    "setup.wizard": "premier démarrage : la page s'explique étape par étape",
    "admin.debug_rbac": "diagnostic technique, hors du travail quotidien",
    "main.rbac_test": "diagnostic technique, hors du travail quotidien",
}


def _pages_dans_le_cadre(app):
    """Les adresses dont l'écran s'affiche dans le cadre commun (layout.html).

    Les pages sans cadre (kiosque, affiches, programme public) n'affichent pas
    le bandeau d'aide : elles ne sont pas concernées. Une vue délègue parfois
    le rendu à une fonction voisine, d'où la recherche en cascade.
    """
    import inspect
    import os
    import re

    dossier = os.path.join(app.root_path, app.template_folder)

    def dans_le_cadre(gabarit):
        chemin = os.path.join(dossier, gabarit)
        if not os.path.exists(chemin):
            return False
        with open(chemin, encoding="utf-8") as fichier:
            parent = re.search(r"\{%-?\s*extends\s+[\"']([^\"']+)", fichier.read())
        return bool(parent) and (parent[1] == "layout.html" or dans_le_cadre(parent[1]))

    def gabarits(fonction, vues):
        fonction = inspect.unwrap(fonction)
        if fonction in vues:
            return set()
        vues.add(fonction)
        try:
            source = inspect.getsource(fonction)
        except (OSError, TypeError):
            return set()
        trouves = set(re.findall(r"[\"']([\w/-]+\.html)[\"']", source))
        for nom in set(re.findall(r"\b(\w+)\(", source)):
            appelee = fonction.__globals__.get(nom)
            if inspect.isfunction(appelee) and (appelee.__module__ or "").startswith("app"):
                trouves |= gabarits(appelee, vues)
        return trouves

    adresses = {regle.endpoint for regle in app.url_map.iter_rules() if "GET" in regle.methods}
    return {
        adresse for adresse in adresses
        if any(dans_le_cadre(g) for g in gabarits(app.view_functions[adresse], set()))
    }


def test_chaque_page_a_sa_fiche(app):
    """Une page nouvelle arrive avec son « À quoi sert cette page ? »."""
    from app.aide.contenu import AIDE_PAGES

    pages = _pages_dans_le_cadre(app)
    # Garde-fou du garde-fou : si la recherche ne trouvait plus les pages, le
    # test passerait en silence (c'est arrivé au test des doublons ci-dessus).
    assert len(pages) > 200, "la recherche des pages ne fonctionne plus"

    oubliees = sorted(pages - set(AIDE_PAGES) - set(SANS_FICHE))
    assert not oubliees, (
        "Pages sans fiche d'aide, à ajouter dans app/aide/contenu.py : " + ", ".join(oubliees)
    )
    perimees = sorted(e for e in SANS_FICHE if e in AIDE_PAGES or e not in pages)
    assert not perimees, f"exceptions devenues inutiles dans SANS_FICHE : {perimees}"


def test_les_titres_distinguent_les_pages():
    """Le titre sert aussi au fil d'Ariane et à l'onglet du navigateur : deux
    pages différentes sous le même titre, et on ne sait plus où l'on est."""
    from app.aide.contenu import AIDE_PAGES

    vus: dict[str, dict] = {}
    for adresse, fiche in AIDE_PAGES.items():
        # Deux adresses de la même page partagent volontairement une fiche.
        assert vus.setdefault(fiche["titre"], fiche) is fiche, f"titre déjà pris : {adresse}"


def test_les_fiches_sont_bien_formees():
    """Une étape écrite comme un texte au lieu d'une liste s'afficherait
    lettre par lettre à l'écran."""
    from app.aide.contenu import AIDE_PAGES

    for adresse, fiche in AIDE_PAGES.items():
        assert set(fiche) <= {"titre", "resume", "etapes", "astuce"}, f"{adresse} : rubrique inconnue"
        assert isinstance(fiche.get("etapes", []), list), f"{adresse} : étapes mal écrites"
        assert all(isinstance(e, str) and e.strip() for e in fiche.get("etapes", [])), adresse
        assert "creil" not in str(fiche).lower(), f"{adresse} : fiche propre à un seul centre"


PAGES_TEMOINS = [
    ("/salles/", "Le plan de vos bâtiments"),
    ("/salles/disponibilite", "Donnez la date,"),
    ("/transitions/", "leurs présences alimentent cette page toutes seules"),
    ("/admin/modules", "Choisir les grandes parties"),
]


def test_la_fiche_s_affiche_dans_les_deux_presentations(app):
    # Un compte à part : la présentation choisie est retenue pour la personne
    # connectée, et les autres tests partagent le compte « admin_client ».
    from test_selecteur_ateliers import _client_role

    client, _ = _client_role(app, "admin_tech", None)
    for choix, encadre in [("ancienne", 'class="aide-page no-print"'), ("nouvelle", 'class="ni-aide no-print"')]:
        client.post("/nouvelle-interface", data={"choix": choix})
        for chemin, attendu in PAGES_TEMOINS:
            reponse = client.get(chemin)
            assert reponse.status_code == 200, (choix, chemin)
            page = reponse.get_data(as_text=True)
            assert encadre in page, (choix, chemin)
            assert attendu in page, (choix, chemin)
