"""Politique des formulaires de création et de réinitialisation.

Les mots de passe existants restent utilisables, notamment après une reprise.
Le wizard Windows applique la même longueur minimale.
"""
MIN_PASSWORD_LENGTH = 12
PASSWORD_REQUIREMENT = "Le mot de passe doit contenir au moins 12 caractères."

#: Des mots courts, sans accent ni majuscule : un mot de passe provisoire se lit
#: sur un papier et se tape une fois, parfois sur un téléphone.
MOTS = """abeille abricot agneau aile ananas ancre arbre argile armoire atelier aubergine avion bague balai balcon balle
banane banc baril bateau beurre biche bijou biscuit bison bocal bois bonnet bouchon bougie bouquet bouton branche brique
brioche brosse bulle cabane cactus cadre cahier canard canot carafe carotte carte casque castor cerise chaise chalet
chameau chapeau chat chemin cheval chocolat cidre cigale citron clairon cloche clou colline colombe comptoir coquille
corbeille cornet coton coussin crayon cuisine cygne dauphin domino dragon drapeau eau encre enveloppe escargot farine
faucon fenouil ferme feuille ficelle figue flamme fleur flocon fontaine forge four fraise framboise fromage fusain galet
gant gare gazelle glace gomme gourde grenier griffon grotte guitare hamac haricot herbe hibou horloge igloo image jardin
jonquille journal jupe kayak koala lac lampe lanterne laurier lavande lilas limace lionne livre loupe lune lustre lutin
machine maison mandarine manteau marbre marelle marmite marron melon menthe merle miel mimosa miroir montagne moulin
mousse mouton murmure navire neige noisette nougat nuage olive orange orchestre ourson outil page palmier panda panier
papier papillon parapluie pastille patate peigne peluche perle persil phare piano pigeon pinceau pivoine planche plume
poire pomme pont potiron poule prairie prune puzzle quille radis raisin rame renard reine rideau riz robot rocher rose
roue ruban ruche sable sabot sapin savon semelle sirop soleil sorbet souris statue sucre tambour tapis tasse tigre tilleul
timbre tomate tonneau tortue toupie train trombone tulipe tuile valise vanille vase verger violon voile wagon yaourt zebre""".split()


def mot_de_passe_provisoire() -> str:
    """« cerise-tambour-lilas-47 » : facile à recopier, tiré au hasard, valable jusqu'à la première connexion."""
    import secrets

    mots: list[str] = []
    while len(mots) < 3:
        mot = secrets.choice(MOTS)
        if mot not in mots:
            mots.append(mot)
    return "-".join(mots) + f"-{secrets.randbelow(90) + 10}"
