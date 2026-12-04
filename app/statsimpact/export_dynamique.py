"""Magatomatique dynamique : classeur de vérification relié par formules.

Une seule zone de saisie (onglet « Général » : une ligne par personne, une
colonne par séance tenue) ; les vues par atelier et la synthèse ne
contiennent que des formules qui lisent cette zone. Corriger un nom, une
date de naissance, un quartier ou un pointage dans Général met donc à jour
tout le classeur, sans copie à reprendre ailleurs.

Le classeur est nominatif et réservé à l'usage interne. Il sert à vérifier
les chiffres avant un bilan : les corrections se reportent ensuite dans
l'ERP, le classeur n'y écrit jamais. Ni macro, ni tableau croisé, ni lien
externe : il doit s'ouvrir tel quel dans LibreOffice, OnlyOffice et Excel.
"""
from collections import defaultdict
from datetime import date
from types import SimpleNamespace

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter as lettre, quote_sheetname
from openpyxl.workbook.properties import CalcProperties
from openpyxl.worksheet.datavalidation import DataValidation

from app.extensions import db
from app.models import Participant, PresenceActivite, Quartier, SessionActivite
from app.services.code_pseudonyme import assurer_codes
from app.services.presences_comptees import seance_tenue
from app.utils.xlsx_safe import Formule

from .common import _continuity_group_key, _export_period_label, _titre_onglet_unique
from .engine import _participant_genre_bucket, _query_sessions_for_period, _resolve_secteur_scope

# Disposition de l'onglet Général (numéros de ligne et de colonne Excel).
LIGNE_ATELIERS = 6          # nom de l'atelier au-dessus de son bloc de séances
LIGNE_ENTETES = 7
PREMIERE_LIGNE = 8          # première personne
COL_SEANCES = 10            # colonne J : première séance
COLONNES_FICHE = ("Nom", "Prénom", "Genre", "Naissance", "Année seule", "Âge",
                  "Quartier · commune", "Résidence QPV", "Présences")
# Lettres des colonnes de la fiche, dans l'ordre ci-dessus.
NOM, PRENOM, GENRE, NAISSANCE, ANNEE, AGE, QUARTIER, RESIDENCE, PRESENCES = "ABCDEFGHI"

LIGNES_LIBRES = 15          # pour ajouter une personne oubliée
# Garde-fous de volume : au-delà, le fichier devient trop lourd à recalculer.
# Mieux vaut refuser clairement que livrer un classeur tronqué.
COUT_MAX = 1_200_000        # ordre de grandeur du nombre de cellules calculées
SEANCES_MAX = 16_000

# Pseudonymisé : le code prend la place du nom ; prénom et naissance ne sont
# pas exportés (colonnes vides et masquées, gardées pour ne pas décaler les formules).
COLONNES_PSEUDONYMISE = ("Code personne", "Prénom (non exporté)", "Genre", "Naissance (non exportée)",
                         "Année (non exportée)", "Âge") + COLONNES_FICHE[6:]

CONSIGNE_NOMINATIF = ("Saisissez ici uniquement l’identité et les pointages (P présent, R retard, "
                      "E excusé ; vide = non pointé). Ne déplacez pas et ne triez pas des cellules isolées.")
CONSIGNE_PSEUDONYMISE = ("Saisissez ici uniquement les pointages (P présent, R retard, E excusé ; vide = non "
                         "pointé) et, si besoin, le genre, l’âge ou le quartier. Le code personne se retrouve "
                         "avec la recherche de l’ERP. Ne déplacez pas et ne triez pas des cellules isolées.")
AVERTISSEMENT_NOMINATIF = ("Classeur nominatif à usage interne : ne le transmettez ni à l’extérieur ni à un "
                           "outil d’IA en ligne. Les corrections faites ici ne remontent pas dans l’ERP : "
                           "reportez-les dans l’ERP.")
AVERTISSEMENT_PSEUDONYMISE = ("Classeur pseudonymisé : ni nom, ni prénom, ni date de naissance, mais il reste des "
                              "données personnelles (code, âge, quartier, venues). Gardez-le en interne et ne le "
                              "transmettez ni à l’extérieur ni à un outil d’IA en ligne. Les corrections se "
                              "reportent dans l’ERP.")

NON_RENSEIGNE = "Non renseigné"
GENRES = ("Femmes", "Hommes", "Autre / non renseigné")
RESIDENCES = ("QPV", "Hors QPV", NON_RENSEIGNE)
TRANCHES_AGE = ((0, 10, "0–10"), (11, 17, "11–17"), (18, 25, "18–25"),
                (26, 59, "26–59"), (60, 200, "60 et plus"))
# Seuls « P » et « R » comptent comme venue (règle commune des bilans) ;
# « E » (excusé) reste visible mais ne compte pas.
CODES_POINTAGE = {"present": "P", "retard": "R", "absent_excuse": "E"}

FOND_ENTETE = PatternFill("solid", fgColor="17534A")
FOND_SAISIE = PatternFill("solid", fgColor="EAF5FF")


class ExportDynamiqueTropGrand(ValueError):
    pass


# --------------------------------------------------------------------------
# Petits outils d'écriture
# --------------------------------------------------------------------------

def _texte(cellule, valeur):
    """Écrit une donnée de l'ERP comme texte, même si elle commence par « = ».

    Sans cela, un nom saisi « =… » deviendrait une formule active à
    l'ouverture du fichier (injection de formule)."""
    if valeur is not None:
        cellule.value = str(valeur)
        cellule.data_type = "s"


def _entetes(feuille, ligne, libelles, colonne_depart=1):
    for colonne, libelle in enumerate(libelles, colonne_depart):
        cellule = feuille.cell(ligne, colonne)
        _texte(cellule, libelle)
        cellule.fill = FOND_ENTETE
        cellule.font = Font(bold=True, color="FFFFFF")
        cellule.alignment = Alignment(wrap_text=True, vertical="center")
    feuille.row_dimensions[ligne].height = 30


def _liste_deroulante(feuille, plage, formule):
    validation = DataValidation(type="list", formula1=formule, allow_blank=True, showErrorMessage=True)
    validation.errorTitle = "Valeur non reconnue"
    validation.error = "Choisissez une valeur de la liste, ou effacez la cellule."
    feuille.add_data_validation(validation)
    validation.add(plage)


def _chaine_formule(texte):
    return '"' + texte.replace('"', '""') + '"'


def _nb_venues(plage):
    return f'COUNTIF({plage},"P")+COUNTIF({plage},"R")'


def _largeurs(feuille, colonnes, largeurs):
    for colonne, largeur in zip(colonnes, largeurs):
        feuille.column_dimensions[colonne].width = largeur


def _nouvel_onglet(classeur, titre):
    feuille = classeur.create_sheet(titre)
    feuille.sheet_view.showGridLines = False
    return feuille


# --------------------------------------------------------------------------
# Lecture des données
# --------------------------------------------------------------------------

def _seances_par_atelier(flt):
    """Séances tenues du périmètre, regroupées par atelier.

    Renvoie (séances dans l'ordre des colonnes, blocs) ; un bloc est
    (libellé, première colonne, séances). Un atelier renommé ou relayé
    (même groupe de continuité) forme un seul bloc."""
    lignes = (_query_sessions_for_period(flt, flt.date_from, flt.date_to)
              .filter(seance_tenue())
              .order_by(SessionActivite.atelier_id, SessionActivite.id)
              .limit(SEANCES_MAX + 1).all())
    if len(lignes) > SEANCES_MAX or len(lignes) * LIGNES_LIBRES > COUT_MAX:
        raise ExportDynamiqueTropGrand("Réduisez la période ou sélectionnez moins d’ateliers.")
    groupes = defaultdict(list)
    for seance, atelier in lignes:
        # seance_tenue() admet l'historique sans date ; le classeur a une
        # période et n'invente pas de date de colonne pour une séance.
        if seance.rdv_date or seance.date_session:
            groupes[_continuity_group_key(atelier)].append((seance, atelier))

    toutes, blocs = [], []
    for groupe in sorted(groupes.values(), key=lambda g: min(a.nom.casefold() for _, a in g)):
        libelle = " / ".join(sorted({a.nom for _, a in groupe}, key=str.casefold))
        seances = sorted((s for s, _ in groupe), key=lambda s: (
            s.rdv_date or s.date_session, s.rdv_debut or s.heure_debut or "", s.id))
        blocs.append((libelle, COL_SEANCES + len(toutes), seances))
        toutes.extend(seances)
    return toutes, blocs


def _pointages(seances):
    """(séance, personne, type) pour les venues et les excusés du périmètre."""
    if not seances:
        return []
    return (db.session.query(PresenceActivite.session_id, PresenceActivite.participant_id,
                             PresenceActivite.presence_type)
            .filter(PresenceActivite.session_id.in_([s.id for s in seances]),
                    PresenceActivite.presence_type.in_(CODES_POINTAGE))
            .limit(COUT_MAX + 1).all())


# --------------------------------------------------------------------------
# Onglets
# --------------------------------------------------------------------------

def _ecrire_referentiel(feuille, quartiers):
    """Liste des quartiers proposée dans Général, avec leur résidence QPV.

    Aucun nom ni identifiant d'usager ici. Renvoie {quartier_id: libellé}."""
    _entetes(feuille, 1, ["Quartier · commune", "Résidence"])
    libelles, deja_pris = {}, set()
    for ligne, quartier in enumerate(quartiers, 2):
        libelle = f"{quartier.nom} · {quartier.ville}"
        while libelle.casefold() in deja_pris:      # deux quartiers homonymes
            libelle += f" ({ligne - 1})"
        deja_pris.add(libelle.casefold())
        libelles[quartier.id] = libelle
        # Rejoue la règle QPV de la fiche participant, historique compris.
        est_qpv = Participant.is_qpv.fget(SimpleNamespace(quartier=quartier, ville=quartier.ville))
        _texte(feuille.cell(ligne, 1), libelle)
        _texte(feuille.cell(ligne, 2), "QPV" if est_qpv else "Hors QPV")
    _largeurs(feuille, "AB", (38, 20))
    return libelles


def _ecrire_general(feuille, flt, personnes, seances, blocs, pointages, libelles_quartiers,
                    nb_quartiers, derniere_ligne, pseudonymise=False, codes=None):
    titre_seance = _titres_seances(seances)
    fin_seances = lettre(COL_SEANCES + len(seances) - 1)
    perimetre = f"Secteur : {_resolve_secteur_scope(flt) or 'Tous'} · Période : {_export_period_label(flt)}"

    # En-tête et compteurs de tête.
    _texte(feuille["A1"], "Magatomatique dynamique pseudonymisé · Général" if pseudonymise
           else "Magatomatique dynamique · Général")
    feuille["A1"].font = Font(size=16, bold=True, color="17534A")
    _texte(feuille["A2"], perimetre)
    _texte(feuille["A3"], CONSIGNE_PSEUDONYMISE if pseudonymise else CONSIGNE_NOMINATIF)
    _texte(feuille["A4"], "Personnes différentes")
    feuille["B4"] = Formule(f'=COUNTIF({PRESENCES}{PREMIERE_LIGNE}:{PRESENCES}{derniere_ligne},">0")')
    _texte(feuille["C4"], "Présences")
    feuille["D4"] = Formule(f"=SUM({PRESENCES}{PREMIERE_LIGNE}:{PRESENCES}{derniere_ligne})")
    _texte(feuille["E4"], "Séances tenues")
    feuille["F4"] = len(seances)
    _texte(feuille["A5"], "Âge calculé au")
    feuille["B5"] = flt.date_to or date.today()
    feuille["B5"].number_format = "dd/mm/yyyy"
    _texte(feuille["A6"], (AVERTISSEMENT_PSEUDONYMISE if pseudonymise else AVERTISSEMENT_NOMINATIF)
           + f" {LIGNES_LIBRES} lignes libres pour ajouter des personnes.")

    _entetes(feuille, LIGNE_ENTETES, COLONNES_PSEUDONYMISE if pseudonymise else COLONNES_FICHE)
    for libelle, colonne_depart, seances_bloc in blocs:
        _texte(feuille.cell(LIGNE_ATELIERS, colonne_depart), libelle)
        _entetes(feuille, LIGNE_ENTETES, [titre_seance[s.id] for s in seances_bloc], colonne_depart)
    _largeurs(feuille, "ABCDEFGHI", (23, 21, 23, 15, 12, 10, 37, 18, 12))
    for colonne in range(COL_SEANCES, COL_SEANCES + len(seances)):
        feuille.column_dimensions[lettre(colonne)].width = 15
    feuille.freeze_panes = f"{lettre(COL_SEANCES)}{PREMIERE_LIGNE}"
    feuille.sheet_view.zoomScale = 85
    if pseudonymise:
        # Colonnes vides (rien n'y est écrit), masquées pour alléger la grille.
        for colonne in (PRENOM, NAISSANCE, ANNEE):
            feuille.column_dimensions[colonne].hidden = True

    # Listes déroulantes : genre, quartier, pointage.
    _liste_deroulante(feuille, f"{GENRE}{PREMIERE_LIGNE}:{GENRE}{derniere_ligne}",
                      _chaine_formule(",".join(GENRES)))
    if nb_quartiers:
        # INDIRECT : forme acceptée par les tableurs pour une liste prise dans un autre onglet.
        _liste_deroulante(feuille, f"{QUARTIER}{PREMIERE_LIGNE}:{QUARTIER}{derniere_ligne}",
                          f'INDIRECT("\'Référentiel\'!$A$2:$A${nb_quartiers + 1}")')
    if seances:
        _liste_deroulante(feuille, f"{lettre(COL_SEANCES)}{PREMIERE_LIGNE}:{fin_seances}{derniere_ligne}",
                          '"P,R,E"')

    date_age = feuille["B5"].value
    referentiel = f"'Référentiel'!$A$2:$B${max(2, nb_quartiers + 1)}"
    for ligne in range(PREMIERE_LIGNE, derniere_ligne + 1):
        rang = ligne - PREMIERE_LIGNE
        personne = personnes[rang] if rang < len(personnes) else None
        _ecrire_fiche(feuille, ligne, personne, date_age, libelles_quartiers, pseudonymise, codes)
        _ecrire_formules_fiche(feuille, ligne, referentiel, fin_seances if seances else None, pseudonymise)

    # Ligne 5 au-dessus de chaque séance : nombre de venues, repris par les vues atelier.
    for colonne in range(COL_SEANCES, COL_SEANCES + len(seances)):
        plage = f"{lettre(colonne)}{PREMIERE_LIGNE}:{lettre(colonne)}{derniere_ligne}"
        fiches_remplies = f"${PRESENCES}${PREMIERE_LIGNE}:${PRESENCES}${derniere_ligne}"
        feuille.cell(5, colonne, Formule(f'=COUNTIFS({plage},"P",{fiches_remplies},">0")'
                                         f'+COUNTIFS({plage},"R",{fiches_remplies},">0")'))

    ligne_de = {p.id: ligne for ligne, p in enumerate(personnes, PREMIERE_LIGNE)}
    colonne_de = {s.id: COL_SEANCES + rang for rang, s in enumerate(seances)}
    for seance_id, personne_id, type_presence in pointages:
        if personne_id in ligne_de:
            _texte(feuille.cell(ligne_de[personne_id], colonne_de[seance_id]), CODES_POINTAGE[type_presence])


def _titres_seances(seances):
    """« 05/03/2026 · 14:00 · #12 » : date, heure, rang de la colonne dans le classeur."""
    titres = {}
    for rang, s in enumerate(seances, 1):
        morceaux = ((s.rdv_date or s.date_session).strftime("%d/%m/%Y"), s.rdv_debut or s.heure_debut or "", f"#{rang}")
        titres[s.id] = " · ".join(filter(None, morceaux))
    return titres


def _ecrire_fiche(feuille, ligne, personne, date_age, libelles_quartiers, pseudonymise=False, codes=None):
    """Cases de saisie d'une personne (vides pour les lignes libres).

    Pseudonymisé : le code remplace le nom ; prénom et naissance ne sont pas
    écrits du tout (une colonne masquée n'est pas une protection) ; l'âge
    exact, calculé ici, devient une case de saisie."""
    valeurs = {}
    if personne:
        valeurs = {NOM: codes[personne.id] if pseudonymise else personne.nom,
                   PRENOM: None if pseudonymise else personne.prenom,
                   GENRE: _participant_genre_bucket(personne, date_age),
                   QUARTIER: libelles_quartiers.get(personne.quartier_id)}
    for colonne in (NOM, PRENOM, GENRE, QUARTIER):
        cellule = feuille[f"{colonne}{ligne}"]
        cellule.fill = FOND_SAISIE
        _texte(cellule, valeurs.get(colonne))
    if pseudonymise:
        feuille[f"{AGE}{ligne}"].fill = FOND_SAISIE
        if personne:
            feuille[f"{AGE}{ligne}"] = age_au(personne, date_age)
    elif personne:
        feuille[f"{NAISSANCE}{ligne}"] = personne.date_naissance
        feuille[f"{ANNEE}{ligne}"] = personne.annee_naissance
    feuille[f"{NAISSANCE}{ligne}"].number_format = "dd/mm/yyyy"
    feuille[f"{NAISSANCE}{ligne}"].fill = FOND_SAISIE
    feuille[f"{ANNEE}{ligne}"].fill = FOND_SAISIE


def age_au(personne, reference):
    """Âge exact au jour de référence, avec la règle de la formule de Général."""
    naissance = personne.date_naissance
    if naissance:
        if naissance > reference:
            return None
        return reference.year - naissance.year - ((reference.month, reference.day) < (naissance.month, naissance.day))
    annee = personne.annee_naissance
    if annee and 1900 <= annee <= reference.year and (reference.month, reference.day) == (12, 31):
        return reference.year - annee
    return None


def _ecrire_formules_fiche(feuille, ligne, referentiel, fin_seances, pseudonymise=False):
    d, e, g, i = (f"{c}{ligne}" for c in (NAISSANCE, ANNEE, QUARTIER, PRESENCES))
    # Âge au dernier jour du périmètre (B5). Une année seule ne donne un âge
    # exact qu'à un arrêté au 31 décembre : sinon on laisse vide plutôt que
    # d'inventer une date de naissance. Même règle que age_au() ci-dessous,
    # qui sert quand la date de naissance n'est pas exportée.
    if not pseudonymise:
        feuille[f"{AGE}{ligne}"] = Formule(
            f'=IF(ISNUMBER({d}),IF({d}>$B$5,"",YEAR($B$5)-YEAR({d})'
            f'-IF(MONTH($B$5)*100+DAY($B$5)<MONTH({d})*100+DAY({d}),1,0)),'
            f'IF(AND(ISNUMBER({e}),{e}>=1900,{e}<=YEAR($B$5),MONTH($B$5)=12,DAY($B$5)=31),YEAR($B$5)-{e},""))')
    # Les jokers ~ * ? d'un nom de quartier sont neutralisés pour la recherche.
    recherche = f'SUBSTITUTE(SUBSTITUTE(SUBSTITUTE({g},"~","~~"),"*","~*"),"?","~?")'
    feuille[f"{RESIDENCE}{ligne}"] = Formule(
        f'=IF({g}="","{NON_RENSEIGNE}",IFERROR(VLOOKUP({recherche},{referentiel},2,FALSE),"{NON_RENSEIGNE}"))')
    # Une ligne sans nom ni prénom ne compte pas, même si des cases sont pointées.
    venues = _nb_venues(f"{lettre(COL_SEANCES)}{ligne}:{fin_seances}{ligne}") if fin_seances else "0"
    feuille[i] = Formule(f'=IF(AND({NOM}{ligne}="",{PRENOM}{ligne}=""),0,{venues})')


def _ecrire_vue_atelier(classeur, general, libelle, colonne_depart, seances, derniere_ligne,
                        pseudonymise=False):
    """Onglet en lecture seule : les personnes venues à cet atelier, lues dans Général.

    Quatre colonnes d'aide masquées permettent de lister ces personnes sans
    trou, avec des formules simples que tous les tableurs comprennent :
    venues dans l'atelier, compteur cumulé, rang si venue, ligne source."""
    feuille = _nouvel_onglet(classeur, _titre_onglet_unique(classeur, libelle))
    g = quote_sheetname(general.title) + "!"
    _texte(feuille["A1"], libelle)
    _texte(feuille["A2"], "Vue calculée : modifiez la fiche ou le pointage dans Général.")
    feuille["A3"], feuille["A4"], feuille["A5"] = "Personnes différentes", "Présences", "Présences par séance"
    for rang in range(len(seances)):
        feuille.cell(5, 8 + rang, Formule(f"={g}{lettre(colonne_depart + rang)}5"))
    identite = ["Code personne", "Prénom (non exporté)"] if pseudonymise else ["Nom", "Prénom"]
    _entetes(feuille, LIGNE_ENTETES, identite + ["Genre", "Âge", "Quartier · commune", "Résidence QPV", "Présences"]
             + [general.cell(LIGNE_ENTETES, colonne_depart + rang).value for rang in range(len(seances))])
    feuille.freeze_panes = f"H{PREMIERE_LIGNE}"
    feuille.protection.sheet = True
    if pseudonymise:
        feuille.column_dimensions["B"].hidden = True
    _largeurs(feuille, "ABCDEFG", (23, 21, 24, 10, 38, 19, 12))

    venues, cumul, rang_si_venu, source = (lettre(8 + len(seances) + k) for k in range(4))
    for colonne in (venues, cumul, rang_si_venu, source):
        feuille.column_dimensions[colonne].hidden = True
    debut, fin = lettre(colonne_depart), lettre(colonne_depart + len(seances) - 1)
    feuille["B3"] = Formule(f"={cumul}{derniere_ligne}")
    feuille["B4"] = Formule(f"=SUM({venues}{PREMIERE_LIGNE}:{venues}{derniere_ligne})")

    # Colonnes de Général recopiées, dans l'ordre de la vue ; la 7e
    # (présences dans l'atelier) vient de la colonne d'aide locale.
    colonnes_lues = [NOM, PRENOM, GENRE, AGE, QUARTIER, RESIDENCE, venues] + \
        [lettre(colonne_depart + rang) for rang in range(len(seances))]
    for ligne in range(PREMIERE_LIGNE, derniere_ligne + 1):
        feuille[f"{venues}{ligne}"] = Formule(
            f'=IF({g}{PRESENCES}{ligne}=0,0,{_nb_venues(f"{g}{debut}{ligne}:{fin}{ligne}")})')
        precedent = f"{cumul}{ligne - 1}+" if ligne > PREMIERE_LIGNE else ""
        feuille[f"{cumul}{ligne}"] = Formule(f"={precedent}IF({venues}{ligne}>0,1,0)")
        feuille[f"{rang_si_venu}{ligne}"] = Formule(f'=IF({venues}{ligne}>0,{cumul}{ligne},"")')
        feuille[f"{source}{ligne}"] = Formule(
            f'=IF(ROW()-{PREMIERE_LIGNE - 1}>$B$3,0,'
            f'MATCH(ROW()-{PREMIERE_LIGNE - 1},${rang_si_venu}${PREMIERE_LIGNE}:${rang_si_venu}${derniere_ligne},0))')
        for colonne, lue in enumerate(colonnes_lues, 1):
            # Repérage par position et non par lettre : la lettre de la colonne
            # d'aide peut coïncider avec une colonne de séance de Général.
            prefixe = "" if colonne == 7 else g
            valeur = f"INDEX({prefixe}${lue}${PREMIERE_LIGNE}:${lue}${derniere_ligne},${source}{ligne})"
            feuille.cell(ligne, colonne, Formule(f'=IF(${source}{ligne}=0,"",IF({valeur}="","",{valeur}))'))
    return feuille


def _ecrire_synthese(feuille, flt, general, vues, derniere_ligne):
    g = quote_sheetname(general.title) + "!"
    _texte(feuille["A1"], "Synthèse · se recalcule après une correction dans Général")
    _texte(feuille["A2"], f"Secteur : {_resolve_secteur_scope(flt) or 'Tous'} · Période : {_export_period_label(flt)}")
    _entetes(feuille, 4, ["Périmètre", "Personnes différentes", "Présences", "Séances tenues"])
    feuille["A5"] = "Ensemble de la sélection"
    for colonne, cellule in enumerate(("B4", "D4", "F4"), 2):
        feuille.cell(5, colonne, Formule(f"={g}{cellule}"))
    for ligne, (libelle, vue, nb_seances) in enumerate(vues, 6):
        v = quote_sheetname(vue.title) + "!"
        _texte(feuille.cell(ligne, 1), libelle)
        feuille.cell(ligne, 2, Formule(f"={v}B3"))
        feuille.cell(ligne, 3, Formule(f"={v}B4"))
        feuille.cell(ligne, 4, nb_seances)

    # Répartitions, toujours parmi les personnes différentes (fiche venue au moins une fois).
    ligne = 7 + len(vues)
    _entetes(feuille, ligne, ["Répartition des personnes différentes", "Effectif"])
    venues = f"{g}${PRESENCES}${PREMIERE_LIGNE}:${PRESENCES}${derniere_ligne}"
    for colonne, libelles in ((GENRE, GENRES), (RESIDENCE, RESIDENCES)):
        plage = f"{g}${colonne}${PREMIERE_LIGNE}:${colonne}${derniere_ligne}"
        for libelle in libelles:
            ligne += 1
            _texte(feuille.cell(ligne, 1), libelle)
            if libelle == GENRES[2]:
                # Le reste : tout ce qui n'est ni Femmes ni Hommes, cases vides comprises.
                formule = (f'=B5-COUNTIFS({venues},">0",{plage},"Femmes")'
                           f'-COUNTIFS({venues},">0",{plage},"Hommes")')
            else:
                formule = f'=COUNTIFS({venues},">0",{plage},{_chaine_formule(libelle)})'
            feuille.cell(ligne, 2, Formule(formule))

    ligne += 2
    _entetes(feuille, ligne, ["Âge au terme de la période", "Effectif"])
    ages = f"{g}${AGE}${PREMIERE_LIGNE}:${AGE}${derniere_ligne}"
    for mini, maxi, libelle in TRANCHES_AGE:
        ligne += 1
        _texte(feuille.cell(ligne, 1), libelle)
        feuille.cell(ligne, 2, Formule(f'=COUNTIFS({venues},">0",{ages},"<>",{ages},">={mini}",{ages},"<={maxi}")'))
    feuille.cell(ligne + 1, 1, "Âge non renseigné")
    feuille.cell(ligne + 1, 2, Formule(f"=B5-SUM(B{ligne - len(TRANCHES_AGE) + 1}:B{ligne})"))
    _largeurs(feuille, "ABCD", (66, 29, 17, 20))
    feuille.freeze_panes = "B5"
    feuille.protection.sheet = True


# --------------------------------------------------------------------------
# Point d'entrée
# --------------------------------------------------------------------------

def construire_magatomatique_dynamique(flt, *, pseudonymise=False, resume=None):
    """Construit le classeur. ``pseudonymise`` : code à la place du nom, ni
    prénom ni date de naissance, âge exact conservé (bilans). ``resume``,
    s'il est fourni, reçoit des compteurs pour le journal d'audit."""
    # Même règle d'imputation par secteur et même sélection d'ateliers que Stats Impact.
    if _resolve_secteur_scope(flt) == "__restricted__":
        raise PermissionError("Périmètre nominatif non autorisé")
    seances, blocs = _seances_par_atelier(flt)
    pointages = _pointages(seances)
    # Ne sortir que les personnes pointées dans le périmètre, excusés compris.
    ids_personnes = {personne_id for _, personne_id, _ in pointages}
    nb_lignes = len(ids_personnes) + LIGNES_LIBRES
    if nb_lignes * (len(seances) + 13 * len(blocs) + 12) > COUT_MAX:
        raise ExportDynamiqueTropGrand("Classeur dynamique trop volumineux. Réduisez la période ou choisissez "
                                       "moins d’ateliers. L’export classique reste disponible.")
    personnes = (Participant.query.filter(Participant.id.in_(ids_personnes))
                 .order_by(Participant.nom, Participant.prenom, Participant.id).all()) if ids_personnes else []
    codes = {}
    if pseudonymise:
        codes = assurer_codes(personnes)
        # Trié par code : un tri par nom laisserait deviner les initiales.
        personnes.sort(key=lambda p: codes[p.id])
    quartiers = Quartier.query.order_by(Quartier.ville, Quartier.nom).all()
    derniere_ligne = PREMIERE_LIGNE + nb_lignes - 1
    if resume is not None:
        resume.update(personnes=len(personnes), seances=len(seances), ateliers=len(blocs))

    classeur = Workbook()
    # Recalcul complet à l'ouverture : les valeurs ne sont pas précalculées.
    classeur.calculation = CalcProperties(calcMode="auto", fullCalcOnLoad=True)
    general = classeur.active
    general.title = "Général"
    general.sheet_view.showGridLines = False
    synthese = _nouvel_onglet(classeur, "Synthèse")
    referentiel = _nouvel_onglet(classeur, "Référentiel")

    libelles_quartiers = _ecrire_referentiel(referentiel, quartiers)
    _ecrire_general(general, flt, personnes, seances, blocs, pointages, libelles_quartiers,
                    len(quartiers), derniere_ligne, pseudonymise, codes)
    vues = [(libelle, _ecrire_vue_atelier(classeur, general, libelle, colonne_depart, seances_bloc,
                                          derniere_ligne, pseudonymise),
             len(seances_bloc))
            for libelle, colonne_depart, seances_bloc in blocs]
    _ecrire_synthese(synthese, flt, general, vues, derniere_ligne)
    referentiel.protection.sheet = True
    return classeur
