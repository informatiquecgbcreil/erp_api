"""L'historique en phrases : « Samira B. a fermé l'accès de Paul N. ».

``app/services/audit.py`` enregistre des codes (« user.disable ») ; ils se
lisent mal quand on cherche simplement qui a fait quoi. Chaque code a ici son
thème et sa phrase, qui suit le nom de la personne. Un participant n'est jamais
nommé, il reste un numéro de fiche ; une ligne sur les salaires dit qu'on y a
touché, jamais ce qu'il y a dedans.

``tests/test_reglages_suivi.py`` relit le code de l'application : un geste
ajouté sans sa phrase fait échouer le test.
"""
from __future__ import annotations

import json
import re

ACCES, ARGENT, FICHES, COPIES, AUTRE = "acces", "argent", "fiches", "copies", "autre"
THEMES = ((ACCES, "Accès et droits"), (ARGENT, "Argent"), (FICHES, "Fiches"), (COPIES, "Sauvegardes"))

#: {compte} : le nom derrière une adresse ; {fiche} : « la fiche n° 12 » ;
#: {cible} : tel quel ; {nom}, {numero}… : ce que le geste a noté en détail.
PHRASES: dict[str, tuple[str, str]] = {
    # --- accès et droits
    "user.create": (ACCES, "a ouvert un accès pour {compte}"),
    "user.edit": (ACCES, "a modifié l'accès de {compte}"),
    "user.delete": (ACCES, "a supprimé le compte {compte}"),
    "user.disable": (ACCES, "a fermé l'accès de {compte}"),
    "user.enable": (ACCES, "a rouvert l'accès de {compte}"),
    "portable.perdu": (ACCES, "a fermé l'accès de {compte} : portable perdu ou volé"),
    "portable.rouvrir": (ACCES, "a rouvert l'accès de {compte}, fermé après la perte de son portable"),
    "portable.retirer": (ACCES, "a retiré le portable de {compte} de la liste « hors du centre »"),
    "portable.adresse": (ACCES, "a indiqué l'adresse du serveur dans le VPN"),
    "user.role": (ACCES, "a changé le métier de {compte}"),
    "user.password_self": (ACCES, "a changé son propre mot de passe"),
    "user.password": (ACCES, "a donné un nouveau mot de passe provisoire à {compte}"),
    "role.create": (ACCES, "a créé le métier « {metier} »"),
    "role.delete": (ACCES, "a supprimé le métier « {metier} »"),
    "role.perms": (ACCES, "a changé ce que peut faire le métier « {metier} »"),
    "rh.compte_lie": (ACCES, "a relié un compte à une fiche salarié"),
    "rh.compte_delie": (ACCES, "a séparé un compte de sa fiche salarié"),
    # --- argent
    "benevolat.taux": (ARGENT, "a changé la valeur d'une heure de bénévolat"),
    "budget.generateur_previsionnel": (ARGENT, "a généré un budget prévisionnel"),
    "budget.generateur_subvention": (ARGENT, "a généré le budget d'un financement"),
    "caisse.ajustement": (ARGENT, "a corrigé la caisse : {cible}"),
    "caisse.comptage": (ARGENT, "a compté la caisse : {cible}"),
    "caisse.depot": (ARGENT, "a noté un dépôt en banque : {cible}"),
    "caisse.depot_annule": (ARGENT, "a annulé un dépôt en banque : {cible}"),
    "caisse.fond": (ARGENT, "a changé le fond de caisse : {cible}"),
    "don.annule": (ARGENT, "a annulé le reçu fiscal n° {numero}"),
    "don.create": (ARGENT, "a enregistré un don, reçu n° {numero}"),
    "encaissement.contre_passation": (ARGENT, "a annulé un règlement : {cible}"),
    "encaissement.qualification": (ARGENT, "a précisé un règlement : {cible}"),
    "montant.anomalie_corrigee": (ARGENT, "a corrigé un montant : {cible}"),
    "projet.archive": (ARGENT, "a archivé le projet « {nom} »"),
    "projet.delete": (ARGENT, "a supprimé le projet « {nom} »"),
    "projet.duplique": (ARGENT, "a dupliqué un projet : « {nom} »"),
    "projet.restaure": (ARGENT, "a ressorti le projet « {nom} » des archives"),
    "subvention.archive": (ARGENT, "a archivé le financement « {nom} »"),
    "subvention.restaure": (ARGENT, "a ressorti le financement « {nom} » des archives"),
    "subvention.atelier_lien": (ARGENT, "a relié un atelier à un financement"),
    "subvention.atelier_delien": (ARGENT, "a séparé un atelier d'un financement"),
    "subvention.create": (ARGENT, "a créé un financement"),
    "subvention.dossier": (ARGENT, "a mis à jour le dossier d'un financement"),
    "subvention.montants": (ARGENT, "a changé les montants d'un financement"),
    "subvention.reconduire": (ARGENT, "a reconduit des financements pour l'année suivante"),
    "subvention.reponse": (ARGENT, "a noté la réponse d'un financeur"),
    "subvention.versement": (ARGENT, "a noté un versement reçu"),
    "subvention.versement_retire": (ARGENT, "a retiré un versement"),
    "rh.frais_km": (ARGENT, "a noté un déplacement"),
    "rh.frais_km_depense": (ARGENT, "a passé un déplacement en dépense"),
    "rh.profil_salarial": (ARGENT, "a modifié un profil salarial"),
    "salles.avoir": (ARGENT, "a fait un avoir sur la location {cible}"),
    "salles.reservation_encaissement": (ARGENT, "a encaissé la location {cible}"),
    "salles.reservation_reglements": (ARGENT, "a mis à jour les règlements de la location {cible}"),
    "salles.tarifs": (ARGENT, "a changé les tarifs des salles"),
    # --- fiches des personnes
    "benevolat.heures": (FICHES, "a noté des heures de bénévolat sur {fiche}"),
    "benevolat.heures_suppr": (FICHES, "a retiré des heures de bénévolat sur {fiche}"),
    "export.rgpd": (FICHES, "a remis à une personne toutes ses données, {fiche}"),
    "export.selection": (FICHES, "a exporté une liste : {cible}"),
    "hart.evaluation": (FICHES, "a enregistré un questionnaire de participation sur {fiche}"),
    "hart.evaluation_suppr": (FICHES, "a supprimé un questionnaire de participation sur {fiche}"),
    "import.annule": (FICHES, "a annulé un import"),
    "inscription_annuelle.create": (FICHES, "a enregistré une {cible}"),
    "inscription_annuelle.delete": (FICHES, "a supprimé une {cible}"),
    "inscription_annuelle.export": (FICHES, "a exporté les inscriptions {cible}"),
    "inscription_annuelle.participant": (FICHES, "a relié une {cible}"),
    "inscription_annuelle.regularisation": (FICHES, "a régularisé une {cible}"),
    "inscription_annuelle.remise_en_attente": (FICHES, "a remis en attente une {cible}"),
    "participant.anonymize": (FICHES, "a rendu anonyme {fiche}"),
    "participant.create": (FICHES, "a créé {fiche}"),
    "participant.delete": (FICHES, "a supprimé {fiche}"),
    "participant.edit": (FICHES, "a modifié {fiche}"),
    "participant.famille": (FICHES, "a changé la composition d'un foyer"),
    "mineur.dossier": (FICHES, "a complété le dossier d'un enfant, {fiche}"),
    "mineur.papier": (FICHES, "a noté le retour du papier signé, {fiche}"),
    "participant.merge": (FICHES, "a réuni deux fiches en une seule, {fiche}"),
    "participants.export_csat": (FICHES, "a exporté des fiches pour le portail CSAT"),
    "participants.export_csat_rapprochement": (FICHES, "a relevé les personnes déjà présentes dans CSAT"),
    "presence.delete": (FICHES, "a retiré une présence"),
    "presence.hors_secteur": (FICHES, "a pointé une personne d'un autre secteur, {fiche}"),
    "presence.valider": (FICHES, "a confirmé une présence, {fiche}"),
    "purge_rgpd.reglages": (FICHES, "a réglé l'effacement des anciennes fiches"),
    "rapprochement.comparaison_sauvegarde": (FICHES, "a comparé les fiches avec une sauvegarde"),
    "rapprochement.decision": (FICHES, "a tranché une fiche en double"),
    "rgpd.conservation": (FICHES, "a effacé les données trop anciennes"),
    "rgpd.conservation_reglages": (FICHES, "a réglé combien de temps les données sont gardées"),
    "rgpd.reapplique_apres_restauration": (FICHES, "a rendu de nouveau anonyme {fiche}, après un retour en arrière"),
    "rgpd.registre_decision": (FICHES, "a décidé du sort de {fiche} au registre des effacements"),
    # --- sauvegardes
    "backup.restore": (COPIES, "a ramené le centre à une sauvegarde : {cible}"),
    "backup.cloud_rapatrie": (COPIES, "a rapporté une copie gardée hors du centre"),
    "backup.cloud_reglage": (COPIES, "a changé l'endroit de la copie hors du centre"),
    "backup.offsite_reglage": (COPIES, "a changé l'endroit de la copie sur un autre disque"),
    "backup.phrase_changee": (COPIES, "a changé la phrase secrète des copies"),
    "backup.phrase_definie": (COPIES, "a choisi la phrase secrète des copies"),
    "backup.reglages": (COPIES, "a changé le nombre de sauvegardes gardées"),
    "registres.dernier_numero": (COPIES, "a indiqué le dernier numéro d'un registre"),
    "registres.effacements_incident_clos": (COPIES, "a clos un incident sur le registre des effacements"),
    "registres.export": (COPIES, "a exporté les registres"),
    "registres.import": (COPIES, "a repris les registres d'un fichier"),
    "registres.numeros_retablis": (COPIES, "a rétabli les numéros des registres"),
    # --- le reste
    "entrainement.active": (AUTRE, "a ouvert le mode entraînement"),
    "entrainement.quitte": (AUTRE, "a quitté le mode entraînement"),
    "instance.presentation": (AUTRE, "a présenté le centre : sa ville, ses secteurs, ses quartiers prioritaires"),
    "instance.identite": (AUTRE, "a changé le nom, la commune ou le logo du centre"),
    "mot_du_jour.ecrit": (AUTRE, "a écrit le mot du jour"),
    "mot_du_jour.efface": (AUTRE, "a effacé le mot du jour"),
    "instance.modules": (AUTRE, "a choisi les outils affichés"),
    "instance.vacances": (AUTRE, "a noté les vacances scolaires"),
    "notifications.reglages": (AUTRE, "a changé qui est prévenu par courriel"),
    "notifications.relance_rh": (AUTRE, "a relancé des messages restés en attente"),
    "rh.bareme_km": (AUTRE, "a changé le barème kilométrique"),
    "rh.bareme_km_bonus": (AUTRE, "a changé le bonus du barème kilométrique"),
    "rh.bareme_km_duplique": (AUTRE, "a recopié un barème kilométrique"),
    "rh.bareme_km_suppr": (AUTRE, "a supprimé une ligne du barème kilométrique"),
    "rh.document_depose": (AUTRE, "a déposé un document pour un salarié"),
    "rh.document_lu": (AUTRE, "a lu un document de son espace"),
    "rh.document_supprime": (AUTRE, "a supprimé un document d'un salarié"),
    "rh.export_classeur": (AUTRE, "a exporté les heures de l'équipe"),
    "rh.heures_corrigees": (AUTRE, "a corrigé les heures d'un salarié"),
    "rh.heures_corrigees_par_interesse": (AUTRE, "a corrigé ses propres heures"),
    "rh.heures_declarees": (AUTRE, "a noté des heures en plus"),
    "rh.import": (AUTRE, "a importé la liste des salariés"),
    "rh.preference_courriels": (AUTRE, "a choisi de recevoir ou non ses courriels"),
    "rh.recup_annulee": (AUTRE, "a annulé une demande de récupération"),
    "rh.recup_auto_decision": (AUTRE, "a répondu à sa propre demande de récupération"),
    "rh.recup_decision": (AUTRE, "a répondu à une demande de récupération"),
    "rh.recup_demande": (AUTRE, "a demandé une récupération"),
    "rh.recup_pris_connaissance": (AUTRE, "a pris connaissance d'une réponse"),
    "rh.recup_refus_relais": (AUTRE, "a refusé une récupération à la place de la direction"),
    "rh.recup_soumise": (AUTRE, "a envoyé une demande de récupération"),
    "rh.recup_transmise": (AUTRE, "a transmis une demande de récupération"),
    "rh.releve_consulte": (AUTRE, "a consulté le relevé d'un salarié"),
    "rh.salarie_create": (AUTRE, "a créé une fiche salarié"),
    "rh.salarie_suppr": (AUTRE, "a supprimé une fiche salarié"),
    "rh.salarie_update": (AUTRE, "a modifié une fiche salarié"),
    "rh.type_document": (AUTRE, "a changé les types de documents des salariés"),
    "salles.bilan_export": (AUTRE, "a exporté le bilan des salles"),
    "salles.categorie": (AUTRE, "a changé une catégorie de locataires"),
    "salles.categories_depart": (AUTRE, "a créé les catégories de locataires de départ"),
    "salles.document": (AUTRE, "a produit un document pour la location {cible}"),
    "salles.espace": (AUTRE, "a modifié la salle « {cible} »"),
    "salles.espace_suppression": (AUTRE, "a supprimé la salle « {cible} »"),
    "salles.etat_lieux": (AUTRE, "a fait l'état des lieux de la location {cible}"),
    "salles.horaires": (AUTRE, "a changé les horaires d'un bâtiment"),
    "salles.occupation": (AUTRE, "a réservé la salle « {cible} »"),
    "salles.occupation_suppression": (AUTRE, "a libéré une salle : « {cible} »"),
    "salles.plan_type": (AUTRE, "a créé les salles d'un bâtiment"),
    "salles.preneur": (AUTRE, "a modifié la fiche d'un locataire"),
    "salles.preneur_anonymise": (AUTRE, "a rendu anonyme la fiche d'un locataire"),
    "salles.reconciliation": (AUTRE, "a remis en ordre les séances et les salles"),
    "salles.reprise_inventaire": (AUTRE, "a rangé l'inventaire par salle"),
    "salles.reservation": (AUTRE, "a noté la location {cible}"),
    "salles.reservation_deplacee": (AUTRE, "a déplacé la location {cible}"),
    "salles.reservation_etape": (AUTRE, "a fait avancer la location {cible}"),
    "salles.reservation_statut": (AUTRE, "a changé l'état de la location {cible}"),
    "salles.reservation_suppression": (AUTRE, "a supprimé la location {cible}"),
    "salles.site": (AUTRE, "a modifié un bâtiment"),
    "salles.site_suppression": (AUTRE, "a supprimé le bâtiment « {cible} »"),
    "secteur.rattacher": (AUTRE, "a rangé des fiches dans le secteur « {cible} »"),
    "secteur.rename": (AUTRE, "a renommé le secteur « {ancien} » en « {cible} »"),
    "sos.rapport": (AUTRE, "a préparé une feuille technique"),
    "statsimpact.dossier_bilan": (AUTRE, "a produit le dossier de bilan"),
    "statsimpact.export_csv": (AUTRE, "a exporté des statistiques"),
    "statsimpact.export_dynamique": (AUTRE, "a exporté des statistiques"),
    "statsimpact.export_fidele": (AUTRE, "a exporté des statistiques"),
    "statsimpact.export_magatomatique": (AUTRE, "a exporté des statistiques"),
}


class _Details(dict):
    def __missing__(self, cle):
        return "?"


def codes_du_theme(theme: str) -> list[str]:
    return [code for code, (t, _) in PHRASES.items() if t == theme]


def phrase(ligne, comptes: dict[str, str], metiers: dict[str, str]) -> str:
    """Ce qu'a fait la personne, à lire après son nom."""
    if ligne.action not in PHRASES:
        return "a fait un geste noté dans l'historique complet"
    try:
        details = json.loads(ligne.details or "{}")
    except ValueError:
        details = {}
    cible = (ligne.cible or "").strip()
    fiche = ligne.participant_id or next(iter(re.findall(r"participant\s?#(\d+)", cible)), None)
    valeurs = _Details({k: v for k, v in details.items()} if isinstance(details, dict) else {})
    valeurs.update(cible=re.sub(r"\s?#(\d+)", r" n° \1", cible) or "sans précision", fiche=f"la fiche n° {fiche}" if fiche else "une fiche",
                   compte=comptes.get(cible.lower(), cible or "un compte supprimé"), metier=metiers.get(cible, cible))
    return PHRASES[ligne.action][1].format_map(valeurs)
