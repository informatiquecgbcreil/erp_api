"""« Commencez par ici » : les étapes d'un centre neuf, les gestes de qui arrive.

- Un centre neuf : la direction voit les étapes sur son accueil. Elles se
  cochent d'après les données, jamais à la main (seule « ouvrir un accès à
  l'équipe » peut se passer : on peut travailler seul).
- Une personne dont on vient d'ouvrir le compte voit ses premiers gestes.

Le guide laisse la place à l'accueil habituel le lendemain du premier appel,
ou dès qu'on le range. Un centre déjà en route avant lui n'est pas concerné :
sa colonne ``guide_depart`` est vide, et le reste.
"""
from __future__ import annotations

from datetime import date, datetime

from flask import current_app, render_template, url_for
from flask_login import current_user

from app.aide.contenu import AIDE_NOUVELLE
from app.extensions import db
from app.models import AtelierActivite, InstanceSettings, Participant, PresenceActivite, Secteur, SessionActivite, User
from app.nouvelle_interface import accueil, menu
from app.nouvelle_interface.accueil import compter, jour_en_toutes_lettres
from app.rbac import can
from app.utils.dates import utcnow

OUVERT, RANGE, EQUIPE = "ouvert", "range", "equipe"
MAJ = accueil._majuscule


# ------------------------------------------------------------------- mémoire

def mots(valeur: str | None) -> set[str]:
    return {m for m in (valeur or "").split(",") if m}


def _avec(valeur: str | None, mot: str) -> str:
    return ",".join(sorted(mots(valeur) | {mot}))


def _range(valeur: str | None) -> str:
    return ",".join(sorted((mots(valeur) - {OUVERT}) | {RANGE}))


def _reglages() -> InstanceSettings | None:
    return InstanceSettings.query.first()


def _preference():
    return current_user.dashboard_pref


def dirige() -> bool:
    return menu.metier(current_user) in ("direction", "directrice") and can("admin:rbac")


def concerne() -> bool:
    """Ce centre a-t-il un guide, rangé ou non ? Pendant l'entraînement, non :
    les étapes se cocheraient d'après les données d'exemple."""
    from app.services import mode_entrainement

    ligne = _reglages()
    return bool(ligne and ligne.guide_depart and dirige() and not mode_entrainement.actif())


def _permise(endpoint: str, *droits: str) -> bool:
    from app.services.modules import endpoint_module, module_enabled

    cle = endpoint_module(endpoint)
    return all(can(d) for d in droits) and (not cle or module_enabled(cle))


# --------------------------------------------------------- un centre tout neuf

def _nombre(n: int, mot: str) -> str:
    """Comme ``compter``, pour un mot masculin."""
    return f"un {mot}" if n == 1 else compter(n, mot)


def _centre(ligne) -> dict:
    secteurs = Secteur.query.filter(Secteur.is_active.is_(True)).count()
    fait = bool(ligne and ligne.territoire_ville and secteurs)
    return {"cle": "centre", "nom": "Présenter votre centre", "fait": fait,
            "dit": f"{ligne.territoire_ville}, {_nombre(secteurs, 'secteur')}" if fait else "Sa ville et ses secteurs. Trois minutes.",
            "pourquoi": "Vos bilans se lisent par secteur\u00a0: autant les choisir avant tout le reste.",
            "geste": "Commencer", "lien": url_for("nouvelle.depart_centre"), "revoir": url_for("admin.instance_settings")}


def _equipe(ligne) -> dict:
    n = User.query.filter(User.actif.is_(True)).count()
    passee = EQUIPE in mots(ligne.guide_depart if ligne else None)
    return {"cle": "equipe", "nom": "Ouvrir un accès à l'équipe", "fait": n > 1, "passee": n < 2 and passee, "passable": n < 2 and not passee,
            "dit": f"{MAJ(compter(n, 'personne'))} ont un accès" if n > 1 else "Passée. Vous pourrez y revenir." if passee
            else "Chacun son compte, selon son métier.",
            "pourquoi": "Chacun verra seulement ce qui concerne son travail.",
            "geste": "Ouvrir un accès", "lien": url_for("admin.users", nouveau=1), "revoir": url_for("admin.users")}


def _atelier() -> dict:
    ateliers = AtelierActivite.query.filter(AtelierActivite.is_deleted.is_(False))
    n, premier = ateliers.count(), ateliers.order_by(AtelierActivite.id).first()
    autres = "" if n < 2 else " et un autre" if n == 2 else f" et {compter(n - 1, 'autre')}"
    return {"cle": "atelier", "nom": "Créer un premier atelier", "fait": n > 0,
            "dit": premier.nom + autres if premier else "Son nom, son secteur et ses dates.",
            "pourquoi": "Choisissez-en un qui a lieu cette semaine\u00a0: vous irez jusqu'au bout.",
            "geste": "Créer un atelier", "lien": url_for("activite.atelier_new"), "revoir": url_for("activite.index")}


def _personne() -> dict:
    n = Participant.query.count()
    return {"cle": "personne", "nom": "Ajouter une première personne", "fait": n > 0,
            "dit": MAJ(compter(n, "personne")) if n else "Le nom et le prénom suffisent pour commencer.",
            "pourquoi": "Le nom et le prénom suffisent. Le reste se complète plus tard.",
            "geste": "Ajouter une personne", "lien": url_for("participants.new_participant"),
            "revoir": url_for("participants.list_participants")}


def _premiere_presence() -> PresenceActivite | None:
    return PresenceActivite.query.order_by(PresenceActivite.id).first()


def _seance_a_ouvrir(aujourd_hui: date) -> tuple[SessionActivite | None, bool]:
    """La séance du jour, sinon la dernière passée, sinon la prochaine ; et peut-on déjà y faire l'appel ?"""
    from app.services.presences_comptees import date_seance

    passee = accueil._seances(date_seance() <= aujourd_hui).order_by(date_seance().desc(), SessionActivite.id.desc()).first()
    if passee:
        return passee, True
    return accueil._seances(date_seance() > aujourd_hui).order_by(date_seance(), SessionActivite.id).first(), False


def _appel(aujourd_hui: date) -> dict:
    etape = {"cle": "appel", "nom": "Faire un premier appel", "fait": False, "dit": "Cocher qui est là. Les chiffres suivent.",
             "pourquoi": "C'est le geste de tous les jours\u00a0: il remplit vos statistiques et vos bilans.",
             "geste": "Faire l'appel", "lien": url_for("nouvelle.seances"), "revoir": url_for("nouvelle.seances")}
    premiere = _premiere_presence()
    if premiere:
        seance = db.session.get(SessionActivite, premiere.session_id)
        n = PresenceActivite.query.filter_by(session_id=premiere.session_id).filter(
            PresenceActivite.presence_type.in_(("present", "retard"))).count()
        jour = seance and (seance.rdv_date or seance.date_session)
        morceaux = [jour_en_toutes_lettres(jour) if jour else "", _nombre(n, "présent") if n else ""]
        etape.update(fait=True, dit=MAJ(", ".join(m for m in morceaux if m)) or "Fait",
                     revoir=url_for("activite.emargement", session_id=premiere.session_id))
        return etape
    seance, possible = _seance_a_ouvrir(aujourd_hui)
    if seance:
        etape["lien"] = url_for("activite.emargement", session_id=seance.id)
        if not possible:
            quand = jour_en_toutes_lettres(seance.rdv_date or seance.date_session)
            etape.update(geste="Ouvrir la séance", dit=f"{seance.atelier.nom}, {quand}.",
                         pourquoi=f"La prochaine séance\u00a0: {seance.atelier.nom}, {quand}. L'appel se fait le jour même.")
    else:
        etape["attend"] = "Il faut d'abord un atelier avec une date."
    return etape


def etapes(aujourd_hui: date) -> list[dict]:
    """Une étape que les droits ou les outils affichés ne permettent pas n'est pas proposée."""
    ligne, liste = _reglages(), []
    if _permise("admin.instance_settings", "admin:rbac", "secteurs:edit"):
        liste.append(_centre(ligne))
    if _permise("admin.users", "admin:users"):
        liste.append(_equipe(ligne))
    if _permise("activite.atelier_new", "ateliers:edit"):
        liste.append(_atelier())
    if _permise("participants.new_participant", "participants:edit"):
        liste.append(_personne())
    if _permise("nouvelle.seances", "emargement:view", "emargement:edit"):
        liste.append(_appel(aujourd_hui))
    sans_secteur = not Secteur.query.filter(Secteur.is_active.is_(True)).first()
    for e in liste:
        # Un atelier et la plupart des comptes demandent un secteur : sans lui, le formulaire serait sans issue.
        if sans_secteur and e["cle"] in ("equipe", "atelier") and not e["fait"]:
            e["attend"] = "Choisissez d'abord vos secteurs."
    return liste


def _ranger_les_etapes(liste: list[dict], unite: str) -> dict:
    """Le numéro de chacune, la prochaine à faire, et où l'on en est."""
    suite = next((e for e in liste if not e["fait"] and not e.get("passee") and not e.get("attend")), None)
    for rang, e in enumerate(liste, 1):
        e.update(n=rang, ici=e is suite)
    return {"etapes": liste, "suite": suite, "rang": f"{unite} {suite['n']} sur {len(liste)}" if suite else "",
            "faites": sum(1 for e in liste if e["fait"])}


def _prenom() -> str:
    return ((current_user.nom or "").split() or [""])[0]


def _plus_tard() -> list[tuple[str, str]]:
    """Ce qui peut attendre, tant que ce n'est pas fait."""
    from app.nouvelle_interface import reglages
    from app.services import sauvegarde

    ligne, liste = _reglages(), []
    if not reglages.vacances_notees():
        liste.append(("Noter les vacances scolaires", url_for("admin.instance_settings", _anchor="vacances")))
    if not any(d["chiffre"] for d in sauvegarde.etat_hors_serveur(controler=False)["destinations"]):
        liste.append(("Brancher une copie hors du centre", url_for("admin.sauvegardes")))
    if not (ligne and ligne.organization_logo_path):
        liste.append(("Ajouter votre logo", url_for("admin.instance_settings")))
    if not reglages.messages_prets():
        liste.append(("Régler l'envoi des courriels", url_for("admin.notifications")))
    return liste


def page_centre(aujourd_hui: date | None = None) -> dict:
    from app.services.mode_entrainement import donnees_reelles

    aujourd_hui = aujourd_hui or datetime.now().date()
    page = _ranger_les_etapes(etapes(aujourd_hui), "Étape")
    total, faites = len(page["etapes"]), page["faites"]
    appel_fait = any(e["cle"] == "appel" and e["fait"] for e in page["etapes"])
    # Le premier appel suffit : les étapes laissées de côté ne retiennent pas le guide.
    fini = appel_fait or page["suite"] is None
    titre, sous = f"Bienvenue, {_prenom()}" if _prenom() else "Bienvenue", f"Votre centre est installé. {MAJ(compter(total, 'étape'))}, et il tourne."
    if fini:
        titre, sous = "C'est parti\u00a0!", "Votre centre tourne. Ce guide peut s'en aller."
    elif faites:
        titre, sous = MAJ(jour_en_toutes_lettres(aujourd_hui)), "Votre centre prend forme."
    return {**page, "pour": "centre", "titre": titre, "sous": sous, "fini": fini, "nom_liste": f"Les {compter(total, 'étape')}",
            "compte": MAJ(compter(faites, "étape")) + (" faites" if faites > 1 else " faite") if faites else "Aucune étape faite",
            "fin": {"rang": "Tout est en place" if faites == total else "L'essentiel est en place", "nom": "Retrouver l'accueil habituel",
                    "dit": "Vos séances du jour, ce qui reste à finir et vos premiers chiffres.", "geste": "Ranger le guide"},
            "range": OUVERT not in mots(_reglages().guide_depart), "vierge": not donnees_reelles(),
            "plus_tard": accueil._sans_casser(_plus_tard, [])}


def _centre_a_montrer() -> bool:
    """Sur l'accueil : tant que le guide est ouvert, et jusqu'au soir du premier appel."""
    if not concerne() or OUVERT not in mots(_reglages().guide_depart):
        return False
    premiere = _premiere_presence()
    return premiere is None or bool(premiere.created_at and premiere.created_at.date() >= utcnow().date())


# -------------------------------------------------------- une personne qui arrive

def _geste(cle, nom, dit, pourquoi, geste, endpoint, *droits):
    return {"cle": cle, "nom": nom, "dit": dit, "pourquoi": pourquoi, "geste": geste, "endpoint": endpoint, "droits": droits}


#: Après le confort de lecture et, pour qui en a, les ateliers et l'appel : ce que chaque métier ouvre chaque semaine.
GESTES = {g["cle"]: g for g in (
    _geste("depenses", "Voir les dépenses", "Ce qui est payé, et par quel financement.", "Noter une dépense prend une minute.", "Voir",
           "budget.depenses_list", "subventions:view"),
    _geste("financements", "Voir les financements", "Ce qui reste, financement par financement.",
           "Chaque financement dit ce qui reste et quand rendre le bilan.", "Voir", "main.subventions_list", "subventions:view"),
    _geste("comptes", "Voir les comptes", "Qui a un accès, et à quoi.", "C'est ici qu'on redonne un mot de passe.", "Voir", "admin.users", "admin:users"),
    _geste("sauvegardes", "Voir les sauvegardes", "La dernière copie, et où elle est.", "Une copie récente, et le centre ne perd rien.", "Voir",
           "admin.sauvegardes", "admin:rbac"),
    _geste("personnes", "Trouver une personne", "Son téléphone, ses ateliers, son inscription.", "Un nom, un bout de téléphone\u00a0: tout se cherche.",
           "Chercher", "participants.list_participants", "participants:view"),
    _geste("stats", "Voir les statistiques", "Qui vient, à quoi, et combien.", "Les chiffres se remplissent tout seuls avec les appels.", "Voir",
           "statsimpact.dashboard", "statsimpact:view"),
    _geste("pages", "Voir toutes vos pages", "Tout ce que votre compte permet, rangé par thème.", "Une page introuvable\u00a0? Elle est là.", "Voir",
           "nouvelle.toutes_les_pages"),
)}
PREFERES = {"finance": ("depenses", "financements"), "admin_tech": ("comptes", "sauvegardes"), "direction": ("stats", "comptes")}
NOMBRE_DE_GESTES = 3


def _mes_gestes() -> list[dict]:
    liste = [{"cle": "confort", "nom": "Régler votre confort de lecture", "dit": "Couleurs, taille du texte, mode sombre.",
              "pourquoi": "Vous passerez du temps devant cet écran\u00a0: qu'il soit agréable.", "geste": "Régler"}]
    metier = menu.metier(current_user)
    if metier not in accueil.SANS_SEANCES and _permise("nouvelle.seances", "emargement:view"):
        from app.services.access_scope import own_sector
        du = f"du secteur {own_sector()}" if own_sector() else "du centre"
        liste.append({"cle": "ateliers", "nom": "Voir vos ateliers", "dit": f"Ceux {du}, et leurs dates.",
                      "pourquoi": "Les séances du jour et celles à venir, avec qui est attendu.", "geste": "Voir", "lien": url_for("nouvelle.seances")})
        if can("emargement:edit"):
            instant = datetime.now()
            suite = accueil._sans_casser(lambda: accueil.journee(instant.date(), instant.hour * 60 + instant.minute), {}).get("prochaine")
            liste.append({"cle": "appel", "nom": "Faire votre premier appel", "dit": "Cocher qui est là, le jour même.",
                          "pourquoi": f"La prochaine séance\u00a0: {suite['nom']}, {suite['quand'][:1].lower()}{suite['quand'][1:]}." if suite
                          else "Le jour d'une séance, ouvrez-la et cochez qui est là.",
                          "geste": "Faire l'appel" if suite and suite["jour_meme"] else "Ouvrir la séance" if suite else "Voir les séances",
                          "lien": suite["lien"] if suite else url_for("nouvelle.seances")})
    choix = [*PREFERES.get("direction" if metier == "directrice" else metier, ()), *GESTES]
    for cle in dict.fromkeys(choix):
        g = GESTES[cle]
        if len(liste) >= NOMBRE_DE_GESTES:
            break
        if _permise(g["endpoint"], *g["droits"]):
            liste.append({**g, "lien": url_for(g["endpoint"])})
    return liste


def page_personne() -> dict:
    from app.nouvelle_interface.reglages_comptes import _detail

    vus = mots(_preference().guide)
    liste = [{**g, "fait": g["cle"] in vus, "revoir": g.get("lien")} for g in _mes_gestes()]
    page = _ranger_les_etapes(liste, "Geste")
    return {**page, "pour": "personne", "titre": f"Bienvenue, {_prenom()}" if _prenom() else "Bienvenue",
            "sous": f"Votre accès est ouvert\u00a0: {_detail(current_user)}." if current_user.roles else "Votre accès est ouvert.",
            "nom_liste": f"{MAJ(compter(len(liste), 'geste'))} pour commencer", "compte": "", "fini": page["suite"] is None,
            "fin": {"rang": "Tout est vu", "nom": "À vous de jouer", "dit": "Cet écran laisse la place à votre journée.", "geste": "Voir ma journée"},
            "range": False, "vierge": False, "plus_tard": []}


def geste_connu(cle: str) -> dict | None:
    return next((g for g in _mes_gestes() if g["cle"] == cle), None)


def noter(cle: str) -> None:
    """Coche un geste de la personne connectée, si son guide est encore ouvert."""
    pref = _preference()
    if pref is not None and OUVERT in mots(pref.guide) and cle not in mots(pref.guide):
        pref.guide = _avec(pref.guide, cle)
        db.session.commit()


# ------------------------------------------------------------------- l'accueil

def sur_l_accueil() -> dict | None:
    """Le guide à montrer à la place de « Aujourd'hui », s'il y en a un."""
    if _centre_a_montrer():
        return page_centre()
    pref = _preference()
    return page_personne() if pref is not None and OUVERT in mots(pref.guide) else None


def a_montrer() -> dict | None:
    # Une panne du guide ne doit pas priver la personne de son accueil.
    return accueil._sans_casser(sur_l_accueil, None)


def afficher(page: dict) -> str:
    return render_template("nouvelle/guide.html", page=page, AIDE_PAGE=AIDE_NOUVELLE["guide"])


def ranger() -> None:
    """Range le guide affiché. La direction qui a mis le centre en route n'a plus besoin des premiers gestes."""
    if concerne():
        ligne = _reglages()
        ligne.guide_depart = _range(ligne.guide_depart)
    pref = _preference()
    if pref is not None and pref.guide:
        pref.guide = _range(pref.guide)
    db.session.commit()


def passer_l_equipe() -> None:
    ligne = _reglages()
    ligne.guide_depart = _avec(ligne.guide_depart, EQUIPE)
    db.session.commit()


# ---------------------------------------------------------- « présenter le centre »

QPV = (("oui", "Oui"), ("non", "Non"), ("inconnu", "Je ne sais pas"))


def _secteurs_a_cocher(saisie) -> list[dict]:
    from app.secteurs import SECTEURS_PROPOSES, _cle, nb_fiches

    en_place = {_cle(s.label): s for s in Secteur.query.order_by(Secteur.label)}
    d_office = {_cle(nom) for nom in current_app.config.get("SECTEURS") or ()}
    # Les six posés d'office par une ancienne version : personne ne les a choisis.
    choisis = {} if set(en_place) == d_office else en_place
    envoyes = [" ".join(v.split()) for v in saisie.getlist("secteurs")] if saisie is not None else []
    coches = {_cle(nom) for nom in envoyes} if saisie is not None else {c for c, s in choisis.items() if s.is_active} or {_cle(SECTEURS_PROPOSES[0])}
    noms = {_cle(nom): nom for nom in SECTEURS_PROPOSES}
    utilises = {c for c, s in en_place.items() if nb_fiches(s.label)}
    for c, s in en_place.items():
        if c in choisis or c in utilises:
            noms[c] = s.label
    for nom in envoyes:
        if nom:
            noms.setdefault(_cle(nom), nom)
    return [{"nom": nom, "coche": c in coches or c in utilises, "utilise": c in utilises} for c, nom in noms.items()]


def afficher_presentation(saisie=None, probleme: str = ""):
    ligne = _reglages()
    lu = saisie if saisie is not None else {"ville": ligne.territoire_ville or "", "code_postal": ligne.territoire_code_postal or "",
                                            "qpv": "non" if ligne.territoire_sans_qpv else ""}
    page = {"secteurs": _secteurs_a_cocher(saisie), "ville": lu.get("ville", ""), "code_postal": lu.get("code_postal", ""),
            "qpv": lu.get("qpv", ""), "autre": lu.get("autres_secteurs", ""), "choix_qpv": QPV, "probleme": probleme}
    return render_template("nouvelle/guide_centre.html", page=page, AIDE_PAGE=AIDE_NOUVELLE["guide_centre"]), 400 if probleme else 200


def presenter(formulaire) -> tuple[str, str | None]:
    """Enregistre la présentation. Renvoie ``(problème, avertissement)`` ; en cas de problème, rien n'est gardé."""
    from app.secteurs import SecteurRefuse, choix_de_depart, poser_secteurs_de_depart
    from app.services import territoire

    ville = " ".join((formulaire.get("ville") or "").split())[:120]
    code_postal = "".join((formulaire.get("code_postal") or "").split())
    if not ville:
        return "Indiquez la ville du centre.", None
    if not (code_postal.isascii() and code_postal.isdigit() and len(code_postal) == 5):
        return "Le code postal a cinq chiffres.", None
    try:
        secteurs = choix_de_depart(formulaire)
    except SecteurRefuse as refus:
        return str(refus), None
    if formulaire.get("qpv") not in dict(QPV):
        return "Répondez à la question sur les quartiers, même par « Je ne sais pas ».", None
    ligne = _reglages()
    poser_secteurs_de_depart(secteurs)
    alerte = territoire.enregistrer(ligne, ville=ville, code_postal=code_postal)
    ligne.territoire_sans_qpv = formulaire["qpv"] == "non" or None
    db.session.commit()
    territoire.oublier()
    return "", alerte
