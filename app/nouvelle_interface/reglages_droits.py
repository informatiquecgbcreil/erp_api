"""Ce que peut faire un métier : Rien, Voir ou Modifier, domaine par domaine.

Les cent dix droits de l'application restent la seule vérité ; ici on les lit
et on les écrit par paquets. Trois règles :

- un réglage fin qui ne tombe sur aucun des trois niveaux s'appelle « Sur
  mesure » : il est montré tel quel, et rien n'y touche tant qu'on ne choisit
  pas un autre niveau ;
- les gestes délicats (supprimer, exporter, fixer un tarif) ne sont jamais
  donnés par « Modifier » : ils se donnent dans l'écran complet, et ceux qu'un
  métier a déjà lui restent ;
- les salaires, les comptes et les droits n'ont pas de niveau du tout.

``tests/test_reglages_droits.py`` vérifie que chaque droit a sa place : une
nouvelle permission oubliée ici fait échouer le test.
"""
from __future__ import annotations

from dataclasses import dataclass

from flask import render_template, request, url_for

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import Role, User
from app.nouvelle_interface import active, menu
from app.nouvelle_interface.finances import compter, liens
from app.nouvelle_interface.reglages import onglets
from app.rbac import DEFAULT_PERMS, HIDDEN_LEGACY_PERMS, ROLE_LABELS, ROLE_TEMPLATES, _expand_perm

PAGE = "admin.droits"
RIEN, VOIR, MODIFIER, MESURE = "rien", "voir", "modifier", "mesure"
NIVEAUX = ((RIEN, "Rien"), (VOIR, "Voir"), (MODIFIER, "Modifier"))
LIBELLES = dict(DEFAULT_PERMS)


def _mots(texte: str) -> frozenset[str]:
    return frozenset(texte.split())


@dataclass(frozen=True)
class Domaine:
    cle: str
    nom: str
    dit: str
    #: « l'accueil pourra voir … »
    objet: str
    #: Ce qui fait le niveau.
    voir: frozenset
    modifier: frozenset
    #: Donné avec le niveau quand on part de rien ; son absence ne compte pas.
    voir_aussi: frozenset = frozenset()
    modifier_aussi: frozenset = frozenset()
    #: Jamais donné ici : il reste à qui l'a déjà avec « Modifier ».
    delicat: frozenset = frozenset()
    #: « Tous les secteurs » : reste tant que le métier voit encore quelque chose.
    portee: frozenset = frozenset()

    @property
    def tout(self) -> frozenset:
        return self.voir | self.modifier | self.voir_aussi | self.modifier_aussi | self.delicat | self.portee


DOMAINES = (
    Domaine("personnes", "Personnes", "Fiches, foyers, bénévoles", "les fiches des personnes",
            _mots("participants:view"), _mots("participants:edit"), _mots("quartiers:view"),
            delicat=_mots("mineurs:consigne participants:delete participants:anonymize participants:edit_all quartiers:edit quartiers:delete "
                          "insertion:view insertion:edit insertion:sensitive_view insertion:admin_refs insertion:export"),
            portee=_mots("participants:view_all")),
    Domaine("seances", "Séances", "Ateliers, appel, signatures", "les séances",
            _mots("ateliers:view emargement:view"), _mots("ateliers:edit emargement:edit"), _mots("transitions:view"),
            delicat=_mots("ateliers:delete ateliers:sync activite:delete activite:restore activite:purge transitions:edit")),
    Domaine("inscriptions", "Inscriptions", "Rentrée et listes d'attente", "les inscriptions",
            _mots("inscriptions:view"), _mots("inscriptions:edit"), _mots("inscriptions_annuelles:view"),
            _mots("inscriptions_annuelles:edit"), _mots("inscriptions_annuelles:export"), _mots("inscriptions_annuelles:tous_secteurs")),
    Domaine("apprentissages", "Apprentissages", "Passeports, questionnaires", "les apprentissages",
            _mots("pedagogie:view questionnaires:view"), _mots("pedagogie:edit questionnaires:edit questionnaires:respond"),
            delicat=_mots("questionnaires:delete questionnaires:export")),
    Domaine("salles", "Salles", "Planning, locations, matériel", "les salles",
            _mots("salles:view"), _mots("salles:reserver"), _mots("locations:view inventaire:view"),
            _mots("locations:edit inventaire:edit"), _mots("salles:edit salles:tarifs inventaire:delete")),
    Domaine("partenaires", "Partenaires", "Annuaire et orientations", "les partenaires",
            _mots("partenaires:view"), _mots("partenaires:edit"), modifier_aussi=_mots("partenaires:orienter"),
            delicat=_mots("partenaires:delete")),
    Domaine("paiements", "Paiements", "Adhésions et caisse", "les paiements",
            _mots("cotisations:view"), _mots("cotisations:edit"), _mots("caisse:view"),
            _mots("caisse:edit inscriptions_annuelles:reglement"), _mots("cotisations:tarifs")),
    Domaine("finances", "Finances", "Dépenses, financements, projets", "les finances",
            _mots("projets:view subventions:view depenses:view"),
            _mots("projets:edit subventions:edit depenses:create depenses:edit"),
            _mots("aap:view aap:charges_view aap:produits_view aap:ventilation_view aap:synthese_view veille:view"),
            _mots("projets:files subventions:link depenses:imputer_aap aap:charges_edit aap:produits_edit aap:ventilation_edit"),
            _mots("projets:delete subventions:delete depenses:delete aap:export veille:edit dons:view dons:edit benevolat:taux")),
    Domaine("bilans", "Bilans", "Chiffres et documents", "les bilans",
            _mots("stats:view statsimpact:view bilans:view"), _mots("bilans:edit"),
            delicat=_mots("statsimpact:insertion_export"), portee=_mots("stats:view_all statsimpact:view_all")),
)
PAR_CLE = {d.cle: d for d in DOMAINES}
#: Sans niveau : ces droits se donnent un par un, dans l'écran complet.
SALAIRES = _mots("salaires:gerer")
ACCES = _mots("admin:users admin:rbac")
EQUIPE = _mots("rh:view rh:edit recup:transmettre recup:decider frais_km:suivi frais_km:baremes coffre:types")
DIVERS = _mots("dashboard:view scope:all_secteurs secteurs:view secteurs:edit salarie:espace glossaire:edit controle:view")
A_PART = SALAIRES | ACCES | EQUIPE | DIVERS


def codes_de(role) -> set[str]:
    return {p.code for p in (role.permissions or [])}


def _a(codes: set[str], voulu: str) -> bool:
    return bool(_expand_perm(voulu) & codes)


def niveau(d: Domaine, codes: set[str]) -> str:
    if not codes & d.tout:
        return RIEN
    if not all(_a(codes, c) for c in d.voir):
        return MESURE
    if all(_a(codes, c) for c in d.modifier):
        return MODIFIER
    return MESURE if codes & (d.modifier | d.modifier_aussi | d.delicat) else VOIR


def poser(d: Domaine, codes: set[str], choix: str) -> set[str]:
    """Les droits du métier si on met ce domaine à ce niveau."""
    avant = niveau(d, codes)
    if choix == avant or choix == MESURE:
        return set(codes)
    ailleurs, ici = codes - d.tout, codes & d.tout
    if choix == RIEN:
        return ailleurs
    garde = ici & (d.voir_aussi | d.portee) | set(d.voir)
    if avant == RIEN:
        garde |= d.voir_aussi
    if choix == MODIFIER:
        garde |= ici | d.modifier
        # « Caisse » ne s'ajoute qu'à qui voit déjà la caisse : passer de Voir à
        # Modifier n'ouvre pas un écran de plus.
        garde |= {c for c in d.modifier_aussi if _a(garde, c.split(":")[0] + ":view")}
    return ailleurs | garde


def _cite(codes, combien: int = 3) -> str:
    """« saisir l'émargement ; supprimer un atelier, et 4 de plus », dans l'ordre de l'écran complet."""
    noms = [_minuscule(LIBELLES[c]) for c in LIBELLES if c in codes]
    reste = len(noms) - combien
    return " ; ".join(noms[:combien] if reste > 1 else noms) + (f", et {reste} de plus" if reste > 1 else "")


def precisions(d: Domaine, codes: set[str]) -> str:
    """Ce qui sort du niveau affiché, avec les mots de l'écran complet."""
    n, ici = niveau(d, codes), codes & d.tout
    if n == RIEN:
        return ""
    if n == MESURE:
        if all(_a(codes, c) for c in d.voir):
            return f"Voir, et aussi : {_cite(ici - d.voir - d.voir_aussi - d.portee)}."
        return f"Seulement : {_cite(ici)}."
    manque = {c for c in (d.voir_aussi if n == VOIR else d.voir_aussi | d.modifier_aussi) if not _a(codes, c)}
    dits = [f"Sauf : {_cite(manque)}."] if manque else []
    if ici & d.delicat:
        dits.append(f"Et aussi : {_cite(ici & d.delicat, 2)}.")
    return " ".join(dits)


def _minuscule(texte: str) -> str:
    return texte[:1].lower() + texte[1:]


def resume(codes: set[str]) -> list[str]:
    """Les phrases qui se lisent après « Avec ce métier, cette personne »."""
    paquets: dict[str, list[str]] = {n: [d.objet for d in DOMAINES if niveau(d, codes) == n] for n in (MODIFIER, VOIR, MESURE, RIEN)}
    fermes = paquets[RIEN] + ([] if codes & SALAIRES else ["les salaires"])
    return [phrase.format(_liste(quoi)) for quoi, phrase in (
        (paquets[MODIFIER], "voit et modifie {}."), (paquets[VOIR], "voit, sans modifier, {}."),
        (paquets[MESURE], "a des droits sur mesure pour {}."), (fermes, "ne voit pas {}.")) if quoi]


def _liste(noms: list[str]) -> str:
    return noms[0] if len(noms) == 1 else ", ".join(noms[:-1]) + " et " + noms[-1]


def portee(codes: set[str]) -> str:
    return "tout le centre" if "scope:all_secteurs" in codes else "son secteur"


def nom_du_metier(role) -> str:
    nom = (role.label or "").strip()
    if nom in ("", role.code):
        nom = ROLE_LABELS.get(role.code, role.code)
    return nom[:1].upper() + nom[1:]


def metiers() -> list[Role]:
    """Du plus répandu au plus rare, comme on y pense ; ceux du centre à la fin."""
    ordre = {c: i for i, c in enumerate(("accueil", "animateur", "responsable_secteur", "finance", "assistant_direction", "direction",
                                         "directrice", "admin_tech"))}
    return sorted(Role.query.options(db.selectinload(Role.permissions)).all(),
                  key=lambda r: (ordre.get(r.code, 50), nom_du_metier(r).lower()))


def personnes_du(role) -> list[User]:
    return User.query.filter(User.actif.is_(True), User.roles.any(Role.id == role.id)).order_by(User.nom).all()


# ---------------------------------------------------------------- l'écran

def demandee() -> bool:
    return active() and request.method == "GET" and request.args.get("vue") != "complete"


def _choix(form) -> dict[str, str]:
    return {d.cle: form.get(f"d_{d.cle}") for d in DOMAINES}


def voulus(role, form) -> set[str]:
    """Les droits demandés par le formulaire. Un domaine absent ou inconnu ne bouge pas."""
    codes = codes_de(role)
    if form.get("depart") == "1" and role.code in ROLE_TEMPLATES:
        return set(ROLE_TEMPLATES[role.code]["perms"])
    for cle, choix in _choix(form).items():
        if choix in (RIEN, VOIR, MODIFIER):
            codes = poser(PAR_CLE[cle], codes, choix)
    return codes


def _phrases(role, avant: set[str], apres: set[str]) -> list[str]:
    sujet = f"« {nom_du_metier(role)} »"
    dites = []
    for d in DOMAINES:
        a, b = niveau(d, avant), niveau(d, apres)
        if avant & d.tout == apres & d.tout:
            continue
        dites.append({RIEN: f"{sujet} ne pourra plus voir {d.objet}.",
                      VOIR: f"{sujet} pourra voir {d.objet}, sans modifier.",
                      MODIFIER: f"{sujet} pourra voir et modifier {d.objet}."}.get(b) if a != b and b != MESURE
                     else f"{sujet} : des droits précis changent sur {d.objet}.")
    if avant & A_PART != apres & A_PART:
        dites.append(f"{sujet} : des droits changent aussi en dehors de ces domaines.")
    return dites


def partie(role, apres: set[str], depart: bool = False) -> dict:
    """Tout ce qui se redessine quand on touche un niveau."""
    from app.services.modules import permission_enabled

    avant = codes_de(role)
    lignes = []
    for d in DOMAINES:
        n, avant_n = niveau(d, apres), niveau(d, avant)
        choix = ([(MESURE, "Sur mesure")] if MESURE in (n, avant_n) else []) + list(NIVEAUX)
        eteint = not any(permission_enabled(c) for c in d.voir)
        lignes.append({"cle": d.cle, "nom": d.nom, "dit": d.dit, "niveau": n, "change": avant & d.tout != apres & d.tout,
                       "precis": precisions(d, apres), "eteint": eteint,
                       "choix": [{"cle": c, "nom": nom, "ici": c == n} for c, nom in choix]})
    phrases = _phrases(role, avant, apres)
    plus, moins = (sorted(LIBELLES.get(c, c) for c in x if c not in HIDDEN_LEGACY_PERMS) for x in (apres - avant, avant - apres))
    return {"domaines": lignes, "phrases": phrases, "plus": plus, "moins": moins, "depart": depart,
            "titre": "Aucun changement en attente" if not phrases else "Un changement à enregistrer" if len(phrases) == 1
            else f"{len(phrases)} changements à enregistrer",
            "menu": menu.apercu(role.code, apres),
            "a_part": [("Les salaires", "Oui" if apres & SALAIRES else "Non"),
                       ("Les demandes et les heures de l'équipe", "Oui" if apres & (EQUIPE - _mots("frais_km:baremes coffre:types")) else "Non"),
                       ("Les accès et les droits", "Oui" if apres & ACCES else "Non")]}


def contexte(role, apres: set[str], probleme: str = "", depart: bool = False) -> dict:
    gens = personnes_du(role)
    noms = [u.nom for u in gens]
    return {
        "onglets": onglets(PAGE), "role": role.code, "nom": nom_du_metier(role), "probleme": probleme,
        "metiers": [{"nom": nom_du_metier(r), "ici": r.id == role.id, "lien": url_for(PAGE, metier=r.code)} for r in metiers()],
        "qui": (f"{compter(len(noms), 'personne')} : {_liste(noms[:4] + ([f'{len(noms) - 4} de plus'] if len(noms) > 4 else []))}."
                if noms else "Personne n'a ce métier pour l'instant."),
        "portee": portee(apres), "partie": partie(role, apres, depart),
        "a_un_depart": role.code in ROLE_TEMPLATES and codes_de(role) != set(ROLE_TEMPLATES[role.code]["perms"]),
        "modeles": [(r.code, nom_du_metier(r)) for r in metiers()],
        "liens": liens(("Tableau de tous les droits", "admin.matrice_droits", "admin:rbac", {}),
                       ("Écran complet", PAGE, "admin:rbac", {"vue": "complete"})),
    }


def _role_demande() -> Role | None:
    tous = metiers()
    return next((r for r in tous if r.code == request.args.get("metier")), None) or (tous[0] if tous else None)


def repondre() -> str:
    role = _role_demande()
    depart = request.args.get("depart") == "1" and role.code in ROLE_TEMPLATES
    apres = set(ROLE_TEMPLATES[role.code]["perms"]) if depart else codes_de(role)
    return afficher(role, apres, depart=depart)


def afficher(role, apres, probleme: str = "", depart: bool = False) -> str:
    return render_template("nouvelle/reglages_droits.html", page=contexte(role, apres, probleme, depart),
                           AIDE_PAGE=AIDE_NOUVELLE["reglages_droits"])
