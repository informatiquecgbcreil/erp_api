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

AIDE_CAISSE = {
    "titre": "La caisse",
    "resume": "Ce qu'il doit y avoir en espèces et en chèques, compter la caisse, préparer un dépôt en banque.",
    "etapes": [
        "Pour compter : écrivez combien vous avez de chaque billet et de chaque pièce. Le total et l'écart s'affichent tout seuls.",
        "Pour la banque : les espèces à déposer sont déjà calculées, la monnaie reste dans la caisse. Décochez les chèques que vous n'emportez pas.",
        "« Préparer le bordereau » enregistre le dépôt et ouvre la feuille à imprimer, avec le détail des chèques.",
    ],
    "astuce": "Un écart se note, il ne se cache pas : recomptez une fois, puis enregistrez. Un dépôt enregistré par erreur s'annule depuis son bordereau, que le journal garde sous la main. La saisie directe d'un total et les corrections sont dans l'écran complet, en bas de page.",
}

#: Ateliers et salles dans la nouvelle interface : même adresse que l'écran
#: habituel, dont la fiche parle d'autres boutons.
AIDE_NOUVELLE = {
    "apprentissages": {
        "titre": "Suivre les apprentissages",
        "resume": "Les séances à évaluer, les passeports, et ce que les personnes ont appris depuis un an.",
        "etapes": [
            "Touchez une séance, puis « Évaluer le groupe ».",
            "Pour une personne en particulier, tapez son nom dans « Ouvrir un passeport ».",
            "« Voir ces personnes » : elles n'ont été évaluées qu'une fois. Réévaluez-les pour qu'elles comptent dans le bilan.",
        ],
        "astuce": "Une séance apparaît une fois l'appel fait, si une compétence a déjà été choisie dans cet atelier. Pour un atelier qui commence, ouvrez « Évaluer une séance d'un autre atelier ». Au bout de deux semaines, une séance commencée passe dans « Évaluées » : les personnes laissées de côté gardent leur niveau.",
    },
    "evaluer": {
        "titre": "Évaluer le groupe",
        "resume": "Noter où en est chacun, sur ce que vous avez travaillé pendant la séance.",
        "etapes": [
            "Touchez ce que vous avez travaillé. « Autre chose » ajoute une compétence qui n'est pas dans la liste.",
            "Pour chaque personne, touchez un niveau. Un deuxième appui sur le même niveau l'efface.",
            "Quelque chose à raconter ? « Une phrase », puis dites qui pourra la lire.",
        ],
        "astuce": "Les niveaux s'enregistrent tout seuls, il n'y a rien à valider ; une phrase, elle, se garde avec son bouton. N'évaluez que ce que vous avez vu : les autres gardent leur niveau d'avant. « Sait le faire » veut dire seul, sans aide. C'est à partir de là que la compétence est acquise dans le bilan.",
    },
    "passeport": {
        "titre": "Le passeport d'une personne",
        "resume": "Ce qu'elle a appris, ses mots, sa place au centre et la suite.",
        "etapes": [
            "« Ce que la personne recevra » montre sa feuille, avant de l'imprimer.",
            "Pour sa place au centre, touchez une marche, puis « Placer sur la marche ». Rien n'est changé avant.",
            "« Ajouter une phrase » : choisissez si elle reste dans l'équipe ou si elle va sur sa feuille.",
        ],
        "astuce": "Écrivez la suite avec la personne : c'est ce qu'elle emportera. Une note réservée à l'équipe n'est jamais imprimée, mais la personne a le droit de demander à la lire. Écrivez-la en y pensant.",
    },
    "bilan_acquis": {
        "titre": "Prouver ce que les personnes ont appris",
        "resume": "Un résultat à donner à un financeur, avec la façon dont il est calculé.",
        "etapes": [
            "Choisissez les dates, puis un atelier ou tous.",
            "« Qui est compté ? » montre combien de personnes sont venues, et combien entrent dans le résultat.",
            "« Copier le paragraphe » pour votre rapport, ou « Imprimer pour un financeur ».",
        ],
        "astuce": "Seules comptent les personnes évaluées deux fois sur la même compétence : sans point de départ, on ne peut pas parler de progrès. Le tableau des preuves n'est jamais imprimé. Dans un petit groupe, relisez avant d'envoyer : même sans nom, on peut reconnaître quelqu'un.",
    },
    "questionnaires": {
        "titre": "Faire répondre à un questionnaire",
        "resume": "Choisir un questionnaire, le proposer à une séance, lire les réponses.",
        "etapes": [
            "Touchez un questionnaire : ses réponses s'affichent à côté.",
            "« Faire répondre » : choisissez la séance, puis la tablette ou le code à scanner avec un téléphone.",
            "Le questionnaire est rempli au début et à la fin ? Demandez aux personnes de choisir leur nom, sinon rien ne peut être comparé.",
        ],
        "astuce": "Dès la première réponse, les questions ne changent plus : « Refaire une version » en crée une copie, que vous modifiez. « Ouvrir sur la tablette » ouvre la page publique sur l'appareil que vous avez en main : avant de le prêter, déconnectez-vous de l'application.",
    },
    "questionnaire_preparer": {
        "titre": "Préparer un questionnaire",
        "resume": "Écrire les questions en voyant ce que la personne verra.",
        "etapes": [
            "Partez d'un modèle, puis changez les mots.",
            "Touchez une question pour choisir comment on y répond, la monter, la descendre ou l'enlever.",
            "Quand l'aperçu vous convient, « Enregistrer ».",
        ],
        "astuce": "Quatre questions suffisent. Lisez-les à voix haute : si vous butez, la personne butera aussi. Une seule idée par question. Rien n'est enregistré avant le bouton.",
    },
    "atelier": {
        "titre": "Un atelier et ses séances",
        "resume": "Les dates à venir, celles qui ont eu lieu, les inscrits et la fréquentation.",
        "etapes": [
            "Touchez une ou plusieurs séances : ce que vous pouvez en faire s'affiche à côté.",
            "Pour l'appel, ouvrez la feuille de la prochaine séance, en haut de page.",
            "« Appel oublié » : la séance est passée et personne n'est noté. Faites l'appel, ou dites qu'elle n'a pas eu lieu.",
        ],
        "astuce": "Annulez une séance plutôt que de la supprimer : elle garde sa trace, ne compte plus dans les chiffres et libère sa salle. L'application ne prévient pas les inscrits à votre place. Supprimer, faire l'export du mois ou éditer une feuille vierge se trouve dans l'écran complet, en bas de page.",
    },
    "atelier_creer": {
        "titre": "Créer un atelier et ses séances",
        "resume": "Un atelier se crée avec toutes ses dates, que vous voyez avant d'enregistrer.",
        "etapes": [
            "Donnez le nom, les jours et les heures : les dates apparaissent toutes seules.",
            "Touchez une date pour la retirer ou la remettre. Les jours fériés et les vacances sont déjà retirés.",
            "Choisissez la salle : chacune dit si elle est libre à chaque fois. Une date en rouge veut dire que la salle est prise ce jour-là.",
        ],
        "astuce": "Une salle déjà prise n'empêche pas d'enregistrer : le chevauchement reste visible sur le planning. Les vacances scolaires se saisissent une fois par an, dans « Nom et logo ». En rendez-vous, il n'y a pas de série : les rendez-vous se posent ensuite, un par un.",
    },
    "salles": {
        "titre": "Les salles, semaine par semaine",
        "resume": "Trouver une salle libre, la réserver, et voir qui est où.",
        "etapes": [
            "Dites le jour, les heures et le nombre de personnes : les salles libres s'affichent, la plus juste en premier.",
            "« Prendre », puis dites pour quoi faire. Pour une association ou un particulier, choisissez « Une location ».",
            "Dans la semaine, touchez « Libre » ou « + » pour réserver cette salle ce jour-là, ou touchez ce qui est déjà noté pour l'ouvrir.",
        ],
        "astuce": "Une séance d'atelier réserve sa salle toute seule : rien à noter ici. Pour fermer une salle plusieurs jours, passez par « Fermer une salle pour travaux », en bas de page.",
    },
    "louer": {
        "titre": "Louer une salle",
        "resume": "Une association, une entreprise ou un particulier prend une salle : le prix se calcule tout seul.",
        "etapes": [
            "Choisissez qui loue, la salle, la date et le moment de la journée.",
            "Cochez ce qui s'ajoute : le prix suit, ligne par ligne.",
            "« Confirmer la location » si c'est sûr, « Garder en option » si on attend une réponse.",
        ],
        "astuce": "Une option bloque la salle jusqu'à la date indiquée, puis la libère toute seule. L'attestation d'assurance manquante n'empêche pas de confirmer : l'application la réclame jusqu'au jour de la remise des clés, sauf si votre centre a choisi de l'exiger avant.",
    },
    "locations": {
        "titre": "Les locations",
        "resume": "Chaque location, et la seule chose à faire maintenant pour qu'elle avance.",
        "etapes": [
            "Choisissez une location : la prochaine étape s'affiche en haut du dossier.",
            "Faites-la, puis touchez le bouton : la suivante apparaît.",
            "« Encaisser » enregistre un paiement, même partiel ; il rejoint la caisse tout seul.",
        ],
        "astuce": "Une étape validée par erreur se corrige dans le dossier complet, où toutes les dates se modifient. Une location facturée ne s'efface pas : l'annuler émet un avoir.",
    },
    "financements": {
        "titre": "Les financements",
        "resume": "Ce que vous pouvez encore dépenser, financement par financement, et ce qui tombe bientôt.",
        "etapes": [
            "Touchez un financement pour l'ouvrir : ses étapes, ses postes, ses dépenses.",
            "« Sans réponse » montre les demandes en attente. Quand le courrier arrive, ouvrez la demande et notez la réponse.",
            "« Ce qui tombe bientôt » : les réponses attendues, les bilans à rendre et les versements qui traînent.",
        ],
        "astuce": "Le reste se compte sur la somme accordée, même si elle n'est pas encore arrivée. Quand le centre dépense avant d'être payé, « Le centre avance » vous le dit : c'est votre trésorerie qui travaille. La veille des appels à projets et le budget prévisionnel sont dans les liens du bas.",
    },
    "financement": {
        "titre": "Un financement",
        "resume": "De la demande à la dépense : ce qui est accordé, arrivé, dépensé, et ce qu'il reste à faire.",
        "etapes": [
            "« Noter la réponse » : accordé ou refusé, et la somme exacte du courrier.",
            "« Noter un versement » à chaque virement reçu, avec sa date. Une erreur ? « Corriger un versement ».",
            "« Le bilan est rendu » range le dossier dans « Terminés », une fois tout envoyé.",
        ],
        "astuce": "Le financeur accorde moins que demandé ? Les postes gardent leur somme prévue : revoyez-les avec « Modifier le dossier ». En attendant, l'application n'autorise jamais à dépenser plus que la somme accordée. « Reconduire » prépare le dossier de l'année suivante, avec les mêmes postes.",
    },
    "justificatif": {
        "titre": "Le justificatif pour le financeur",
        "resume": "Une feuille à imprimer : l'argent, ce qui a été fait, et qui est venu.",
        "etapes": [
            "Réglez d'abord ce qui manque : une facture, un versement, les ateliers financés.",
            "Cochez ce que vous voulez montrer. La feuille change tout de suite.",
            "Écrivez votre mot, « Garder ce mot », puis « Imprimer ». Dans la fenêtre, « Enregistrer au format PDF » en fait un fichier à envoyer.",
        ],
        "astuce": "Une facture qui manque n'empêche pas d'imprimer. Aucun nom de participant n'apparaît, et sous cinq personnes les âges ne sont pas donnés : on pourrait les reconnaître. Les âges sont ceux du 31 décembre de l'année du financement : réimprimée plus tard, la feuille dit la même chose. Le mot reste gardé avec le financement, vous le retrouverez l'an prochain.",
    },
    "depenses": {
        "titre": "Les dépenses",
        "resume": "Retrouver un achat, joindre sa facture, corriger ce qui cloche.",
        "etapes": [
            "Tapez un mot, un fournisseur ou un montant.",
            "Touchez une dépense : qui la paie, sa facture, et ce qu'il faut corriger.",
            "« Sans facture » et « À vérifier » : videz ces deux listes avant un bilan.",
        ],
        "astuce": "« À vérifier » regroupe les montants à 0 € et les partages qui ne font pas le compte. « Refaire la même » sert pour un achat qui revient chaque mois. Supprimer une dépense se fait dans l'écran complet, et c'est définitif.",
    },
    "depense_ajouter": {
        "titre": "Ajouter une dépense",
        "resume": "Ce que vous avez acheté, et qui le paie.",
        "etapes": [
            "Le montant, quoi, chez qui, quel jour. La photo de la facture peut attendre.",
            "Choisissez le financement, puis le poste : ce qui lui reste est écrit à côté.",
            "Il manque de l'argent sur ce poste ? Choisissez qui paie la différence : un autre poste, ou les fonds propres du centre.",
        ],
        "astuce": "« Déjà notée ? » prévient quand la même somme existe chez le même fournisseur : vérifiez, puis enregistrez si c'est bien un autre achat. Un remboursement, du matériel à mettre à l'inventaire ou une facture à plusieurs lignes se saisissent avec les liens du bas.",
    },
    "projet": {
        "titre": "Un projet",
        "resume": "La prochaine étape, ce que ça donne, avec quel argent, et ce qui s'est passé.",
        "etapes": [
            "L'étape la plus proche est en haut. « C'est fait » passe à la suivante.",
            "« Ce que ça donne » compte tout seul, d'après les appels. Les objectifs se règlent dans « Objectifs et indicateurs ».",
            "Écrivez une phrase dans le carnet à chaque temps fort.",
        ],
        "astuce": "Le carnet est ce qui sauve un bilan : une phrase le jour même vaut mieux qu'une page six mois après. N'y mettez pas de nom de participant, il se retrouve dans les documents du projet. Modifier, archiver ou supprimer un projet se fait dans l'écran complet.",
    },
    "mes_heures": {
        "titre": "Mes heures",
        "resume": "Noter vos heures en plus, demander à récupérer, suivre la réponse.",
        "etapes": [
            "« J'ai travaillé en plus » : le jour, pour quoi, combien de temps. L'agenda propose ce qui était prévu ce jour-là.",
            "« Je veux récupérer » : le jour et la durée. L'écran vous dit ce qu'il vous restera et s'il y a une séance. Signez, puis envoyez.",
            "« Mes demandes » : envoyée, transmise, puis acceptée ou refusée. Un refus est toujours expliqué.",
        ],
        "astuce": "Une séance ce jour-là n'empêche pas de demander : la direction le verra aussi. Vous pouvez récupérer par avance, votre compteur passe alors en dessous de zéro. Une erreur dans vos heures ? La direction ou l'assistant·e les corrige, avec la raison.",
    },
    "mes_deplacements": {
        "titre": "Mes déplacements",
        "resume": "Noter un trajet fait avec votre voiture, pour être remboursé.",
        "etapes": [
            "Touchez un trajet que vous faites souvent, ou « Ailleurs ».",
            "Vérifiez la distance, aller et retour, et la date. Le montant s'affiche tout seul.",
            "Signez pour certifier le trajet, puis « Enregistrer ce trajet ».",
        ],
        "astuce": "Le montant suit le barème officiel, d'après les chevaux fiscaux (case P.6 de la carte grise). « À rembourser » devient « Transmis à la comptabilité » quand votre trajet est passé en dépense. L'état de frais à imprimer se trouve en bas.",
    },
    "equipe": {
        "titre": "L'équipe",
        "resume": "Répondre aux demandes de récupération, et voir qui est là.",
        "etapes": [
            "Pour chaque demande, choisissez. « Plus tard » la laisse dans la liste.",
            "Un refus s'explique : la personne lira votre raison.",
            "Signez une seule fois, puis « Envoyer ». Chaque personne est prévenue.",
        ],
        "astuce": "Votre signature est gardée sur chacune des demandes auxquelles vous répondez. La direction peut répondre sans attendre la transmission. « Dans son secteur ce jour-là » vous dit ce qui est prévu : rien n'est bloqué. Les salaires n'apparaissent jamais ici.",
    },
    "partenaires": {
        "titre": "Qui peut aider ?",
        "resume": "Trouver le bon partenaire, et noter vers qui vous orientez la personne.",
        "etapes": [
            "Choisissez le besoin, ou cherchez un nom.",
            "Touchez un partenaire : son téléphone, son adresse, comment y aller. « Imprimer pour la personne » en fait une feuille.",
            "« Orienter une personne » : qui, pour quoi, et quand reprendre des nouvelles.",
        ],
        "astuce": "Écrivez le prénom et le nom comme sur la fiche : l'orientation y est reliée toute seule, et compte dans vos bilans. Sans fiche, elle est gardée avec le nom. Un partenaire ne sort pas pour un besoin ? Cochez ce besoin dans sa fiche.",
    },
    "suites": {
        "titre": "Suites à donner",
        "resume": "Reprendre des nouvelles des personnes que vous avez orientées.",
        "etapes": [
            "Appelez la personne : où en est-elle ?",
            "« Réglé » ou « Pas abouti » : c'est terminé. « Plus tard » : elle revient dans une semaine.",
            "« Rendez-vous » : indiquez le jour, elle revient le lendemain.",
        ],
        "astuce": "Une orientation sans date de suite revient au bout de deux semaines, pendant trois mois. « Annuler », juste après votre réponse, remet la personne dans la liste. L'export sans aucun nom ne contient que des totaux : c'est lui qui se donne à un financeur.",
    },
    "benevoles": {
        "titre": "Les bénévoles",
        "resume": "Noter les heures de tout un groupe en une seule fois.",
        "etapes": [
            "Pour quoi, quel jour, combien de temps.",
            "Cochez toutes les personnes qui étaient là.",
            "« Noter » : chacune reçoit la même durée.",
        ],
        "astuce": "Quelqu'un est parti plus tôt ? Notez ses heures à part. Une personne ajoutée par son nom doit avoir une fiche ; elle rejoint ensuite la liste. Une erreur se corrige dans « Toutes les heures notées ». Ces heures comptent dans le bilan de la CAF.",
    },
    "bilans": {
        "titre": "Préparer un bilan",
        "resume": "Pour qui, ce qui manque encore, et les documents à envoyer.",
        "etapes": [
            "Vérifiez l'année (jusqu'à fin juin, l'écran propose celle qui vient de finir), puis choisissez à qui le bilan est destiné.",
            "« Avant d'envoyer » : réglez ce qui n'est pas coché. Un tiret veut dire qu'il n'y a rien à vérifier, faute de données.",
            "Ouvrez ou téléchargez les documents, en bas.",
        ],
        "astuce": "Vous ne voyez que les bilans que vos droits vous permettent d'ouvrir. Rien n'empêche d'envoyer un bilan incomplet : l'écran prévient, il ne bloque pas. Les chiffres sont ceux des documents eux-mêmes.",
    },
    "csat": {
        "titre": "Envoyer à CSAT",
        "resume": "Préparer les fichiers à déposer sur le portail CSAT (Centres Sociaux Acteurs des Transitions), sans envoyer deux fois la même personne.",
        "etapes": [
            "La première fois, si des personnes sont déjà dans CSAT, faites-les reconnaître : « Des personnes sont déjà dans CSAT ? ».",
            "Choisissez la période, et les ateliers si tous ne sont pas concernés. Touchez « Télécharger le fichier », puis importez-le dans CSAT.",
            "Pour les séances, il y a un fichier par atelier.",
        ],
        "astuce": "L'application ne se connecte pas à CSAT : elle note ce que vous avez téléchargé, pas ce que vous y avez importé. Si l'import échoue là-bas, « L'import a échoué dans CSAT ? » redonne tout le monde. Seules les personnes venues sont envoyées, avec leur nom, ville, genre et date de naissance.",
    },
    "guide": {
        "titre": "Commencez par ici",
        "resume": "Les premiers pas, l'un après l'autre. Le bandeau jaune montre toujours le prochain.",
        "etapes": [
            "Touchez le bouton du bandeau jaune : il ouvre la bonne page.",
            "Revenez ensuite avec « Aujourd'hui », en haut du menu : ce qui est fait est coché.",
            "Vous connaissez déjà ? « Ranger ce guide » rend l'accueil habituel tout de suite.",
        ],
        "astuce": "Pour un centre qui démarre, les étapes se cochent d'après ce qui est vraiment enregistré. Le guide s'en va de lui-même le lendemain du premier appel, et la direction le retrouve en bas des réglages.",
    },
    "guide_centre": {
        "titre": "Présenter votre centre",
        "resume": "Sa ville, ses secteurs et ses quartiers prioritaires : ce dont les bilans ont besoin dès le premier jour.",
        "etapes": [
            "Écrivez la ville et le code postal du centre.",
            "Cochez vos secteurs. Il en manque un ? Écrivez-le dans « Un autre secteur », puis « Ajouter ».",
            "Dites si vous avez des quartiers prioritaires. « Je ne sais pas » convient : les bilans vous le rappelleront.",
        ],
        "astuce": "Un secteur, c'est ce qui sépare vos chiffres dans les bilans : gardez les mots de votre projet social. Peu importe si vous hésitez : on peut renommer un secteur plus tard, et ses fiches suivent.",
    },
    "reglages": {
        "titre": "Les réglages",
        "resume": "Le point de départ de tout ce qui se règle : accès, droits, nom du centre, sauvegardes, messages.",
        "etapes": [
            "Le bandeau jaune dit ce qui manque. Quand il n'y est pas, tout va bien.",
            "Tapez ce que vous voulez faire, avec vos mots : « mot de passe », « logo », « tablette ».",
            "« Où en est le centre » donne l'état en six lignes.",
        ],
        "astuce": "Vous ne voyez que ce que vos droits permettent. Chaque écran garde son « Écran complet » en bas, avec les réglages plus rares.",
    },
    "reglages_comptes": {
        "titre": "Les comptes de l'équipe",
        "resume": "Ouvrir un accès, redonner un mot de passe, fermer l'accès de quelqu'un qui part.",
        "etapes": [
            "« Quelqu'un arrive » : son nom, son courriel, son métier. Un mot de passe s'affiche : imprimez-le, remettez-le en main propre.",
            "Mot de passe oublié : choisissez la personne, puis « Nouveau mot de passe ».",
            "Départ : « Cette personne s'en va », puis « Fermer son accès ». Rien n'est effacé.",
        ],
        "astuce": "Le mot de passe ne s'affiche qu'une fois. À la première connexion, l'application en demande un autre, que personne d'autre ne connaît. Perdu avant ? Donnez-en un nouveau. En fermant un accès, les messages automatiques cessent aussi d'arriver chez cette personne. Un compte qui a accès aux salaires ne se change que par quelqu'un qui les gère déjà : pour une direction seule, « Mot de passe oublié » envoie un lien par courriel, à condition qu'une boîte soit reliée.",
    },
    "reglages_droits": {
        "titre": "Ce que chaque métier peut faire",
        "resume": "Pour chaque métier et chaque domaine : rien, voir, ou modifier.",
        "etapes": [
            "Choisissez le métier. Les noms des personnes qui l'ont s'affichent.",
            "Touchez un niveau : à droite, son futur menu et les changements en toutes lettres.",
            "« Enregistrer ». Le changement vaut tout de suite, pour toutes ces personnes.",
        ],
        "astuce": "« Sur mesure » veut dire qu'un réglage fin existe déjà : il reste tel quel tant que vous ne touchez pas à ce domaine. « Modifier » ne donne jamais le droit de supprimer, ni d'exporter : ces gestes se donnent dans l'écran complet. Les salaires restent à part.",
    },
    "reglages_centre": {
        "titre": "Le centre",
        "resume": "Le nom, le logo, les vacances scolaires, les secteurs et les outils affichés.",
        "etapes": [
            "Chaque partie a son bouton : enregistrer l'une ne touche pas aux autres.",
            "Vacances : choisissez votre zone, « Chercher les dates officielles », relisez, puis « Garder ces dates ».",
            "« Renommer » un secteur : ses fiches, ses séances et ses budgets suivent.",
        ],
        "astuce": "Les vacances se notent une fois par an. Du premier au dernier jour sans séance : la reprise n'est pas comptée. Sans Internet, « Noter à la main » fait pareil. Les séances déjà posées pendant ces jours ne sont pas annulées.",
    },
    "reglages_sauvegardes": {
        "titre": "Les sauvegardes",
        "resume": "Où sont les copies de vos données, et comment revenir à un jour passé.",
        "etapes": [
            "Trois endroits doivent être cochés : l'ordinateur du centre, un autre disque, et hors du centre.",
            "« Sauvegarder maintenant » avant un gros changement ou une mise à jour.",
            "Revenir en arrière : choisissez le jour, lisez ce qui sera effacé, écrivez REVENIR.",
        ],
        "astuce": "Revenir en arrière ramène tout le centre, pas une seule fiche. Une copie de l'état actuel est faite juste avant : on peut donc revenir du retour. Notez la phrase secrète sur papier : personne ne peut la retrouver à votre place.",
    },
    "reglages_messages": {
        "titre": "Les messages automatiques",
        "resume": "Qui reçoit un courriel de l'application, pour quoi, et quand.",
        "etapes": [
            "Touchez une alerte, cochez les personnes à prévenir, choisissez « Chaque matin » ou « Le lundi ».",
            "« Enregistrer » : à droite, vous relisez ce que chacun recevra.",
            "« M'envoyer un essai » vérifie que la boîte qui envoie fonctionne.",
        ],
        "astuce": "Une seule lettre par personne, et rien du tout quand il n'y a rien à dire. Prévenez seulement les personnes qui peuvent agir : un courriel de trop ne se lit plus.",
    },
    "reglages_historique": {
        "titre": "Qui a fait quoi",
        "resume": "Les gestes importants, en phrases, du plus récent au plus ancien.",
        "etapes": [
            "Choisissez un thème : accès, argent, fiches, sauvegardes.",
            "Ou cherchez un nom ou un mot.",
            "En cas de panne, « Préparer la feuille » : elle ne contient aucun nom de personne.",
        ],
        "astuce": "Seuls les gestes sensibles sont notés, pas chaque lecture de fiche. L'historique sert à comprendre, pas à surveiller : l'équipe doit savoir qu'il existe.",
    },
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
        "resume": "Votre point de départ : vos séances du jour, ce qui reste à finir et quelques chiffres depuis la rentrée.",
        "etapes": [
            "Le bloc jaune montre la prochaine séance : « Faire l'appel » ouvre directement la feuille de présence.",
            "« À finir » liste les appels oubliés, les rappels proches et les fiches incomplètes.",
            "Les chiffres comptent les séances déjà tenues de votre secteur, ou de tout le centre si votre compte y a accès.",
            "« Laisser un mot à l'équipe » affiche une phrase sur l'accueil de tout le monde, signée de votre nom. Chacun peut la remplacer ou l'effacer. N'y mettez pas le nom d'un habitant.",
            "« Anniversaires de la semaine » : aujourd'hui et les six jours suivants, parmi les personnes venues depuis un an. Le 1er janvier n'y figure pas : c'est souvent la date écrite quand on ne connaît pas le vrai jour.",
        ],
        "astuce": "Le bouton « Ancienne interface », en bas du menu, vous ramène à la présentation habituelle à tout moment.",
    },
    "nouvelle.mineurs": {
        "titre": "Les moins de 18 ans",
        "resume": "Les enfants et les adolescents de l'année, et ce qui manque à leur dossier.",
        "etapes": [
            "« Compléter » ouvre le dossier : trois minutes avec un parent suffisent.",
            "« Imprimer les papiers à signer » sort une feuille par enfant, déjà remplie avec ce que vous savez.",
            "Les boutons du haut trient par ce qui manque. Les premiers de la liste sont ceux qui viennent bientôt.",
        ],
        "astuce": "Un dossier incomplet n'empêche jamais un enfant de venir : l'appel le rappelle, c'est tout. À la rentrée, les numéros restent, et l'accord des parents est à redemander. Dès le mois de mai, vous pouvez déjà le faire signer pour l'année suivante. Un enfant sans date de naissance n'apparaît pas ici : ajoutez-la sur sa fiche.",
    },
    "nouvelle.mineur_dossier": {
        "titre": "Le dossier d'un enfant",
        "resume": "Qui prévenir, comment il repart, et l'accord de ses parents.",
        "etapes": [
            "Notez les personnes à prévenir dans l'ordre : la première est celle qu'on appelle d'abord. Cochez celles qui peuvent venir chercher l'enfant.",
            "Dites comment il repart. Sans réponse, l'appel affiche « On vient le chercher », par prudence.",
            "Le parent signe au doigt, ou sur le papier. Choisissez « Plus tard » s'il n'est pas là : le reste s'enregistre quand même.",
        ],
        "astuce": "Santé : écrivez la consigne (« pas d'arachide »), jamais la maladie, et seulement si les parents l'acceptent. L'ordonnance et la fiche sanitaire restent sur papier. Cette consigne n'est lue que par l'accueil, la direction et l'équipe des ateliers de l'enfant ; elle s'efface le 31 août. Photos : il faut l'accord des deux parents, sauf si un seul exerce l'autorité parentale.",
    },
    "nouvelle.mineur_papier": {
        "titre": "Le papier à faire signer",
        "resume": "Une page par enfant, à donner aux parents.",
        "etapes": [
            "Imprimez. Le nom de l'enfant et les numéros déjà connus sont remplis.",
            "Au retour, « Le papier est revenu » le note : il ne sera plus réimprimé avec les autres.",
            "« Reporter ses réponses » ouvre le dossier. Choisissez « Sur le papier, rangé au centre », et recopiez la date.",
        ],
        "astuce": "Gardez le papier signé : c'est lui la preuve. Tant que ses réponses ne sont pas reportées, l'accord compte comme manquant.",
    },
    "nouvelle.mineurs_papiers": {
        "titre": "Les papiers à faire signer",
        "resume": "Tous les papiers qui manquent, un par enfant.",
        "etapes": [
            "Imprimez : soixante papiers au plus à la fois. Le nom de l'enfant et les numéros déjà connus sont remplis.",
            "Au retour d'un papier, ouvrez la fiche de l'enfant puis « Imprimer le papier », et choisissez « Le papier est revenu » : il ne sera plus réimprimé avec les autres.",
            "« Reporter ses réponses » ouvre le dossier. Choisissez « Sur le papier, rangé au centre », et recopiez la date.",
        ],
        "astuce": "Gardez le papier signé : c'est lui la preuve. Tant que ses réponses ne sont pas reportées, l'accord compte comme manquant.",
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
            "Le numéro de téléphone s'affiche sous les personnes qui ne sont pas encore notées, si leur fiche vous est ouverte : touchez-le pour appeler.",
            "« Pas de photo » : la personne a refusé d'apparaître sur les photos. « Sans réponse » ne veut pas dire oui : demandez avant.",
            "« Quelqu'un en plus » cherche une personne dans tout le centre, ou crée sa fiche : elle est aussitôt notée présente.",
            "« Terminer l'appel » vous ramène à votre journée. Rien d'autre à valider.",
        ],
        "astuce": "Une présence signée ou précisée par un motif ne s'efface pas d'un simple appui : il faut passer par « Autre cas ». Matériel, modules et bilan sont dans la feuille complète, en bas de page.",
    },
    "nouvelle.appel_papier": {
        "titre": "La feuille d'appel à remplir au stylo",
        "resume": "La liste du jour à imprimer, avec des cases à cocher et des lignes vides : pour une sortie, ou quand le Wi-Fi ne marche pas.",
        "etapes": [
            "« Imprimer », puis cochez et faites signer sur le papier.",
            "Au retour, ouvrez l'appel de cette séance et notez les présents : le papier seul ne compte pas dans les chiffres.",
            "Pour une sortie, « Ajouter les téléphones » imprime aussi les numéros des personnes dont la fiche vous est ouverte.",
        ],
        "astuce": "Avec les numéros, cette feuille est un document personnel : gardez-la sur vous, et détruisez-la au retour.",
    },
    "nouvelle.atelier_courriels": {
        "titre": "Écrire un courriel au groupe",
        "resume": "Les adresses des personnes d'un atelier, prêtes à coller dans votre logiciel de courrier. L'application n'envoie rien elle-même.",
        "etapes": [
            "Choisissez « Inscriptions en cours » ou « Venues récentes » (les cinq dernières séances).",
            "« Copier les adresses », puis collez-les dans la case « Copie cachée » ou « Cci » de votre message, jamais dans « À ».",
            "« À prévenir autrement » liste les personnes sans adresse, ou dont l'adresse est mal écrite, avec leur téléphone.",
        ],
        "astuce": "La copie cachée est une obligation, pas une politesse : sans elle, vous donnez l'adresse de chacun à tout le groupe.",
    },
    "nouvelle.on_ne_les_voit_plus": {
        "titre": "On ne les voit plus",
        "resume": "Les personnes qui venaient régulièrement à un atelier et ont manqué ses trois dernières séances sans être excusées.",
        "etapes": [
            "Une personne régulière est venue au moins trois fois à l'atelier depuis un an. Seuls comptent les jours où elle vient d'habitude : quelqu'un du lundi n'a pas manqué le jeudi.",
            "« Toujours au centre » : elle a changé d'activité, elle n'a pas disparu.",
            "La liste se vide d'elle-même : dès que la personne revient, qu'elle est notée excusée, ou six mois après sa dernière venue.",
        ],
        "astuce": "Seules les séances dont l'appel est fait comptent. Si quelqu'un apparaît ici alors qu'il est venu, c'est sans doute qu'on a oublié de le noter.",
    },
    "nouvelle.presents_maintenant": {
        "titre": "Qui est là maintenant ?",
        "resume": "Les personnes notées présentes aux séances en cours, salle par salle. Utile pour une alarme, ou pour répondre à « elle est chez vous ? ».",
        "etapes": [
            "« Actualiser » relit les appels. Une séance s'affiche un quart d'heure avant son début et jusqu'à un quart d'heure après sa fin.",
            "« Appel pas encore fait » : on ne sait pas qui est dans la salle. Le nombre d'inscrits donne une idée.",
            "Pour un autre secteur que le vôtre, vous voyez combien de personnes sont là et où, sans leurs noms.",
        ],
        "astuce": "L'équipe, les visiteurs, les enfants qui accompagnent et les locataires n'y figurent pas. Lors d'une évacuation, cette liste aide à compter ; elle ne remplace ni le tour des salles ni votre registre.",
    },
    "nouvelle.programme_semaine": {
        "titre": "L'affiche de la semaine",
        "resume": "Les ateliers collectifs de la semaine sur une feuille à imprimer : jour, heure, salle. Aucun nom de personne.",
        "etapes": [
            "À partir du vendredi, la page propose la semaine suivante. « Semaine d'avant » et « Semaine d'après » changent de semaine.",
            "« Choisir les ateliers affichés » retire ceux qui ne sont pas ouverts à tous.",
            "« Imprimer l'affiche » : dans la fenêtre d'impression, choisissez le format A4 en hauteur.",
        ],
        "astuce": "Tous les secteurs y figurent. Les séances annulées et les rendez-vous individuels n'y sont jamais. Si une séance change après coup, réimprimez.",
    },
    "nouvelle.affiche_wifi": {
        "titre": "L'affiche du Wi-Fi",
        "resume": "Une feuille avec un code à scanner : le téléphone se connecte au Wi-Fi du public sans rien taper.",
        "etapes": [
            "Recopiez le nom du réseau et son mot de passe, exactement comme ils sont écrits.",
            "Essayez le code avec votre propre téléphone avant d'accrocher l'affiche.",
            "Le mot de passe change ? Refaites l'affiche et jetez l'ancienne.",
        ],
        "astuce": "L'application ne garde ni le nom du réseau ni le mot de passe. N'affichez que le Wi-Fi du public, jamais celui des bureaux.",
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
    "nouvelle.inscriptions_chercher": {
        "titre": "Inscriptions",
        "resume": "Toutes les inscriptions de l'année, et le détail de celle que vous choisissez.",
        "etapes": [
            "Tapez un prénom, un nom ou un téléphone. Les boutons au-dessus de la liste disent combien d'inscriptions restent à régler, à relier à une fiche, ou attendent une première venue.",
            "Touchez une inscription : son détail s'affiche à côté (sur un téléphone, à la place de la liste).",
            "« Encaisser » note la somme reçue, même une partie seulement. Elle se répartit toute seule entre l'adhésion et la participation.",
        ],
        "astuce": "« Une fiche lui ressemble » : comparez avant de choisir. « C'est la même personne » relie l'inscription à la fiche existante ; « C'est quelqu'un d'autre » en crée une nouvelle. Les bénévoles, les ateliers demandés et les filtres par secteur sont dans l'écran complet, en bas de page.",
    },
    "nouvelle.inscription_ressemblances": {
        "titre": "Inscrire quelqu'un",
        "resume": "L'inscription, la fiche et le paiement en une seule fois.",
        "etapes": [
            "Tapez le prénom et le nom. Si une fiche existe déjà, elle est proposée : « Reprendre sa fiche » évite de créer un doublon.",
            "Pour une famille, ajoutez chaque personne : le prix se met à jour à droite.",
            "Choisissez comment la personne paie, ou « Plus tard ». La somme due est déjà écrite : corrigez-la si elle n'en règle qu'une partie.",
        ],
        "astuce": "Le prénom et le nom suffisent : le reste se complète plus tard. Le lien de parenté et les disponibilités des bénévoles se saisissent dans le formulaire complet, en bas de page.",
    },
    "nouvelle.inscription_faite": {
        "titre": "Inscription enregistrée",
        "resume": "Ce qui vient d'être noté, et la suite.",
        "etapes": [
            "Si une fiche ressemble à la personne, dites si c'est elle : sinon elle n'apparaîtra pas à l'appel.",
            "« Imprimer son bulletin » sort la feuille à lui remettre.",
        ],
    },
    "nouvelle.atelier_cree": {
        "titre": "Atelier créé",
        "resume": "Ce qui vient d'être créé, et la suite.",
        "etapes": [
            "« Inscrire quelqu'un » ouvre la liste des inscrits : les personnes inscrites apparaissent toutes seules à l'appel.",
            "Pour un atelier en rendez-vous, posez les rendez-vous un par un.",
        ],
        "astuce": "Les compétences travaillées se choisissent ensuite, avec « Modifier l'atelier ».",
    },
    "nouvelle.paiements_chercher": {
        "titre": "Qui doit payer",
        "resume": "Une ligne par personne ou par famille, la plus grosse somme en premier.",
        "etapes": [
            "Cherchez par le nom de n'importe quel membre de la famille, ou par téléphone.",
            "Écrivez la somme reçue et le moyen de paiement, puis « Encaisser ». Une seule somme règle toute la famille : l'adhésion d'abord, puis les participations.",
            "« Noter une relance » écrit la date dans la liste et la rappelle dans « À traiter » deux semaines plus tard. L'application n'envoie rien : c'est à vous d'appeler ou d'écrire.",
        ],
        "astuce": "Erreur de saisie ? Ouvrez la fiche complète de la personne : chaque paiement s'y corrige, sans rien effacer. Le total par secteur est dans l'écran complet, en bas de page.",
    },
    "nouvelle.passeports_chercher": {
        "titre": "Ouvrir un passeport",
        "resume": "Les passeports qui correspondent au nom tapé.",
        "etapes": ["Tapez au moins deux lettres du prénom ou du nom.", "Touchez la personne pour ouvrir son passeport."],
    },
    "nouvelle.questionnaire_code": {
        "titre": "Le code à scanner",
        "resume": "Chacun répond sur son téléphone.",
        "etapes": [
            "Montrez cet écran au groupe, ou imprimez-le.",
            "Chacun vise le code avec l'appareil photo de son téléphone, puis touche le lien.",
            "Une fois tout le monde passé, « Fermer le code ».",
        ],
        "astuce": "Le téléphone doit pouvoir joindre l'application : souvent, il faut être sur le Wi-Fi du centre. Essayez avec le vôtre avant l'arrivée du groupe.",
    },
    "auth.choisir_mot_de_passe": {
        "titre": "Choisir son mot de passe",
        "resume": "Remplacer le mot de passe provisoire qu'on vous a remis, ou changer le vôtre quand vous voulez.",
        "etapes": [
            "Si on vous le demande, tapez d'abord votre mot de passe actuel.",
            "Pensez à trois ou quatre mots qui n'ont rien à voir ensemble, et tapez-les deux fois de la même façon.",
            "Validez : la session reste ouverte ici. Sur vos autres appareils, il faudra vous reconnecter.",
        ],
        "astuce": "Changez-le si quelqu'un a pu le voir. Personne ne peut le lire, pas même la direction. Ne le collez pas sur l'écran : si vous l'oubliez, on vous en redonnera un provisoire.",
    },
    "nouvelle.reglages_dehors": {
        "titre": "Travailler hors du centre",
        "resume": "Savoir s'il faut vraiment un accès à distance, et lequel, sans jamais ouvrir l'application sur Internet.",
        "etapes": [
            "Dites ce que vous voulez faire dehors : une feuille, un document ou votre agenda suffisent souvent.",
            "Sinon, « Préparer l'accès, pas à pas » vous guide avec Tailscale. Un VPN est déjà en place ? « J'ai déjà un VPN ».",
            "« Qui entre de l'extérieur » dit combien de portables sont déjà venus, et quand.",
        ],
        "astuce": "Un VPN est un tunnel privé entre le portable et le serveur. L'application n'ouvre rien toute seule : l'adresse s'autorise sur le serveur, avec la confirmation de Windows. L'administrateur technique et la direction voient ces pages.",
    },
    "nouvelle.reglages_dehors_preparer": {
        "titre": "Préparer l'accès",
        "resume": "Quatre étapes pour qu'un portable travaille hors du centre, avec Tailscale.",
        "etapes": [
            "Le portable : son disque doit être chiffré et il demande un mot de passe.",
            "Le serveur : installez Tailscale, puis autorisez l'adresse trouvée avec « Adresses d'accès au serveur », dans le menu Démarrer.",
            "Le portable, puis un essai hors du Wi-Fi du centre : la dernière page dit quand il arrive.",
        ],
        "astuce": "Un portable personnel n'est pas refusé, mais mieux vaut l'éviter : vous ne pourrez pas le vider s'il est volé. Gratuit ou payant, vérifiez auprès de Tailscale ce qui vaut pour votre association.",
    },
    "nouvelle.reglages_dehors_vpn": {
        "titre": "J'ai déjà un VPN",
        "resume": "Garder le VPN que vous avez déjà, et dire à l'application quelle adresse le serveur y porte.",
        "etapes": [
            "Écrivez l'adresse du serveur dans le VPN. Une adresse visible depuis Internet est refusée.",
            "Autorisez-la sur le serveur : la page montre comment, et se met à jour quand c'est fait.",
            "Quelqu'un d'autre gère le VPN ? « Copier ce message » donne les quatre demandes à lui envoyer.",
        ],
        "astuce": "Le VPN doit être installé sur le serveur lui-même. S'il s'arrête à la box, le pare-feu de Windows refuse le portable.",
    },
    "nouvelle.reglages_dehors_verifier": {
        "titre": "Vérifier l'accès",
        "resume": "Savoir si un portable entre vraiment par le VPN, et sinon pourquoi.",
        "etapes": [
            "Gardez cette page ouverte au centre.",
            "Sur le portable, coupez le Wi-Fi du centre, passez par un téléphone, ouvrez l'adresse et connectez-vous.",
            "Rien n'arrive ? Dites ce que vous voyez sur le portable : la page donne les gestes à faire.",
        ],
        "astuce": "La page regarde toute seule pendant une demi-heure, puis s'arrête. Une entrée s'affiche pendant un quart d'heure.",
    },
    "nouvelle.reglages_dehors_portables": {
        "titre": "Les portables qui entrent",
        "resume": "Les portables déjà venus par le VPN, avec leur dernière entrée.",
        "etapes": [
            "Un portable apparaît à la première connexion par le VPN.",
            "« Perdu ou volé » ouvre les quatre gestes à faire.",
            "« Il ne sert plus » le retire de la liste. Retirez-le aussi du VPN.",
        ],
        "astuce": "La liste garde la première et la dernière entrée de chaque personne, rien d'autre : ni le lieu, ni ce qui a été ouvert. L'équipe doit savoir qu'elle existe.",
    },
    "nouvelle.reglages_dehors_perdu": {
        "titre": "Portable perdu ou volé",
        "resume": "Les quatre gestes à faire tout de suite, dans l'ordre.",
        "etapes": [
            "Choisissez la personne, puis « Fermer le compte » : la page restée ouverte sur le portable se ferme au prochain clic.",
            "Retirez le portable du VPN, puis changez le mot de passe de sa messagerie.",
            "« Rouvrir le compte » : un nouveau mot de passe est demandé. Répondez enfin à « Son disque était-il chiffré ? ».",
        ],
        "astuce": "L'administrateur technique peut fermer et rouvrir ici le compte de la direction, jamais en voir ni en choisir le mot de passe. Ses gestes sont dans l'historique. « Imprimer la fiche » donne une page sans aucun nom, à préparer avant d'en avoir besoin.",
    },
    "nouvelle.reglages_vue": {
        "titre": "Les réglages",
        "resume": "Le point de départ de tout ce qui se règle dans la nouvelle interface.",
        "etapes": [
            "Le bandeau jaune dit ce qui manque.",
            "Tapez ce que vous voulez faire, avec vos mots.",
            "Les onglets mènent aux comptes, aux droits, au centre, aux sauvegardes, aux messages et à l'historique.",
        ],
        "astuce": "Vous ne voyez que ce que vos droits permettent.",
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
            "La liste s'affiche par pages de 100 : « Page suivante » pour continuer, ou choisissez 300 ou 1000 personnes par page. Le nombre annoncé est toujours le total.",
            "Les cases cochées ne concernent que la page affichée.",
            "La colonne « Venues » donne le même nombre que la fiche : ni les absences excusées, ni les séances annulées ou à venir. Si vous ne voyez qu'un secteur, seules ses venues comptent.",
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
            "Les opportunités les plus pertinentes (score le plus haut) sont en haut de la liste : le score compte les mots-clés qui correspondent à l'association (votre ville, votre département, éducation populaire, CAF, jeunesse…).",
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
            "Ajoutez vos propres sources : la page « appels à projets » de votre ville, de votre agglomération, de votre département ou de votre région, le flux RSS d'une fondation.",
            "Vérifiez que votre département est nommé en haut de la page. Sinon, indiquez le code postal du centre dans les réglages : la veille écartera les aides réservées aux autres régions.",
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
        "resume": "L'argent des subventions, compte par compte et projet par projet, filtrable par année, secteur et projet.",
        "etapes": [
            "Réglez les filtres en haut puis parcourez les tableaux.",
            "« Par compte » réunit les lignes qui portent le même numéro : « 62 » et « 62 - Autres services extérieurs » s'additionnent. Si « Aussi noté » affiche un nom sans rapport, une ligne a sans doute reçu le mauvais numéro.",
            "Choisissez un projet pour voir aussi ses indicateurs de fréquentation.",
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
            "Vérifiez les alertes : quartiers prioritaires non déclarés, fiches sans date de naissance, séances sans durée — corrigez-les pour fiabiliser les chiffres.",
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
            "Liste des ateliers : un atelier d'un autre secteur apparaît, marqué « autre secteur, séances imputées ici », quand certaines de ses séances sont comptées dans votre secteur. Les venues passées d'un atelier arrêté comptent toujours ; pour le choisir à part, cochez « Montrer aussi les ateliers arrêtés ». Aucun atelier coché = tous les ateliers du périmètre ; une case cochée ne compte qu'après « Appliquer ».",
            "Nouvelles au centre : les personnes venues pour la toute première fois. Quand vous regardez un secteur, la page dit aussi combien le découvrent, même si elles venaient déjà au centre pour autre chose.",
            "Quartier prioritaire : le pourcentage se calcule sur les personnes dont on connaît la situation, comme au SENACS, et les autres sont annoncées à côté. Pour un financeur, donnez toujours les effectifs avec le pourcentage.",
            "Taux de remplissage : seules les séances dont le nombre de places est indiqué comptent. Pour compter les autres, remplissez « Capacité défaut » dans la fiche de l'atelier.",
            "Onglet « Liste des participants » : cinquante personnes par page, rangées par nom. Pour retrouver quelqu'un, tapez son nom ou son prénom dans « Chercher une personne », avec ou sans accents. La recherche porte sur les personnes venues pendant la période affichée.",
        ],
    },
    "statsimpact.exports": {
        "titre": "Exports des résultats et de l'impact",
        "resume": "Les exports de la fréquentation : le Dossier bilan pour les financeurs, puis les fichiers de vérification et les tableaux détaillés, réservés à l'usage interne.",
        "etapes": [
            "Choisissez la période et le périmètre.",
            "Liste des ateliers : un atelier d'un autre secteur apparaît, marqué « autre secteur, séances imputées ici », quand certaines de ses séances sont comptées dans votre secteur. Les venues passées d'un atelier arrêté comptent toujours ; pour le choisir à part, cochez « Montrer aussi les ateliers arrêtés ». Aucun atelier coché = tous les ateliers du périmètre ; une case cochée ne compte qu'après « Appliquer ».",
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
            "« Voir les dépenses à vérifier » liste les dépenses qui méritent un coup d'œil. « Exporter les dépenses (CSV) » donne un fichier à ouvrir dans Excel, sans les dépenses supprimées. Ces deux boutons n'apparaissent que si vous avez accès aux dépenses.",
            "Le référentiel de consommation sert aux estimations d'impact énergétique.",
        ],
    },
    "main.rbac_test": {
        "titre": "Vérifier mes droits",
        "resume": "La liste de tout ce que l'application sait faire, avec « Accordé » ou « Refusé » pour votre compte.",
        "etapes": [
            "Repérez le droit qui vous manque : la colonne « Libellé » le décrit en français.",
            "Les droits viennent du rôle : pour en ajouter un, la direction modifie le rôle, ou vous en donne un autre.",
        ],
        "astuce": "Un droit « Accordé » ne suffit pas toujours : selon votre rôle, vous ne voyez que votre secteur.",
    },
    "admin.debug_rbac": {
        "titre": "Mes droits, en détail",
        "resume": "La liste brute des droits de votre compte, à recopier quand vous demandez de l'aide.",
        "etapes": [
            "Pour une version expliquée en français, préférez la page « Vérifier mes droits ».",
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
        "astuce": "Aucun quartier prioritaire déclaré ? La page vous pose la question : sans réponse, vos habitants sont comptés « Hors QPV » dans les bilans. S'il n'y en a pas chez vous, un clic suffit pour le dire.",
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
            "Renseignez le nom et les logos. Celui de la structure apparaît dans le menu, sur la page de connexion, sur les tablettes et en tête des documents à imprimer (inscriptions, reçus, attestations, fiches projet, passeport).",
            "Indiquez la ville siège et, si besoin, les QPV à suivre à part : le bilan SENACS, les indicateurs et la carte s'en servent.",
            "Une fois par an, saisissez les vacances scolaires de votre académie : les séances créées en série sautent ces jours. Indiquez le premier et le dernier jour sans séance.",
            "Pour les locations de salles, choisissez si l'attestation d'assurance est obligatoire avant de confirmer, ou simplement rappelée.",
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
            "Activez la comparaison pour observer une évolution. Sans dates, c'est la même période un an plus tôt.",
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
            "Parcourez les sections pour comprendre son activité. Les totaux comptent les venues réelles : une absence excusée, une séance annulée ou à venir reste dans la liste, marquée « non comptée ».",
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
            "Pour un écran au mur, ouvrez « Le programme du jour » depuis la tablette : il montre les ateliers ouverts en ce moment et se met à jour tout seul.",
            "Le QR code « Administration » mène à la page de connexion : chaque membre de l'équipe s'y connecte avec son compte.",
        ],
        "astuce": "Pour brancher une tablette ou le poste d'un collègue pas à pas, et faire disparaître une alerte de sécurité : Administration > Connecter un appareil.",
    },

    # ---------------------- Salles : le plan et les plannings -----------
    "salles.index": {
        "titre": "Les salles et le plan des lieux",
        "resume": "Le plan de vos bâtiments : chaque site, ses salles, ses bureaux et ses placards, rangés les uns dans les autres.",
        "etapes": [
            "Commencez par créer un site : c'est un bâtiment, avec son adresse.",
            "Ajoutez ses espaces un par un, ou cliquez sur « Installer un plan type » pour partir d'un modèle tout prêt que vous corrigerez.",
            "Rangez les espaces les uns dans les autres : une grande salle qui se coupe en deux contient deux demi-salles. Occuper l'une bloque automatiquement l'autre.",
            "Cliquez sur une salle pour voir ce qui s'y passe et ce qui y est rangé.",
        ],
        "astuce": "Un planning vous semble incomplet ? « Reconstruire les plannings » relit les séances et les créneaux de l'équipe. C'est sans danger : rien de ce que vous avez saisi à la main n'est effacé.",
    },
    "salles.site_form": {
        "titre": "La fiche d'un bâtiment",
        "resume": "Décrire un bâtiment : son adresse, à qui il appartient et ce que votre convention vous autorise à y faire.",
        "etapes": [
            "Donnez un nom et une adresse au bâtiment.",
            "Précisez s'il est à vous, mis à disposition (mairie, bailleur) ou extérieur.",
            "Si vous l'occupez par convention, indiquez si vous avez le droit de le prêter à d'autres : l'application vous le rappellera au moment de louer une salle.",
            "Si les locaux vous sont prêtés gratuitement, notez leur valeur locative estimée : elle compte comme une contribution en nature dans vos bilans.",
        ],
        "astuce": "Supprimer un bâtiment supprime aussi son plan. S'il ne sert plus, préférez le désactiver.",
    },
    "salles.espace_form": {
        "titre": "La description d'une salle",
        "resume": "Décrire un espace : sa taille, son nombre de places et surtout ce qu'on a le droit d'en faire.",
        "etapes": [
            "Donnez-lui un nom et choisissez dans quel espace ou bâtiment il se trouve.",
            "Cochez ce qui est vrai : « Occupable » (on peut y programmer une activité), « Mobilisable par un tiers » (on peut le prêter ou le louer), « Point de stockage » (on y range du matériel), « Sécurisé » (il ferme à clé : notez qui a la clé).",
            "Renseignez le nombre de places confortable et le maximum réglementaire : ce sont deux chiffres différents.",
            "Le battement est le temps gardé libre entre deux occupations, pour ranger et aérer.",
        ],
        "astuce": "Une salle n'apparaît pas quand vous préparez une location ? La case « Mobilisable par un tiers » n'est sans doute pas cochée.",
    },
    "salles.espace_fiche": {
        "titre": "La fiche d'une salle",
        "resume": "Tout sur une salle : ses caractéristiques, qui l'occupe dans les 60 prochains jours et le matériel qui y est rangé.",
        "etapes": [
            "Regardez la liste des occupations à venir avant de promettre la salle à quelqu'un.",
            "« Lever » libère une date que vous aviez bloquée à la main.",
            "Une date qui vient d'une séance d'atelier ou d'un agenda ne se lève pas ici : corrigez la séance ou le créneau, la salle suivra.",
        ],
    },
    "salles.site_horaires": {
        "titre": "Les horaires d'ouverture du bâtiment",
        "resume": "Les heures d'ouverture habituelles du bâtiment, jour par jour.",
        "etapes": [
            "Cochez les jours où le bâtiment est ouvert, puis indiquez l'heure d'ouverture et de fermeture.",
            "Les jours fériés sont calculés tout seuls et comptés comme fermés : inutile de les saisir.",
        ],
        "astuce": "Ces horaires préviennent, ils n'interdisent rien : vous pouvez toujours réserver une salle un samedi soir. Pour une fermeture d'été ou des travaux, passez par « Occuper une salle », nature « Indisponible ». Ils servent aussi à calculer le taux d'occupation dans le bilan des salles.",
    },
    "salles.disponibilite": {
        "titre": "Trouver une salle libre",
        "resume": "Quelqu'un vous demande une salle ? Donnez la date, l'heure et le nombre de personnes : l'application répond qui est libre.",
        "etapes": [
            "Choisissez la date et le créneau.",
            "Indiquez combien de personnes viendront, pour écarter les salles trop petites.",
            "Cochez « louables uniquement » si la demande vient de l'extérieur.",
            "Les salles prises s'affichent aussi, avec la raison : on peut parfois s'arranger.",
        ],
    },
    "salles.planning": {
        "titre": "Le planning de la semaine",
        "resume": "Une semaine, toutes les salles : qui est où, et quand.",
        "etapes": [
            "Passez d'une semaine à l'autre avec les flèches.",
            "Cliquez sur « + » dans une case vide pour occuper la salle ce jour-là.",
            "Cliquez sur « × » pour libérer une date saisie à la main.",
            "Une ligne en italique signifie que la salle est bloquée parce qu'une salle qui la contient, ou qu'elle contient, est occupée.",
        ],
        "astuce": "À l'impression, la page est prévue pour une feuille A3 en largeur : parfaite pour l'accueil ou la salle de pause.",
    },
    "salles.planning_mensuel": {
        "titre": "Le planning du mois",
        "resume": "Le mois entier d'un coup d'œil, pour toutes les salles ou pour une seule.",
        "etapes": [
            "Passez d'un mois à l'autre avec les flèches.",
            "Choisissez une salle dans la liste pour ne voir qu'elle.",
            "Pour ajouter ou retirer une occupation, revenez à la vue semaine.",
        ],
    },
    "salles.planning_jour": {
        "titre": "Les salles aujourd'hui",
        "resume": "Ce qui se passe aujourd'hui dans chaque salle. Idéal sur un écran à l'accueil, pour orienter les gens sans décrocher le téléphone.",
        "etapes": [
            "Ouvrez la page sur l'écran du hall et cliquez sur « Affichage hall » : elle passe en plein écran, avec le nom des activités et leur salle.",
            "Pour préparer la journée du lendemain, ouvrez la vue semaine.",
        ],
        "astuce": "Relisez les intitulés avant de laisser la page affichée au public : le nom d'une personne n'a rien à y faire.",
    },
    "salles.occuper_form": {
        "titre": "Occuper ou bloquer une salle",
        "resume": "Prendre une salle pour une réunion ou une animation, ou la rendre indisponible (travaux, panne, fermeture).",
        "etapes": [
            "Choisissez la nature de l'occupation, puis la salle.",
            "Donnez un intitulé clair : c'est lui qui s'affichera sur le planning.",
            "Indiquez les dates et les heures, ou cochez la journée entière.",
            "Réservez en même temps le matériel partagé dont vous avez besoin (vidéoprojecteur, sono…).",
            "Lisez le message qui suit l'enregistrement : si la salle était déjà prise, l'occupation est enregistrée quand même et l'application vous donne les dates en double. À vous de voir avec les personnes concernées, ou de retirer la date sur le planning.",
        ],
        "astuce": "Pour un atelier qui revient chaque semaine, ne passez pas par ici : donnez-lui une salle de référence dans ses paramètres, chaque séance créée ensuite occupera la salle toute seule.",
    },
    "salles.inventaire_reprise": {
        "titre": "Ranger l'inventaire dans les salles",
        "resume": "Votre inventaire contient des lieux écrits à la main (« placard du fond »). Cette page les relie aux vrais emplacements du plan.",
        "etapes": [
            "Vérifiez d'abord que vos placards et réserves existent dans le plan et que la case « Point de stockage » y est cochée : sinon ils n'apparaissent pas dans la liste.",
            "Pour chaque lieu écrit à la main, choisissez l'emplacement correspondant.",
            "Enregistrez : tout le matériel qui portait ce texte est rangé d'un coup.",
        ],
        "astuce": "Le texte d'origine est conservé : une erreur se rattrape.",
    },
    "salles.ressources": {
        "titre": "Le matériel partagé",
        "resume": "Le matériel qui passe de salle en salle (vidéoprojecteur, sono, tables) et qui peut manquer si deux groupes le veulent en même temps.",
        "etapes": [
            "Ajoutez chaque matériel avec le nombre d'exemplaires que vous possédez.",
            "Choisissez une date et un créneau pour voir ce qui est déjà retenu et ce qui reste disponible.",
            "Réservez-le ensuite en même temps que la salle.",
        ],
        "astuce": "N'y mettez que ce qui se partage : les chaises qui ne quittent jamais leur salle n'ont rien à faire ici.",
    },
    "salles.bilan": {
        "titre": "Le bilan d'occupation des salles",
        "resume": "À quoi vos locaux ont servi pendant la période : heures occupées, taux d'occupation, salles prêtées, salles qui dorment.",
        "etapes": [
            "Choisissez la période (l'année scolaire en cours est proposée d'office) et les espaces à compter.",
            "Lisez le taux avec prudence : il compare les heures occupées aux heures d'ouverture de vos bâtiments.",
            "« Convenu » est le prix fixé pour les dates de la période, payé ou non. « Encaissé » est l'argent vraiment reçu pendant la période. Les deux peuvent être très différents : une location de juin se paie parfois en mai.",
            "Une réservation sur plusieurs mois compte dans chacun, pour ses dates à lui.",
            "Recopiez la phrase toute prête dans votre bilan, ou exportez le tableau.",
        ],
        "astuce": "Pour un financeur, gardez « Espaces d'activité ». Compter aussi les bureaux fait chuter le taux, qui ne veut alors plus dire grand-chose.",
    },

    # ---------------------- Salles : prêter et louer --------------------
    "salles.reservations": {
        "titre": "Les mises à disposition de salles",
        "resume": "Toutes les salles prêtées ou louées à des associations, des entreprises ou des particuliers.",
        "etapes": [
            "Filtrez pour retrouver une demande, puis ouvrez-la.",
            "Une « option » est une pré-réservation : la salle est retenue, rien n'est encore signé.",
            "« Confirmée » engage tout le monde ; « Terminée » veut dire que l'occupation a eu lieu.",
        ],
        "astuce": "Pour votre toute première location, il faut dans l'ordre : une salle « mobilisable par un tiers », une grille de tarifs, puis la fiche de l'association ou de la personne qui loue.",
    },
    "salles.reservation_nouvelle": {
        "titre": "Prêter ou louer une salle",
        "resume": "Enregistrer une demande de salle venue de l'extérieur. Le prix se calcule tout seul à partir de vos tarifs.",
        "etapes": [
            "Choisissez qui demande la salle (créez sa fiche si besoin), puis la salle.",
            "Indiquez les dates et les horaires. Pour une occupation régulière, cochez les jours de la semaine ; vous pouvez sauter les jours fériés.",
            "Ajoutez les prestations souhaitées (ménage, sono…), la caution et l'acompte si vous en demandez.",
            "Si c'est gratuit, cochez-le et écrivez pourquoi : le motif est obligatoire.",
            "Enregistrez en option en attendant une réponse ferme, avec une date limite : passé ce jour, la salle se libère quand un collègue ouvre la liste des mises à disposition.",
        ],
        "astuce": "Même gratuite, une mise à disposition a une valeur : l'application la calcule, et elle se défend très bien dans un bilan.",
    },
    "salles.reservation_fiche": {
        "titre": "Le dossier d'une réservation",
        "resume": "Le dossier complet : ce qui bloque, le prix détaillé, les documents à signer, les règlements, la caution et les clés.",
        "etapes": [
            "Lisez d'abord les points à vérifier : un point rouge (salle déjà prise, par exemple) empêche de confirmer. Une assurance manquante se rappelle, sans bloquer.",
            "Contrôlez le prix ligne par ligne. Vous pouvez en imposer un autre, à condition d'écrire pourquoi.",
            "Éditez le contrat ou la convention, puis l'état des lieux d'entrée et de sortie.",
            "Enregistrez les règlements reçus : ils rejoignent la caisse. Une erreur se corrige par une écriture inverse avec un motif, jamais en effaçant.",
            "À la fin, notez le retour des clés et la restitution de la caution.",
        ],
        "astuce": "La personne renonce ? Annulez la réservation au lieu de la supprimer : la salle est libérée et vous gardez la trace. La suppression est d'ailleurs refusée dès qu'il y a un règlement ou une facture.",
    },
    "salles.impayes": {
        "titre": "Les locations à encaisser",
        "resume": "Qui vous doit encore de l'argent pour une salle, et à qui vous devez rendre une caution.",
        "etapes": [
            "Commencez par les sommes les plus anciennes.",
            "Ouvrez la réservation pour enregistrer le règlement ou la restitution de la caution.",
        ],
        "astuce": "Une caution oubliée dans un tiroir fâche plus sûrement une association qu'un tarif trop élevé.",
    },
    "salles.preneurs": {
        "titre": "Les associations et personnes qui louent",
        "resume": "Le carnet d'adresses de celles et ceux qui empruntent ou louent vos salles.",
        "etapes": [
            "Cherchez avant de créer, pour éviter les fiches en double.",
            "Ouvrez une fiche pour compléter les coordonnées ou l'attestation d'assurance.",
        ],
    },
    "salles.preneur_form": {
        "titre": "La fiche d'un preneur",
        "resume": "Coordonnées, catégorie de tarif et assurance de l'association ou de la personne qui utilise vos salles.",
        "etapes": [
            "Choisissez sa catégorie : elle décide du tarif et, parfois, de la gratuité.",
            "Renseignez l'assurance responsabilité civile et sa date de fin : sans attestation valable, l'application vous rappelle de la réclamer avant de remettre les clés.",
            "Enregistrez, puis créez la réservation.",
        ],
        "astuce": "« Anonymiser » efface l'identité de façon définitive. C'est refusé tant qu'une réservation est en cours ou qu'il reste de l'argent dû.",
    },
    "salles.categories": {
        "titre": "Les catégories de preneurs",
        "resume": "Classer ceux qui empruntent vos salles (associations du quartier, entreprises, particuliers…) pour leur appliquer le bon tarif.",
        "etapes": [
            "Créez les catégories courantes d'un clic, ou ajoutez les vôtres.",
            "Pour une catégorie habituellement gratuite, cochez « Gratuit par principe » : la gratuité s'appliquera toute seule, avec un motif automatique que vous pouvez remplacer au moment de la demande.",
            "Une catégorie qui ne sert plus se désactive : les anciennes réservations ne bougent pas.",
        ],
    },
    "salles.tarifs": {
        "titre": "La grille des tarifs de salles",
        "resume": "Le prix de chaque salle, à l'heure, à la demi-journée, à la journée, à la semaine, au mois ou à l'année, selon qui la demande.",
        "etapes": [
            "Choisissez la salle et la catégorie de preneurs.",
            "Remplissez seulement les durées que vous proposez.",
            "Indiquez la date à partir de laquelle le tarif s'applique : les réservations déjà faites gardent leur prix.",
        ],
        "astuce": "Une case vide veut dire « pas de tarif », pas « gratuit ». Quand plusieurs durées conviennent, l'application retient la moins chère pour la personne.",
    },
    "salles.prestations": {
        "titre": "Les prestations et les majorations",
        "resume": "Ce qui s'ajoute au prix de la salle : les services en plus (ménage, sono) et les suppléments du soir, du week-end ou des jours fériés.",
        "etapes": [
            "Créez une prestation avec son prix, au forfait, par heure ou par jour.",
            "Reliez-la à un matériel partagé si elle en utilise un : le matériel sera réservé en même temps.",
            "Créez une majoration en choisissant quand elle s'applique, puis un pourcentage ou un montant, pas les deux.",
        ],
    },

    # ---------------------- Activités : ateliers et séances -------------
    "activite.atelier_new": {
        "titre": "Créer un atelier",
        "resume": "Un atelier est une activité qui se répète : cours de français, permanence numérique, sortie familles. On le crée une fois, puis on lui ajoute des séances.",
        "etapes": [
            "Donnez-lui un nom que tout le monde reconnaît et choisissez son secteur : c'est lui qui portera les chiffres dans les bilans.",
            "Choisissez son fonctionnement : collectif (des séances en groupe) ou individuel mensuel (des rendez-vous relevés mois par mois).",
            "Indiquez le type de public, la durée habituelle et le nombre de places.",
            "Choisissez la salle où il a lieu d'habitude : ses séances l'occuperont automatiquement.",
        ],
        "astuce": "Un atelier intersecteur est visible par toute l'équipe, mais il compte toujours dans un secteur précis : vérifiez que c'est le bon.",
    },
    "activite.atelier_edit": {
        "titre": "Modifier un atelier",
        "resume": "Les réglages d'un atelier : nom, secteur, places, salle, modèle de feuille d'émargement et motifs de venue.",
        "etapes": [
            "Corrigez ce qui a changé, puis enregistrez : les présences déjà saisies restent en place.",
            "Dans la liste des motifs, séparez chaque motif par un point-virgule.",
            "L'atelier s'arrête ? Décochez « Actif » : il est archivé, son historique et ses chiffres sont conservés.",
        ],
        "astuce": "Si cet atelier remplace un ancien, reliez-les par la continuité statistique : vos comparaisons d'une année sur l'autre resteront justes.",
    },
    "activite.emargement_model_new": {
        "titre": "Créer un modèle d'émargement",
        "resume": "Ajouter un modèle de feuille d'émargement, qui sera ensuite proposé dans les réglages des ateliers.",
        "etapes": [
            "Donnez-lui un nom clair : c'est ce que verra l'équipe.",
            "Choisissez la présentation de la feuille et, si besoin, le secteur auquel la réserver.",
            "Le numéro d'ordre décide de sa place dans la liste.",
        ],
    },
    "activite.emargement_model_edit": {
        "titre": "Modifier un modèle d'émargement",
        "resume": "Changer le nom, la place dans la liste ou le secteur d'un modèle de feuille d'émargement.",
        "etapes": [
            "Corrigez puis enregistrez.",
            "Pour ne plus le proposer, décochez « Actif » plutôt que de le supprimer.",
        ],
    },
    "activite.session_new": {
        "titre": "Créer une séance",
        "resume": "Ajouter une date à un atelier. C'est sur cette séance que vous ferez ensuite l'appel.",
        "etapes": [
            "Vérifiez la date, les heures et la salle.",
            "Choisissez les modules pédagogiques travaillés. Si l'atelier sert plusieurs projets, choisir le projet raccourcit la liste des modules.",
            "Cochez « événementielle » pour une fête, une sortie ou un temps fort : la CAF les compte à part dans SENACS.",
            "Notez le matériel utilisé si vous suivez la consommation d'énergie.",
        ],
        "astuce": "Le même atelier chaque mardi jusqu'en juin ? Utilisez plutôt la création de séances en série.",
    },
    "activite.session_bulk_new": {
        "titre": "Créer des séances en série",
        "resume": "Créer d'un coup toutes les séances d'un trimestre ou d'une année.",
        "etapes": [
            "Indiquez la première et la dernière date.",
            "Cochez le ou les jours de la semaine.",
            "Réglez les heures, la salle et le nombre de places.",
            "Laissez cochée la case qui évite de recréer une séance déjà existante.",
        ],
        "astuce": "Laissez cochées les cases « jours fériés » et « vacances scolaires » : ces dates sont sautées. Les vacances se saisissent une fois par an, dans « Nom et logo ».",
    },
    "activite.session_edit_schedule": {
        "titre": "Corriger la date d'une séance",
        "resume": "Changer la date, l'heure, le nombre de places, la salle ou le secteur d'une séance sans perdre les présences.",
        "etapes": [
            "Corrigez ce qui doit l'être.",
            "Écrivez la raison du changement : elle est obligatoire et reste dans l'historique de la séance.",
            "Enregistrez : le planning des salles suit.",
        ],
        "astuce": "Changer le secteur déplace aussi les chiffres de la séance vers le bilan de ce secteur.",
    },
    "activite.session_skills": {
        "titre": "Les compétences d'une séance",
        "resume": "Dire ce qui a été travaillé pendant la séance, pour pouvoir ensuite évaluer les participants dessus.",
        "etapes": [
            "Regardez d'abord les compétences déjà apportées par les modules rattachés : inutile de les cocher à nouveau.",
            "Ajoutez une par une celles que vous avez travaillées en plus.",
            "Passez ensuite à l'évaluation du groupe.",
        ],
        "astuce": "Trois compétences vraiment travaillées valent mieux que quinze ajoutées pour faire bien.",
    },
    "activite.inscriptions_atelier": {
        "titre": "Les inscrits d'un atelier",
        "resume": "Qui est inscrit à cet atelier pour toute sa durée, et qui attend une place.",
        "etapes": [
            "Cherchez une personne par son nom et inscrivez-la.",
            "Quand l'atelier est complet, la personne suivante passe en liste d'attente. Si une place se libère, la première en attente est inscrite automatiquement : pensez à la prévenir.",
            "Pour réserver une place à une date précise seulement, ouvrez la séance concernée.",
        ],
        "astuce": "Être inscrit ne veut pas dire être venu : seule la présence pointée compte dans vos bilans.",
    },
    "activite.inscriptions_session": {
        "titre": "Les inscrits d'une séance",
        "resume": "Qui a réservé pour cette date précise, en plus des inscrits réguliers de l'atelier.",
        "etapes": [
            "Cherchez une personne et inscrivez-la à cette séance.",
            "Si c'est complet, elle passe en liste d'attente, et monte automatiquement quand une place se libère.",
            "Le jour venu, pointez directement les présents depuis cette liste.",
        ],
    },
    "activite.saisie_grille_imprimer": {
        "titre": "La feuille du mois à imprimer",
        "resume": "Une feuille de présence en papier pour tout le mois, à remplir au stylo puis à recopier dans la grille.",
        "etapes": [
            "Vérifiez le mois et l'atelier en haut de la feuille : ils viennent de la grille d'où vous l'avez ouverte.",
            "Imprimez, puis cochez les présents à chaque séance. Les lignes vides servent aux nouveaux venus, les colonnes vides aux séances imprévues.",
            "À la fin, recopiez tout en une fois dans « La saisie en grille ».",
        ],
        "astuce": "C'est votre roue de secours les jours où internet ou la tablette font la tête. Attention : la feuille porte des noms, ne la laissez pas traîner.",
    },
    "activite.participant_edit": {
        "titre": "Corriger une fiche participant",
        "resume": "Corriger rapidement l'identité et les coordonnées d'une personne depuis l'espace Activités.",
        "etapes": [
            "Corrigez ce qui a changé, puis enregistrez.",
            "Renseignez la date de naissance, le genre, la ville et le quartier : ce sont eux qui alimentent vos bilans.",
            "Si une personne demande à disparaître de vos fichiers, cliquez sur « Anonymiser » dans la liste des participants : son nom s'efface, vos statistiques restent justes.",
        ],
        "astuce": "Une personne inscrite deux fois ? Ne supprimez pas l'une des deux fiches : fusionnez-les, vous garderez toutes ses présences.",
    },

    # ---------------------- Inscriptions et participants ----------------
    "inscriptions_annuelles.a_regulariser": {
        "titre": "Les personnes venues sans bulletin",
        "resume": "Les personnes qui participent aux activités cette année sans bulletin d'inscription.",
        "etapes": [
            "La liste commence par celles qui viennent le plus souvent : ce sont les premières à régulariser.",
            "Ouvrez un bulletin pour une personne, ou cochez-en plusieurs pour les créer d'un coup. Un enfant déjà inscrit avec sa famille n'apparaît pas ici.",
            "Complétez ensuite chaque bulletin avec la personne.",
        ],
        "astuce": "La création groupée n'invente ni règlement ni adhésion : elle prépare le bulletin, l'argent se saisit quand il arrive vraiment.",
    },
    "inscriptions_annuelles.a_verifier_liste": {
        "titre": "Les inscriptions à vérifier",
        "resume": "D'anciens défauts de l'application ont pu laisser des erreurs dans les inscriptions. Elles sont listées ici, jamais corrigées toutes seules.",
        "etapes": [
            "« Inscrites deux fois » : gardez la bonne inscription, le plus souvent celle de la famille, et annulez l'autre. Vérifiez ensuite le montant dû sur celle que vous gardez.",
            "« Un membre n'est pas facturé » : ouvrez l'inscription en modification et enregistrez. Sa fiche et sa participation se créent.",
            "« Déjà venues, sans aucune venue » : pointez la personne si elle est vraiment venue. Sinon, cliquez sur « Remettre en attente ».",
        ],
        "astuce": "Le lien vers cette liste n'apparaît que s'il y a quelque chose à vérifier. Quand il disparaît, c'est terminé.",
    },
    "inscriptions_annuelles.modifier": {
        "titre": "Modifier un bulletin d'inscription",
        "resume": "Compléter ou corriger un bulletin déjà saisi : foyer, activités souhaitées, bénévolat.",
        "etapes": [
            "Corrigez les informations de la famille.",
            "Ajoutez les membres du foyer qui manquent : leur fiche et leur participation se créent dès que vous enregistrez, et le reste à payer augmente. Une personne déjà rattachée ne se retire pas d'ici : passez par sa fiche.",
            "Cochez les ateliers souhaités et, le cas échéant, l'envie de donner un coup de main.",
        ],
        "astuce": "Une inscription individuelle qui devient familiale garde une seule adhésion : ce qui est déjà payé reste payé, seul l'écart s'ajoute. Les règlements se suivent depuis l'inscription en détail.",
    },
    "participants.cotisation_recu": {
        "titre": "Le reçu d'un règlement",
        "resume": "Le reçu à remettre à une personne qui vient de régler son adhésion ou sa participation.",
        "etapes": [
            "Vérifiez le nom et le montant.",
            "Imprimez-le, signez-le et remettez-le.",
        ],
        "astuce": "Ce n'est pas un reçu fiscal : il prouve seulement le paiement. Pour un don, passez par « Les dons et reçus fiscaux ».",
    },
    "participants.export_csat": {
        "titre": "L'export pour le portail CSAT",
        "resume": "Préparer le fichier des participants à importer dans le portail CSAT : les personnes venues aux séances choisies, chacune une seule fois.",
        "etapes": [
            "Choisissez une période et, si besoin, les ateliers concernés, puis affichez les séances. Sans atelier choisi, ils sont tous pris.",
            "Gardez cochées les séances à prendre en compte (500 au maximum).",
            "Téléchargez le fichier : les personnes qu'il contient sont notées « envoyées » et ne repartiront plus, pour ne pas créer de doublons dans CSAT.",
            "La première fois, marquez les personnes déjà saisies dans CSAT : là-bas, page Participants, « Exporter CSV » ; ici, « Marquer les personnes déjà dans CSAT ».",
            "L'import a échoué dans CSAT ? Décochez « Seulement les personnes jamais envoyées » et téléchargez de nouveau.",
        ],
        "astuce": "Le fichier contient des noms et des dates de naissance : importez-le dans le portail, puis supprimez-le de votre ordinateur.",
    },

    # ---------------------- Insertion et français -----------------------
    "insertion.participant_detail": {
        "titre": "La fiche insertion d'une personne",
        "resume": "Le suivi du français et de l'insertion d'une personne : son parcours, ses niveaux et ses diplômes.",
        "etapes": [
            "Le parcours est le cadre : quel dispositif, qui l'a orientée, de quand à quand.",
            "Le positionnement est le niveau constaté à une date : faites-en un à l'entrée et un à la sortie pour montrer les progrès.",
            "La certification est l'examen passé (DELF, TCF…) et son résultat.",
        ],
        "astuce": "Ces informations sont sensibles : ne notez que ce qui sert vraiment à l'accompagnement.",
    },
    "insertion.participant_edit": {
        "titre": "Modifier le profil insertion",
        "resume": "Le pays d'origine, le contrat d'intégration (CIR), et la liste de tout ce qui a été saisi pour la personne : parcours, niveaux, examens.",
        "etapes": [
            "Remplissez ce que la personne vous a dit, avec son accord.",
            "Laissez vide ce que vous ignorez : un blanc vaut mieux qu'une supposition.",
            "Plus bas, modifiez ou supprimez une ligne saisie par erreur dans ses parcours, ses niveaux ou ses examens.",
        ],
    },
    "insertion.parcours_new": {
        "titre": "Ouvrir un parcours d'insertion",
        "resume": "Enregistrer l'entrée d'une personne dans un dispositif d'apprentissage du français ou d'insertion.",
        "etapes": [
            "Choisissez le dispositif et l'organisme qui l'a orientée.",
            "Indiquez la date d'entrée. Laissez la date de sortie vide tant que le parcours continue.",
            "Notez la date de fin du titre de séjour si elle est utile au suivi.",
        ],
        "astuce": "Le dispositif ou l'organisme n'est pas dans la liste ? Ajoutez-le dans « Les référentiels Insertion ».",
    },
    "insertion.parcours_edit": {
        "titre": "Modifier un parcours d'insertion",
        "resume": "Mettre à jour un parcours : dates, dispositif, titre de séjour, ou sortie de la personne.",
        "etapes": [
            "Quand la personne s'en va, renseignez la date de sortie au lieu de supprimer le parcours.",
            "La date de sortie ne peut pas précéder la date d'entrée.",
        ],
    },
    "insertion.positionnement_new": {
        "titre": "Noter un niveau de français",
        "resume": "Enregistrer le niveau constaté à une date donnée.",
        "etapes": [
            "Choisissez le niveau et la date du test ou de l'entretien.",
            "Précisez le moment : entrée, intermédiaire, sortie, ou externe si l'évaluation a été faite ailleurs.",
        ],
        "astuce": "Un seul positionnement ne montre rien. C'est l'écart entre l'entrée et la sortie qui raconte le progrès.",
    },
    "insertion.positionnement_edit": {
        "titre": "Corriger un niveau de français",
        "resume": "Corriger une erreur de saisie dans un positionnement.",
        "etapes": [
            "Corrigez le niveau, la date ou le moment.",
            "La personne a progressé ? Ne modifiez pas l'ancien niveau : ajoutez-en un nouveau.",
        ],
    },
    "insertion.certification_new": {
        "titre": "Enregistrer un examen de français",
        "resume": "Noter un diplôme ou un test passé par la personne, et son résultat.",
        "etapes": [
            "Choisissez l'examen, le niveau visé et la date.",
            "Indiquez le résultat : obtenu, non obtenu, absent ou en attente.",
        ],
        "astuce": "Saisissez l'examen dès l'inscription, « en attente » : vous n'aurez plus qu'à mettre le résultat.",
    },
    "insertion.certification_edit": {
        "titre": "Modifier un examen de français",
        "resume": "Compléter le résultat d'un examen ou corriger une erreur.",
        "etapes": [
            "Mettez à jour le résultat quand il tombe.",
            "Vérifiez la date et le niveau, puis enregistrez.",
        ],
    },
    "insertion.referentiel_list": {
        "titre": "Une liste de choix Insertion",
        "resume": "Les réponses proposées dans un menu déroulant du module Insertion : dispositifs, prescripteurs, diplômes…",
        "etapes": [
            "Ajoutez ce qui manque, corrigez un intitulé, changez l'ordre.",
            "Désactivez ce qui ne sert plus : cela disparaît des menus, pas des anciennes fiches.",
        ],
    },
    "insertion.referentiel_new": {
        "titre": "Ajouter un choix à la liste",
        "resume": "Ajouter une réponse possible dans un menu déroulant du module Insertion.",
        "etapes": [
            "Écrivez l'intitulé tel qu'il doit apparaître. Le code est facultatif.",
            "Le numéro d'ordre décide de sa place : les plus petits en premier.",
        ],
        "astuce": "Vérifiez que le choix n'existe pas déjà sous un autre nom : deux écritures pour la même chose faussent les bilans.",
    },
    "insertion.referentiel_edit": {
        "titre": "Modifier un choix de la liste",
        "resume": "Renommer, déplacer ou désactiver une réponse d'un menu déroulant du module Insertion.",
        "etapes": [
            "Le nouvel intitulé s'affiche partout, y compris sur les fiches déjà remplies.",
            "Décochez « active » pour ne plus le proposer.",
        ],
    },

    # ---------------------- Pédagogie et questionnaires -----------------
    "pedagogie.portail_competences": {
        "titre": "Relier les exercices en ligne aux compétences",
        "resume": "Dire à l'application quelle compétence valide chaque exercice du portail, pour que les réussites alimentent le suivi des personnes.",
        "etapes": [
            "Choisissez un exercice du portail, puis la compétence qu'il fait travailler.",
            "Fixez le score à atteindre, en pourcentage, puis ajoutez : une seule tentative au-dessus suffit pour que l'exercice soit réussi.",
            "Cliquez sur « Synchroniser maintenant » pour aller chercher les derniers résultats.",
        ],
        "astuce": "Vos propres évaluations ont le dernier mot : la synchronisation ne les écrase jamais.",
    },
    "pedagogie.referentiels_edit": {
        "titre": "Modifier un référentiel de compétences",
        "resume": "Le contenu d'un référentiel : la liste des compétences que vous évaluez, avec leur code et leur intitulé.",
        "etapes": [
            "Ajoutez les compétences une par une, avec un code court et une phrase simple.",
            "Vous en avez beaucoup ? Importez un fichier CSV avec deux colonnes : le code et le nom.",
        ],
        "astuce": "Écrivez « Envoyer un mail avec une pièce jointe » plutôt que « Maîtriser la messagerie » : on saura vraiment si c'est acquis.",
    },
    "questionnaires.edit": {
        "titre": "Modifier un questionnaire",
        "resume": "Composer un questionnaire : ses questions, à qui il s'adresse et où il est proposé.",
        "etapes": [
            "Réglez son type et les secteurs, ateliers ou projets concernés.",
            "Ajoutez les questions une par une. Pour une question à choix, écrivez une réponse possible par ligne.",
            "« Obligatoire » sur Oui : l'enregistrement attend une réponse, ou « Ne souhaite pas répondre ».",
            "Vérifiez qu'il est « actif », sinon il ne sera proposé à personne.",
        ],
        "astuce": "Dès la première réponse, les questions ne changent plus : pour les modifier, faites une copie du questionnaire. Et au-delà de cinq questions, les gens répondent n'importe quoi pour en finir.",
    },
    "questionnaires.respond": {
        "titre": "Remplir un questionnaire avec une personne",
        "resume": "Saisir les réponses d'une personne à un questionnaire, à la suite d'une séance.",
        "etapes": [
            "Choisissez le questionnaire et la personne, puis cliquez sur « Charger ». Seules les personnes pointées à cette séance sont proposées.",
            "Remplissez les réponses avec elle, puis enregistrez. S'il manque une réponse obligatoire, la question est signalée et rien de ce que vous avez saisi n'est perdu.",
        ],
        "astuce": "Lisez les questions telles qu'elles sont écrites, sans suggérer la réponse. Sinon, c'est votre avis qui finit dans le bilan.",
    },
    "questionnaires.statistiques": {
        "titre": "Les résultats d'un questionnaire",
        "resume": "Le dépouillement : combien de réponses, ce que les gens ont dit et, si le projet a un questionnaire « avant » et un « après », ce qui a changé.",
        "etapes": [
            "Regardez d'abord le nombre de réponses et le taux : sur six réponses, on raconte, on ne fait pas de pourcentages.",
            "Lisez ensuite question par question.",
            "Le taux compare les avis aux personnes réellement venues, sans les excusés. Une question sautée ne compte pas comme une réponse.",
            "Un envoi sans aucune réponse n'est pas compté : l'écran indique combien ont été laissés de côté.",
            "Exportez vers Excel ou imprimez pour votre bilan.",
        ],
        "astuce": "L'avant / après ne compte que les personnes qui ont répondu les deux fois à la même question en donnant leur nom. Les avis anonymes comptent dans les autres résultats, pas dans celui-là.",
    },

    # ---------------------- Partenaires, quartiers, transitions ---------
    "partenaires.edit": {
        "titre": "La fiche d'un partenaire",
        "resume": "Coordonnées d'un partenaire, ce qu'il sait faire pour vos habitants et l'historique de ses interventions chez vous.",
        "etapes": [
            "Mettez à jour les coordonnées et les secteurs avec lesquels il travaille.",
            "Cochez ses compétences d'orientation : c'est ce qui permet à l'application de le proposer quand une personne cherche de l'aide.",
            "Précisez comment on y accède : accueil libre, rendez-vous, permanence…",
            "Après chaque venue, ajoutez une ligne dans l'historique des interventions.",
        ],
        "astuce": "Un partenaire sans compétence cochée n'est jamais proposé dans les orientations.",
    },
    "partenaires.import_partenaires": {
        "titre": "Importer des partenaires",
        "resume": "Ajouter ou mettre à jour beaucoup de partenaires d'un coup, à partir d'un tableau.",
        "etapes": [
            "Téléchargez le modèle et remplissez-le dans Excel ou LibreOffice. Seul le nom est obligatoire.",
            "Pour plusieurs valeurs dans une case, séparez-les par une barre verticale : Numérique|Familles.",
            "Enregistrez au format CSV, puis importez le fichier.",
            "Ensuite, ouvrez la carte des partenaires et lancez « Géocoder les adresses » pour les placer.",
        ],
        "astuce": "Le rapprochement se fait par le nom : un partenaire déjà présent est mis à jour, pas créé en double. Écrivez donc son nom exactement comme dans l'annuaire.",
    },
    "quartiers.edit": {
        "titre": "Modifier un quartier",
        "resume": "Le nom d'un quartier, sa ville, le quartier prioritaire (QPV) dont il fait partie et sa place sur la carte.",
        "etapes": [
            "Gardez le nom que les habitants utilisent vraiment.",
            "S'il est dans un quartier prioritaire, écrivez le nom du QPV : la case QPV se coche toute seule.",
            "Cliquez sur la carte pour le placer.",
        ],
        "astuce": "Plusieurs quartiers peuvent partager le même QPV : chacun garde ses chiffres, et le total du QPV se fait tout seul dans les bilans.",
    },
    "quartiers.villes": {
        "titre": "Nettoyer les noms de villes",
        "resume": "Une même commune écrite de trois façons compte pour trois communes. Cette page les réunit.",
        "etapes": [
            "Commencez par les groupes proposés en haut : choisissez l'écriture à garder et fusionnez.",
            "Plus bas, corrigez une par une les écritures restantes avec « Remplacer par ».",
            "Un nom coupé n'est jamais corrigé tout seul : deux communes voisines peuvent commencer pareil, c'est à vous de trancher.",
        ],
        "astuce": "C'est souvent la réponse à « la liste des quartiers est vide » : la ville de la fiche ne s'écrit pas comme celle des quartiers.",
    },
    "transitions.dashboard": {
        "titre": "Le suivi des transitions",
        "resume": "Ce que le centre fait pour la transition écologique et sociale : ateliers, défis des habitants, kilos et kilomètres économisés.",
        "etapes": [
            "Étiquetez d'abord les ateliers concernés : leurs présences alimentent cette page toutes seules.",
            "Ajoutez un défi en cherchant la personne qui s'engage, puis marquez-le « Réalisé » ou « Abandonné ».",
            "Notez vos mesures chiffrées (km évités, kilos détournés de la benne) : elles s'additionnent.",
            "Téléchargez le bilan annuel au format Excel.",
        ],
        "astuce": "Les kWh, le CO₂ et vos mesures sont des estimations : présentez-les comme telles, un financeur préfère un ordre de grandeur honnête.",
    },
    "transitions.ateliers": {
        "titre": "Étiqueter les ateliers de transition",
        "resume": "Dire quels ateliers comptent dans le suivi des transitions, et sur quel thème.",
        "etapes": [
            "Cherchez un atelier par son nom.",
            "Cochez le ou les thèmes qu'il touche et, si vous le souhaitez, les objectifs sectoriels auxquels il contribue.",
            "Enregistrez : ses séances et ses présences rejoignent le tableau de bord.",
        ],
        "astuce": "Une erreur ? Décochez tous les thèmes : l'atelier sort du suivi, ses présences ne bougent pas.",
    },

    # ---------------------- Projets : objectifs, actions et fiches ------
    "projets.objectifs_referentiel": {
        "titre": "Les objectifs d'un secteur",
        "resume": "La liste des objectifs de votre secteur. Les actions s'y rattachent ensuite, et les fiches les reprennent automatiquement.",
        "etapes": [
            "Ajoutez un objectif avec un code court (OS1) et une phrase claire. L'axe est facultatif.",
            "Le numéro d'ordre décide de sa place dans la liste.",
            "Un objectif abandonné ? Décochez « actif » plutôt que de le supprimer.",
        ],
        "astuce": "Reprenez les mots exacts de votre projet social : le jour du bilan, vous n'aurez rien à traduire.",
    },
    "projets.objectifs_synthese": {
        "titre": "La consolidation des objectifs",
        "resume": "Pour chaque objectif du secteur : les actions qui y contribuent, et ce qu'elles ont donné en séances, présences et participants.",
        "etapes": [
            "Choisissez le secteur et l'année. C'est l'année précédente qui s'affiche d'abord.",
            "Un objectif sans action rattachée est un trou à combler, ou un objectif à revoir.",
            "Ouvrez une action pour compléter sa contribution.",
        ],
        "astuce": "Une personne qui participe à trois actions n'est comptée qu'une fois dans les participants uniques : c'est normal que les lignes ne s'additionnent pas.",
    },
    "projets.projet_synthese": {
        "titre": "La fiche de travail d'un projet",
        "resume": "Tout le projet sur une page : public touché, financement, actions, indicateurs et journal de bord.",
        "etapes": [
            "Choisissez l'année à lire.",
            "Regardez la partie « Complétude » : elle liste ce qui manque avant de partager la fiche. Rien n'est bloquant.",
            "Créez une fiche pour chaque action menée dans le projet.",
            "Notez les réussites et les galères dans le journal de bord, au fil de l'eau.",
        ],
        "astuce": "Deux lignes de journal par mois, et votre bilan s'écrit presque tout seul en décembre.",
    },
    "projets.projet_fiche_document": {
        "titre": "La fiche projet à partager",
        "resume": "La version propre du projet, prête à imprimer ou à enregistrer en PDF pour un partenaire ou un financeur.",
        "etapes": [
            "Choisissez l'exercice, puis relisez.",
            "Une information manque ? Corrigez-la dans la fiche de travail, puis revenez ici.",
            "Cliquez sur « Imprimer / PDF ».",
        ],
    },
    "projets.projet_action_detail": {
        "titre": "La fiche de travail d'une action",
        "resume": "Décrire une action du projet et voir ses résultats, calculés à partir des ateliers qui lui sont rattachés.",
        "etapes": [
            "Remplissez le contenu : objectifs, public visé, partenaires, bilan.",
            "Cochez les ateliers qui font partie de l'action : ce sont leurs présences qui donnent les chiffres.",
            "Vérifiez les dates de début et de fin : seules les séances de cette période sont comptées.",
        ],
        "astuce": "Des chiffres à zéro ? Aucun atelier n'est coché, ou les dates de l'action ne couvrent pas les séances.",
    },
    "projets.projet_action_fiche_document": {
        "titre": "La fiche action à partager",
        "resume": "La version propre d'une action, prête à imprimer ou à enregistrer en PDF.",
        "etapes": [
            "Choisissez l'exercice et relisez.",
            "Pour corriger un texte, retournez dans la fiche de travail.",
            "Cliquez sur « Imprimer / PDF ».",
        ],
    },
    "projets.projet_action_fiche_editer": {
        "titre": "Rédiger la fiche action au format imposé",
        "resume": "Rédiger la fiche action avec toutes les rubriques attendues, puis la récupérer dans un document Word.",
        "etapes": [
            "Remplissez les rubriques une par une. Selon la rubrique, écrivez une idée par ligne, ou séparez les colonnes par une barre verticale.",
            "Cochez les objectifs sectoriels auxquels l'action contribue et expliquez comment.",
            "Enregistrez, puis cliquez sur « Générer la fiche (Word) ».",
        ],
        "astuce": "Ne recopiez pas les chiffres : le nombre de séances et de participants s'ajoute tout seul dans le document.",
    },
    "projets.projet_indicateurs": {
        "titre": "Les indicateurs d'un projet",
        "resume": "Les chiffres et les étapes qui diront si le projet a réussi.",
        "etapes": [
            "Un « nombre manuel » se saisit à la main, une « coche » se valide, une « statistique connectée » se calcule toute seule à partir des présences.",
            "Donnez un objectif à chaque indicateur : sans lui, impossible de dire s'il est atteint.",
            "Pour aller vite, ajoutez un pack d'indicateurs tout prêts.",
            "Traitez les alertes affichées en haut de la page.",
        ],
        "astuce": "Cinq indicateurs suivis valent mieux que vingt oubliés. Préférez ceux qui se calculent tout seuls.",
    },
    "projets.projet_jalons": {
        "titre": "L'échéancier d'un projet",
        "resume": "Les grandes dates du projet : dépôt du dossier, comités de pilotage, bilan.",
        "etapes": [
            "Ajoutez chaque étape avec sa date.",
            "Marquez-la comme faite le moment venu. Une étape dépassée s'affiche en retard.",
            "Vous vous êtes trompé ? Une étape faite peut être rouverte.",
        ],
    },

    # ---------------------- Projets : argent ----------------------------
    "projets.projet_finance": {
        "titre": "Le dossier financier d'un projet",
        "resume": "L'argent du projet au même endroit : ce qui est prévu, ce qui est financé, ce qui est dépensé.",
        "etapes": [
            "Choisissez l'exercice, puis lisez la vue d'ensemble et ses alertes.",
            "Dans « Budget prévu », ajoutez ce que le projet va coûter.",
            "Dans « Financements », créez une subvention ou rattachez-en une qui existe déjà.",
            "Dans « Dépenses & réalisé », ajoutez une dépense. Elle va en entier sur la ligne choisie ; pour la partager entre plusieurs financeurs, ouvrez-la ensuite avec « Ouvrir / répartir ».",
        ],
        "astuce": "Impossible d'ajouter une dépense ? Il faut d'abord une subvention rattachée au projet, avec au moins une ligne de charge.",
    },
    "projets.projet_budget_synthese": {
        "titre": "La synthèse du budget d'un projet",
        "resume": "En un coup d'œil : combien coûte le projet, combien est financé, combien il manque.",
        "etapes": [
            "Comparez les charges prévues et les produits accordés.",
            "Regardez le reste à financer : c'est ce qu'il faut encore trouver.",
            "Lisez les alertes en bas de page.",
        ],
        "astuce": "« Demandé » n'est pas « accordé », et « accordé » n'est pas « reçu ». Ne dépensez jamais un montant demandé.",
    },
    "projets.projet_budget_charges": {
        "titre": "Les charges d'un projet",
        "resume": "Tout ce que le projet va coûter, ligne par ligne.",
        "etapes": [
            "Ajoutez une charge : un intitulé clair, un compte (60, 61, 64…) et un montant prévu.",
            "« Directe » : la dépense n'existe que pour ce projet. « Indirecte » : une part des frais du centre.",
            "Complétez le montant réalisé quand vous le connaissez.",
            "Les lignes en alerte manquent de financement, ou coûtent plus que prévu.",
        ],
    },
    "projets.projet_budget_charge_edit": {
        "titre": "Modifier une charge du projet",
        "resume": "Corriger une dépense prévue du projet : intitulé, compte, montant prévu ou montant réel.",
        "etapes": [
            "Corrigez puis enregistrez.",
            "Si vous baissez le montant prévu, vérifiez ensuite la répartition entre financeurs.",
        ],
    },
    "projets.projet_budget_produits": {
        "titre": "Les financeurs d'un projet",
        "resume": "Qui finance le projet, et où en est chaque demande : demandé, accordé, reçu.",
        "etapes": [
            "Ajoutez chaque financeur, y compris votre autofinancement.",
            "Mettez à jour les montants à chaque courrier reçu, sans effacer le montant demandé.",
            "Surveillez les financeurs accordés mais pas encore versés, et ceux qu'il reste à répartir.",
        ],
    },
    "projets.projet_budget_produit_edit": {
        "titre": "Modifier un financeur du projet",
        "resume": "Mettre à jour une demande de financement : montants, statut et référence du dossier.",
        "etapes": [
            "Saisissez la réponse du financeur dans « Accordé », puis le versement dans « Reçu ».",
            "Notez la référence du dossier : c'est elle qu'on vous demandera au téléphone.",
        ],
    },
    "projets.projet_budget_ventilation": {
        "titre": "La répartition du budget d'un projet",
        "resume": "Dire quel financeur paie quelle dépense. Les dépenses sont en lignes, les financeurs en colonnes.",
        "etapes": [
            "Commencez par les lignes où il reste le plus à financer.",
            "Écrivez dans chaque case la part payée par le financeur. Une case vide ou à 0 enlève la répartition.",
            "Enregistrez. L'application refuse si vous dépassez le montant d'une charge ou celui d'un financeur, et vous dit où.",
        ],
        "astuce": "Vérifiez ce que chaque financeur accepte de payer : beaucoup refusent les salaires ou l'investissement.",
    },

    # ---------------------- Budgets, subventions et achats --------------
    "previsionnel.detail": {
        "titre": "Un budget prévisionnel en détail",
        "resume": "Le budget prévu pour l'année : charges, produits, répartition par projet, et comparaison avec ce qui s'est vraiment passé.",
        "etapes": [
            "Ajoutez les lignes dans « Charges » et « Produits » : partez d'une ligne type ou écrivez la vôtre.",
            "Rattachez une ligne à un projet, ou laissez-la « transversale ».",
            "Consultez « Prévu vs réalisé » en cours d'année pour voir les écarts.",
            "Dans « Appels à projet », cochez les lignes à présenter à un financeur pour préparer une demande.",
        ],
        "astuce": "« Reconduire » recopie le budget sur une autre année : pratique en novembre. Un budget archivé ne se modifie plus : repassez-le en brouillon pour le rouvrir.",
    },
    "previsionnel.appel_detail": {
        "titre": "Une demande de financement en détail",
        "resume": "Le budget présenté à un financeur, puis sa réponse. C'est ici qu'une demande devient une vraie subvention.",
        "etapes": [
            "Ajustez les lignes et les montants présentés. Ce qui est déjà demandé ailleurs est déduit du reste disponible.",
            "À la réponse du financeur, saisissez le statut, le montant accordé et le montant reçu.",
            "Créez l'enveloppe réelle : c'est sur elle que vous imputerez ensuite les dépenses.",
        ],
        "astuce": "Retirer une ligne de la demande ne la supprime pas du budget prévisionnel.",
    },
    "bilans.bilans_financeurs": {
        "titre": "La synthèse par financeur",
        "resume": "Toutes les subventions de l'année dans un tableau : accordé, dépensé, reste et ce qu'il faut encore répartir.",
        "etapes": [
            "Choisissez l'exercice.",
            "Repérez les subventions peu dépensées : une somme non utilisée peut être réclamée.",
            "Ouvrez une subvention pour agir.",
        ],
    },
    "main.subventions_par_financeur": {
        "titre": "Les subventions par financeur",
        "resume": "Vos dossiers regroupés par organisme : combien vous demandez, obtenez et recevez de chacun.",
        "etapes": [
            "Choisissez l'exercice.",
            "Comparez l'attribué et le reçu, et relancez les versements en retard.",
            "Exportez vers Excel pour votre réunion.",
        ],
        "astuce": "Le même financeur apparaît deux fois ? Son nom est écrit de deux façons dans les dossiers : harmonisez-le.",
    },
    "main.subvention_bilan": {
        "titre": "Le bilan chiffré d'une subvention",
        "resume": "Demandé, attribué, reçu, dépensé, et le détail ligne par ligne.",
        "etapes": [
            "Vérifiez que la somme reçue correspond à l'attribuée.",
            "Regardez le reste de chaque ligne avant d'engager une nouvelle dépense.",
            "Exportez le tableau si votre comptable en a besoin.",
        ],
    },
    "main.subvention_justificatif": {
        "titre": "Le justificatif d'activité d'une subvention",
        "resume": "La preuve de ce que la subvention a permis : séances, heures, participants, publics et coût par personne.",
        "etapes": [
            "Rattachez d'abord les ateliers financés, depuis le pilotage de la subvention.",
            "Donnez à chacun sa part de la subvention : le total ne doit pas dépasser 100 %.",
            "Reprenez la phrase toute prête, exportez vers Excel ou imprimez.",
        ],
        "astuce": "Tout vient de l'émargement : un appel oublié, c'est une séance qui n'existe pas aux yeux du financeur.",
    },
    "main.subvention_feuille_temps": {
        "titre": "La feuille de temps d'une subvention",
        "resume": "Les heures réellement passées sur un financement : séances, réunions et préparation. À imprimer, signer et joindre au dossier.",
        "etapes": [
            "Choisissez la période.",
            "Indiquez, si le financeur l'accepte, un temps de préparation par séance.",
            "Vérifiez que vos réunions apparaissent : dans « Mon agenda », rattachez-les au projet avec « Compte sur le projet ».",
            "Imprimez, puis faites signer.",
        ],
        "astuce": "Ce document engage la structure : ne gardez que du temps réellement passé, et évitez de compter les mêmes heures pour deux financeurs.",
    },
    "main.subvention_historique": {
        "titre": "L'historique d'une subvention",
        "resume": "Qui a modifié quoi dans ce dossier, et quand.",
        "etapes": [
            "Lisez la liste pour comprendre d'où vient un changement de montant ou de statut.",
            "Pour corriger, retournez au pilotage de la subvention : l'historique, lui, ne se modifie pas.",
        ],
    },
    "inventaire_materiel.edit_item": {
        "titre": "La fiche d'un matériel",
        "resume": "Tout sur un matériel : ce que c'est, où il est, dans quel état et ce qu'il vaut.",
        "etapes": [
            "Mettez à jour l'état : OK, à réparer, HS ou donné.",
            "Choisissez l'emplacement dans la liste des salles et armoires. Le champ « Localisation » ne sert plus qu'aux précisions.",
            "Notez le numéro de série : l'assurance le demandera en cas de vol.",
        ],
        "astuce": "Un matériel jeté ou donné ? Changez son état plutôt que de le supprimer : la suppression est définitive.",
    },

    # ---------------------- Caisse, participations et dons --------------
    "main.repartition_participation": {
        "titre": "La répartition des participations",
        "resume": "Partager l'argent des participations entre les secteurs, selon les venues réelles de chaque personne.",
        "etapes": [
            "Choisissez l'année scolaire. L'adhésion n'entre pas dans le partage : seule la participation est répartie.",
            "Lisez le tableau par secteur, puis le détail par personne si un chiffre vous étonne.",
            "Les montants bougent tant que l'année n'est pas finie. Pour un chiffre définitif, faites un « arrêté » à une date : il ne changera plus.",
            "Pour une année civile, calculez sur une période libre.",
        ],
        "astuce": "N'engagez jamais un budget sur la répartition vivante : appuyez-vous sur un arrêté.",
    },
    "main.caisse_bordereau": {
        "titre": "Le bordereau de dépôt en banque",
        "resume": "La feuille qui accompagne les espèces et les chèques déposés à la banque.",
        "etapes": [
            "Recomptez, et vérifiez que le total correspond.",
            "Imprimez, signez, et faites tamponner par la banque.",
            "Classez l'exemplaire tamponné : c'est votre preuve de dépôt.",
            "Une erreur ? « Annuler ce dépôt », en bas de page, demande une raison. Les chèques attendent alors de nouveau la banque, et vous préparez un nouveau dépôt.",
        ],
        "astuce": "N'annulez pas un dépôt que la banque a bien reçu. Si un seul chèque revient impayé, c'est ce paiement-là qui se corrige, sur la fiche de la personne.",
    },
    "main.caisse_a_qualifier": {
        "titre": "Les sommes anciennes à qualifier",
        "resume": "Des règlements venus d'une ancienne version, dont on ne connaît pas le mode de paiement. À vous de le préciser, une bonne fois.",
        "etapes": [
            "Retrouvez la trace de la somme : reçu, cahier de caisse, relevé de banque.",
            "Choisissez le mode de paiement. Si elle a été payée en plusieurs fois, découpez-la en deux ou trois parts.",
            "« Entre dans la caisse » : cet argent n'a encore jamais été compté. « Déjà compté » : un comptage de caisse l'avait déjà pris en compte.",
        ],
        "astuce": "Dans le doute, ne tranchez pas au hasard : une erreur ici se retrouve en écart au prochain comptage. Demandez à la personne qui tenait la caisse.",
    },
    "main.caisse_rapprochement_bulletins": {
        "titre": "Rapprocher les anciens bulletins",
        "resume": "Vérifier que l'argent noté autrefois sur les bulletins d'inscription est bien compté une fois, et une seule.",
        "etapes": [
            "Pour chaque bulletin, comparez la somme notée avec les règlements affichés en face.",
            "« Déjà reporté » : la somme figure déjà dans les règlements. Rien n'est ajouté.",
            "« Somme distincte » : l'argent a été reçu mais n'apparaît nulle part. Indiquez ce qui manque.",
            "Écrivez à chaque fois sur quoi vous vous appuyez : la note est obligatoire.",
        ],
        "astuce": "Ce travail ne se fait qu'une fois, après la mise à jour de la caisse. L'idéal : à deux, avec le cahier de caisse ouvert.",
    },
    "main.anomalies_montants": {
        "titre": "Les montants impossibles à corriger",
        "resume": "Une ancienne version acceptait des montants qui n'étaient pas des nombres. Cette page les liste pour les remplacer.",
        "etapes": [
            "Pour chaque ligne, retrouvez la vraie somme. Écrivez 0 si aucun argent n'a existé.",
            "Indiquez le motif, puis corrigez.",
        ],
        "astuce": "La page est vide ? Tant mieux, il n'y a rien à faire. Ces montants sont déjà écartés de vos calculs.",
    },
    "main.don_recu": {
        "titre": "Le reçu fiscal d'un don",
        "resume": "Le reçu officiel à remettre au donateur pour sa déclaration d'impôts.",
        "etapes": [
            "Vérifiez le nom, l'adresse, le montant et la date du don.",
            "Imprimez ou enregistrez en PDF, puis faites signer la personne habilitée.",
            "Gardez-en une copie.",
        ],
        "astuce": "Seule une structure reconnue d'intérêt général peut délivrer ces reçus. En cas de doute, posez la question à votre direction avant le premier.",
    },

    # ---------------------- Agenda, installation sur appareil -----------
    "main.mon_agenda_calendrier": {
        "titre": "Mon calendrier",
        "resume": "Vos séances, réunions et temps de préparation, au mois ou à la semaine.",
        "etapes": [
            "Passez d'un mois à l'autre avec les flèches, ou choisissez la vue semaine.",
            "Cliquez sur « + » dans une journée pour ajouter une réunion ou un temps de préparation. Il peut se répéter plusieurs semaines.",
            "Choisissez une salle si besoin : elle est aussitôt occupée sur le planning.",
            "Rattachez le créneau à un projet financé : il comptera dans sa feuille de temps.",
        ],
        "astuce": "Si votre agenda Google est branché, il reçoit exactement ce que vous voyez ici. Évitez donc d'écrire le nom d'une personne dans le titre d'un rendez-vous.",
    },
    "pwa.installer": {
        "titre": "Installer l'application sur un appareil",
        "resume": "Mettre une icône de l'application sur votre téléphone, votre tablette ou votre ordinateur. Rien à télécharger dans un magasin d'applications.",
        "etapes": [
            "Suivez les instructions correspondant à votre appareil.",
            "Pour un autre appareil, scannez le QR code avec son appareil photo, en étant connecté au wifi du centre.",
            "Ouvrez l'application avec la nouvelle icône.",
        ],
        "astuce": "L'application ne marche que sur le réseau du centre : une fois dehors, elle reste hors ligne, et c'est voulu. Sur un appareil partagé, déconnectez-vous après usage.",
    },
    "main.publication_programme": {
        "titre": "Publier le programme en ligne",
        "resume": "Envoyer le programme des activités sur votre site internet. Aucun nom de participant n'est envoyé.",
        "etapes": [
            "La toute première fois, la personne qui gère votre serveur doit renseigner l'accès à votre hébergement : la page indique lesquels.",
            "Cliquez sur « Publier maintenant » après chaque changement de programme.",
            "Ouvrez la page publique pour vérifier le résultat.",
        ],
        "astuce": "Pas d'accès configuré ? Téléchargez le fichier et déposez-le vous-même sur votre site.",
    },

    # ---------------------- Administration ------------------------------
    "admin.edit_user": {
        "titre": "Modifier un compte",
        "resume": "Le nom, le rôle et le secteur d'une personne de l'équipe. C'est aussi ici qu'on lui donne un nouveau mot de passe.",
        "etapes": [
            "Le rôle décide de ce que la personne a le droit de faire, le secteur de ce qu'elle voit.",
            "Laissez le mot de passe vide pour garder l'ancien. Un nouveau doit faire au moins 12 caractères.",
            "L'adresse e-mail sert à se connecter et ne se modifie pas ici.",
        ],
        "astuce": "Quelqu'un quitte l'équipe ? Désactivez son compte dans la liste au lieu de partager ou de recycler son mot de passe.",
    },
    "admin.modules": {
        "titre": "Les outils du centre",
        "resume": "Choisir les grandes parties de l'application dont votre équipe a besoin. Le reste disparaît des menus.",
        "etapes": [
            "Partez d'un profil tout prêt, puis cochez ou décochez.",
            "Enregistrez : les menus et les accès changent pour toute l'équipe.",
        ],
        "astuce": "Désactiver un outil n'efface rien : réactivez-le et tout est encore là. « Accueil et présences » reste toujours actif.",
    },
    "admin.notifications": {
        "titre": "Les notifications par e-mail",
        "resume": "Recevoir par e-mail un récapitulatif de ce qui demande votre attention : échéances, impayés, sauvegarde en retard…",
        "etapes": [
            "Cochez les alertes utiles et indiquez qui les reçoit, en séparant les adresses par une virgule.",
            "Réglez la fréquence et, si c'est proposé, le seuil. Enregistrez.",
            "Cliquez sur « Envoyer un aperçu maintenant » pour vérifier que les messages partent.",
        ],
        "astuce": "Rien n'arrive ? L'envoi de mails se règle dans « Identité de la structure ». Et s'il n'y a rien à signaler, aucun message ne part.",
    },
    "admin.import_skills": {
        "titre": "Importer un référentiel de compétences",
        "resume": "Charger d'un coup une liste officielle de compétences (compétences numériques, par exemple) depuis un fichier CSV.",
        "etapes": [
            "Préparez un fichier avec les colonnes indiquées sur la page, en vous aidant de l'exemple.",
            "Donnez un code et un nom au référentiel.",
            "Choisissez le fichier, puis importez.",
        ],
        "astuce": "Pour une dizaine de compétences, il est plus rapide de les saisir à la main dans « Les référentiels de compétences ».",
    },
    "admin.historical_import": {
        "titre": "Reprendre d'anciennes présences",
        "resume": "Récupérer des années de présences tenues dans un gros classeur Excel. Première étape : l'analyse, qui n'enregistre rien.",
        "etapes": [
            "Faites une sauvegarde avant de commencer.",
            "Choisissez votre classeur (.xlsx), et l'année si elle n'est pas écrite dedans.",
            "Cliquez sur « Analyser sans enregistrer » : vous verrez ce que l'application a compris avant de décider quoi que ce soit.",
        ],
        "astuce": "Votre analyse est gardée 7 jours et n'est visible que de vous : inutile de tout trancher en une fois.",
    },
    "admin.historical_preview": {
        "titre": "Vérifier la reprise des présences",
        "resume": "Relire ce que l'application a compris de votre classeur et trancher les cas douteux, avant d'enregistrer.",
        "etapes": [
            "Commencez par « Proposer un triage » : l'application règle les cas évidents et vous laisse les autres.",
            "Pour chaque personne douteuse, dites si c'est une fiche existante ou une nouvelle personne.",
            "Donnez un secteur à chaque activité et vérifiez les dates des séances.",
            "Enregistrez vos décisions avant de changer de page. Quand plus rien ne bloque, importez le lot en bas.",
        ],
        "astuce": "« Ne rien importer » abandonne aussi les présences de la ligne. Si la personne existe déjà, choisissez « C'est la fiche existante ».",
    },
    "main.controle_registres": {
        "titre": "Les registres de l'installation",
        "resume": "Deux carnets tenus à part : les numéros de reçus et de factures déjà donnés, et les personnes dont les données ont été effacées. Ils évitent qu'une sauvegarde restaurée fasse revenir l'un ou l'autre.",
        "etapes": [
            "Tout va bien ? Il n'y a rien à faire ici.",
            "« Émission suspendue » : relevez le plus grand numéro sur vos derniers reçus, factures et avoirs, puis saisissez-le pour repartir.",
            "Changement d'ordinateur : exportez les registres ici, restaurez votre sauvegarde sur le nouveau poste, puis importez-les là-bas.",
        ],
        "astuce": "En cas de doute sur un numéro, regardez les papiers, pas votre mémoire : deux reçus fiscaux avec le même numéro posent un vrai problème.",
    },
}

# Deux adresses historiques ouvrent exactement la même page qu'une autre :
# elles partagent sa fiche, pour n'avoir qu'un texte à tenir à jour.
AIDE_PAGES["main.setup_start"] = AIDE_PAGES["main.controle"]
AIDE_PAGES["inventaire.facture_new_alias"] = AIDE_PAGES["inventaire.facture_new"]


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
            ("Vos premiers pas", [
                "À la première connexion, l'accueil vous guide. Une personne qui arrive voit quelques gestes : régler son confort de lecture, voir ses ateliers, faire son premier appel.",
                "Dans un centre tout neuf, la direction voit les étapes pour le mettre en route : présenter le centre, ouvrir un accès à l'équipe, créer un atelier, ajouter une personne, faire l'appel. Chacune se coche quand c'est fait.",
                "« Ranger ce guide, je connais déjà », en bas, rend l'accueil habituel. La direction retrouve le sien en bas des réglages, sous « Guide de démarrage ».",
            ]),
            ("Comprendre l'écran", [
                "Le menu, à gauche, montre les pages de votre métier. « Aujourd'hui » est votre point de départ : vos séances du jour et ce qui reste à finir. Au téléphone, le menu est en bas de l'écran.",
                "« Chercher », en haut du menu, retrouve une personne, un atelier ou une page : tapez deux ou trois lettres. Ctrl + K l'ouvre aussi.",
                "« Toutes les pages », en bas du menu, liste tout ce que votre compte peut ouvrir, rangé par thème.",
                "« Confort de lecture » règle les couleurs (claires, douces, sombres, contraste fort), la taille du texte et une écriture aérée. Ces réglages restent sur l'appareil. Le menu expert, plus complet, se trouve dans ses options avancées.",
                "« Aide », en bas du menu, ouvre cette notice à tout moment. Sur la plupart des pages, l'encadré « À quoi sert cette page ? » explique le contexte.",
            ]),
            ("Si votre écran a le menu en haut", [
                "C'est l'ancienne interface : les comptes ouverts avant la nouvelle l'ont gardée. Mêmes données, mêmes droits, mêmes chiffres : seule la présentation change.",
                "Le menu du haut est organisé en espaces (Publics, Activités, Bilans, Ressources). Le bouton Simple/Expert change la densité de l'information : commencez en Simple.",
                "Sur l'accueil, « Passer à la nouvelle interface » change votre écran, pour vous seulement. « Ancienne interface », en bas du menu de gauche, vous ramène ici.",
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
        "id": "mineurs",
        "icone": "🧒",
        "titre": "Accueillir les moins de 18 ans",
        "intro": "Qui prévenir, qui vient chercher l'enfant, et ce que ses parents acceptent. Ces écrans sont dans la nouvelle interface.",
        "sections": [
            ("Le dossier", [
                "La fiche d'un enfant montre en grand la personne à appeler d'abord. Dessous : les autres personnes à prévenir, celles qui peuvent venir le chercher, et l'accord de ses parents.",
                "Un dossier complet, c'est trois choses : au moins une personne à prévenir avec son téléphone, comment l'enfant repart, et l'accord signé de ses parents. Les questions de santé restent facultatives.",
                "Il manque quelque chose ? L'enfant vient quand même. L'appel et la page « Les moins de 18 ans » le rappellent.",
                "L'application se fie à la date de naissance. Sans elle, une personne est traitée comme un adulte : pensez à la demander.",
            ]),
            ("Pendant l'appel", [
                "À côté de chaque enfant s'affiche « On vient le chercher » ou « Rentre seul ». Si personne ne l'a précisé, c'est toujours « On vient le chercher ».",
                "« Prévenir » ouvre les numéros de ses proches, même si l'enfant est suivi par un autre secteur : c'est vous qui êtes avec lui.",
                "Pour une sortie, la feuille au stylo « avec les téléphones » porte les numéros des parents, les consignes, et dit qui n'a pas l'accord pour sortir à pied. Gardez-la sur vous et détruisez-la au retour.",
            ]),
            ("La santé", [
                "On écrit la consigne à suivre, jamais la maladie ni la religion : « pas d'arachide », « sans porc ». L'ordonnance, la fiche sanitaire et le protocole de soins (PAI) restent sur papier : l'application retient seulement où ils sont rangés.",
                "Il faut l'accord exprès des parents. Sans la case cochée, la consigne ne s'enregistre pas.",
                "Elle est lue par l'accueil, la direction et les personnes qui animent les ateliers de l'enfant. La comptabilité ne la voit pas. Elle s'efface toute seule après le 31 août.",
            ]),
            ("L'accord des parents", [
                "Il se signe au doigt sur la tablette, ou sur un papier que l'application imprime prérempli. Il vaut jusqu'au 31 août, puis se redemande. Dès le mois de mai, il peut se signer pour l'année suivante.",
                "Pour les photos et les vidéos, les deux parents doivent être d'accord, sauf si un seul exerce l'autorité parentale. Sinon, l'appel affiche « Pas de photo ».",
                "Un parent peut changer d'avis : ouvrez le dossier et choisissez « Ses parents retirent leur accord ».",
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
                "Le statut d'attente tombe TOUT SEUL dès que la personne est pointée présente une première fois, quelle que soit la manière d'émarger. Une absence excusée, une séance annulée ou à venir ne comptent pas.",
                "Vous vous êtes trompé de personne en pointant ? Corrigez la présence : si elle n'est finalement jamais venue, son inscription repasse en attente.",
            ]),
            ("La famille", [
                "Une inscription familiale déclare les autres membres du foyer : une ligne par personne, autant qu'il en faut. Le nom se reprend de l'inscription s'il est laissé vide, et le lien de filiation reste facultatif.",
                "À la création de la fiche participant, chaque membre reçoit la sienne et tout le monde est regroupé dans une même famille — exactement la famille que vous composeriez à la main depuis une fiche.",
                "Un enfant déjà connu de l'application (mêmes nom, prénom et date de naissance) rejoint sa fiche au lieu d'être créé une seconde fois.",
                "Un membre ajouté plus tard, par « Modifier », reçoit sa fiche et sa participation dès l'enregistrement.",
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
                "Sur la tablette, la personne avance d'un écran à l'autre : son atelier, son nom, ce qui l'amène (si l'atelier a des motifs), sa signature. « Je viens pour la première fois » crée sa fiche ; seuls le nom et le prénom sont obligatoires, le reste peut se passer.",
                "Après la signature, l'écran revient seul à « Quel est votre nom ? » au bout de 20 secondes : le prénom ne reste pas affiché. Le bouton « Personne suivante » le fait tout de suite.",
                "Si quelqu'un choisit son nom puis s'en va sans signer, la tablette demande « Êtes-vous toujours là ? », puis efface tout au bout de deux minutes sans geste. Un avis commencé puis abandonné s'efface de la même façon. Une signature qui attend le retour du réseau n'est pas effacée.",
                "« Mieux lire » agrandit le texte, change les couleurs ou la forme des lettres. Ces réglages s'effacent pour la personne suivante. « Écouter » lit l'écran à voix haute, sans jamais dire un nom ; il apparaît seulement si une voix française est installée sur la tablette.",
                "Si le réseau se coupe, la signature est gardée à l'écran et « Valider » revient avec le réseau. Ne fermez pas la page en attendant.",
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
        "id": "salles",
        "icone": "🏢",
        "titre": "Les salles : planning, prêt et location",
        "intro": "Savoir qui est où, trouver une salle libre, et prêter ou louer vos locaux sans rien oublier.",
        "sections": [
            ("S'y retrouver", [
                "Tout est dans le menu Ressources : « Planning des salles », « Qui est libre ? », « Mises à disposition », « Impayés et cautions », « Bilan d'occupation » et « Salles et espaces ». Dans la nouvelle interface, ouvrez « Toutes les pages », rubrique « Salles et matériel ».",
                "Selon votre compte, vous verrez tout ou partie de ces pages. Le planning se consulte largement ; les tarifs se modifient avec un droit à part, donné au départ à la direction et à la finance.",
                "Deux mots à ne pas confondre. « Occuper une salle » sert à vos propres besoins : réunion, animation, travaux. Une « mise à disposition » concerne quelqu'un d'extérieur, gratuitement ou contre paiement : elle a un dossier, un contrat et une assurance à vérifier.",
            ]),
            ("Décrire vos lieux, une seule fois", [
                "« Salles et espaces » est le plan de vos bâtiments. Commencez par « Nouveau site » : un site, c'est un bâtiment. Le bouton « Installer un plan type de centre social » ajoute ensuite une trentaine d'espaces à renommer ou à supprimer.",
                "Rangez les espaces les uns dans les autres. Une grande salle qui se coupe en deux contient deux demi-salles : quand l'une est prise, l'application sait que la grande ne l'est plus en entier.",
                "Sur chaque salle, quelques cases décident de tout : « Occupable » la fait apparaître au planning, « Mobilisable par un tiers » permet de la prêter ou de la louer, « Point de stockage » permet d'y ranger du matériel de l'inventaire.",
                "Indiquez deux chiffres de capacité : l'effectif confortable, et le maximum fixé par la commission de sécurité. Le second bloque une location trop nombreuse.",
                "« Horaires » enregistre les heures d'ouverture du bâtiment. Elles préviennent quand une date tombe en dehors, sans rien interdire, et servent à calculer le taux d'occupation.",
            ]),
            ("Le planning au quotidien", [
                "Les ateliers occupent leur salle tout seuls : choisissez la « Salle de référence » dans les paramètres de l'atelier, chaque séance créée ensuite la bloque. Pour une sortie, changez la salle sur la séance concernée.",
                "Pour une réunion ou des travaux, passez par « Occuper une salle », ou par le « + » d'une case vide du planning de la semaine. Pour une fermeture d'été, choisissez la nature « Indisponible ».",
                "Lisez toujours le message après l'enregistrement. Si la salle était déjà prise, l'occupation est enregistrée quand même et l'application vous donne les dates en double : à vous d'en parler avec les personnes concernées.",
                "Une date saisie à la main se libère d'un clic sur le planning. Une date qui vient d'un atelier se corrige dans la séance : la salle suit.",
                "Quelqu'un appelle pour une salle ? « Qui est libre ? » répond en quelques secondes, d'après la date, l'heure et le nombre de personnes.",
            ]),
            ("Avant la toute première location", [
                "Quatre réglages, à faire dans cet ordre et une seule fois.",
                "1. Sur la fiche du bâtiment, indiquez ce que votre convention d'occupation permet. Si elle interdit de prêter les locaux à d'autres, l'application refusera de confirmer une location. Si vous ne savez pas, demandez au propriétaire avant de promettre quoi que ce soit.",
                "2. Sur chaque salle concernée, cochez « Mobilisable par un tiers ». Sans cette case, elle n'est pas proposée.",
                "3. Créez les catégories de preneurs : association du quartier, entreprise, particulier… Le « preneur » est la personne ou la structure qui utilise la salle. C'est sa catégorie qui décide du prix.",
                "4. Remplissez la grille tarifaire : un prix par salle, par durée et par catégorie, avec une date d'effet. Une case vide veut dire « pas de tarif », pas « gratuit » : la durée n'est simplement pas proposée au calcul. Si toute la grille est vide, le prix restera à zéro.",
                "En option : les prestations (ménage, sono) et les majorations (soir, week-end, jour férié). Une prestation reliée à un matériel partagé réserve ce matériel en même temps que la salle.",
            ]),
            ("Prêter ou louer une salle, de A à Z", [
                "Étape 1, la fiche du preneur. « Mises à disposition » → « Preneurs », cherchez d'abord s'il existe déjà. Sinon créez-le : nom, contact, catégorie, et la date de fin de son assurance responsabilité civile. Pas encore d'attestation ? Vous pouvez réserver quand même : l'application vous rappelle de la demander, au plus tard le jour de la remise des clés. Si votre centre la veut avant de confirmer, une case le permet dans « Nom et logo » (Administration).",
                "Étape 2, la demande. « Mises à disposition » → « Nouvelle » : le preneur, la salle, un intitulé, les dates et les heures. Pour une occupation régulière, donnez la première et la dernière date et cochez le ou les jours : « tous les mardis de septembre à juin » tient en une seule demande. Cochez « Ne pas retenir les jours fériés » si besoin.",
                "Étape 3, l'option. La case « Poser une option » est cochée d'avance : laissez-la tant que tout n'est pas réglé. La salle est retenue. Décochée, elle confirme la réservation tout de suite, sauf si un point rouge s'y oppose : la demande reste alors en option. Mettez une date limite : passé ce jour, elle se libère quand un collègue ouvre la page « Mises à disposition ». Sans date limite, elle ne se libérera jamais seule.",
                "Étape 4, les vérifications. Après l'enregistrement, le dossier s'ouvre avec « Points à vérifier avant de s'engager ». Un point rouge (salle déjà prise, trop de monde, gratuité sans motif…) bloque la confirmation et le contrat ; un simple avertissement, comme l'assurance à recevoir, ne bloque rien. Contrôlez aussi « Le prix, ligne par ligne ».",
                "Étape 5, le contrat. « Éditer le contrat / la convention » télécharge le document à signer : une convention si c'est gratuit, un contrat si c'est payant. Au retour du papier, notez la date de signature dans « États des lieux et signature ».",
                "Étape 6, la confirmation. Tout en bas, « Changer l'état » → « Confirmée ». La date limite de l'option disparaît : la salle est réservée pour de bon.",
                "Étape 7, l'argent. L'acompte que vous demandez s'écrit dans « Suivi ». L'argent que vous recevez, acompte ou solde, s'enregistre dans « Règlements reçus » : il entre alors dans la caisse et fait baisser le reste à payer. « Émettre la facture » lui donne un numéro définitif : ne cliquez que lorsque le prix est sûr.",
                "Étape 8, le jour J. Imprimez l'état des lieux d'entrée, notez sa date, la remise des clés et la caution « Encaissée ». La caution n'est pas une recette : elle se note dans « Suivi », jamais dans « Règlements reçus ».",
                "Étape 9, après. Faites l'état des lieux de sortie, notez les dégradations s'il y en a, le retour des clés, puis la date dans « Caution restituée le ». Passez enfin le dossier à « Terminée ».",
            ]),
            ("Gratuit, rabais, annulation, erreur", [
                "C'est gratuit ? Cochez « Mise à disposition gratuite » et écrivez pourquoi : sans motif, la confirmation est refusée et il faut refaire la demande. Pour une catégorie « Gratuit par principe », l'application s'en charge seule et note un motif automatique ; remplacez-le par le vrai motif dès la demande, il sera plus parlant en cas de contrôle.",
                "Le prix ne convient pas ? « Prix imposé » le remplace, à condition d'écrire le motif, qui s'imprime avec le prix. Une fois la facture émise, le montant ne change plus.",
                "Les dates, la salle ou le preneur ont changé ? Le dossier ne permet pas de les corriger : annulez-le et refaites une demande.",
                "La personne renonce ? Passez le dossier à « Annulée » : toutes les dates se libèrent et la trace reste. S'il y avait une facture, un avoir (le document qui l'annule) est émis tout seul. Ce dossier ne pourra plus être réactivé : si la location reprend, faites une nouvelle demande.",
                "Une erreur dans un règlement ? « Corriger » demande un motif et passe une écriture inverse. Rien ne s'efface : c'est ce qui garde la caisse juste.",
                "« Supprimer » est réservé aux demandes saisies par erreur. C'est refusé dès qu'il y a un règlement ou une facture.",
            ]),
            ("Suivre l'argent et faire le bilan", [
                "« Impayés et cautions » se regarde une fois par semaine. D'abord les occupations passées qui ne sont pas entièrement réglées, puis les cautions que vous devez rendre. Une location à venir n'y figure pas encore.",
                "« Bilan d'occupation » calcule les heures occupées, le taux d'occupation et la valeur de ce que vous prêtez gratuitement. L'année scolaire en cours est proposée d'office, et une phrase est prête à recopier dans votre rapport.",
                "Prêter une salle, c'est soutenir une association. Enregistrez même les prêts gratuits : leur valeur est calculée d'après votre grille et se défend devant un financeur.",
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
                "Le module pédagogique part d'une séance réelle : on choisit les quelques savoir-faire travaillés ce jour-là, puis on note où en est chaque participant (découvre, avec de l'aide, sait le faire, peut l'expliquer).",
                "Pas besoin de tout remplir : deux ou trois compétences par séance suffisent pour suivre une progression dans le temps.",
            ]),
            ("Référentiels, modules et objectifs", [
                "Les référentiels sont des bibliothèques de compétences (numérique, FLE…). Vous pouvez en importer par fichier CSV.",
                "Un module regroupe des compétences qui vont ensemble, pour les réutiliser. Les objectifs et le plan de projet relient ces compétences à vos projets.",
            ]),
            ("Le passeport et le pilotage", [
                "Pendant ou après la séance, « Évaluer le groupe » enregistre le niveau de chaque personne : découvre, avec de l'aide, sait le faire, ou peut l'expliquer. Les bilans comptent comme « acquis » les deux derniers.",
                "Chaque participant a un passeport de compétences qui garde la trace de son parcours, avec notes et pièces jointes.",
                "La feuille à remettre reprend le passeport en mots simples, sans les notes de l'équipe.",
                "Le bilan des acquis compare la première et la dernière évaluation de chaque personne, pour vos rapports. Le détail des preuves reste dans l'équipe.",
                "Le pilotage des objectifs (RA / PAG) agrège tout cela pour vos documents officiels : Rapport d'Activité et Projet d'Animation Globale.",
            ]),
        ],
    },
    {
        "id": "insertion",
        "icone": "🧭",
        "titre": "Le suivi insertion et le français",
        "intro": "Garder la trace d'un accompagnement : le dispositif, le niveau de français, les examens. Des informations sensibles, à noter avec mesure.",
        "sections": [
            ("À quoi ça sert, et qui le voit", [
                "Le module Insertion complète la fiche participant pour les personnes suivies dans un dispositif : cours de français, accompagnement vers l'emploi, orientation par un partenaire. Il sert à montrer un parcours : d'où la personne est partie, où elle en est.",
                "Menu Publics → « Insertion ». Dans la nouvelle interface : « Toutes les pages », rubrique « Personnes ». La liste montre seulement les personnes qui ont déjà un suivi. Le pays d'origine n'y apparaît que si vous avez le droit de voir les données sensibles.",
                "Ouvrir la fiche d'une personne demande un droit particulier, « Voir les données sensibles d'insertion ». Si la page répond « accès refusé », ce n'est pas une panne : demandez à la direction si votre travail le justifie.",
            ]),
            ("Commencer le suivi d'une personne", [
                "La personne n'est pas dans la liste Insertion ? C'est normal au début. Ouvrez sa fiche dans l'annuaire des participants, puis sa synthèse, et cliquez sur « Insertion ». Elle apparaîtra dans la liste dès la première information enregistrée.",
                "Commencez par « Ajouter un parcours ». Un parcours, c'est le cadre : quel dispositif, quel organisme l'a orientée (le prescripteur), et à quelle date elle est entrée. Laissez la date de sortie vide tant que le suivi continue.",
                "Tous les champs sont facultatifs. Pour le titre de séjour, ne notez le type et les dates que si votre accompagnement en a besoin : l'application ne vous préviendra pas de son expiration.",
                "« Mettre à jour la fiche » sert à noter le pays d'origine et le contrat d'intégration républicaine (CIR), et à corriger ou supprimer une ligne déjà saisie.",
            ]),
            ("Montrer les progrès en français", [
                "« Ajouter un positionnement » enregistre le niveau constaté à une date : A1, A2, B1… Précisez le moment : entrée, intermédiaire, sortie, ou externe si le test a été fait ailleurs.",
                "Il en faut au moins deux pour raconter quelque chose : un à l'entrée, un à la sortie. Si la personne progresse, ajoutez un nouveau positionnement ; ne modifiez pas l'ancien, vous effaceriez le point de départ.",
                "« Ajouter une certification » concerne un vrai examen : DELF, TCF… Vous pouvez le saisir « En attente » dès l'inscription, puis mettre « Obtenu », « Non obtenu » ou « Absent » le jour du résultat.",
            ]),
            ("Quand la personne s'en va", [
                "Ouvrez « Mettre à jour la fiche », modifiez le parcours, renseignez la date de sortie et décochez « Parcours actif ». Ne le supprimez pas : c'est la preuve de votre accompagnement.",
                "La personne revient l'année suivante ? Ajoutez un nouveau parcours. L'historique reste complet.",
            ]),
            ("Le lien avec les feuilles d'émargement", [
                "Le modèle de feuille « Collectif par dispositif (N&B) » regroupe les présents par dispositif. Il lit le parcours actif à la date de la séance : un parcours sans dispositif donne « Non renseigné » sur la feuille.",
            ]),
            ("Les listes de choix", [
                "Dispositifs, prescripteurs, types de titre de séjour, diplômes et niveaux sont des listes que votre centre tient à jour, dans « Gérer les listes et référentiels ». Il faut un droit particulier pour les modifier.",
                "Un choix ne sert plus ? Désactivez-le au lieu de le supprimer : il disparaît des menus mais reste sur les fiches déjà remplies.",
            ]),
            ("La bonne mesure", [
                "Avant de noter une information, posez-vous une question : est-ce que j'en ai besoin pour accompagner cette personne ? Si la réponse est non, laissez vide. Dites-lui ce que vous notez et pourquoi.",
                "La personne a le droit de demander ce que vous conservez sur elle. Son suivi insertion fait partie de l'export de ses données et de la purge RGPD.",
            ]),
        ],
    },
    {
        "id": "questionnaires",
        "icone": "🗳️",
        "titre": "Les questionnaires",
        "intro": "Demander l'avis des habitants, et montrer ce qui a changé pour eux.",
        "sections": [
            ("Questionnaire ou évaluation ?", [
                "Un questionnaire recueille ce que la personne pense ou ressent : c'est elle qui répond. Une évaluation, dans la partie Pédagogie, dit ce qu'elle sait faire : c'est l'équipe qui la remplit. Les deux se complètent, sans se remplacer.",
                "Menu Bilans → « Questionnaires d'impact ». Dans la nouvelle interface : « Toutes les pages », rubrique « Bilans et chiffres ».",
            ]),
            ("Créer un questionnaire", [
                "« Nouveau questionnaire » : donnez un nom que votre équipe reconnaîtra, puis enregistrez. Les questions s'ajoutent ensuite, une par une.",
                "Le type a son importance. « Satisfaction » pour un avis simple ; « Avant (état initial) » et « Après (état final) » si vous voulez mesurer un changement.",
                "Secteurs et ateliers décident où il sera proposé. Rien de choisi : il est proposé partout. « Actif » sur Non : il n'est proposé nulle part.",
                "Quatre sortes de questions : une échelle de 1 à 5, oui ou non, un choix multiple (écrivez une réponse possible par ligne) et un texte libre. Seules les échelles donnent une moyenne et permettent de comparer avant et après.",
                "Restez court : cinq questions, avec des mots de tous les jours. À une question « Obligatoire », il faut répondre, ou choisir « Ne souhaite pas répondre » : personne n'est forcé de se livrer. Ces refus sont comptés à part dans les résultats.",
                "Tant que personne n'a répondu, une question mal écrite se supprime et se recrée. Dès la première réponse, les questions ne changent plus : les réponses déjà données perdraient leur sens. Pour les changer, faites une copie du questionnaire.",
            ]),
            ("Faire répondre", [
                "Avec vous : dans la liste des séances de l'atelier, le bouton « Questionnaire » ouvre la saisie. Choisissez le questionnaire et la personne, cliquez sur « Charger », puis remplissez avec elle. Seules les personnes pointées à cette séance sont proposées : faites l'émargement d'abord.",
                "En autonomie : sur la tablette en mode kiosque, la page d'émargement propose « Donner mon avis ». La personne répond seule. Elle est anonyme, sauf si elle choisit son nom dans la liste.",
                "Au kiosque, une personne qui choisit son nom ne répond qu'une fois par questionnaire et par séance. Quand c'est vous qui saisissez, rien n'empêche d'enregistrer deux fois la même personne : organisez-vous avec vos collègues.",
                "Une réponse enregistrée ne se corrige pas : relisez avec la personne avant de valider.",
            ]),
            ("Anonyme ou avec un nom ?", [
                "Anonyme, on répond plus franchement : c'est idéal pour un avis sur l'accueil ou sur un atelier. Sans choisir de participant, la réponse est anonyme.",
                "Avec un nom, on peut suivre une personne entre le début et la fin : c'est nécessaire pour prouver un progrès. La réponse apparaît alors sur sa synthèse : dites-le-lui.",
            ]),
            ("Lire les résultats", [
                "« Dépouiller » affiche le nombre de réponses, le taux de réponse, puis chaque question. Le taux compare les réponses au nombre de personnes pointées aux séances où le questionnaire a servi.",
                "En dessous d'une dizaine de réponses, oubliez les pourcentages et racontez : « cinq personnes sur sept » est plus honnête que « 71 % ».",
                "« Excel » télécharge le tout, et « Imprimer / PDF » donne une version à joindre à un dossier. Relisez les réponses libres avant de les transmettre : on y trouve parfois un nom.",
            ]),
            ("Mesurer un avant et un après", [
                "Le plus simple : un seul questionnaire, du type « Avant et après (rempli deux fois) ». Les mêmes personnes y répondent au début, puis à la fin, un autre jour. Dans la nouvelle interface, partez du modèle « Avant et après ».",
                "Vous pouvez aussi garder deux questionnaires, l'un du type « Avant (état initial) », l'autre du type « Après (état final) », rattachés au même projet. Dans ce cas, dupliquez le premier : la copie garde les mêmes questions, mot pour mot, et l'application ne compare que les questions qui ont le même texte.",
                "Dans les deux cas, choisissez le nom de chaque personne. Un avis sans nom ne peut pas être rapproché d'un autre : il compte dans les réponses, pas dans la comparaison.",
                "Seules les notes de 1 à 5 sont comparées, chez les personnes qui ont répondu les deux fois. Le dépouillement et « Bilan des acquis » suivent la même règle : si peu de personnes ont répondu deux fois, dites-le à côté du chiffre.",
            ]),
        ],
    },
    {
        "id": "transitions",
        "icone": "🌱",
        "titre": "Les transitions écologiques et sociales",
        "intro": "Valoriser ce que vos ateliers font déjà pour la transition, sans ressaisir les présences.",
        "sections": [
            ("L'idée", [
                "Un atelier de réparation de vélos, une cuisine de saison, une sortie nature : vous agissez sans doute déjà pour la transition. Cette page rassemble ces actions et leurs chiffres, à partir de votre émargement habituel.",
                "Menu Bilans → « Transitions ». Dans la nouvelle interface : « Toutes les pages », rubrique « Bilans et chiffres ».",
            ]),
            ("Étape 1 : dire quels ateliers comptent", [
                "« Étiqueter les ateliers » : pour chaque atelier concerné, cochez une ou plusieurs thématiques (alimentation, mobilité, énergie, réemploi, nature, numérique responsable), puis enregistrez. Tout le reste en découle.",
                "Vous pouvez aussi cocher les objectifs sectoriels auxquels l'atelier contribue : un tableau croisé apparaît alors.",
                "L'étiquette vaut pour toutes les séances de l'atelier, y compris celles déjà passées. N'étiquetez que ce qui a un vrai rapport : un financeur préfère trois ateliers solides à quinze discutables.",
            ]),
            ("Étape 2 : lire le tableau", [
                "Séances, participations, habitants et heures viennent tout seuls de l'émargement. Seules les séances réellement tenues et les venues réelles comptent. Une séance sans horaires compte pour zéro heure.",
                "L'année est l'année civile, de janvier à décembre, et non l'année scolaire.",
                "Un atelier qui touche deux thématiques apparaît sur les deux lignes. N'additionnez donc pas les lignes : les totaux du haut, eux, comptent chaque atelier et chaque habitant une seule fois.",
                "Les kWh et le CO₂ sont des estimations, tirées du matériel déclaré en séance. S'il n'est pas renseigné, ils restent à zéro.",
            ]),
            ("Les défis des habitants", [
                "Un mois à vélo, une semaine sans plastique… Cherchez la personne qui s'engage, donnez un titre et une thématique au défi, puis cliquez sur « Engager ». Si elle appartient à une famille, « toute la famille » porte le défi au nom du foyer.",
                "À la fin, marquez-le « Réalisé » ou « Abandonné ». Relisez avant de cliquer : l'état ne se change plus ensuite sur cette page.",
                "Un défi compte dans l'année où il a été engagé, même s'il s'achève l'année suivante.",
            ]),
            ("Les mesures chiffrées", [
                "Pour ce que l'émargement ne dit pas : kilomètres évités, kilos détournés de la benne, repas végétariens servis. Choisissez l'atelier, nommez la mesure, donnez la valeur et l'unité.",
                "Écrivez toujours le même nom et la même unité : « km évités » et « kilomètres évités » feraient deux totaux séparés. Une erreur se supprime dans « Dernières saisies (corriger / supprimer) », puis se ressaisit.",
                "Ces chiffres sont indicatifs. Notez quelque part comment vous les avez obtenus : on vous le demandera.",
            ]),
            ("Le bilan annuel", [
                "« Bilan annuel (XLSX) » télécharge un classeur Excel avec la synthèse, le détail par thématique, les défis et les mesures. Il est fait pour être recopié dans le portail CSAT : l'application n'envoie rien à votre place.",
                "La feuille des défis contient le nom des personnes ou des familles engagées. Retirez-la avant de transmettre le fichier à l'extérieur.",
                "Les thématiques s'adaptent à votre projet, tout en bas de la page. Une thématique désactivée disparaît du tableau et du bilan, sans rien effacer : vous pouvez la réactiver.",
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
                "Sous Windows : double-cliquez sur l'installateur « Mon-Centre-Social-…-Setup-x64.exe » avec le compte administrateur du serveur, et suivez l'assistant. Il installe tout : la base de données, l'application, l'accès sécurisé des autres postes, le démarrage automatique et la sauvegarde quotidienne. Rien d'autre à télécharger.",
                "Choisissez « Nouvelle installation », ou « Reprendre une ancienne installation » pour retrouver vos données.",
                "Le guide pas à pas est le fichier docs/GUIDE-WINDOWS.md fourni avec l'application ; pour un serveur Linux, docs/GUIDE-LINUX.md.",
            ]),
            ("Mettre à jour", [
                "Faites d'abord une sauvegarde : « Administration » › « État de l'application » › « Gérer les sauvegardes » › « Sauvegarder maintenant ».",
                "Lancez ensuite le nouvel installateur sur le serveur, à un moment où personne ne saisit. Il remplace le programme, garde vos données et vos comptes, et met la base à jour tout seul. Sous Linux, suivez « Mettre à jour » dans docs/GUIDE-LINUX.md.",
            ]),
            ("Les sauvegardes", [
                "Une sauvegarde se fait toute seule chaque jour, serveur allumé. Réglez aussi une copie hors du serveur (disque externe, autre lieu) : sinon, un vol ou une panne emporte tout.",
                "Testez une restauration de temps en temps : une sauvegarde jamais testée n'est qu'une promesse.",
            ]),
            ("Quand quelque chose ne va pas", [
                "Une page d'erreur ? « Administration » › « État de l'application » › « Rapport SOS » prépare un rapport sans nom de personne, à envoyer à votre personne référente.",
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
        "geste": "Tapez son nom dans la recherche (Ctrl + K), ou ouvrez « Toutes les pages », en bas du menu de gauche. Si votre menu est en haut de l'écran : passez l'affichage en « Expert », en bas de page, pour voir tous les menus.",
        "page": "aide.notice",
    },
]
