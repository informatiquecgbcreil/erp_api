"""Contenu de l'aide intégrée.

Deux structures alimentent toute l'aide de l'application :

- ``AIDE_PAGES`` : aide contextuelle par page. La clé est le nom de
  l'endpoint Flask (ex: "main.dashboard"). Le gabarit ``layout.html``
  affiche automatiquement un bandeau « Comprendre cette page » sur
  chaque page référencée ici — aucun template à modifier.
- ``NOTICE`` : la notice complète (centre d'aide /aide), organisée en
  chapitres. C'est le mode d'emploi de référence, imprimable.

Un test (tests/test_aide.py) garantit que chaque clé de AIDE_PAGES
correspond à une vraie page de l'application : impossible de laisser
l'aide diverger du logiciel sans casser la CI.

Règles d'écriture (public : débutant complet) :
- vouvoiement, phrases courtes, pas de jargon technique ;
- dire d'abord À QUOI SERT la page, puis COMMENT s'en servir ;
- une astuce concrète quand c'est utile.
"""

#: La page « Statistiques » de la nouvelle interface a la même adresse que
#: l'analyse détaillée (« statsimpact.dashboard »), qui garde sa propre fiche.
AIDE_STATISTIQUES = {
    "titre": "Statistiques",
    "resume": "La fréquentation en un coup d'œil : combien de personnes, à quel rythme, dans quels ateliers, et qui vient.",
    "etapes": [
        "Choisissez la période en haut de page. Chaque chiffre est comparé à la même période, un an plus tôt.",
        "Cliquez sur un secteur ou sur un atelier : toute la page se recalcule pour lui seul.",
        "« Voir les nombres » donne le tableau derrière le graphique.",
    ],
    "astuce": "Une présence, c'est une venue ; une personne venue dix fois compte pour dix présences et une seule personne. Les excusés et les séances annulées ne comptent pas. Les tableaux, les horaires et les comparaisons plus fines sont dans l'analyse détaillée, en bas de page.",
}

AIDE_PAGES: dict[str, dict] = {
    # ------------------------------------------------------------------
    # Accueil et navigation
    # ------------------------------------------------------------------
    "main.dashboard": {
        "titre": "Le tableau de bord",
        "resume": "C'est votre page d'accueil : elle rassemble vos actions du jour, les points à traiter et les chiffres clés.",
        "etapes": [
            "Consultez les indicateurs pour voir l'activité de la structure d'un coup d'œil.",
            "Utilisez les boutons d'action rapide pour vos tâches courantes.",
            "La barre de recherche en haut retrouve une personne, un projet ou une subvention en quelques lettres.",
        ],
        "astuce": "Le bouton « Personnaliser » vous permet de choisir les indicateurs et raccourcis affichés. Le mode Simple/Expert (en haut à droite) allège ou enrichit l'affichage.",
    },
    "nouvelle.accueil": {
        "titre": "Aujourd'hui",
        "resume": "L'accueil de la nouvelle interface : vos séances du jour, ce qui reste à finir et quelques chiffres depuis la rentrée.",
        "etapes": [
            "Le bloc jaune montre la prochaine séance : « Faire l'appel » ouvre directement la feuille de présence.",
            "« À finir » liste les appels oubliés, les rappels proches et les fiches incomplètes.",
            "Les chiffres comptent les séances déjà tenues de votre secteur, ou de tout le centre si votre compte y a accès.",
        ],
        "astuce": "Le bouton « Ancienne interface », en bas du menu, vous ramène à la présentation habituelle à tout moment.",
    },
    "nouvelle.seances": {
        "titre": "Séances",
        "resume": "Vos séances d'aujourd'hui, les appels oubliés, les deux semaines à venir et la liste de vos ateliers.",
        "etapes": [
            "Touchez une séance du jour pour faire l'appel. En couleur foncée : l'appel n'est pas commencé.",
            "« Appels oubliés » liste les séances passées des douze derniers mois sans aucune présence : elles manquent dans vos chiffres.",
            "« Recopier une feuille papier » ouvre la saisie en grille : un mois entier d'un atelier sur un seul écran.",
            "Un atelier ouvre toutes ses séances : c'est là qu'on en ajoute.",
        ],
        "astuce": "Une séance qui n'a pas eu lieu ? Annulez-la depuis son atelier : elle quittera les appels oubliés sans fausser les chiffres.",
    },
    # L'appel partage l'adresse de l'émargement : sa fiche est rangée sous son geste principal.
    "nouvelle.appel_noter": {
        "titre": "L'appel",
        "resume": "Un appui sur un nom pour noter une personne présente, un second pour annuler. Tout s'enregistre aussitôt.",
        "etapes": [
            "Les personnes inscrites sont en haut ; en dessous, celles qui sont venues récemment sans inscription.",
            "« Autre cas » : en retard, excusé, faire signer, ou retirer de l'appel. C'est aussi là que se lisent l'inscription et le règlement.",
            "« Quelqu'un en plus » cherche une personne dans tout le centre, ou crée sa fiche : elle est aussitôt notée présente.",
            "« Terminer l'appel » vous ramène à votre journée. Rien d'autre à valider.",
        ],
        "astuce": "Une présence signée ou précisée par un motif ne s'efface pas d'un simple appui : il faut passer par « Autre cas ». Matériel, modules et bilan sont dans la feuille complète, en bas de page.",
    },
    "nouvelle.appel_chercher": {
        "titre": "Quelqu'un en plus",
        "resume": "Ajoutez à l'appel une personne qui n'était pas attendue, connue du centre ou non.",
        "etapes": [
            "Tapez son prénom, son nom ou son téléphone, puis touchez « Présent » à côté de la bonne personne.",
            "Personne ne correspond ? « Créer sa fiche » demande seulement un prénom et un nom.",
        ],
        "astuce": "Si l'application vous montre un nom proche, vérifiez : deux fiches pour une même personne faussent les statistiques.",
    },
    # Mêmes adresses que l'annuaire et la synthèse : leurs fiches d'aide sont rangées sous un geste.
    "nouvelle.personnes_chercher": {
        "titre": "Personnes",
        "resume": "Retrouvez quelqu'un par son prénom, son nom, son téléphone ou son e-mail. Sans recherche, la page montre les personnes venues récemment.",
        "etapes": [
            "Tapez les premières lettres, dans n'importe quel ordre : les accents et les majuscules ne comptent pas.",
            "Sur un grand écran, un clic affiche l'essentiel à droite ; « Ouvrir la fiche » montre le reste. Sur un téléphone, la fiche s'ouvre directement.",
            "Personne ne correspond ? « Ajouter » reprend le nom que vous venez de taper.",
        ],
        "astuce": "« Suivies par un autre secteur » montre les personnes déjà connues du centre dont la fiche ne vous est pas ouverte : n'en créez pas une deuxième. Les filtres et les exports sont dans la liste complète, en bas de page.",
    },
    "nouvelle.personne_resume": {
        "titre": "La fiche d'une personne",
        "resume": "Comment la joindre, ses venues, ses inscriptions, ses acquis, et ce qui manque sur sa fiche.",
        "etapes": [
            "« À compléter » ne demande que les informations absentes. Pour corriger une information déjà notée, passez par « Modifier ».",
            "Les barres montrent ses venues mois par mois : un creux se repère d'un coup d'œil.",
            "« Inscrire à » propose vos ateliers et leurs prochaines séances. Si c'est complet, la personne passe en liste d'attente.",
        ],
        "astuce": "Les venues comptées sont celles des statistiques : une absence excusée ou une séance annulée n'en est pas une. Notes, questionnaires, famille et règlements sont dans la fiche complète, en bas de page.",
    },
    "nouvelle.toutes_les_pages": {
        "titre": "Toutes les pages",
        "resume": "La liste de toutes les pages auxquelles vous avez droit, rangées par thème.",
        "etapes": [
            "Tapez ce que vous voulez faire, avec vos mots : « congés », « facture », « présences ».",
            "Cliquez sur la page trouvée.",
        ],
        "astuce": "Pour garder toutes ces pages dans le menu : Confort de lecture, Options avancées, « Ajouter le menu expert ».",
    },
    "main.guides_liste": {
        "titre": "Les guides pas à pas",
        "resume": "Un guide vous emmène sur les bonnes pages, dans le bon ordre, avec une explication à chaque étape.",
        "etapes": [
            "Choisissez un guide et cliquez sur « Démarrer ».",
            "Suivez le bandeau en haut de page : il vous dit quoi faire, étape par étape.",
            "Vous pouvez quitter un guide à tout moment et le reprendre plus tard.",
        ],
        "astuce": "Le glossaire (bouton en haut de la page) explique tous les mots du métier : parfait pour un nouvel arrivant.",
    },
    "main.glossaire": {
        "titre": "Le glossaire",
        "resume": "Tous les mots du métier et de l'application, expliqués simplement — le dico du social.",
        "etapes": [
            "Tapez un mot dans la barre de recherche pour le retrouver instantanément.",
            "Chaque terme indique aussi où le retrouver dans l'application.",
        ],
        "astuce": "Le bouton Imprimer permet d'en faire un livret d'accueil pour un nouveau salarié ou bénévole.",
    },
    "activite.saisie_grille": {
        "titre": "La saisie en grille",
        "resume": "Pour rattraper les feuilles d'émargement papier : un mois entier de présences en cases à cocher.",
        "etapes": [
            "Choisissez l'atelier puis le mois de la feuille papier.",
            "Cochez les présents (participants en lignes, dates en colonnes), puis Enregistrer.",
            "Si une séance ou une personne manque, ajoutez-la depuis les formulaires sous la grille.",
        ],
        "astuce": "Les cases 🔒 sont des présences signées au kiosque ou à statut particulier : elles ne se modifient que depuis la feuille d'émargement détaillée.",
    },
    "activite.emargements_attente": {
        "titre": "Les émargements en attente",
        "resume": "Toutes les séances passées sans présence saisie : la feuille n'est pas revenue, ou pas encore saisie.",
        "etapes": [
            "Les ateliers les plus en retard sont en haut de la liste.",
            "« Saisir (grille) » ouvre directement le bon atelier et le bon mois.",
            "« Relancer » pose un rappel dans « À traiter » pour courir après la feuille.",
        ],
        "astuce": "Une séance qui n'a réellement accueilli personne peut être annulée depuis sa page : elle sortira de cette liste.",
    },
    "main.mon_agenda": {
        "titre": "Synchroniser mon agenda",
        "resume": "Abonnez votre agenda (Google, Apple, Outlook) à vos séances : ajouté une fois, il se met à jour tout seul.",
        "etapes": [
            "Copiez votre lien personnel.",
            "Dans Google Agenda, « Autres agendas » → + → « À partir de l'URL » → collez le lien.",
            "Vos séances apparaissent ; Google les rafraîchit ensuite automatiquement (comptez quelques heures, ce n'est pas instantané).",
        ],
        "astuce": "Le lien est secret et ne contient aucun nom de participant. En cas de doute, régénérez-le : l'ancien cesse aussitôt de fonctionner.",
    },
    "main.impayes": {
        "titre": "Les impayés",
        "resume": "La liste de toutes les cotisations non soldées de l'année scolaire, la plus grosse ardoise en premier.",
        "etapes": [
            "Choisissez l'année scolaire (et le secteur si vous avez la vue globale).",
            "Le total à recouvrer est affiché en haut.",
            "Cliquez sur une personne pour ouvrir sa fiche : c'est là qu'on enregistre un règlement ou une relance.",
        ],
        "astuce": "Sur la fiche, le bouton « Relancer » pose un rappel dans « À traiter » ; le bouton « 🧾 Reçu » imprime une preuve de règlement pour la famille.",
    },
    "main.caisse": {
        "titre": "La caisse",
        "resume": "La boîte physique des espèces et chèques : les encaissements y entrent tout seuls, ici on compte et on dépose.",
        "etapes": [
            "Réglez d'abord le fond de caisse (la somme gardée en permanence pour rendre la monnaie).",
            "Comptez régulièrement : saisissez le total, l'application calcule l'écart et le trace.",
            "Pour un dépôt en banque : espèces au-dessus du fond + chèques, puis imprimez le bordereau.",
        ],
        "astuce": "Le guide « Je compte la caisse et je fais le dépôt » (page Guides) accompagne toute l'opération, pensé pour une première fois.",
    },
    "main.parcours_metier": {
        "titre": "Les parcours par métier",
        "resume": "Cette page part de votre situation réelle — accueil, animation, coordination, direction, finance ou administration — et propose les bons raccourcis.",
        "etapes": [
            "Repérez la carte qui correspond à votre rôle du moment.",
            "Cliquez sur l’action principale en vert pour démarrer rapidement.",
            "Utilisez les autres boutons pour accéder aux tâches liées.",
        ],
        "astuce": "Une même personne peut utiliser plusieurs cartes selon sa journée : accueil le matin, bilan l’après-midi.",
    },
    "main.assistant_bilan_financeur": {
        "titre": "L’assistant bilan financeur",
        "resume": "Une checklist pour préparer un dossier financeur sans oublier les pièces et données principales.",
        "etapes": [
            "Choisissez l’année puis la subvention à préparer.",
            "Vérifiez chaque point de la checklist : financeur, budget réel, dépenses et échéance.",
            "Ouvrez les documents prêts ou la qualité bilan pour finaliser.",
        ],
        "astuce": "Utilisez cette page quelques semaines avant l’échéance : elle sert à anticiper, pas seulement à exporter au dernier moment.",
    },
    "main.qualite_bilans": {
        "titre": "La qualité des données pour les bilans",
        "resume": "Cette page trie les anomalies selon leur impact sur les bilans : bloquant, important ou confort.",
        "etapes": [
            "Commencez toujours par les points bloquants.",
            "Traitez ensuite les points importants pour fiabiliser les chiffres.",
            "Gardez les points de confort pour les périodes plus calmes.",
        ],
        "astuce": "Cette vue est faite pour une réunion de préparation bilan : elle aide à répartir les corrections entre collègues.",
    },
    "main.direction_pilotage": {
        "titre": "Le pilotage direction",
        "resume": "Cette page rassemble les chiffres que la direction suit régulièrement : publics, présences, budget, bénévolat, alertes et échéances.",
        "etapes": [
            "Choisissez l’année et, si besoin, un secteur.",
            "Lisez d’abord les points de vigilance : ce sont les sujets à traiter ou à arbitrer.",
            "Utilisez les raccourcis pour ouvrir les documents, la qualité des données ou le support comité/CA.",
        ],
        "astuce": "Cette page ne remplace pas les bilans détaillés : elle sert de tableau de bord de décision rapide.",
    },
    "main.comite_pilotage": {
        "titre": "Le support comité / CA",
        "resume": "Une synthèse imprimable, sans données nominatives, pour préparer un comité de pilotage ou un conseil d’administration.",
        "etapes": [
            "Vérifiez les chiffres clés et les points de vigilance.",
            "Ajoutez vos commentaires oralement ou dans le compte rendu de réunion.",
            "Utilisez le bouton Imprimer / PDF pour partager le support.",
        ],
        "astuce": "Gardez cette vue courte : elle doit aider à décider, pas remplacer tous les tableaux détaillés.",
    },
    "main.journal_metier": {
        "titre": "Le journal métier",
        "resume": "Cette page retrace les actions importantes de l’application dans un langage plus lisible que le journal technique.",
        "etapes": [
            "Filtrez par type d’action ou par cible si vous cherchez un dossier précis.",
            "Regardez qui a fait l’action et à quelle date.",
            "Passez à la vue technique seulement si vous devez diagnostiquer finement un événement.",
        ],
        "astuce": "C’est un outil de confiance : il sert à comprendre ce qui s’est passé, pas à surveiller le travail quotidien.",
    },
    "admin.matrice_droits": {
        "titre": "La matrice des droits",
        "resume": "Une vue simple des permissions par rôle pour décider qui peut voir, modifier ou administrer les données sensibles.",
        "etapes": [
            "Lisez les permissions par grande famille : publics, activités, finances, bilans, ressources sensibles.",
            "Une coche indique que le rôle possède ce droit.",
            "Cliquez sur Modifier les droits pour ajuster les rôles si nécessaire.",
        ],
        "astuce": "Validez cette matrice en équipe de direction avant d’ouvrir de nouveaux accès.",
    },
    "main.dashboard_customize": {
        "titre": "Personnaliser votre tableau de bord",
        "resume": "Choisissez ici ce que VOUS voulez voir en arrivant dans l'application.",
        "etapes": [
            "Cochez les indicateurs et raccourcis qui vous servent au quotidien.",
            "Enregistrez : ce réglage n'affecte que votre compte, pas celui de vos collègues.",
        ],
        "astuce": "Le bouton « Réinitialiser » revient à l'affichage standard si vous êtes perdu.",
    },
    "main.global_search_results": {
        "titre": "La recherche globale",
        "resume": "Une seule barre de recherche pour tout retrouver : personnes, projets, subventions, ateliers, partenaires, quartiers.",
        "etapes": [
            "Tapez un nom (même partiel) : les résultats sont classés par type.",
            "Cliquez sur un résultat pour ouvrir sa fiche.",
        ],
        "astuce": "Vous pouvez préciser le type : « participants dupont » ne cherchera que dans les personnes.",
    },
    "main.suivi_rappels": {
        "titre": "À traiter — vos rappels et alertes",
        "resume": "Cette page rassemble tout ce qui demande votre attention : rappels, orientations en attente, échéances de projets et de budgets.",
        "etapes": [
            "Les éléments sont classés du plus urgent (rouge) au moins urgent.",
            "Cliquez sur un élément pour ouvrir la fiche concernée et agir.",
            "Créez vos propres rappels avec le bouton « Nouveau rappel » : ils apparaîtront ici à l'échéance.",
        ],
        "astuce": "Consultez cette page chaque matin : c'est votre liste de choses à faire.",
    },
    "main.hub_publics": {
        "titre": "L'espace Publics",
        "resume": "Le point d'entrée vers tout ce qui concerne les personnes : participants, orientations, quartiers.",
        "etapes": ["Choisissez une carte pour accéder au module correspondant."],
    },
    "main.hub_activites": {
        "titre": "L'espace Activités",
        "resume": "Le point d'entrée vers les ateliers, les séances, l'émargement et les projets.",
        "etapes": ["Choisissez une carte pour accéder au module correspondant."],
    },
    "main.hub_bilans": {
        "titre": "Pour qui est ce bilan ?",
        "resume": "Dites à qui vous l'envoyez : la page propose les documents qui conviennent.",
        "etapes": [
            "Choisissez l'année : elle suit dans les pages que vous ouvrez.",
            "Trouvez votre destinataire : la CAF, un financeur, le CA ou l'équipe.",
            "Avant d'envoyer, passez par « Vérifier les données ».",
        ],
        "astuce": "Vous ne voyez que les bilans ouverts par vos droits. Les pages plus rares sont en bas, dans « Toutes les autres pages ».",
    },
    "main.hub_ressources": {
        "titre": "L'espace Ressources",
        "resume": "Le point d'entrée vers les partenaires, questionnaires, inventaires et le matériel.",
        "etapes": ["Choisissez une carte pour accéder au module correspondant."],
    },
    "main.documents_exports": {
        "titre": "Documents prêts à transmettre",
        "resume": "Retrouvez ici, par année, les exports et documents imprimables : listes, bilans, fiches.",
        "etapes": [
            "Choisissez l'année en haut de la page.",
            "Cliquez sur un document pour le télécharger ou l'imprimer.",
        ],
    },

    # ------------------------------------------------------------------
    # Inscriptions annuelles (campagne de rentrée)
    # ------------------------------------------------------------------
    "inscriptions_annuelles.index": {
        "titre": "Les inscriptions de la rentrée",
        "resume": "Toutes les inscriptions de l'année scolaire en cours : qui s'est inscrit, à quels ateliers, qui veut donner un coup de main, et qui a réglé.",
        "etapes": [
            "Choisissez l'année scolaire en haut de la page (elle court de septembre à août).",
            "Cliquez sur « Nouvelle inscription » pour saisir un bulletin rempli à l'accueil.",
            "Utilisez les filtres pour retrouver ce que vous cherchez : reste à régler, envies de bénévolat, secteur.",
            "Le bouton « Exporter en XLSX » télécharge le fichier complet de la campagne, avec toutes les données récoltées.",
        ],
        "astuce": "Les compteurs du haut ne bougent pas avec les filtres : ils montrent toujours où en est la campagne entière.",
    },
    "inscriptions_annuelles.nouvelle": {
        "titre": "Saisir un bulletin d'inscription",
        "resume": "Le formulaire reprend le bulletin papier : coordonnées, secteur qui fait venir la personne, composition du foyer, ateliers choisis, envie de bénévolat.",
        "etapes": [
            "Seuls le nom et le prénom sont obligatoires : enregistrez ce que vous avez, complétez plus tard.",
            "Choisissez « individuelle » ou « familiale ». En familiale, cliquez sur « Ajouter une personne » pour chaque membre du foyer : le coût se met à jour à l'écran.",
            "Le nom d'un membre peut rester vide : celui de l'inscription est repris. Le lien de filiation est facultatif.",
            "Cochez les ateliers demandés. Si l'atelier n'existe pas encore, écrivez-le dans « Autres souhaits ».",
            "Si la personne veut faire du bénévolat, cochez la case : le formulaire déplie la mission et la grille des disponibilités.",
        ],
        "astuce": "Une personne qui veut aider sans savoir quand ? Cochez « Je ne sais pas encore » : elle apparaîtra quand même dans la liste des bénévoles.",
    },
    "inscriptions_annuelles.detail": {
        "titre": "Une inscription en détail",
        "resume": "Tout ce qui concerne un bulletin : la famille, ce qui a été demandé, la fiche participant, le coût et le règlement.",
        "etapes": [
            "« Créer la fiche participant » enregistre la personne dans l'annuaire avec le statut « en attente de 1re participation », ouvre une fiche pour chaque membre du foyer et les regroupe en famille.",
            "Si des fiches ressemblantes existent, rattachez l'inscription à la bonne plutôt que de créer un doublon.",
            "Le bloc « Ce que ça coûte » détaille l'adhésion et la participation de chaque personne, au tarif du jour de l'inscription.",
            "« Encaisser » enregistre la somme reçue, même partielle : elle se répartit toute seule sur les adhésions et participations. « Solder » encaisse exactement ce qu'il reste.",
            "« Fiche à imprimer » sort la feuille à donner à l'accueil au moment du paiement.",
        ],
        "astuce": "Le statut d'attente tombe tout seul dès le premier émargement : rien à faire à la main.",
    },
    "inscriptions_annuelles.fiche": {
        "titre": "La fiche d'inscription à imprimer",
        "resume": "La feuille récapitulative à remettre à l'accueil : coordonnées, foyer, ateliers, bénévolat et le décompte à payer.",
        "etapes": [
            "Cliquez sur « Imprimer la fiche ». Les menus de l'application n'apparaissent pas sur le papier.",
            "Le cadre du bas détaille l'adhésion, la participation par personne et le total dû, puis les cases à cocher : intégralement réglé, acompte ou rien réglé.",
        ],
        "astuce": "Le décompte utilise le barème des tarifs de l'année. S'il est vide, les montants s'affichent à 0 € : complétez-le dans Ressources → Tarifs.",
    },

    # ------------------------------------------------------------------
    # Participants
    # ------------------------------------------------------------------
    "participants.list_participants": {
        "titre": "L'annuaire des participants",
        "resume": "Toutes les personnes accueillies par la structure, tous secteurs confondus. Une personne = une seule fiche, même si elle fréquente plusieurs secteurs.",
        "etapes": [
            "Recherchez par nom dans la barre de recherche.",
            "Cliquez sur une personne pour ouvrir sa fiche complète.",
            "« Nouveau participant » crée une fiche : vérifiez d'abord que la personne n'existe pas déjà !",
        ],
        "astuce": "Une fiche en double fausse toutes les statistiques. En cas de doute, cherchez d'abord, créez ensuite. La page « Doublons » aide à fusionner les fiches créées en double.",
    },
    "participants.new_participant": {
        "titre": "Créer une fiche participant",
        "resume": "Enregistrez une nouvelle personne. Seuls le nom et le prénom sont obligatoires, mais chaque information compte pour les bilans.",
        "etapes": [
            "Renseignez au minimum nom et prénom.",
            "La date de naissance et le quartier servent aux statistiques officielles (CAF/SENACS) : renseignez-les dès que possible.",
            "Posez la question du droit à l'image et enregistrez la réponse : votre nom et la date seront tracés comme preuve.",
        ],
        "astuce": "Une fiche complète aujourd'hui = un bilan SENACS juste en mars. Les fiches incomplètes sont signalées dans « Qualité des données ».",
    },
    "participants.edit_participant": {
        "titre": "La fiche participant",
        "resume": "Toutes les informations d'une personne : identité, coordonnées, quartier, droit à l'image, parcours.",
        "etapes": [
            "Modifiez les champs puis « Enregistrer ».",
            "La section « Droit à l'image » trace qui a recueilli la réponse et quand : c'est votre preuve RGPD.",
            "« Exporter toutes les données » génère le dossier complet à remettre à la personne si elle le demande (obligation légale, délai d'un mois).",
        ],
        "astuce": "L'anonymisation est définitive : elle efface l'identité mais conserve les chiffres pour les statistiques. À utiliser si la personne demande l'effacement de ses données.",
    },
    "participants.import_annuaire": {
        "titre": "Importer un annuaire",
        "resume": "Créez en une fois les fiches des habitants listés dans un fichier Excel, sans doublon.",
        "etapes": [
            "Choisissez le fichier : l'outil l'analyse d'abord sans rien créer.",
            "Vérifiez l'aperçu, puis validez la création des fiches.",
            "Une sauvegarde complète est faite juste avant la création. « Annuler cet import » retire les fiches du dernier import qui n'ont pas servi depuis.",
        ],
        "astuce": "Une fiche qui a déjà reçu des présences ou une inscription n'est jamais retirée par l'annulation.",
    },
    "participants.duplicates": {
        "titre": "Fusionner les fiches en double",
        "resume": "Quand une personne a été créée deux fois, cette page permet de fusionner les fiches sans perdre l'historique.",
        "etapes": [
            "Vérifiez que les fiches proposées concernent bien la même personne.",
            "Choisissez la fiche à conserver : les présences et données de l'autre y seront rattachées.",
        ],
        "astuce": "En cas de doute (homonymes !), comparez les dates de naissance avant de fusionner.",
    },

    # ------------------------------------------------------------------
    # Activités / ateliers / émargement
    # ------------------------------------------------------------------
    "activite.index": {
        "titre": "Les ateliers et activités",
        "resume": "La liste des ateliers de votre secteur : ateliers réguliers, accompagnements individuels, événements.",
        "etapes": [
            "Cliquez sur un atelier pour voir ses séances.",
            "« Nouvelle activité » crée un atelier ; vous ajouterez ensuite ses séances.",
            "Sur la fiche de l'atelier, cochez son « type de public » (familles, jeunes, personnes âgées…) : il est repris dans le Dossier bilan. Une suggestion calculée d'après les venues vous aide à choisir.",
            "La corbeille conserve les ateliers supprimés : rien n'est perdu par erreur.",
        ],
        "astuce": "Renseignez les horaires des séances : ils alimentent les « heures face public » du bilan SENACS.",
    },
    "activite.sessions": {
        "titre": "Les séances d'un atelier",
        "resume": "Chaque date d'atelier est une séance. C'est depuis ici que vous faites l'émargement (la liste de présence).",
        "etapes": [
            "« Nouvelle séance » pour ajouter une date.",
            "Cliquez sur « Émargement » pour pointer les présents.",
            "Les séances annulées peuvent être marquées comme telles plutôt que supprimées.",
        ],
    },
    "activite.emargement": {
        "titre": "L'émargement (liste de présence)",
        "resume": "Pointez les personnes présentes à la séance. C'est LA donnée qui alimente toutes vos statistiques de fréquentation.",
        "etapes": [
            "Cochez les présents parmi les inscrits, ou ajoutez une personne via la recherche.",
            "Une personne absente de l'annuaire ? Créez sa fiche d'abord (bouton dédié).",
            "La feuille peut être signée sur écran (tablette) ou imprimée puis archivée.",
        ],
        "astuce": "Un émargement fait le jour même est fiable ; un émargement reconstitué de mémoire en fin de mois ne l'est pas. Les présences comptent pour les bilans CAF.",
    },
    "activite.participants": {
        "titre": "Les participants de votre secteur",
        "resume": "La vue « secteur » de l'annuaire : les personnes qui fréquentent vos activités.",
        "etapes": [
            "Cliquez sur une personne pour modifier sa fiche.",
            "Générez une attestation de participation depuis la fiche.",
        ],
    },
    "activite.attestations": {
        "titre": "Les attestations de participation",
        "resume": "Générez des attestations officielles (présence, participation) en série pour un groupe de personnes.",
        "etapes": [
            "Sélectionnez les personnes concernées.",
            "Choisissez les options du document puis générez : un fichier Word par personne.",
        ],
    },
    "activite.emargement_models": {
        "titre": "Les modèles de feuilles d'émargement",
        "resume": "Personnalisez l'apparence des feuilles d'émargement imprimées (logo, mentions, colonnes).",
        "etapes": [
            "Créez un modèle par type de besoin (atelier régulier, événement…).",
            "Le modèle choisi s'applique au moment d'imprimer une feuille.",
        ],
    },

    # ------------------------------------------------------------------
    # Projets
    # ------------------------------------------------------------------
    "projets.projets_list": {
        "titre": "Les projets",
        "resume": "Un projet = une action structurée avec des objectifs, un budget et des indicateurs (ex : CLAS, FLE, projet jardin).",
        "etapes": [
            "Cliquez sur un projet pour ouvrir son dossier complet.",
            "« Nouveau projet » : donnez un nom et un secteur, vous compléterez ensuite.",
        ],
        "astuce": "Reliez vos ateliers aux projets : les présences alimenteront automatiquement les indicateurs du projet.",
    },
    "projets.projets_edit": {
        "titre": "Le dossier d'un projet",
        "resume": "Tout le projet en un seul endroit : description, actions, journal de bord, indicateurs, budget, bilans.",
        "etapes": [
            "Les onglets du haut naviguent entre les volets du projet.",
            "Le journal de bord garde la mémoire des faits marquants : remplissez-le au fil de l'eau, il nourrira vos bilans.",
            "« Indicateurs » mesure l'avancement ; « Budget » suit les charges et produits.",
        ],
    },
    "projets.finance_home": {
        "titre": "Le pilotage financier",
        "resume": "La vue d'ensemble financière : où en sont les budgets, secteur par secteur.",
        "etapes": [
            "Choisissez votre secteur et l'année.",
            "La vue « simple » va à l'essentiel ; la vue détaillée montre toutes les lignes.",
        ],
    },
    "projets.finance_secteur": {
        "titre": "Le pilotage financier du secteur",
        "resume": "Le tableau de bord financier annuel de votre secteur : subventions, dépenses, restes à consommer.",
        "etapes": [
            "Vérifiez les alertes en haut de page : elles signalent les incohérences à corriger.",
            "L'export Excel produit le dossier financier annuel complet.",
        ],
    },

    # ------------------------------------------------------------------
    # Subventions et dépenses
    # ------------------------------------------------------------------
    "veille.index": {
        "titre": "La veille financements",
        "resume": "L'application surveille internet pour vous : appels à projets, AMI, appels à candidatures et subventions susceptibles de financer l'association, collectés automatiquement tous les 3 jours.",
        "etapes": [
            "Les opportunités les plus pertinentes (score le plus haut) sont en haut de la liste : le score compte les mots-clés qui correspondent à l'association (Oise, éducation populaire, CAF, jeunesse…).",
            "Cliquez sur un titre pour ouvrir l'appel sur le site du financeur.",
            "Changez le statut (« À étudier », « Candidature en cours », « Écarté »…) pour organiser le travail d'équipe : la veille s'en souvient.",
            "Les dates de clôture à moins de 15 jours s'affichent en rouge : ne les laissez pas passer !",
        ],
        "astuce": "« Rafraîchir maintenant » relance la collecte sans attendre. La première fois, ouvrez la page Sources : la source Aides-territoires (la plus riche) demande une clé API gratuite.",
    },
    "veille.sources": {
        "titre": "Les sources de la veille",
        "resume": "La liste des sites que la veille lit tous les 3 jours : ajoutez, corrigez ou mettez en pause une source.",
        "etapes": [
            "Chaque source affiche sa dernière lecture : un ✔ vert si tout va bien, un ✖ rouge avec le message d'erreur sinon (adresse à corriger, clé API manquante…).",
            "Pour Aides-territoires : créez un compte gratuit sur aides-territoires.beta.gouv.fr et collez votre clé API dans la fiche.",
            "Ajoutez vos propres sources : le flux RSS d'une fondation, la page « appels à projets » de votre ville ou de votre agglomération.",
        ],
        "astuce": "Le type « Page web (extraction de liens) » fonctionne avec n'importe quel site : la veille y repère les liens contenant « appel à projets », « subvention », etc.",
    },
    "main.subventions_list": {
        "titre": "Les subventions",
        "resume": "Chaque financement reçu (CAF, Ville, État…) est une subvention, découpée en lignes de budget.",
        "etapes": [
            "Cliquez sur une subvention pour ouvrir son pilotage détaillé.",
            "« Nouvelle subvention » : nom, secteur, année et montants.",
        ],
        "astuce": "Le « demandé » est ce que vous avez sollicité, l'« attribué » ce qui est accordé, le « reçu » ce qui est arrivé sur le compte. Les trois peuvent différer !",
    },
    "main.subvention_pilotage": {
        "titre": "Le pilotage d'une subvention",
        "resume": "Suivez ligne par ligne l'utilisation d'un financement : prévu, dépensé, reste à consommer.",
        "etapes": [
            "Créez les lignes de budget correspondant aux postes de votre convention.",
            "Rattachez les dépenses aux lignes : le « consommé » se calcule tout seul.",
            "Le bilan de la subvention (bouton dédié) est votre justificatif pour le financeur.",
        ],
        "astuce": "Une dépense peut être répartie entre plusieurs lignes ou subventions (ventilation au prorata).",
    },
    "budget.depenses_list": {
        "titre": "Les dépenses",
        "resume": "Toutes les dépenses enregistrées, avec leur affectation aux subventions.",
        "etapes": [
            "« Nouvelle dépense » : montant, libellé, justificatif, et affectation à une ou plusieurs lignes de budget.",
            "Une dépense non affectée n'est justifiée auprès d'aucun financeur.",
            "« À vérifier » : les dépenses à 0 € et celles dont la répartition ne correspond pas au montant.",
        ],
    },
    "budget.depenses_a_verifier": {
        "titre": "Les dépenses à vérifier",
        "resume": "La liste des dépenses dont les chiffres se contredisent, à contrôler avant de rendre un bilan à un financeur.",
        "etapes": [
            "Choisissez l'exercice de votre bilan, ou laissez « Tous ».",
            "Prenez les sections dans l'ordre : les montants à 0 €, puis les répartitions fausses. Les plus gros écarts sont en premier.",
            "Cliquez sur « Corriger », vérifiez sur la facture et enregistrez. Le bouton « Dépenses à vérifier », en haut de la dépense, vous ramène à la liste.",
        ],
        "astuce": "Une répartition incomplète peut être voulue, par exemple en attendant la réponse d'un financeur : laissez-la telle quelle. Une répartition différente du montant, elle, est toujours une erreur.",
    },
    "budget.depense_new": {
        "titre": "Enregistrer une dépense",
        "resume": "Saisissez la dépense puis affectez-la aux budgets concernés : c'est ce qui permet de justifier l'usage des subventions.",
        "etapes": [
            "Renseignez le montant, la date et le libellé (et la pièce justificative si possible).",
            "Affectez la dépense à une ou plusieurs lignes de subvention.",
            "Pour un avoir ou un remboursement, tapez un montant négatif : une case de confirmation apparaît.",
        ],
        "astuce": "Saisissez les dépenses au fil de l'eau : un bilan financier se prépare toute l'année, pas la veille de l'échéance.",
    },
    "budget.depense_edit": {
        "titre": "Modifier une dépense",
        "resume": "Corrigez une dépense, sa répartition entre financeurs et ses justificatifs.",
        "etapes": [
            "Changez le libellé, le montant ou la date, puis enregistrez.",
            "Si une seule ligne finance la dépense, sa part suit le nouveau montant toute seule.",
            "Si plusieurs lignes la financent, l'écran suivant vous demande ce que chacune paie maintenant. Rien n'est enregistré avant votre réponse.",
        ],
        "astuce": "Le total affecté dépasse le montant de la dépense ? Cliquez sur « Enregistrer les modifications » sans rien changer : la répartition est remise d'aplomb, ou l'écran de répartition s'ouvre.",
    },

    # ------------------------------------------------------------------
    # Bilans et statistiques
    # ------------------------------------------------------------------
    "main.stats": {
        "titre": "Les statistiques",
        "resume": "Les chiffres de fréquentation et d'activité, filtrables par année, secteur et projet.",
        "etapes": [
            "Réglez les filtres en haut puis parcourez les indicateurs.",
            "Ces chiffres viennent des émargements : leur fiabilité dépend du pointage des présences.",
        ],
    },
    "main.stats_bilans": {
        "titre": "Stats & bilans",
        "resume": "La vue de pilotage : indicateurs clés et accès aux différents bilans.",
        "etapes": ["Choisissez l'année et le périmètre, puis ouvrez le bilan souhaité."],
    },
    "main.bilan_global": {
        "titre": "Le bilan financeurs",
        "resume": "La synthèse financière globale de la structure, prête à présenter aux financeurs.",
        "etapes": [
            "Vérifiez l'année sélectionnée.",
            "L'export Excel produit le document à transmettre.",
        ],
    },
    "bilans.dashboard": {
        "titre": "Les bilans",
        "resume": "Le centre des bilans : par secteur, par subvention, bilans narratifs (« lourds ») et SENACS.",
        "etapes": ["Choisissez le type de bilan selon votre destinataire (financeur, CA, CAF)."],
    },
    "bilans.bilan_senacs": {
        "titre": "Le bilan SENACS (CAF)",
        "resume": "L'enquête annuelle nationale des centres sociaux. Cette page pré-calcule les chiffres demandés à partir de vos données.",
        "etapes": [
            "Choisissez l'année des données (campagne SENACS de l'année suivante).",
            "Vérifiez les alertes : fiches sans date de naissance, séances sans durée — corrigez-les pour fiabiliser les chiffres.",
            "Exportez les tableaux de consolidation et reportez-les dans senacs.fr.",
        ],
        "astuce": "Les participants sont automatiquement dédoublonnés entre secteurs : une personne qui fréquente trois ateliers compte une seule fois, comme l'exige l'enquête. Bénévolat, emplois et finances restent à saisir à la main.",
    },
    "main.qualite_donnees_transverse": {
        "titre": "La qualité des données",
        "resume": "Le détecteur de fiches incomplètes ou incohérentes : tout ce qui risque de fausser vos bilans.",
        "etapes": [
            "Parcourez les anomalies par famille (participants, projets, finances…).",
            "Cliquez sur une anomalie pour ouvrir la fiche et la corriger.",
            "Créez un rappel sur une anomalie pour la traiter plus tard.",
        ],
        "astuce": "Dix minutes par semaine sur cette page = des bilans annuels sans mauvaise surprise.",
    },
    "statsimpact.dashboard": {
        "titre": "Résultats et impact des activités",
        "resume": "Analyses détaillées de la fréquentation : démographie, assiduité, comparaisons entre périodes.",
        "etapes": [
            "Réglez les filtres (période, secteur, ateliers).",
            "Les graphiques se mettent à jour automatiquement.",
            "Liste des ateliers : un atelier d'un autre secteur apparaît, marqué « autre secteur, séances imputées ici », quand certaines de ses séances sont comptées dans votre secteur. Les ateliers inactifs s'affichent en cochant « Inclure les ateliers inactifs ». Aucun atelier coché = tous les ateliers du périmètre ; une case cochée ne compte qu'après « Appliquer ».",
        ],
    },
    "statsimpact.exports": {
        "titre": "Exports des résultats et de l'impact",
        "resume": "Les exports de la fréquentation : le Dossier bilan pour les financeurs, puis les fichiers de vérification et les tableaux détaillés, réservés à l'usage interne.",
        "etapes": [
            "Choisissez la période et le périmètre.",
            "Liste des ateliers : un atelier d'un autre secteur apparaît, marqué « autre secteur, séances imputées ici », quand certaines de ses séances sont comptées dans votre secteur. Les ateliers inactifs s'affichent en cochant « Inclure les ateliers inactifs ». Aucun atelier coché = tous les ateliers du périmètre ; une case cochée ne compte qu'après « Appliquer ».",
            "Téléchargez l'export adapté à votre besoin.",
            "Chaque bouton porte une étiquette : « Agrégé » (aucune donnée personnelle, peut être transmis à un financeur ou à un assistant d'IA en ligne), « Pseudonymisé » (les noms sont remplacés par un code, mais cela reste une donnée personnelle) ou « Nominatif » (noms des participants). Seuls les fichiers « Agrégé » sortent du centre.",
            "Magatomatique classique : une synthèse, puis une feuille par atelier avec les participants en lignes et les séances en colonnes.",
            "Magatomatique dynamique : un classeur pour vérifier vos chiffres avant un bilan. Corrigez une fiche ou un pointage dans l'onglet « Général » (P présent, R retard, E excusé) : les onglets par atelier et la synthèse se recalculent.",
            "Une erreur trouvée dans le classeur se corrige ensuite dans l'application (fiche participant, saisie en grille) : le classeur ne modifie jamais l'application.",
            "« Version pseudonymisée » : le nom est remplacé par un code (P-…), sans prénom ni date de naissance ; l'âge, le genre, le quartier et les présences restent. Tapez le code dans la barre de recherche pour retrouver la fiche.",
            "Dossier bilan : tous les chiffres d'un bilan de financeur ou d'un rapport d'activité sur le secteur ou les ateliers choisis (séances, heures, lieux, personnes par sexe, âge et quartier, résidents QPV, types de public, projection jusqu'au 31 décembre, subventions, bénévolat). Il ne contient aucune donnée personnelle.",
            "Le fichier « .md » du Dossier bilan est fait pour un assistant d'IA : déposez-le dans la conversation et demandez-lui de remplir votre bilan. Il commence par un mode d'emploi qui explique chaque chiffre à l'assistant.",
        ],
        "astuce": "Le Magatomatique dynamique contient des noms : gardez-le en interne, ne l'envoyez pas à un partenaire et ne le déposez pas dans un outil d'IA en ligne. Ne triez pas des cellules isolées dans « Général » : triez des lignes entières, ou pas du tout.",
    },

    # ------------------------------------------------------------------
    # Administration et contrôle
    # ------------------------------------------------------------------
    "admin.users": {
        "titre": "Les comptes utilisateurs",
        "resume": "Créez les comptes de vos collègues et choisissez leur rôle : c'est le rôle qui détermine ce que chacun peut voir et faire.",
        "etapes": [
            "« Créer un compte » : email, mot de passe provisoire, rôle et secteur.",
            "Rôle « responsable_secteur » : accès limité à son secteur. Rôle « direction » : accès global complet. Rôle « admin_tech » : gestion technique sans les données métier.",
            "Un collègue qui part ? Supprimez ou désactivez son compte le jour même.",
        ],
        "astuce": "Donnez à chacun le rôle MINIMUM nécessaire : c'est la meilleure protection des données de vos publics.",
    },
    "main.controle": {
        "titre": "La page Contrôle",
        "resume": "Les outils de vérification et de configuration avancée de l'application.",
        "etapes": [
            "« Purge RGPD » gère l'anonymisation des fiches inactives.",
            "Le référentiel de consommation sert aux estimations d'impact énergétique.",
        ],
    },
    "main.purge_rgpd": {
        "titre": "La purge RGPD",
        "resume": "La loi interdit de garder indéfiniment les données d'une personne qui ne vient plus. Cette page anonymise automatiquement les fiches sans activité depuis 3 ans.",
        "etapes": [
            "Consultez la liste des fiches en attente d'anonymisation.",
            "Une personne listée fréquente encore la structure ? Ouvrez sa fiche et enregistrez-la : elle sort de la liste.",
            "La purge tourne toute seule chaque jour ; le bouton permet de la lancer immédiatement.",
        ],
        "astuce": "L'anonymisation conserve les chiffres (les présences passées comptent toujours dans les statistiques) mais efface définitivement l'identité.",
    },

    # ==================================================================
    # PHASE 2 — modules secondaires
    # ==================================================================

    # ---------------------- Projets (compléments) ----------------------
    "projets.projets_new": {
        "titre": "Créer un projet",
        "resume": "Donnez un nom et un secteur à votre projet ; vous compléterez ensuite ses actions, son budget et ses indicateurs.",
        "etapes": [
            "Renseignez le nom et le secteur porteur.",
            "Validez : vous arrivez sur le dossier du projet, à enrichir au fil de l'eau.",
        ],
    },
    "projets.finance_simple": {
        "titre": "Finance — vue simple",
        "resume": "Une vue allégée des finances de votre secteur, à l'essentiel : ce qui rentre, ce qui sort, ce qui reste.",
        "etapes": ["Choisissez l'année ; passez à la vue détaillée si vous avez besoin du détail ligne par ligne."],
    },

    # ---------------------- Pédagogie -----------------------------------
    "pedagogie.index": {
        "titre": "Suivi des apprentissages",
        "resume": "Le module pédagogique part d'une séance réelle : qu'est-ce qu'on travaille aujourd'hui, qui est là, et est-ce que les personnes progressent ?",
        "etapes": [
            "« Évaluer le groupe » pour noter où en est chaque personne, séance après séance.",
            "Le passeport de compétences de chaque participant garde la trace de son parcours.",
        ],
        "astuce": "Inutile de tout remplir : choisissez 2 ou 3 savoir-faire par séance, c'est suffisant pour suivre une progression.",
    },
    "activite.evaluation_batch": {
        "titre": "Évaluer le groupe",
        "resume": "Un clic par personne pour dire où elle en est. Le résultat arrive aussitôt dans son passeport.",
        "etapes": [
            "Choisissez la compétence que vous regardez, puis le niveau de chaque personne.",
            "Laissez vide ce que vous n'avez pas observé : rien ne change pour ces personnes.",
            "Ajoutez une phrase si besoin, en choisissant qui pourra la lire.",
            "Enregistrez : seuls les niveaux modifiés sont mis à jour.",
        ],
        "astuce": "Un second clic sur un niveau l'annule. Seules les personnes venues apparaissent : une absence excusée ne s'évalue pas.",
    },
    "pedagogie.participant_passeport": {
        "titre": "Le passeport d'une personne",
        "resume": "Tout ce que l'équipe sait du parcours d'une personne, dans l'ordre des dates.",
        "etapes": [
            "« Ce que la personne sait faire » compare le point de départ et aujourd'hui, avec la dernière preuve.",
            "« Entre nous » rassemble les notes réservées à l'équipe.",
            "« La suite » garde la prochaine étape, choisie avec la personne.",
            "« Voir la feuille à lui remettre » ouvre la page à imprimer.",
        ],
        "astuce": "Une note n'est imprimée sur la feuille que si vous avez coché « Sur sa feuille ».",
    },
    "pedagogie.participant_passeport_feuille": {
        "titre": "La feuille à remettre",
        "resume": "Une page en mots simples, à imprimer et à donner à la personne : ses réussites, où elle en est et la suite.",
        "etapes": [
            "Relisez la feuille avec la personne.",
            "Imprimez-la ou enregistrez-la en PDF.",
        ],
        "astuce": "Les notes d'équipe n'y figurent jamais. Pour ajouter une phrase, cochez « Sur sa feuille » dans l'onglet Notes du passeport.",
    },
    "pedagogie.bilan_acquis": {
        "titre": "Le bilan des acquis",
        "resume": "Ce que les personnes ont appris entre leur première et leur dernière évaluation de la période.",
        "etapes": [
            "Choisissez les dates, puis un secteur ou un atelier si besoin.",
            "Recopiez le paragraphe dans votre rapport, ou imprimez la page.",
            "Gardez le tableau des preuves dans l'équipe : il n'est pas imprimé.",
        ],
        "astuce": "Une personne ne compte que si une même compétence a été évaluée à deux dates différentes. Pensez à évaluer dès la première séance : sans point de départ, pas de progression à montrer.",
    },
    "pedagogie.parcours_pedagogique": {
        "titre": "Le suivi simple d'une séance",
        "resume": "Pour une séance donnée, dites ce qui est travaillé, puis évaluez le groupe.",
        "etapes": [
            "Sélectionnez la séance.",
            "Ajoutez ce qui est travaillé ce jour-là.",
            "« Évaluer le groupe » : un clic par personne. C'est ce résultat qui compte dans le bilan des acquis.",
        ],
        "astuce": "Vous retrouvez les séances de votre secteur et des ateliers intersecteurs, avec tous leurs présents, même suivis par un autre secteur. Le droit « Voir les participants (tous secteurs) » permet aussi de consulter les autres séances.",
    },
    "pedagogie.modules_pedagogiques": {
        "titre": "Les modules pédagogiques",
        "resume": "Un module regroupe des compétences qui vont ensemble (ex : « bases du numérique », « FLE niveau A1 »), pour les réutiliser facilement.",
        "etapes": ["Créez un module, puis rattachez-y les compétences des référentiels."],
    },
    "pedagogie.objectifs": {
        "titre": "Compétences et objectifs",
        "resume": "Définissez et suivez les objectifs de compétences, en lien avec les référentiels.",
        "etapes": ["Parcourez les compétences ; suivez leur progression à partir des observations de séances."],
    },
    "pedagogie.suivi_pedagogique": {
        "titre": "Le suivi pédagogique",
        "resume": "La vue d'ensemble de la progression des participants sur les compétences travaillées.",
        "etapes": ["Repérez qui progresse et qui a besoin d'un appui particulier."],
    },
    "pedagogie.pilotage_objectifs": {
        "titre": "Pilotage des objectifs (RA / PAG)",
        "resume": "La synthèse des objectifs pour vos documents officiels : Rapport d'Activité et Projet d'Animation Globale.",
        "etapes": ["Consultez les indicateurs agrégés ; exportez pour vos bilans."],
    },
    "pedagogie.plan_projet": {
        "titre": "Le plan de projet pédagogique",
        "resume": "Structurez les objectifs pédagogiques d'un projet et reliez-les aux compétences travaillées.",
        "etapes": ["Décrivez les objectifs ; rattachez-les aux modules et compétences."],
    },
    "pedagogie.referentiels_list": {
        "titre": "Les référentiels de compétences",
        "resume": "Les bibliothèques de compétences (numérique, FLE…) dans lesquelles vous piochez pour vos séances.",
        "etapes": [
            "Ouvrez un référentiel pour voir ses compétences.",
            "Vous pouvez importer des compétences en masse via un fichier CSV.",
        ],
    },
    "pedagogie.kiosk_pedagogique": {
        "titre": "Les observations d'objectifs",
        "resume": "Des observations libres sur les objectifs d'une séance. Elles se lisent dans le passeport, mais ne comptent pas dans le bilan des acquis.",
        "etapes": [
            "Sélectionnez la séance : les anciennes observations sont conservées.",
            "Pour mesurer un progrès, préférez « Évaluer le groupe ».",
        ],
    },

    # ---------------------- Partenaires & orientations ------------------
    "partenaires.index": {
        "titre": "L'annuaire des partenaires",
        "resume": "Tous vos partenaires (institutions, associations, écoles, bailleurs…) avec leurs domaines d'intervention.",
        "etapes": [
            "Cliquez sur un partenaire pour voir ou modifier sa fiche.",
            "« Nouveau partenaire » pour en ajouter un.",
            "Les domaines d'orientation servent à proposer le bon partenaire lors d'une orientation.",
        ],
    },
    "partenaires.create": {
        "titre": "Ajouter un partenaire",
        "resume": "Enregistrez un nouveau partenaire et ses domaines d'intervention.",
        "etapes": [
            "Renseignez le nom et les coordonnées.",
            "Cochez les domaines pour lesquels ce partenaire peut accueillir vos orientations.",
        ],
    },
    "partenaires.orientations": {
        "titre": "Les orientations (accès aux droits)",
        "resume": "Le suivi des personnes que vous orientez vers un partenaire ou un dispositif (logement, santé, emploi, administratif…).",
        "etapes": [
            "Filtrez par année, domaine ou statut.",
            "Mettez à jour le statut d'une orientation au fil de son avancement.",
            "Le tableau de bord en haut résume l'activité d'accès aux droits — utile pour le bilan SENACS.",
        ],
        "astuce": "L'accès aux droits est un indicateur valorisé par la CAF : tracez vos orientations, même informelles.",
    },

    # ---------------------- Quartiers -----------------------------------
    "quartiers.index": {
        "titre": "Les quartiers",
        "resume": "La liste des quartiers utilisés pour rattacher les participants et produire les statistiques de territoire.",
        "etapes": [
            "Ajoutez vos quartiers d'intervention.",
            "Marquez ceux classés en politique de la ville (QPV) : c'est un indicateur clé pour la CAF et la Ville.",
        ],
        "astuce": "Un quartier bien renseigné (avec son statut QPV) alimente automatiquement le bilan SENACS.",
    },
    "quartiers.stats": {
        "titre": "Statistiques par quartier",
        "resume": "La répartition de vos publics par quartier, avec le focus politique de la ville (QPV).",
        "etapes": ["Consultez les chiffres ; ils dépendent du quartier renseigné sur les fiches participants."],
    },

    # ---------------------- Questionnaires ------------------------------
    "questionnaires.index": {
        "titre": "Les questionnaires",
        "resume": "Créez des questionnaires (satisfaction, besoins, évaluation) à faire remplir lors des séances.",
        "etapes": [
            "Cliquez sur un questionnaire pour le modifier ou voir ses réponses.",
            "« Nouveau questionnaire » pour en créer un.",
        ],
    },
    "questionnaires.create": {
        "titre": "Créer un questionnaire",
        "resume": "Donnez un titre à votre questionnaire ; vous ajouterez ensuite ses questions.",
        "etapes": ["Renseignez le titre et le secteur, puis ajoutez les questions une à une."],
    },

    # ---------------------- Insertion -----------------------------------
    "insertion.index": {
        "titre": "Le module Insertion",
        "resume": "Le suivi du parcours d'insertion socio-professionnelle : titres de séjour, parcours, positionnements, certifications. Ces données sont sensibles et réservées aux agents habilités.",
        "etapes": [
            "Recherchez une personne pour ouvrir son dossier d'insertion.",
            "Renseignez son parcours au fil des étapes.",
        ],
        "astuce": "Ces informations sont protégées : seuls les comptes autorisés y accèdent. Ne les renseignez que si elles sont utiles à l'accompagnement.",
    },
    "insertion.referentiels_overview": {
        "titre": "Les référentiels Insertion",
        "resume": "Les listes de choix du module insertion (titres de séjour, niveaux, dispositifs, prescripteurs…), à tenir à jour.",
        "etapes": ["Ouvrez un référentiel pour ajouter, modifier ou retirer ses valeurs."],
    },

    # ---------------------- Budgets prévisionnels -----------------------
    "previsionnel.index": {
        "titre": "Les budgets demandés",
        "resume": "Préparez les budgets prévisionnels par secteur et par année, avant de solliciter vos financeurs.",
        "etapes": [
            "Créez un budget : secteur, année, et postes de dépenses/recettes (à partir du référentiel).",
            "Comparez ensuite le prévu au réalisé pour piloter en cours d'année.",
        ],
        "astuce": "Un budget prévisionnel sert de base à vos demandes de subvention : il se transforme en lignes réelles une fois le financement obtenu.",
    },
    "previsionnel.referentiel": {
        "titre": "Le référentiel budgétaire",
        "resume": "Les comptes, catégories et modèles de budget réutilisables pour construire vos prévisionnels rapidement.",
        "etapes": ["Maintenez vos comptes et catégories ; créez des modèles pour les budgets récurrents."],
    },

    # ---------------------- Factures & inventaire -----------------------
    "inventaire.factures_list": {
        "titre": "Les factures d'achat",
        "resume": "Enregistrez vos factures d'achat ; elles alimentent l'inventaire et le suivi des dépenses.",
        "etapes": [
            "« Nouvelle facture » pour en saisir une.",
            "Rattachez les articles achetés pour suivre votre matériel.",
        ],
    },
    "inventaire.facture_new": {
        "titre": "Saisir une facture d'achat",
        "resume": "Enregistrez une facture (fournisseur, montant, date) et le matériel acquis.",
        "etapes": ["Renseignez l'en-tête de la facture, puis ajoutez les lignes d'articles."],
    },
    "inventaire.facture_detail": {
        "titre": "Les lignes d'une facture",
        "resume": "Détaillez la facture ligne par ligne, puis validez-la : chaque ligne devient une dépense.",
        "etapes": [
            "Choisissez qui finance, puis indiquez le libellé et la quantité.",
            "Tapez le montant de la ligne, ou seulement le prix unitaire : le montant est alors calculé.",
            "Pour une remise ou un avoir, tapez un montant négatif : une case de confirmation apparaît.",
            "Vérifiez le total avec la facture papier, puis cliquez sur « Valider ». Les lignes ne sont plus modifiables ensuite.",
        ],
        "astuce": "Un article gratuit n'a pas de ligne ici : ajoutez-le directement dans l'inventaire du matériel.",
    },
    "inventaire_materiel.list_items": {
        "titre": "L'inventaire du matériel",
        "resume": "Le parc de matériel de la structure : équipements, état, secteur de rattachement.",
        "etapes": [
            "Filtrez par secteur ou par état.",
            "« Ajouter » pour enregistrer un nouvel équipement.",
        ],
    },
    "inventaire_materiel.new_item": {
        "titre": "Ajouter du matériel",
        "resume": "Enregistrez un équipement dans l'inventaire.",
        "etapes": ["Renseignez le nom, l'état, le secteur et les informations utiles (valeur, date d'achat)."],
    },

    # ---------------------- Bilans (détail) -----------------------------
    "bilans.bilan_secteur": {
        "titre": "Le bilan par secteur",
        "resume": "La synthèse de l'activité et des finances d'un secteur sur une année.",
        "etapes": ["Choisissez l'année et le secteur ; exportez pour vos comptes-rendus."],
    },
    "bilans.bilan_subvention": {
        "titre": "Le bilan par subvention",
        "resume": "Le bilan détaillé d'un financement, prêt à justifier auprès du financeur.",
        "etapes": ["Sélectionnez la subvention et l'année ; vérifiez la cohérence avant export."],
    },
    "bilans.bilans_lourds": {
        "titre": "Les bilans narratifs",
        "resume": "Les bilans « lourds » : le récit de l'année par secteur (faits marquants, photos, frise), au-delà des chiffres.",
        "etapes": [
            "Rédigez le récit de l'année ; ajoutez photos et temps forts. Il faut le droit « Rédiger les notes et ajouter les photos des bilans » ; sans lui, la page se consulte.",
            "Les personnes qui ont progressé sont comptées comme dans le bilan des acquis, sur l'année civile.",
            "Exportez en Word pour vos rapports d'activité.",
        ],
        "astuce": "Alimentez-les au fil de l'eau depuis le journal de bord des projets : vous gagnerez un temps précieux en fin d'année.",
    },
    "bilans.inventaire": {
        "titre": "Le bilan d'inventaire",
        "resume": "La synthèse du matériel et des achats sur l'année.",
        "etapes": ["Choisissez l'année pour voir l'état du parc et les acquisitions."],
    },
    "bilans.qualite": {
        "titre": "La qualité des données (bilans)",
        "resume": "Le contrôle de cohérence des données avant de produire vos bilans officiels.",
        "etapes": ["Corrigez les anomalies signalées pour fiabiliser vos chiffres."],
    },

    # ---------------------- Stats-impact (détail) -----------------------
    "statsimpact.stats_pedagogie": {
        "titre": "Stats-impact : pédagogie",
        "resume": "Les statistiques de progression pédagogique : compétences travaillées, acquis, par public.",
        "etapes": ["Réglez les filtres ; analysez les progressions."],
    },
    "statsimpact.qualite_donnees": {
        "titre": "Stats-impact : qualité des données",
        "resume": "Le détecteur d'anomalies propre au module stats-impact (séances, présences, durées).",
        "etapes": ["Corrigez les points signalés pour des statistiques fiables."],
    },

    # ---------------------- Administration (détail) ---------------------
    "admin.droits": {
        "titre": "Les droits d'accès",
        "resume": "L'écran avancé des droits : quels rôles existent, ce que chacun permet, et qui possède quel rôle.",
        "etapes": [
            "Attribuez un ou plusieurs rôles à un utilisateur.",
            "Modifiez finement les permissions d'un rôle si besoin.",
        ],
        "astuce": "Pour la gestion courante, l'écran « Utilisateurs » suffit. Ne touchez aux permissions des rôles que si vous savez ce que vous faites.",
    },
    "admin.secteurs": {
        "titre": "Les secteurs",
        "resume": "La liste des secteurs/pôles de la structure (Famille, Numérique, Santé…) utilisés partout dans l'application.",
        "etapes": [
            "Activez, renommez ou ajoutez vos secteurs selon votre organisation.",
            "Renommer un secteur renomme aussi ses fiches, ses séances et les comptes de ses responsables. Les arrêtés de répartition de la participation, eux, gardent le nom d'époque.",
            "« Anciens noms à rattacher » n'apparaît que si des fiches portent un nom absent de la liste : choisissez leur secteur, une sauvegarde est faite avant.",
        ],
        "astuce": "Un bilan ressorti après un renommage porte le nouveau nom : gardez une copie de ceux déjà transmis aux financeurs.",
    },
    "admin.instance_settings": {
        "titre": "Identité de la structure",
        "resume": "Le nom, les logos, le territoire, l'adresse publique et la messagerie (SMTP) de votre structure.",
        "etapes": [
            "Renseignez le nom et les logos : ils apparaissent dans l'application et sur les documents.",
            "Indiquez la ville siège et, si besoin, les QPV à suivre à part : le bilan SENACS, les indicateurs et la carte s'en servent.",
            "Configurez la messagerie (SMTP) pour activer l'envoi des emails (réinitialisation de mot de passe).",
        ],
        "astuce": "Sans QPV suivi, les bilans comptent simplement « QPV » et « hors QPV ». Un quartier distingué (facultatif) a sa propre ligne, avant celle de son QPV. Sans précision, c'est le quartier de la ville du centre : pour un quartier d'une autre commune, écrivez-la entre parenthèses, par exemple « Gare (Nogent-sur-Oise) ».",
    },
    "admin.referentiels": {
        "titre": "Listes de compétences",
        "resume": "Les listes de compétences utilisées par le suivi pédagogique.",
        "etapes": ["Consultez les listes et le nombre de compétences ; importez-en de nouvelles si besoin."],
    },
    "admin.import_excel": {
        "titre": "Import Excel des présences",
        "resume": "Importez en masse des présences depuis un fichier Excel, utile pour reprendre un historique existant.",
        "etapes": [
            "Choisissez le secteur et le fichier.",
            "Lancez d'abord un test (« simulation ») pour vérifier avant d'importer pour de bon.",
            "L'import réel fait d'abord une sauvegarde complète. S'il échoue à la faire, rien n'est importé.",
            "Erreur de fichier, de colonnes ou de secteur ? « Annuler cet import » retire ce que le dernier import a créé, sans toucher au reste.",
        ],
        "astuce": "Faites toujours une simulation d'abord : elle montre ce qui sera importé sans rien modifier.",
    },
    "admin.mode_entrainement": {
        "titre": "Mode entraînement",
        "resume": "Remplit une base vierge de fausses données pour découvrir l'application et former l'équipe, puis efface tout d'un clic.",
        "etapes": [
            "Activez le mode entraînement sur une base encore vide : habitants, activités, présences et adhésions d'exemple sont créés.",
            "Essayez tout : créer, modifier, supprimer. Le bandeau orange rappelle que rien ne compte.",
            "Quand l'équipe est prête, tapez EFFACER puis « Tout effacer et passer en mode réel » : une sauvegarde est faite, puis toutes les données d'entraînement sont effacées.",
        ],
        "astuce": "Les comptes, le nom et le logo, le territoire, les secteurs, les quartiers, les salles et les tarifs sont gardés : réglez-les pendant l'entraînement, ils serviront pour de vrai.",
    },
    "aide.fiche_reflexe": {
        "titre": "Fiche réflexe",
        "resume": "Une page A4 à imprimer et coller près du poste : que faire quand l'application affiche une erreur, quand un import est raté, quand une tablette refuse le code…",
        "etapes": [
            "Cliquez sur « Imprimer la fiche » : elle tient sur une seule feuille A4.",
            "Écrivez à la main le nom et le téléphone de la personne référente, et l'endroit où se trouve le serveur.",
            "Collez-la près du poste d'accueil et du serveur.",
        ],
        "astuce": "La fiche suit l'application : réimprimez-la après une mise à jour importante.",
    },
    "admin.connecter_appareil": {
        "titre": "Connecter un appareil",
        "resume": "Les QR codes pour brancher une tablette d'émargement ou le poste d'un collègue, et la marche à suivre quand une alerte de sécurité s'affiche.",
        "etapes": [
            "Tablette d'émargement : scannez le premier QR code avec la tablette, connectée au wifi du centre. Rien à installer.",
            "Poste ou téléphone d'un collègue : scannez le second QR code ; la page qui s'ouvre explique comment installer l'application sur son appareil.",
            "Si l'appareil affiche « Votre connexion n'est pas privée », installez une fois le certificat du centre en suivant le guide de votre appareil.",
        ],
        "astuce": "Sous Windows, comparez l'empreinte affichée par Windows avec celle de cette page avant de cliquer sur « Oui » : c'est la preuve que le certificat vient bien du serveur du centre.",
    },
    "admin.rapport_sos": {
        "titre": "Rapport SOS",
        "resume": "Rassemble ce qu'il faut pour faire réparer une panne : version installée, état de l'application et dernières erreurs, sans aucune donnée personnelle.",
        "etapes": [
            "Décrivez ce que vous faisiez quand le problème est apparu (l'écran, le bouton), sans nom ni coordonnées.",
            "Générez le rapport, relisez-le, puis copiez-le ou téléchargez-le.",
            "Collez-le dans une IA de programmation ou envoyez-le à la personne qui maintient l'application.",
        ],
        "astuce": "Les noms, e-mails, téléphones et adresses connus de l'application sont remplacés par [NOM], [EMAIL], [TÉLÉPHONE], [ADRESSE].",
    },
    "admin.sauvegardes": {
        "titre": "Sauvegardes",
        "resume": "Réglez où partent les sauvegardes pour respecter la règle 3-2-1 : 3 copies, sur 2 supports, dont 1 hors du centre.",
        "etapes": [
            "La sauvegarde se fait seule chaque nuit sur le serveur ; « Sauvegarder maintenant » en fait une tout de suite.",
            "Case ② : choisissez avec « Parcourir » un disque externe ou un partage réseau du centre, puis « Enregistrer et tester l'écriture ».",
            "Case ③ : choisissez le dossier synchronisé vers le cloud, puis définissez la phrase secrète et notez-la hors du serveur.",
            "Les trois voyants passent au vert quand tout est en place. Serveur perdu : « Rapatrier » une copie cloud avec la phrase secrète, puis la restaurer.",
        ],
        "astuce": "La phrase secrète n'est enregistrée nulle part : sans elle, personne ne peut rouvrir les copies cloud. Vérifiez-la de temps en temps avec « Vérifier ma phrase ».",
    },

    # ---------------------- Pages de pilotage prioritaires -------------
    "quartiers.carte": {
        "titre": "La carte des habitants",
        "resume": "Visualisez la répartition des participants par quartier, sans afficher les adresses individuelles.",
        "etapes": [
            "Choisissez un secteur, un type de public ou une période.",
            "Cliquez sur une bulle pour consulter l'effectif du quartier.",
            "Si des habitants restent non localisés, vérifiez leur quartier ou leur adresse.",
        ],
        "astuce": "La taille d'une bulle représente un effectif, jamais un domicile précis.",
    },
    "partenaires.carte": {
        "titre": "La carte des partenaires",
        "resume": "Repérez les structures partenaires et leurs domaines d'intervention sur une carte.",
        "etapes": [
            "Filtrez la carte par secteur d'intervention.",
            "Cliquez sur un marqueur pour consulter le partenaire.",
            "Ouvrez sa fiche pour retrouver ses coordonnées et les orientations possibles.",
        ],
        "astuce": "Un partenaire absent de la carte a généralement une adresse manquante ou non reconnue.",
    },
    "admin.sante_systeme": {
        "titre": "L'état technique de l'application",
        "resume": "Vérifiez le fonctionnement de la base de données, des sauvegardes, de la messagerie et du portail.",
        "etapes": [
            "Repérez les éléments signalés en rouge ou comme non configurés.",
            "Créez une sauvegarde si la dernière est absente ou trop ancienne.",
            "Utilisez les boutons de test pour la messagerie et le portail.",
        ],
        "astuce": "Un voyant rouge ne bloque pas toujours l'application, mais il doit être vérifié rapidement.",
    },
    "admin.journal_audit": {
        "titre": "L'historique des actions sensibles",
        "resume": "Retrouvez les modifications importantes : droits, comptes, restaurations et exports de données personnelles.",
        "etapes": [
            "Filtrez par type d'action ou par élément concerné.",
            "Vérifiez la date, l'utilisateur et le détail de l'opération.",
            "Retirez les filtres pour revenir aux dernières actions.",
        ],
        "astuce": "Cette page aide à comprendre qui a effectué une action sensible et à quel moment.",
    },
    "main.controle_navigation": {
        "titre": "Vérifier les liens de l'application",
        "resume": "Repérez les liens ou pages qui risquent de ne pas fonctionner correctement.",
        "etapes": [
            "Cliquez sur « Relancer la vérification ».",
            "Traitez d'abord les éléments indiqués comme bloquants.",
            "Transmettez le nom du fichier et le message au responsable technique.",
        ],
        "astuce": "Cette vérification ne modifie aucune donnée métier.",
    },
    "previsionnel.generateur": {
        "titre": "Créer un budget demandé",
        "resume": "Préparez un budget complet en charges et produits, puis exportez-le ou rattachez-le à un dossier.",
        "etapes": [
            "Choisissez l'organisme, l'exercice et le secteur.",
            "Ajoutez ou adaptez les lignes jusqu'à équilibrer charges et produits.",
            "Exportez vers Excel ou envoyez le budget vers un projet ou une subvention.",
        ],
        "astuce": "Vos modifications sont conservées dans ce navigateur ; « Réinitialiser » revient au modèle de départ.",
    },
    "main.hart_collectif": {
        "titre": "La participation des habitants",
        "resume": "Visualisez le niveau de participation attribué aux habitants, de l'information à la décision partagée.",
        "etapes": [
            "Choisissez le secteur et la période à étudier.",
            "Activez la comparaison si vous souhaitez observer une évolution.",
            "Cliquez sur une marche pour voir les habitants concernés.",
        ],
        "astuce": "Le niveau résulte d'une évaluation humaine : il n'est pas calculé automatiquement.",
    },
    "main.benevolat": {
        "titre": "Le suivi du bénévolat",
        "resume": "Enregistrez les heures données par les habitants et calculez leur valorisation.",
        "etapes": [
            "Choisissez l'année et, si nécessaire, le secteur.",
            "Recherchez la personne puis saisissez la date, les heures et l'activité.",
            "Vérifiez les totaux avant d'imprimer ou d'exporter.",
        ],
        "astuce": "Ces heures alimentent le bilan SENACS et la valorisation comptable du bénévolat.",
    },
    "main.rh": {
        "titre": "Le suivi de l'équipe salariée",
        "resume": "Suivez les postes, contrats, temps de travail et coûts de l'équipe pour les bilans et les finances.",
        "etapes": [
            "Choisissez l'exercice à consulter.",
            "Ajoutez ou importez les salariés avec leur poste, leur secteur et leur contrat.",
            "Vérifiez la colonne « Compte » : une fiche reliée à un compte ouvre l'espace salarié de la personne.",
            "Vérifiez les personnes sans secteur et mettez à jour les départs.",
        ],
        "astuce": "Les comptes se relient tout seuls quand le nom est identique sur la fiche et sur le compte. Pour un départ, renseignez la date de sortie plutôt que de supprimer la fiche.",
    },
    # ------------------------------------------------------------------
    # Espace salarié (heures sup, récupérations, frais km, salaires, documents)
    # ------------------------------------------------------------------
    "salaries.mes_recuperations": {
        "titre": "Mes heures sup et récupérations",
        "resume": "Déclarez vos heures supplémentaires et demandez à les récupérer : votre solde se tient à jour tout seul.",
        "etapes": [
            "Déclarez les heures le jour où vous les faites, en choisissant l'activité de votre agenda si c'est le cas.",
            "Pour récupérer, créez une demande et signez-la dans le cadre : elle part à l'assistant·e de direction.",
            "Suivez l'avancement dans « Mes demandes en cours » : vous recevez un e-mail quand elle est transmise à la direction, refusée ou décidée.",
            "L'assistant·e et la direction voient vos heures dès leur saisie et peuvent les corriger, toujours avec une justification que vous voyez ici et recevez par e-mail.",
        ],
        "astuce": "Le solde peut être négatif : vous avez récupéré par avance, les prochaines heures sup le combleront.",
    },
    "salaries.demande_detail": {
        "titre": "Le détail d'une demande de récupération",
        "resume": "Toutes les étapes de la demande : qui a signé, qui a refusé et pourquoi, qui a pris connaissance de la décision.",
        "etapes": ["Chaque étape signée affiche la signature dessinée ; la prise de connaissance par l'assistant·e n'est pas signée.", "Le bouton Imprimer en fait une pièce justificative."],
    },
    "salaries.equipe_recuperations": {
        "titre": "Les demandes de récupération de l'équipe",
        "resume": "L'assistant·e transmet ou refuse les demandes, la direction décide, l'assistant·e prend connaissance de la décision. Les heures sup déclarées se voient en direct et se corrigent ici.",
        "etapes": [
            "Filtrez sur « À traiter » pour ne voir que ce qui attend une action.",
            "Ouvrez l'action de la ligne (Transmettre ou refuser, Décider) et signez dans le cadre ; « Pris connaissance » se fait d'un clic.",
            "Une justification n'est demandée qu'en cas de refus ou de correction d'heures : le salarié la voit et la reçoit par e-mail.",
            "Pour corriger des heures sup, indiquez la durée à retenir (plus ou moins que la déclaration, 0 pour retirer) : la déclaration d'origine reste visible.",
        ],
        "astuce": "En l'absence de l'assistant·e, la direction peut décider directement une demande qui n'a pas été transmise.",
    },
    "salaries.mes_frais_km": {
        "titre": "Mes frais kilométriques",
        "resume": "Saisissez un trajet : le montant est calculé au barème officiel, puis vous signez la note.",
        "etapes": [
            "Renseignez la date, le véhicule, la distance aller-retour et le motif.",
            "Cliquez sur « Calculer le montant » pour voir ce qui vous sera remboursé.",
            "Ajoutez un justificatif si vous en avez un, signez, enregistrez.",
        ],
        "astuce": "Le barème se calcule sur la distance de toute l'année : au-delà de 5 000 km, le taux baisse, et l'application en tient compte toute seule.",
    },
    "salaries.equipe_frais_km": {
        "titre": "Les frais kilométriques de l'équipe",
        "resume": "Toutes les notes signées, avec leurs justificatifs, prêtes à être passées en dépense.",
        "etapes": [
            "Filtrez par exercice, salarié ou période.",
            "« Passer en dépense » crée la dépense sur la ligne de financement choisie et relie les deux.",
        ],
        "astuce": "La ligne proposée d'office est celle du secteur du salarié, au compte 625 (déplacements) : vérifiez-la avant de valider.",
    },
    "salaries.baremes_km": {
        "titre": "Les barèmes kilométriques",
        "resume": "Les taux officiels par véhicule, puissance et tranche de distance annuelle.",
        "etapes": [
            "Saisissez une ligne par véhicule, puissance et tranche (jusqu'à 5 000 km, jusqu'à 20 000 km, au-delà).",
            "Chaque année, recopiez le barème précédent puis corrigez les lignes revalorisées.",
        ],
        "astuce": "Tant que le barème d'une année n'est pas saisi, celui de l'année précédente s'applique, et la note le signale.",
    },
    "salaries.mon_salaire": {
        "titre": "Mon coût horaire",
        "resume": "Votre coût horaire, renseigné par la direction, et un calculateur pour chiffrer une action.",
        "etapes": ["Indiquez un nombre d'heures (ou heures par semaine × semaines) pour obtenir le coût.",
                   "Ou partez d'un budget pour savoir combien d'heures il finance."],
        "astuce": "Ces montants ne sont visibles que par vous et par la direction.",
    },
    "salaries.equipe_salaires": {
        "titre": "Les profils salariaux",
        "resume": "Les coûts horaires de l'équipe : information confidentielle, réservée à la direction.",
        "etapes": ["Ouvrez un salarié pour renseigner ou modifier son profil."],
        "astuce": "Personne ne peut s'attribuer cet accès s'il ne l'a pas déjà, même l'administrateur technique.",
    },
    "salaries.profil_salarial": {
        "titre": "Le profil salarial d'un salarié",
        "resume": "Taux horaire hors charges, coût chargé, semaines travaillées et détail des charges.",
        "etapes": [
            "Saisissez les deux taux et le nombre de semaines travaillées (46 ou 47 en convention ALISFA).",
            "Le détail des charges décrit le coût chargé : il ne s'y ajoute pas.",
            "Cochez « Reporter » pour mettre à jour la masse salariale de la fiche RH et du SENACS.",
        ],
    },
    "salaries.documents": {
        "titre": "Mes documents",
        "resume": "Le coffre-fort : fiches de paie, contrats, attestations… lisibles seulement par les personnes choisies.",
        "etapes": ["Cliquez sur un document pour le télécharger.", "Seule la personne qui a déposé un document peut le retirer."],
    },
    "salaries.deposer_document": {
        "titre": "Déposer un document",
        "resume": "Choisissez le type, le fichier et les personnes qui pourront le lire.",
        "etapes": [
            "Indiquez le salarié concerné : son compte reçoit l'accès automatiquement.",
            "Cochez les autres personnes autorisées. Personne d'autre n'y aura accès.",
        ],
    },
    "salaries.exports_rh": {
        "titre": "Les exports RH",
        "resume": "Pour la paie mensuelle et les bilans : heures, récupérations et frais kilométriques, par salarié, par secteur, par période.",
        "etapes": [
            "Choisissez le mois (ou des dates), puis éventuellement des secteurs et des salariés.",
            "« Télécharger le classeur Excel » donne la synthèse, les totaux par secteur et le détail de chaque ligne.",
            "Les liens « relevé » et « état de frais » ouvrent les documents individuels, prêts à imprimer.",
        ],
        "astuce": "Ces exports ne contiennent jamais de coût horaire ni de salaire : ils peuvent partir au cabinet comptable.",
    },
    "salaries.releve": {
        "titre": "Le relevé d'heures",
        "resume": "Le solde au début du mois, chaque mouvement, et le solde à la fin : la pièce à joindre à la paie.",
        "etapes": ["Changez de mois si besoin, puis Imprimer / PDF.", "Faites viser le relevé par le salarié et la direction."],
    },
    "salaries.etat_frais_km": {
        "titre": "L'état de frais kilométriques",
        "resume": "Les trajets du mois, le barème appliqué et le total à rembourser.",
        "etapes": ["Changez de mois si besoin, puis Imprimer / PDF.", "Les cadres en bas servent aux visas (salarié, direction, comptabilité)."],
    },
    "salaries.types_documents": {
        "titre": "Les types de documents",
        "resume": "Chaque type de document fixe les formats de fichier acceptés dans le coffre-fort.",
    },
    "main.dons_registre": {
        "titre": "Les dons et reçus fiscaux",
        "resume": "Enregistrez les dons et générez un reçu fiscal numéroté.",
        "etapes": [
            "Choisissez l'exercice puis renseignez le donateur et le don.",
            "Vérifiez les coordonnées de l'organisme avant de créer le reçu.",
            "Ouvrez le reçu pour l'imprimer ; en cas d'erreur, annulez-le.",
        ],
        "astuce": "Un reçu émis ne se supprime pas : son annulation reste visible dans le registre.",
    },
    "main.tarifs_cotisations": {
        "titre": "Les tarifs d'adhésion et de participation",
        "resume": "Définissez les montants appliqués aux nouvelles cotisations d'une année scolaire.",
        "etapes": [
            "Choisissez l'année scolaire.",
            "Ajoutez un montant et sa date de début pour chaque type de tarif.",
            "Vérifiez quel tarif est actuellement en vigueur.",
        ],
        "astuce": "Modifier un tarif ne change jamais les cotisations déjà créées.",
    },
    "main.cout_unitaire": {
        "titre": "Calculer le coût d'une action",
        "resume": "Rapprochez un financement de l'activité réalisée pour obtenir un coût par participant, présence, heure ou séance.",
        "etapes": [
            "Choisissez la période et les ateliers concernés.",
            "Saisissez un montant ou sélectionnez une subvention.",
            "Calculez puis exportez le résultat si vous devez le transmettre.",
        ],
        "astuce": "Le résultat dépend directement de la qualité des séances et des présences enregistrées.",
    },
    "participants.synthese_participant": {
        "titre": "La synthèse d'une personne",
        "resume": "Retrouvez au même endroit l'identité, les présences, les orientations et le parcours d'une personne.",
        "etapes": [
            "Consultez d'abord les indicateurs et les points d'attention.",
            "Parcourez les sections pour comprendre son activité.",
            "Utilisez « Modifier », « Insertion » ou « Passeport » pour compléter la fiche.",
        ],
        "astuce": "Seules les informations autorisées par votre rôle et votre secteur sont affichées.",
    },
    "main.tresorerie": {
        "titre": "Les subventions à recevoir",
        "resume": "Anticipez les versements attendus et repérez les encaissements en retard ou sans date prévue.",
        "etapes": [
            "Choisissez l'exercice à analyser.",
            "Consultez les versements attendus par mois et les alertes.",
            "Ouvrez les subventions concernées pour compléter les dates ou montants reçus.",
        ],
        "astuce": "Un versement sans date prévue ne peut pas apparaître dans le calendrier mensuel.",
    },
    "main.comparaison": {
        "titre": "Comparer deux années",
        "resume": "Comparez l'activité et les financements de l'année choisie avec l'année précédente.",
        "etapes": [
            "Choisissez l'année la plus récente à comparer.",
            "Lisez d'abord l'évolution globale, puis le détail par secteur.",
            "Exportez ou imprimez la comparaison pour la partager.",
        ],
        "astuce": "Avant de conclure, vérifiez que les deux années ont un niveau de saisie comparable.",
    },

    # ---------------------- Accès tablette / kiosque --------------------
    "launcher.index": {
        "titre": "Portail : kiosque et connexion",
        "resume": "Page publique à laisser ouverte sur un écran d'accueil : les QR codes du kiosque d'émargement et de la page de connexion.",
        "etapes": [
            "Scannez le QR code « Accès Kiosk » pour ouvrir l'émargement public : les participants confirment leur présence eux-mêmes, sans accéder au reste de l'application.",
            "Le QR code « Administration » mène à la page de connexion : chaque membre de l'équipe s'y connecte avec son compte.",
        ],
        "astuce": "Pour brancher une tablette ou le poste d'un collègue pas à pas, et faire disparaître une alerte de sécurité : Administration > Connecter un appareil.",
    },
}


# ----------------------------------------------------------------------
# LA NOTICE COMPLÈTE (centre d'aide /aide)
# ----------------------------------------------------------------------
# Chaque chapitre : id (ancre), icone, titre, intro, sections [(titre, [paragraphes])]

NOTICE: list[dict] = [
    {
        "id": "demarrer",
        "icone": "🚀",
        "titre": "Démarrer avec l'application",
        "intro": "Ce qu'il faut savoir pour vos premiers pas.",
        "sections": [
            ("Se connecter", [
                "Ouvrez l'adresse de l'application dans votre navigateur (demandez-la à votre responsable). Saisissez votre email et votre mot de passe.",
                "Mot de passe oublié ? Cliquez sur le lien sous le formulaire : vous recevrez un email de réinitialisation (si la messagerie est configurée). Sinon, demandez à un administrateur.",
                "Après 5 mots de passe erronés, la connexion est bloquée 15 minutes par sécurité : c'est normal, attendez puis réessayez.",
            ]),
            ("Comprendre l'écran", [
                "En haut : le menu de navigation, organisé en espaces (Publics, Activités, Bilans, Ressources) ; la barre de recherche globale ; vos réglages d'affichage.",
                "Le bouton Simple/Expert change la densité de l'information : commencez en Simple, passez en Expert quand vous serez à l'aise.",
                "Le bouton « ? » (en haut à droite) ouvre cette notice à tout moment. Sur la plupart des pages, un bandeau « Comprendre cette page » explique le contexte.",
            ]),
            ("Essayer la nouvelle interface", [
                "Sur l'accueil, « Essayer la nouvelle interface » remplace le menu et l'accueil, pour vous seulement. Vos données et les autres pages ne changent pas.",
                "Le menu de gauche montre les pages de votre métier. « Toutes les pages » liste le reste ; le menu expert s'ajoute dans Confort de lecture, Options avancées.",
                "« Confort de lecture » règle les couleurs (claires, douces, sombres, contraste fort), la taille du texte et une écriture aérée. Ces réglages restent sur l'appareil.",
                "« Ancienne interface », en bas du menu, vous ramène ici à tout moment.",
            ]),
            ("Les trois règles d'or", [
                "1. UNE personne = UNE fiche. Cherchez toujours avant de créer : les doublons faussent tous les bilans.",
                "2. Pointez les présences le jour même : l'émargement est la matière première de toutes vos statistiques.",
                "3. Complétez les fiches (date de naissance, quartier) : le bilan CAF de mars se prépare toute l'année.",
            ]),
        ],
    },
    {
        "id": "participants",
        "icone": "👥",
        "titre": "Les participants",
        "intro": "L'annuaire unique des personnes accueillies, partagé entre tous les secteurs.",
        "sections": [
            ("Créer et modifier une fiche", [
                "Espace Publics → Participants → Nouveau participant. Seuls nom et prénom sont obligatoires, mais chaque champ compte : la date de naissance alimente les tranches d'âge SENACS, le quartier alimente les statistiques de territoire (QPV).",
                "La fiche est partagée entre secteurs : si la personne fréquente déjà un autre secteur, sa fiche existe déjà — utilisez la recherche.",
            ]),
            ("Le droit à l'image (RGPD)", [
                "Demandez à la personne si elle accepte d'apparaître en photo/vidéo, et enregistrez sa réponse dans la section dédiée de sa fiche. La date et votre nom sont tracés automatiquement : c'est la preuve du recueil, exigée en cas de contrôle.",
                "Une personne peut changer d'avis à tout moment : mettez simplement à jour le champ.",
            ]),
            ("Le droit d'accès et l'effacement (RGPD)", [
                "Toute personne peut demander une copie de ses données : bouton « Exporter toutes les données » sur sa fiche. Vous avez un mois pour la remettre.",
                "Toute personne peut demander l'effacement : utilisez « Anonymiser » sur sa fiche. Son identité est effacée définitivement, mais les chiffres de fréquentation restent comptés.",
                "Les fiches sans activité depuis 3 ans sont anonymisées automatiquement (voir Administration → Purge RGPD).",
            ]),
            ("Les doublons", [
                "Si une personne a été créée deux fois, la page Doublons propose la fusion : l'historique des deux fiches est réuni sur celle que vous conservez.",
            ]),
        ],
    },
    {
        "id": "inscriptions_annuelles",
        "icone": "📝",
        "titre": "Les inscriptions de la rentrée",
        "intro": "De la feuille remplie à l'accueil jusqu'à la première venue de la personne.",
        "sections": [
            ("L'année scolaire", [
                "Les inscriptions sont annuelles : l'année court de septembre à août et porte le nom de son année de rentrée. « 2026-2027 » désigne l'année qui commence en septembre 2026.",
                "Chaque campagne est indépendante : les bulletins de l'an dernier restent consultables, ils ne se mélangent pas avec ceux de cette année.",
            ]),
            ("Saisir un bulletin", [
                "Espace Publics → Inscriptions annuelles → Nouvelle inscription. On y retrouve le bulletin papier : coordonnées, secteur qui fait venir la personne, ateliers choisis (avec un champ libre pour ce qui n'est pas dans la liste), envie de bénévolat.",
                "Pour le bénévolat, cochez ce que la personne veut faire et quand : la grille jour × demi-journée, ou « Je ne sais pas encore » si elle ne peut pas se prononcer.",
                "Seuls le nom et le prénom sont obligatoires. À l'accueil, on enregistre ce qu'on a et on complète ensuite.",
            ]),
            ("De l'inscription à la fiche participant", [
                "Depuis la fiche de l'inscription, « Créer la fiche participant » enregistre la personne dans l'annuaire avec un statut spécial : « en attente de 1re participation ». Elle est inscrite dans la foulée aux ateliers cochés.",
                "Si des fiches ressemblantes existent déjà (ancien inscrit, homonyme), l'application les propose : rattachez le bulletin à la bonne fiche plutôt que de créer un doublon.",
                "Le statut d'attente tombe TOUT SEUL dès que la personne est pointée présente une première fois, quelle que soit la manière d'émarger. Vous n'avez rien à faire.",
            ]),
            ("La famille", [
                "Une inscription familiale déclare les autres membres du foyer : une ligne par personne, autant qu'il en faut. Le nom se reprend de l'inscription s'il est laissé vide, et le lien de filiation reste facultatif.",
                "À la création de la fiche participant, chaque membre reçoit la sienne et tout le monde est regroupé dans une même famille — exactement la famille que vous composeriez à la main depuis une fiche.",
                "Un enfant déjà connu de l'application (mêmes nom, prénom et date de naissance) rejoint sa fiche au lieu d'être créé une seconde fois.",
            ]),
            ("Ce que ça coûte", [
                "Deux étages : l'adhésion, une fois (au tarif individuel ou familial), et la participation, une fois PAR PERSONNE du foyer.",
                "Exemple avec un barème à 7 € / 10 € / 30 € : une personne seule paye 7 + 30 = 37 € ; une mère et son enfant payent 10 + 30 × 2 = 70 €.",
                "Les montants viennent du barème (Espace Ressources → Tarifs adhésions & participation), lus à la date de l'inscription. Une ligne de barème qui démarre en janvier s'applique donc aux inscriptions suivantes, sans toucher aux précédentes : c'est ainsi qu'on prorate en cours d'année, et chaque tarif se prorate séparément.",
            ]),
            ("Le règlement", [
                "À la création de la fiche participant, l'adhésion et les participations sont enregistrées dans le module Adhésions & participation : elles comptent dans les impayés, la caisse et les bilans, sans double saisie.",
                "Saisissez la somme reçue, même partielle : elle se répartit toute seule sur les lignes impayées, l'adhésion d'abord. Le bouton « Solder » encaisse exactement ce qu'il reste.",
                "Trois états seulement : non réglé, partiellement réglé, à jour. Ils s'affichent sur la fiche de la personne ET sur la feuille d'émargement, pour que vous voyiez qui doit encore payer au moment de cocher les présents.",
                "Si vous encaissez avant d'avoir créé la fiche, la somme est notée sur le bulletin et reportée automatiquement ensuite.",
            ]),
            ("Imprimer et exporter", [
                "« Fiche à imprimer » sort la feuille récapitulative à donner à l'accueil au moment du paiement, avec un cadre pour le règlement et les signatures.",
                "« Exporter en XLSX » télécharge le fichier complet de la campagne : une feuille détaillée avec toutes les données récoltées, une feuille de synthèse, et une feuille bénévolat prête pour la réunion d'équipe.",
            ]),
        ],
    },
    {
        "id": "activites",
        "icone": "📅",
        "titre": "Ateliers, séances et émargement",
        "intro": "Le cœur du suivi d'activité : qui participe à quoi, et quand.",
        "sections": [
            ("Organiser un atelier", [
                "Un atelier est une activité (FLE, CLAS, atelier numérique, café couture…). Chaque date de cet atelier est une séance.",
                "Espace Activités → Nouvelle activité : nom, secteur, type (collectif ou individuel). Puis ajoutez les séances avec dates et horaires.",
                "Renseignez les horaires des séances : ils calculent les « heures face public » demandées par la CAF.",
            ]),
            ("Faire l'émargement", [
                "Ouvrez la séance → Émargement. Cochez les présents, ajoutez les nouveaux venus par la recherche.",
                "La feuille peut être signée à l'écran (tablette en mode kiosque) ou imprimée. Les feuilles archivées sont conservées et téléchargeables.",
                "C'est l'émargement qui crée les « participations » comptées dans tous les bilans : sa régularité fait la fiabilité de vos chiffres.",
            ]),
            ("Attestations", [
                "Espace Activités → Attestations : sélectionnez des personnes et générez leurs attestations de participation (documents Word personnalisables).",
            ]),
        ],
    },
    {
        "id": "projets",
        "icone": "🎯",
        "titre": "Les projets",
        "intro": "Structurer une action : objectifs, journal de bord, indicateurs, budget.",
        "sections": [
            ("Créer un projet", [
                "Espace Activités → Projets → Nouveau projet. Un projet rassemble des actions, un budget (charges/produits), des indicateurs de réussite et un journal de bord.",
                "Reliez vos ateliers au projet : les présences alimenteront automatiquement ses indicateurs.",
            ]),
            ("Suivre et rendre compte", [
                "Le journal de bord conserve les faits marquants, réussites et difficultés : remplissez-le au fil de l'eau, c'est la matière de vos bilans narratifs.",
                "La fiche projet imprimable et le bilan d'action servent de support aux comités de pilotage et aux financeurs.",
            ]),
        ],
    },
    {
        "id": "finances",
        "icone": "💶",
        "titre": "Subventions, dépenses et pilotage financier",
        "intro": "Suivre chaque financement et justifier son utilisation.",
        "sections": [
            ("Les subventions", [
                "Une subvention = un financement reçu (CAF, Ville, Département…), pour un secteur et une année. Trois montants la décrivent : demandé (sollicité), attribué (accordé), reçu (versé).",
                "Le pilotage d'une subvention se fait ligne par ligne : créez les lignes de budget correspondant à votre convention (salaires, activités, fonctionnement…).",
            ]),
            ("Les dépenses", [
                "Enregistrez chaque dépense puis affectez-la aux lignes de budget concernées. Une dépense peut être répartie entre plusieurs subventions (ventilation).",
                "Le « consommé » et le « reste à consommer » de chaque ligne se calculent automatiquement.",
            ]),
            ("Les bilans financiers", [
                "Le bilan d'une subvention (depuis sa page de pilotage) justifie l'utilisation du financement auprès du financeur.",
                "Le pilotage financier du secteur donne la vue annuelle complète, avec alertes d'incohérence et export Excel.",
                "Le bilan financeurs global (espace Bilans) présente la synthèse de toute la structure.",
            ]),
        ],
    },
    {
        "id": "bilans",
        "icone": "📊",
        "titre": "Statistiques et bilans",
        "intro": "Des émargements aux bilans officiels.",
        "sections": [
            ("D'où viennent les chiffres ?", [
                "Toutes les statistiques découlent des fiches participants et des émargements. Une fiche incomplète ou une présence non pointée = un chiffre faux.",
                "La page « Qualité des données » liste tout ce qui mérite correction : consultez-la régulièrement.",
            ]),
            ("Le bilan SENACS (CAF)", [
                "Espace Bilans → Bilan SENACS : l'application pré-calcule les publics (participants uniques dédoublonnés entre secteurs, tranches d'âge officielles, quartiers), le tableau actions/séances et la liste des partenaires.",
                "L'export Excel reprend vos tableaux de consolidation : il reste à saisir les chiffres dans senacs.fr, et à compléter à la main ce que l'application ne gère pas (bénévolat, emplois, finances, événementiel).",
            ]),
            ("Stats-impact", [
                "Pour aller plus loin : analyses démographiques, assiduité, comparaisons de périodes, exports détaillés par atelier.",
                "Le Magatomatique dynamique est un classeur de vérification : on y repère un oubli (une présence non pointée, un quartier manquant) et l'on voit tout de suite l'effet sur les chiffres. La correction se fait ensuite dans l'application, qui reste la seule référence pour les bilans.",
                "Ce classeur est nominatif : il reste en interne et ne s'envoie ni à un partenaire ni à un outil d'IA en ligne.",
                "Sa version pseudonymisée remplace le nom par un code stable (le même d'un export à l'autre) et retire prénom et date de naissance. Attention : pseudonymisé ne veut pas dire anonyme. Avec l'âge, le quartier et les jours de venue, une personne reste reconnaissable par qui la connaît. Le fichier reste donc à usage interne.",
                "Chaque export Stats-impact est inscrit au journal d'audit (qui, quand, quel périmètre, combien de personnes), sans aucun nom. Le code d'une personne est effacé quand sa fiche est anonymisée : les anciens fichiers ne la désignent alors plus.",
            ]),
            ("Le Dossier bilan", [
                "Page Exports de Stats-impact : choisissez un secteur ou des ateliers et une période, puis « Dossier bilan ». Vous obtenez tous les chiffres que demandent les bilans de financeurs (bilan Contrat de ville, grille égalité femmes-hommes, rapport d'activité).",
                "Il ne contient que des comptes et des sommes : ni nom, ni code personne, ni date de naissance. C'est le seul export Stats-impact que vous pouvez confier à un assistant d'IA en ligne.",
                "La date d'arrêt est la fin de la période, ou aujourd'hui si la période n'est pas finie. Les âges sont pris au dernier jour de la période (le 31 décembre pour une année civile, comme le SENACS et le Magatomatique). La projection ajoute les séances déjà programmées jusqu'au 31 décembre : c'est une estimation, à présenter comme telle.",
                "Le type de public (familles, jeunes, personnes âgées…) se coche sur la fiche de chaque atelier. L'application propose une suggestion d'après les venues, mais ne coche jamais à votre place.",
                "Les finances n'apparaissent que pour les personnes qui ont accès aux subventions. La rubrique « Qualité des données » dit ce qui fragilise un chiffre (sexe ou âge non renseigné, séance sans émargement) : corrigez dans l'application, puis retéléchargez le dossier.",
                "Une mention « ⚠ À vérifier » dans les finances signale des charges saisies incomplètes (par exemple plus d'argent reçu que de charges réalisées) : complétez le budget de la subvention avant de reprendre le pourcentage dans un bilan.",
            ]),
        ],
    },
    {
        "id": "rappels",
        "icone": "🔔",
        "titre": "Rappels et suivi quotidien",
        "intro": "Ne rien laisser passer.",
        "sections": [
            ("La page « À traiter »", [
                "Elle rassemble vos rappels, les orientations en attente, les échéances de projets et de budgets. Consultez-la chaque matin.",
                "Créez un rappel sur n'importe quel sujet avec une échéance : il remontera au bon moment, classé par urgence.",
            ]),
        ],
    },
    {
        "id": "pedagogie",
        "icone": "🎓",
        "titre": "Pédagogie et passeport de compétences",
        "intro": "Suivre ce que les personnes apprennent, séance après séance.",
        "sections": [
            ("La logique du module", [
                "Le module pédagogique part d'une séance réelle : on choisit les quelques savoir-faire travaillés ce jour-là, puis on note où en est chaque participant (acquis, en cours, à revoir).",
                "Pas besoin de tout remplir : deux ou trois compétences par séance suffisent pour suivre une progression dans le temps.",
            ]),
            ("Référentiels, modules et objectifs", [
                "Les référentiels sont des bibliothèques de compétences (numérique, FLE…). Vous pouvez en importer par fichier CSV.",
                "Un module regroupe des compétences qui vont ensemble, pour les réutiliser. Les objectifs et le plan de projet relient ces compétences à vos projets.",
            ]),
            ("Le passeport et le pilotage", [
                "Pendant ou après la séance, « Évaluer le groupe » enregistre le niveau de chaque personne : non acquis, en cours, acquis ou expert.",
                "Chaque participant a un passeport de compétences qui garde la trace de son parcours, avec notes et pièces jointes.",
                "La feuille à remettre reprend le passeport en mots simples, sans les notes de l'équipe.",
                "Le bilan des acquis compare la première et la dernière évaluation de chaque personne, pour vos rapports. Le détail des preuves reste dans l'équipe.",
                "Le pilotage des objectifs (RA / PAG) agrège tout cela pour vos documents officiels : Rapport d'Activité et Projet d'Animation Globale.",
            ]),
        ],
    },
    {
        "id": "partenaires",
        "icone": "🤝",
        "titre": "Partenaires et orientations",
        "intro": "Votre réseau et le suivi de l'accès aux droits.",
        "sections": [
            ("L'annuaire des partenaires", [
                "Espace Ressources → Partenaires : institutions, associations, écoles, bailleurs… Renseignez pour chacun ses domaines d'intervention (logement, santé, emploi…).",
                "Ces domaines servent à proposer le bon partenaire au moment d'orienter une personne.",
            ]),
            ("Les orientations (accès aux droits)", [
                "Quand vous orientez une personne vers un partenaire ou un dispositif, enregistrez-le : domaine, demande, urgence, et suivez le statut jusqu'à la résolution.",
                "Le tableau de bord des orientations résume cette activité d'accès aux droits — un indicateur valorisé par la CAF dans le bilan SENACS. Tracez vos orientations, même informelles.",
            ]),
        ],
    },
    {
        "id": "configuration",
        "icone": "⚙️",
        "titre": "Configuration de l'application",
        "intro": "Les réglages de structure, à faire surtout en début d'année (réservé aux administrateurs).",
        "sections": [
            ("Identité de la structure", [
                "Administration → Instance : nom, logos, adresse publique et messagerie (SMTP). La messagerie est nécessaire pour l'envoi des emails de réinitialisation de mot de passe.",
            ]),
            ("Secteurs et référentiels", [
                "Les secteurs (Famille, Numérique, Santé…) structurent toute l'application : modifiez-les avec précaution, de préférence en début d'année.",
                "Les référentiels (compétences pédagogiques, listes de choix insertion, comptes budgétaires) sont les bibliothèques de valeurs réutilisées dans les formulaires.",
            ]),
            ("Reprise de données", [
                "Administration → Import Excel : pour reprendre un historique de présences existant. Lancez toujours une simulation d'abord : elle montre ce qui sera importé sans rien modifier.",
            ]),
        ],
    },
    {
        "id": "espace_salarie",
        "icone": "🧑‍💼",
        "titre": "L'espace salarié",
        "intro": "Heures supplémentaires, récupérations, frais kilométriques, coût horaire et documents : tout ce qui concerne chaque salarié, au même endroit.",
        "sections": [
            ("Y accéder", [
                "Sur l'accueil, l'onglet « Espace salarié » rassemble vos chiffres (solde d'heures, demandes en cours, frais km) et vos raccourcis.",
                "Votre compte doit être relié à votre fiche salarié. Le lien se fait tout seul quand le nom est identique des deux côtés ; sinon, la direction le fait en un clic depuis Équipe salariée.",
            ]),
            ("Heures supplémentaires et récupérations", [
                "Les heures supplémentaires sont créditées dès leur déclaration. L'assistant·e et la direction les voient en direct et peuvent les corriger, en plus ou en moins, toujours avec une justification visible du salarié.",
                "Une demande de récupération suit le circuit : signée par le salarié → transmise (ou refusée, avec justification) par l'assistant·e de direction → acceptée ou refusée (avec justification) par la direction → prise en compte par l'assistant·e. Le salarié est prévenu par e-mail à chaque étape.",
            ]),
            ("Frais kilométriques", [
                "Le montant est calculé au barème officiel, sur la distance cumulée de l'année avec le véhicule. La note est signée et peut porter un justificatif.",
                "La comptabilité passe chaque note en dépense sur une ligne de financement : la dépense et la note restent reliées.",
            ]),
            ("Confidentialité", [
                "Les profils salariaux ne sont visibles que par la direction (et chaque salarié pour le sien). Cet accès ne peut être donné que par quelqu'un qui l'a déjà.",
                "Un document du coffre-fort n'est lisible que par la personne qui l'a déposé et par celles qu'elle a choisies.",
            ]),
        ],
    },
    {
        "id": "administration",
        "icone": "🔧",
        "titre": "Administration (direction / référent)",
        "intro": "Gérer les comptes, les droits et les obligations légales.",
        "sections": [
            ("Les comptes et les rôles", [
                "Administration → Utilisateurs : créez un compte par collègue, avec le rôle adapté. Le rôle détermine TOUT ce que la personne peut voir et faire.",
                "« responsable_secteur » : son secteur uniquement. « direction » : tout. « admin_tech » : la technique (comptes, réglages) sans les données métier. D'autres rôles affinés existent dans l'écran RBAC.",
                "Règle d'or : le minimum nécessaire à chacun. Un départ ? Supprimez le compte le jour même.",
            ]),
            ("La purge RGPD", [
                "Contrôle → Purge RGPD : les fiches sans activité depuis 3 ans sont anonymisées automatiquement, une fois par jour. La page montre la liste en attente et permet de lancer manuellement.",
                "Chaque anonymisation est tracée dans le journal de l'application.",
            ]),
            ("La sécurité des connexions", [
                "Chaque tentative de connexion est journalisée (conservée 1 an). Après 5 échecs en 15 minutes, le compte est temporairement bloqué : les tentatives de piratage par essais successifs sont neutralisées.",
            ]),
            ("Identité de la structure", [
                "Administration → Instance : nom de la structure, logos, adresse publique, messagerie (SMTP) pour les emails de réinitialisation de mot de passe.",
            ]),
        ],
    },
    {
        "id": "installation",
        "icone": "💾",
        "titre": "Installation, sauvegardes et dépannage",
        "intro": "Pour la personne qui gère le serveur (aucune compétence technique requise).",
        "sections": [
            ("Installer l'application", [
                "Téléchargez le projet (ZIP), ouvrez le dossier « installation », clic droit sur Installer.ps1 → Exécuter avec PowerShell, et répondez aux questions. Le script installe tout : Python, la base de données PostgreSQL, l'application, le démarrage automatique et la sauvegarde quotidienne.",
                "Le guide détaillé pas-à-pas est dans installation/LISEZMOI-INSTALLATION.md.",
            ]),
            ("Mettre à jour", [
                "Téléchargez la nouvelle version et relancez Installer.ps1 : il remplace le programme en conservant vos données, et applique tout seul les évolutions de la base.",
            ]),
            ("Les sauvegardes", [
                "Une sauvegarde tourne chaque nuit à 2h00. Testez une restauration de temps en temps : une sauvegarde jamais testée n'est qu'une promesse.",
            ]),
            ("Quand quelque chose ne va pas", [
                "Une page d'erreur ? Le détail technique est enregistré dans instance/logs/erreurs.log sur le serveur : transmettez ce fichier à votre support, il contient la date, la page et la cause exacte.",
                "L'application ne répond plus ? Redémarrez le service Windows « Mon Centre Social » (« AppGestion » sur les installations d'avant l'installateur), ou l'ordinateur. Vos données sont dans PostgreSQL : un redémarrage ne perd rien.",
            ]),
        ],
    },
]


# ----------------------------------------------------------------------
# LA FICHE RÉFLEXE (une page A4 à coller près du poste, /aide/fiche-reflexe)
# ----------------------------------------------------------------------
# « Il se passe ceci → je fais cela », avec les vrais noms de menus et de
# boutons, écrits entre « … ». tests/test_fiche_reflexe.py vérifie que
# chacun existe dans un écran : renommer un bouton sans mettre la fiche à
# jour fait échouer les tests, la fiche imprimée ne ment donc jamais.
# « page » : l'écran où commencer, lien de la version à l'écran.

FICHE_REFLEXE: list[dict] = [
    {
        "icone": "🆘",
        "situation": "L'application affiche une erreur",
        "geste": "« Administration » › « État de l'application » › « Rapport SOS ». Décrivez ce que vous faisiez, sans nom de personne, puis envoyez le rapport à la personne référente.",
        "page": "admin.rapport_sos",
    },
    {
        "icone": "🔌",
        "situation": "Plus rien ne s'ouvre, sur aucun poste",
        "geste": "Vérifiez que l'ordinateur serveur est allumé et branché au réseau, puis redémarrez-le. Un redémarrage ne perd aucune donnée.",
        "page": "",
    },
    {
        "icone": "↩️",
        "situation": "J'ai importé le mauvais fichier Excel",
        "geste": "Revenez sur l'écran d'import (« Participants » › « Importer depuis un tableur », ou l'import des présences) : encart « Dernier import » › « Annuler cet import ». Seul le dernier import s'annule.",
        "page": "participants.import_annuaire",
    },
    {
        "icone": "💾",
        "situation": "Les sauvegardes sont-elles à jour ?",
        "geste": "« Administration » › « État de l'application » : la carte Sauvegarde doit dire « à jour ». Sinon : « Gérer les sauvegardes » › « Sauvegarder maintenant ».",
        "page": "admin.sante_systeme",
    },
    {
        "icone": "📱",
        "situation": "Brancher une tablette ou le poste d'un collègue",
        "geste": "« Administration » › « État de l'application » › « Connecter un appareil ». Scannez le QR code avec l'appareil, connecté au wifi du centre.",
        "page": "admin.connecter_appareil",
    },
    {
        "icone": "🔒",
        "situation": "« Votre connexion n'est pas privée » sur un appareil",
        "geste": "Même page, partie « L'alerte de sécurité » : installez une fois le certificat du centre en comparant son empreinte. Jamais sur un réseau public.",
        "page": "admin.connecter_appareil",
    },
    {
        "icone": "✍️",
        "situation": "La tablette refuse le code d'émargement",
        "geste": "Le code vaut 12 heures. Sur la feuille d'émargement de la séance, « Rouvrir le pointage tablette » donne un nouveau code et un nouveau QR code.",
        "page": "activite.index",
    },
    {
        "icone": "🔑",
        "situation": "Un collègue a oublié son mot de passe",
        "geste": "Page de connexion › « Mot de passe oublié ? » (si l'envoi d'e-mails est réglé). Sinon, la direction : « Administration » › « Équipe » › « Modifier » › « Nouveau mot de passe ».",
        "page": "admin.users",
    },
    {
        "icone": "👋",
        "situation": "Un salarié ou un bénévole arrive ou part",
        "geste": "« Administration » › « Équipe » : créez son compte à l'arrivée. À son départ, « Désactiver » plutôt que supprimer : l'historique reste juste.",
        "page": "admin.users",
    },
    {
        "icone": "📄",
        "situation": "Un habitant demande une copie de ses données",
        "geste": "Sa fiche › « Modifier » › « Exporter toutes les données de la personne ». À lui remettre dans le mois (obligation RGPD).",
        "page": "main.hub_publics",
    },
    {
        "icone": "🧭",
        "situation": "Je ne trouve pas une page",
        "geste": "Tapez son nom dans la recherche en haut (Ctrl+K), ouvrez « ❓ Aide », ou passez l'affichage en « Expert » en bas de page pour voir tous les menus.",
        "page": "aide.notice",
    },
]
