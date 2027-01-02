"""Le menu de la nouvelle interface.

Deux niveaux :

- sept entrées au plus, choisies selon le métier (``MENUS``) ;
- toutes les pages, rangées par thème (``THEMES``) : c'est le contenu de
  « Toutes les pages » et du menu expert.

Le métier ne donne qu'un ORDRE : une page n'est proposée que si le droit et
le module sont là. Les droits sont ceux que la page exige vraiment :
``tests/test_nouvelle_interface.py`` ouvre chaque lien, rôle par rôle, puis
droit par droit.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from flask import g, has_request_context, request, url_for
from werkzeug.routing import BuildError

from app.rbac import can


@dataclass(frozen=True)
class Page:
    nom: str
    endpoint: str
    #: Un seul de ces droits suffit. Vide : la page n'en demande pas.
    droits: tuple[str, ...] = ()
    #: Les mots que les gens tapent sans connaître le nom de la page.
    mots: str = ""
    args: dict = field(default_factory=dict, hash=False)
    ancre: str = ""

    def visible(self, permis=None) -> bool:
        """``permis`` : répondre pour un autre métier que celui de la personne connectée."""
        from app.services.modules import can_manage_modules, endpoint_module, module_enabled

        if permis is None and self.endpoint == "admin.modules":
            from flask_login import current_user
            return can_manage_modules(current_user)
        cle = endpoint_module(self.endpoint)
        if cle and not module_enabled(cle):
            return False
        return not self.droits or any((permis or can)(d) for d in self.droits)

    def lien(self) -> str | None:
        try:
            return url_for(self.endpoint, **self.args) + self.ancre
        except BuildError:
            return None


PERSONNES = ("participants:view", "participants:view_all")
STATS = ("statsimpact:view", "stats:view")
#: Ces deux pages rassemblent des documents : elles s'ouvrent dès qu'un seul
#: document est permis, et répondent « accès refusé » sinon.
DOCUMENTS = STATS + ("dashboard:view", "projets:view", "emargement:view", "partenaires:view", "questionnaires:view",
                     "bilans:view")
BILANS = DOCUMENTS + PERSONNES + ("subventions:view", "transitions:view", "quartiers:view", "salles:view",
                                  "inventaire:view", "pedagogie:view", "rh:view")

THEMES: list[tuple[str, str, list[Page]]] = [
    ("journee", "Ma journée", [
        Page("Aujourd'hui", "nouvelle.accueil", ("dashboard:view",), "accueil tableau de bord"),
        Page("À traiter", "main.suivi_rappels", ("dashboard:view",), "rappel urgent retard échéance"),
        Page("Qui est là maintenant ?", "nouvelle.presents_maintenant", ("emargement:view",),
             "présents incendie alarme évacuation sécurité"),
        Page("Mon agenda", "main.mon_agenda_calendrier", ("emargement:view",), "calendrier planning"),
        Page("Relier mon agenda", "main.mon_agenda", ("emargement:view",), "google apple synchroniser téléphone"),
        Page("Affiche du Wi-Fi", "nouvelle.affiche_wifi", ("dashboard:view",), "code internet connexion réseau imprimer"),
        Page("Pas à pas par métier", "main.parcours_metier", ("dashboard:view",), "parcours métiers guide débuter"),
        Page("Tableau de bord complet", "main.dashboard", ("dashboard:view",), "indicateurs graphiques budget",
             {"vue": "complete", "espace": "activites"}),
    ]),
    ("personnes", "Personnes", [
        Page("Participants", "participants.list_participants", PERSONNES, "habitant fiche adhérent annuaire usager ajouter nouvelle personne"),
        Page("Vue d'ensemble des publics", "main.hub_publics",
             PERSONNES + ("inscriptions_annuelles:view", "insertion:view", "quartiers:view"), "accueil publics"),
        Page("Inscriptions annuelles", "inscriptions_annuelles.index", ("inscriptions_annuelles:view",),
             "rentrée bulletin adhésion inscrire famille"),
        Page("Les moins de 18 ans", "nouvelle.mineurs", ("participants:view",),
             "enfant mineur parents autorisation accord signature urgence prévenir allergie"),
        Page("Insertion", "insertion.index", ("insertion:view",), "emploi parcours"),
        Page("Quartiers", "quartiers.index", ("quartiers:view",), "qpv ville"),
        Page("Carte des habitants", "quartiers.carte", ("quartiers:view",), "plan adresse"),
        Page("Participation des habitants", "main.hart_collectif", ("participants:view",), "pyramide hart"),
        Page("Bénévolat", "main.benevolat", ("participants:view",), "bénévole heures données"),
    ]),
    ("seances", "Séances et acquis", [
        Page("Séances et appel", "nouvelle.seances", ("emargement:view",),
             "présence émargement séance signature oublié rattraper aujourd'hui feuille imprimer"),
        Page("Ateliers", "activite.index", ("emargement:view", "ateliers:view"), "activité créer ajouter nouvel atelier séance planning"),
        Page("On ne les voit plus", "nouvelle.on_ne_les_voit_plus", ("emargement:view",),
             "absent décrocheur habitué relancer appeler"),
        Page("Affiche de la semaine", "nouvelle.programme_semaine", ("emargement:view",), "programme planning imprimer A4"),
        Page("Vue d'ensemble des activités", "main.hub_activites", ("emargement:view", "pedagogie:view") + STATS,
             "accueil activités"),
        Page("Apprentissages", "pedagogie.index", ("pedagogie:view",), "passeport compétence évaluer pédagogie"),
        Page("Suivi pédagogique", "pedagogie.suivi_pedagogique", ("pedagogie:view",), "progrès"),
        Page("Bilan des acquis", "pedagogie.bilan_acquis", ("pedagogie:view",), "preuve progrès évaluation"),
    ]),
    ("salles", "Salles et matériel", [
        Page("Planning des salles", "salles.planning", ("salles:view",), "réserver occupation"),
        Page("Qui est libre ?", "salles.disponibilite", ("salles:view",), "salle disponible réserver"),
        Page("Salles et espaces", "salles.index", ("salles:view",), "bâtiment"),
        Page("Mises à disposition", "salles.reservations", ("locations:view",), "location prêt clés association"),
        Page("Impayés et cautions", "salles.impayes", ("locations:view",), "location dette"),
        Page("Bilan d'occupation", "salles.bilan", ("salles:view",), "salles chiffres"),
        Page("Inventaire du matériel", "inventaire_materiel.list_items", ("inventaire:view",),
             "ordinateur tablette équipement"),
        Page("Vue d'ensemble des ressources", "main.hub_ressources",
             ("inventaire:view", "partenaires:view", "participants:view", "subventions:view", "stats:view", "dons:view",
              "rh:view"), "accueil ressources"),
    ]),
    ("partenaires", "Partenaires", [
        Page("Annuaire des partenaires", "partenaires.index", ("partenaires:view",), "association contact orientation"),
        Page("Carte des partenaires", "partenaires.carte", ("partenaires:view",), "plan adresse"),
    ]),
    ("finances", "Financements", [
        Page("Vue d'ensemble des finances", "projets.finance_home", ("projets:view",), "accueil finances"),
        Page("Dépenses", "budget.depenses_list", ("depenses:view",), "facture achat payer noter ajouter dépense"),
        Page("Financements accordés", "main.subventions_list", ("subventions:view",), "subvention caf ville"),
        Page("Budgets demandés", "previsionnel.index", ("subventions:view",), "prévisionnel demande dossier"),
        Page("Générateur de budget", "previsionnel.generateur", ("subventions:view",), "cerfa prévisionnel"),
        Page("Projets financés", "projets.projets_list", ("projets:view",), "action projet"),
        Page("Finances en bref", "projets.finance_simple", ("projets:view",), "vue simple"),
        Page("Pilotage annuel", "projets.finance_secteur", ("projets:view",), "secteur budget année"),
        Page("Appels à projets", "veille.index", ("veille:view",), "veille financements"),
        Page("Dons et reçus fiscaux", "main.dons_registre", ("dons:view",), "don cerfa mécénat"),
    ]),
    ("caisse", "Caisse et adhésions", [
        Page("Adhésions et participations à régler", "main.impayes", ("cotisations:view",),
             "impayés paiement relance dette cotisation"),
        Page("Caisse", "main.caisse", ("caisse:view",), "espèces banque dépôt encaisser"),
        Page("Tarifs", "main.tarifs_cotisations", ("cotisations:tarifs",), "prix adhésion participation"),
        Page("Répartition de la participation", "main.repartition_participation", ("cotisations:view",), "prorata"),
        Page("Coût d'une action", "main.cout_unitaire", ("stats:view",), "coût unitaire prix"),
    ]),
    ("bilans", "Bilans et chiffres", [
        Page("Statistiques", "statsimpact.dashboard", STATS, "fréquentation résultats chiffres graphiques présences"),
        Page("Préparer un bilan", "main.hub_bilans", BILANS, "caf senacs rapport financeur ca"),
        Page("Documents prêts", "main.documents_exports", DOCUMENTS, "export excel word pdf télécharger"),
        Page("Bilans complets", "bilans.bilans_lourds", ("bilans:view",), "rapport annuel"),
        Page("Envoyer à CSAT", "participants.export_csat", ("participants:view",),
             "csat portail transitions importer exporter participants séances fichier csv"),
        Page("Questionnaires", "questionnaires.index", ("questionnaires:view",), "sondage enquête satisfaction"),
        Page("Transitions", "transitions.dashboard", ("transitions:view",), "écologie défi développement durable"),
    ]),
    ("moi", "Mon espace", [
        Page("Mon espace salarié", "main.dashboard", ("salarie:espace",), "congés solde", {"espace": "salarie"}),
        Page("Mes heures et récupérations", "salaries.mes_recuperations", ("salarie:espace",),
             "congés absence heures sup"),
        Page("Mes frais kilométriques", "salaries.mes_frais_km", ("salarie:espace",), "voiture km déplacement note remboursement"),
        Page("Mes documents", "salaries.documents", ("salarie:espace",), "paie contrat coffre"),
        Page("Changer mon mot de passe", "auth.choisir_mot_de_passe", (), "sécurité connexion code accès"),
    ]),
    ("equipe", "Équipe", [
        Page("Équipe salariée", "main.rh", ("rh:view",), "rh salarié etp"),
        Page("Demandes de récupération", "salaries.equipe_recuperations", ("recup:transmettre", "recup:decider"),
             "congés accepter refuser"),
        Page("Frais km de l'équipe", "salaries.equipe_frais_km", ("frais_km:suivi",), "voiture remboursement"),
        Page("Exports pour la paie", "salaries.exports_rh", ("rh:view", "frais_km:suivi"), "rh salaire"),
        Page("Profils salariaux", "salaries.equipe_salaires", ("salaires:gerer",), "salaire"),
    ]),
    ("reglages", "Réglages", [
        Page("Vue d'ensemble des réglages", "nouvelle.reglages_vue", ("admin:users", "admin:rbac"), "paramètres configuration administration"),
        Page("Comptes de l'équipe", "admin.users", ("admin:users",), "utilisateur mot de passe collègue créer ajouter compte"),
        Page("Droits d'accès", "admin.droits", ("admin:rbac",), "rôle permission"),
        Page("Outils du centre", "admin.modules", ("admin:rbac",), "module activer désactiver"),
        Page("Nom et logo", "admin.instance_settings", ("admin:rbac",), "identité territoire centre"),
        Page("Secteurs", "admin.secteurs", ("secteurs:edit",), "service"),
        Page("Listes de compétences", "admin.referentiels", ("admin:rbac",), "référentiel"),
        Page("Notifications", "admin.notifications", ("admin:rbac",), "mail courriel"),
        Page("Connecter un appareil", "admin.connecter_appareil", ("admin:rbac",), "téléphone tablette qr code"),
        Page("Travailler hors du centre", "nouvelle.reglages_dehors", ("admin:rbac",), "vpn tailscale wireguard télétravail distance"),
        Page("Portable perdu ou volé", "nouvelle.reglages_dehors_perdu", ("admin:rbac",), "vol perte ordinateur cnil"),
        Page("Sauvegardes", "admin.sauvegardes", ("admin:rbac",), "restaurer copie sécurité"),
        Page("État de l'application", "admin.sante_systeme", ("admin:rbac",), "santé panne problème"),
        Page("Historique sensible", "admin.journal_audit", ("admin:rbac",), "journal audit qui a fait"),
        Page("Mode entraînement", "admin.mode_entrainement", ("admin:rbac",), "essai fausses données formation"),
        Page("Importer depuis Excel", "admin.import_excel", ("ateliers:sync",), "tableur"),
        Page("Contrôle des données", "main.controle", ("controle:view",), "erreur vérifier"),
        Page("Vérifier les liens", "main.controle_navigation", ("controle:view",), "lien cassé"),
    ]),
]

_PAR_ENDPOINT = {}
for _cle, _nom, _pages in THEMES:
    for _page in _pages:
        _PAR_ENDPOINT.setdefault(_page.endpoint, _page)


@dataclass(frozen=True)
class Entree:
    """Une des sept entrées du menu : un nom court et une page d'arrivée."""
    nom: str
    icone: str
    #: Pages d'arrivée possibles : la première permise est la bonne.
    vers: tuple[str, ...]
    #: Parties de l'application où l'entrée reste allumée.
    zones: tuple[str, ...]


ENTREES: dict[str, Entree] = {
    "jour": Entree("Aujourd'hui", "jour", ("nouvelle.accueil",), ("nouvelle.accueil",)),
    "stats": Entree("Statistiques", "stats", ("statsimpact.dashboard",), ("statsimpact.",)),
    "seances": Entree("Séances", "seance", ("nouvelle.seances", "activite.index"), ("nouvelle.seances", "nouvelle.appel", "nouvelle.atelier", "nouvelle.on_ne_les_voit_plus",
                                                                                      "nouvelle.programme_semaine", "activite.")),
    "activite": Entree("Activité", "seance", ("main.hub_activites",), ("main.hub_activites", "nouvelle.seances", "nouvelle.appel", "nouvelle.atelier", "activite.", "pedagogie.")),
    "personnes": Entree("Personnes", "gens", ("participants.list_participants",),
                        ("participants.", "nouvelle.personne", "main.benevolat", "nouvelle.benevoles", "main.hub_publics", "insertion.", "quartiers.")),
    "inscriptions": Entree("Inscriptions", "inscription", ("inscriptions_annuelles.index",),
                           ("inscriptions_annuelles.",)),
    "apprentissages": Entree("Apprentissages", "livre", ("pedagogie.index",),
                             ("pedagogie.", "activite.evaluation_batch", "questionnaires.", "nouvelle.passeport", "nouvelle.questionnaire")),
    "salles": Entree("Salles", "salle", ("salles.planning",), ("salles.", "nouvelle.salles", "nouvelle.location")),
    "partenaires": Entree("Partenaires", "partenaire", ("partenaires.index",), ("partenaires.", "nouvelle.partenaire", "nouvelle.suite")),
    "paiements": Entree("Paiements", "sac", ("main.impayes", "main.caisse"),
                        ("main.impayes", "main.caisse", "main.tarifs", "main.repartition")),
    "depenses": Entree("Dépenses", "recu", ("budget.depenses_list",), ("budget.", "nouvelle.depense")),
    "subventions": Entree("Subventions", "euro", ("main.subventions_list",), ("main.subvention", "nouvelle.financement", "previsionnel.")),
    "projets": Entree("Projets", "projet", ("projets.projets_list",), ("projets.projet", "nouvelle.projet")),
    "finances": Entree("Finances", "euro", ("main.subventions_list", "budget.depenses_list", "projets.projets_list"),
                       ("projets.", "budget.", "main.subvention", "previsionnel.", "veille.", "nouvelle.financement",
                        "nouvelle.depense", "nouvelle.projet")),
    "equipe": Entree("Équipe", "equipe", ("main.rh", "salaries.equipe_recuperations"),
                     ("main.rh", "salaries.equipe", "salaries.exports", "nouvelle.equipe")),
    "bilans": Entree("Bilans", "bilan", ("main.hub_bilans",),
                     ("main.hub_bilans", "main.documents_exports", "bilans.", "pedagogie.", "questionnaires.", "nouvelle.questionnaire")),
    "comptes": Entree("Comptes", "gens", ("admin.users",), ("admin.user", "nouvelle.reglages_compte")),
    "sauvegardes": Entree("Sauvegardes", "bilan", ("admin.sauvegardes",), ("admin.sauvegarde", "nouvelle.reglages_sauvegarde")),
    "etat": Entree("État", "stats", ("admin.sante_systeme",), ("admin.sante",)),
    "reglages": Entree("Réglages", "reglage", ("nouvelle.reglages_vue",), ("admin.", "main.controle", "nouvelle.reglages")),
}

#: L'ordre voulu par métier. « Statistiques » est toujours juste sous l'accueil.
MENUS: dict[str, tuple[str, ...]] = {
    "direction": ("jour", "stats", "activite", "finances", "equipe", "bilans", "reglages"),
    "finance": ("jour", "stats", "depenses", "subventions", "projets", "paiements", "bilans"),
    "responsable_secteur": ("jour", "stats", "seances", "personnes", "inscriptions", "finances", "bilans"),
    "animateur": ("jour", "stats", "seances", "personnes", "apprentissages", "salles", "bilans"),
    "accueil": ("jour", "stats", "personnes", "inscriptions", "seances", "salles", "paiements"),
    "assistant_direction": ("jour", "stats", "personnes", "seances", "salles", "partenaires", "equipe"),
    "admin_tech": ("jour", "stats", "comptes", "sauvegardes", "etat", "reglages"),
}
MENUS["directrice"] = MENUS["direction"]
MENUS["coordinateur"] = MENUS["responsable_secteur"]
MENUS["secretaire"] = MENUS["accueil"]
MENUS["benevole"] = MENUS["animateur"]

#: Rôle créé par le centre : du plus quotidien au plus rare, selon les droits.
REPLI = ("jour", "stats", "seances", "personnes", "inscriptions", "apprentissages", "depenses", "subventions",
         "projets", "paiements", "salles", "partenaires", "bilans", "equipe", "reglages")

#: Quand une personne cumule plusieurs rôles (même ordre que l'accueil habituel).
PRIORITE = ("direction", "directrice", "finance", "responsable_secteur", "coordinateur", "animateur", "accueil",
            "secretaire", "assistant_direction", "benevole", "admin_tech")

MAX_ENTREES = 7


def metier(user) -> str:
    """Le métier retenu pour le menu ; vide pour un rôle créé par le centre."""
    return next((code for code in PRIORITE if user.has_role(code)), "")


def _theme(cle: str) -> list[Page]:
    return next(pages for c, _nom, pages in THEMES if c == cle)


def _arrivee(cle: str, permis=None) -> str | None:
    """Adresse d'une entrée, ou None si rien ne lui est permis."""
    for endpoint in ENTREES[cle].vers:
        page = _PAR_ENDPOINT[endpoint]
        if page.visible(permis):
            lien = page.lien()
            if lien:
                return lien
    # Qui n'a qu'une page ou deux des réglages (contrôle, import) ouvre leur liste.
    if cle == "reglages" and any(p.visible(permis) for p in _theme("reglages")):
        return url_for("nouvelle.toutes_les_pages", _anchor="reglages")
    return None


def apercu(role_code: str, codes: set[str]) -> list[str]:
    """Le menu qu'aurait un métier avec ces droits."""
    from app.rbac import _expand_perm

    def permis(droit: str) -> bool:
        return bool(_expand_perm(droit) & codes)

    ordre = MENUS.get(role_code, REPLI)
    return [ENTREES[cle].nom for cle in ordre if _arrivee(cle, permis)][:MAX_ENTREES]


def entrees(user, endpoint: str = "") -> list[dict]:
    """Les entrées du menu de cette personne ; une seule est allumée."""
    resultat, precision = [], []
    for cle in MENUS.get(metier(user), REPLI):
        lien = _arrivee(cle)
        if not lien:
            continue
        entree = ENTREES[cle]
        precision.append(max((len(zone) for zone in entree.zones if endpoint.startswith(zone)), default=0))
        resultat.append({"cle": cle, "nom": entree.nom, "icone": entree.icone, "lien": lien, "actif": False})
        if len(resultat) == MAX_ENTREES:
            break
    # La zone la plus précise gagne : « Évaluer le groupe » vit dans les pages des
    # séances, mais relève d'« Apprentissages » pour qui a cette entrée.
    if any(precision):
        resultat[precision.index(max(precision))]["actif"] = True
    return resultat


def themes(endpoint: str = "") -> list[dict]:
    """Toutes les pages permises, par thème. Un thème vide n'apparaît pas."""
    resultat = []
    for cle, nom, pages in THEMES:
        liste = []
        for page in pages:
            lien = page.lien() if page.visible() else None
            if lien:
                liste.append({"nom": page.nom, "lien": lien, "mots": page.mots,
                              "actif": page.endpoint == endpoint and not page.args})
        if liste:
            resultat.append({"cle": cle, "nom": nom, "pages": liste, "ouvert": any(p["actif"] for p in liste)})
    return resultat


def contexte(user) -> dict:
    """Le menu de la page en cours, calculé une seule fois par requête."""
    if has_request_context() and "ni_menu" in g:
        return g.ni_menu
    endpoint = request.endpoint or ""
    resultat = {"entrees": entrees(user, endpoint), "themes": themes(endpoint)}
    if has_request_context():
        g.ni_menu = resultat
    return resultat
