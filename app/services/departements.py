"""Le département du centre, déduit de son code postal.

La veille des financements, les jours fériés, la zone de vacances et le
générateur de budget supposaient un centre dans l'Oise. Tous n'ont besoin que
du département : le code postal, déjà demandé à l'installation, suffit.

Limite connue : quelques communes en bordure ont le code postal du département
voisin. Les effets restent sans gravité (des aides voisines dans la veille).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

#: Région -> {code: département}.
_REGIONS = {
    "Auvergne-Rhône-Alpes": {
        "01": "Ain", "03": "Allier", "07": "Ardèche", "15": "Cantal", "26": "Drôme", "38": "Isère", "42": "Loire",
        "43": "Haute-Loire", "63": "Puy-de-Dôme", "69": "Rhône", "73": "Savoie", "74": "Haute-Savoie"},
    "Bourgogne-Franche-Comté": {
        "21": "Côte-d'Or", "25": "Doubs", "39": "Jura", "58": "Nièvre", "70": "Haute-Saône", "71": "Saône-et-Loire",
        "89": "Yonne", "90": "Territoire de Belfort"},
    "Bretagne": {"22": "Côtes-d'Armor", "29": "Finistère", "35": "Ille-et-Vilaine", "56": "Morbihan"},
    "Centre-Val de Loire": {
        "18": "Cher", "28": "Eure-et-Loir", "36": "Indre", "37": "Indre-et-Loire", "41": "Loir-et-Cher", "45": "Loiret"},
    "Corse": {"2A": "Corse-du-Sud", "2B": "Haute-Corse"},
    "Grand Est": {
        "08": "Ardennes", "10": "Aube", "51": "Marne", "52": "Haute-Marne", "54": "Meurthe-et-Moselle", "55": "Meuse",
        "57": "Moselle", "67": "Bas-Rhin", "68": "Haut-Rhin", "88": "Vosges"},
    "Hauts-de-France": {"02": "Aisne", "59": "Nord", "60": "Oise", "62": "Pas-de-Calais", "80": "Somme"},
    "Île-de-France": {
        "75": "Paris", "77": "Seine-et-Marne", "78": "Yvelines", "91": "Essonne", "92": "Hauts-de-Seine",
        "93": "Seine-Saint-Denis", "94": "Val-de-Marne", "95": "Val-d'Oise"},
    "Normandie": {"14": "Calvados", "27": "Eure", "50": "Manche", "61": "Orne", "76": "Seine-Maritime"},
    "Nouvelle-Aquitaine": {
        "16": "Charente", "17": "Charente-Maritime", "19": "Corrèze", "23": "Creuse", "24": "Dordogne", "33": "Gironde",
        "40": "Landes", "47": "Lot-et-Garonne", "64": "Pyrénées-Atlantiques", "79": "Deux-Sèvres", "86": "Vienne",
        "87": "Haute-Vienne"},
    "Occitanie": {
        "09": "Ariège", "11": "Aude", "12": "Aveyron", "30": "Gard", "31": "Haute-Garonne", "32": "Gers", "34": "Hérault",
        "46": "Lot", "48": "Lozère", "65": "Hautes-Pyrénées", "66": "Pyrénées-Orientales", "81": "Tarn",
        "82": "Tarn-et-Garonne"},
    "Pays de la Loire": {"44": "Loire-Atlantique", "49": "Maine-et-Loire", "53": "Mayenne", "72": "Sarthe", "85": "Vendée"},
    "Provence-Alpes-Côte d'Azur": {
        "04": "Alpes-de-Haute-Provence", "05": "Hautes-Alpes", "06": "Alpes-Maritimes", "13": "Bouches-du-Rhône",
        "83": "Var", "84": "Vaucluse"},
    "Guadeloupe": {"971": "Guadeloupe"},
    "Martinique": {"972": "Martinique"},
    "Guyane": {"973": "Guyane"},
    "La Réunion": {"974": "La Réunion"},
    "Mayotte": {"976": "Mayotte"},
}

#: Les régions d'avant 2016 : financeurs et associations les nomment encore.
_ANCIENNES_REGIONS = {
    "Alsace": "67 68", "Aquitaine": "24 33 40 47 64", "Auvergne": "03 15 43 63", "Basse-Normandie": "14 50 61",
    "Bourgogne": "21 58 71 89", "Champagne-Ardenne": "08 10 51 52", "Franche-Comté": "25 39 70 90",
    "Haute-Normandie": "27 76", "Languedoc-Roussillon": "11 30 34 48 66", "Limousin": "19 23 87",
    "Lorraine": "54 55 57 88", "Midi-Pyrénées": "09 12 31 32 46 65 81 82", "Nord-Pas-de-Calais": "59 62",
    "Picardie": "02 60 80", "Poitou-Charentes": "16 17 79 86", "Rhône-Alpes": "01 07 26 38 42 69 73 74",
}

#: Zones de vacances : les académies des zones A et C ; le reste de la métropole
#: est en zone B, la Corse et l'outre-mer ont leur propre calendrier.
_ZONE_A = set("25 39 70 90 24 33 40 47 64 03 15 43 63 21 58 71 89 07 26 38 73 74 19 23 87 01 42 69 16 17 79 86".split())
_ZONE_C = set("77 93 94 11 30 34 48 66 75 09 12 31 32 46 65 81 82 78 91 92 95".split())
_ZONES_PROPRES = {"2A": "Corse", "2B": "Corse", "971": "Guadeloupe", "972": "Martinique", "973": "Guyane",
                  "974": "Réunion", "976": "Mayotte"}

REGIONS = tuple(_REGIONS)


@dataclass(frozen=True)
class Departement:
    code: str
    nom: str
    region: str

    @property
    def ancienne_region(self) -> str | None:
        return next((nom for nom, codes in _ANCIENNES_REGIONS.items() if self.code in codes.split()), None)

    @property
    def zone_vacances(self) -> str:
        if self.code in _ZONE_A:
            return "Zone A"
        if self.code in _ZONE_C:
            return "Zone C"
        return _ZONES_PROPRES.get(self.code, "Zone B")


DEPARTEMENTS = {code: Departement(code, nom, region) for region, liste in _REGIONS.items() for code, nom in liste.items()}


def du_code_postal(code_postal: str | None) -> Departement | None:
    """« 68000 » -> Haut-Rhin. None si le code est absent, mal écrit ou inconnu :
    l'application reste alors neutre plutôt que de supposer un département."""
    cp = re.sub(r"\s+", "", code_postal or "")
    if not re.fullmatch(r"\d{5}", cp) or cp in {"97133", "97150"}:  # Saint-Barthélemy, Saint-Martin
        return None
    if cp.startswith("20"):
        return DEPARTEMENTS["2A" if cp < "20200" else "2B"]
    return DEPARTEMENTS.get(cp[:3] if cp.startswith("97") else cp[:2])


def du_centre() -> Departement | None:
    """Le département réglé pour cette installation (None hors de l'application)."""
    from flask import has_app_context

    if not has_app_context():
        return None
    from app.services.territoire import territoire

    return territoire().departement
