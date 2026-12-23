// Champs d'argent et nombres : ce qui est illisible est signalé AVANT l'envoi.
//
// Pourquoi : « 12o » ou « 1.255,50 » partait au serveur, qui enregistrait
// 0,00 € sans le dire. Le serveur refuse désormais ces saisies ; ce script
// évite en plus de perdre tout le formulaire pour une faute de frappe.
//
// Montants.lire() reproduit lire_montant_strict() et lire_nombre_strict()
// (app/utils/montants.py).
// Toute règle changée ici se change là-bas : un test compare les deux.
//
// Attributs reconnus :
//   data-money-input          champ d'argent (facultatif s'il est vide), bornes
//                             facultatives dans data-mini et data-maxi
//   data-nombre-input         autre nombre (ETP, %…), bornes facultatives dans
//                             data-mini et data-maxi
//   data-montant-depense      le montant de la dépense : négatif = avoir
//   data-avoir-bloc           case de confirmation, montrée si négatif
(function () {
  if (window.Montants) return;  // chargé deux fois (page + gabarit inclus)
  var ARGENT = { argent: true, mini: null, maxi: 1000000 };
  var NOMBRE_MAX = 1000000000;
  var CHAMPS = "[data-money-input], [data-nombre-input]";
  var SIMPLE = /^[+-]?(\d+([.,]\d*)?|[.,]\d+)$/;
  var MILLIERS = /^[+-]?\d{1,3}(?:(?:\.\d{3})+,\d{1,2}|(?:,\d{3})+\.\d{1,2}|(?:\.\d{3}){2,}|(?:,\d{3}){2,})$/;
  var AMBIGU = /^[+-]?[1-9]\d{0,2}[.,]\d{3}$/;

  // Arrondi au centime par déplacement de la virgule : 1.005 * 100 vaut
  // 100.49999 en flottant et perdrait un centime.
  function arrondir(texte) {
    var negatif = texte.charAt(0) === "-";
    var n = Number(Math.round(Number(texte.replace(/^[+-]/, "") + "e2")) + "e-2");
    return negatif && n ? -n : n;
  }

  function regles(champ) {
    function borne(nom) { return champ.hasAttribute(nom) ? Number(champ.getAttribute(nom)) : null; }
    var argent = champ.hasAttribute("data-money-input");
    var maxi = borne("data-maxi");
    return { argent: argent, mini: borne("data-mini"), maxi: argent && maxi === null ? ARGENT.maxi : maxi };
  }

  function euros(n) {
    return (n % 1 ? n.toFixed(2) : String(n)).replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, " ") + " €";
  }

  function horsBornes(affiche, valeur, r) {
    if (r.argent && r.mini !== null && valeur < r.mini) {
      return "« " + affiche + " » : le montant ne peut pas être " +
        (r.mini === 0 ? "négatif." : "inférieur à " + euros(r.mini) + ".");
    }
    if (r.argent) {
      return "« " + affiche + " » dépasse " +
        (r.maxi === ARGENT.maxi ? "un million d'euros" : euros(r.maxi)) + " : vérifiez la saisie.";
    }
    if (r.mini !== null && r.maxi !== null) return "« " + affiche + " » : indiquez un nombre entre " + r.mini + " et " + r.maxi + ".";
    return "« " + affiche + " » : ce nombre " +
      (r.mini !== null && valeur < r.mini ? "ne peut pas être inférieur à " + r.mini : "est trop grand") + ".";
  }

  function lire(brut, r) {
    r = r || ARGENT;
    var maxi = r.maxi === null ? NOMBRE_MAX : r.maxi;
    var saisi = String(brut == null ? "" : brut).trim();
    var affiche = saisi.length <= 30 ? saisi : saisi.slice(0, 30) + "…";
    var s = saisi.replace(/[\u2212\u2013]/g, "-").replace(/\s+/g, "")
      .replace(/^([+-]?\d+)€(\d{2})$/, "$1,$2").replace(/^€/, "").replace(/€$/, "");
    if (!s) return { valeur: null, vide: true, erreur: "Le montant est à indiquer." };
    // Une borne basse sur un champ d'argent (« il reste 3 000 € ») ne lève pas
    // le doute : « 5.000 » y reste une somme trop forte, pas cinq euros.
    if (AMBIGU.test(s) && (r.argent || Math.abs(Number(s.replace(/[.,]/g, ""))) <= maxi)) {
      return {
        valeur: null, vide: false,
        erreur: "« " + affiche + " » peut se lire de deux façons : écrivez " + s.replace(/[.,]/g, "") +
          " ou " + arrondir(s.replace(",", ".")).toFixed(2).replace(".", ",") + "."
      };
    }
    if (MILLIERS.test(s)) {
      var decimale = s.indexOf(".") >= 0 && s.indexOf(",") >= 0
        ? Math.max(s.lastIndexOf("."), s.lastIndexOf(",")) : s.length;
      s = s.slice(0, decimale).replace(/[.,]/g, "") + "." + (s.slice(decimale + 1) || "0");
    } else if (!SIMPLE.test(s)) {
      return {
        valeur: null, vide: false,
        erreur: "« " + affiche + " » n'est pas un " + (r.argent ? "montant lisible. Écrivez par exemple 1255,50."
          : "nombre lisible. Écrivez par exemple 12,5.")
      };
    }
    s = s.replace(",", ".").replace(/\.$/, "");
    var exact = Number(s);
    var valeur = Math.abs(exact) > maxi ? null : r.argent ? arrondir(s) : exact;
    if (valeur === null || Math.abs(valeur) > maxi || (r.mini !== null && valeur < r.mini)) {
      return { valeur: null, vide: false, erreur: horsBornes(affiche, exact, r) };
    }
    return { valeur: valeur, vide: false, erreur: "" };
  }

  function controler(champ) {
    var lu = lire(champ.value, regles(champ));
    champ.setCustomValidity(lu.vide ? "" : lu.erreur);
    if (champ.hasAttribute("data-montant-depense") && champ.form) {
      var bloc = champ.form.querySelector("[data-avoir-bloc]");
      if (bloc) {
        // Un montant déjà négatif en base a déjà été confirmé.
        var dejaAvoir = bloc.getAttribute("data-avoir-bloc") === "deja";
        var montrer = lu.valeur !== null && lu.valeur < 0 && !dejaAvoir;
        var coche = bloc.querySelector("input[type=checkbox]");
        bloc.style.display = montrer ? "" : "none";
        coche.required = montrer;
        if (!montrer) coche.checked = false;
      }
    }
  }

  function champsControles(racine) {
    return Array.prototype.slice.call(racine.querySelectorAll(CHAMPS));
  }

  window.Montants = {
    lire: lire,
    // Pour les totaux affichés pendant la saisie : 0 tant que c'est illisible.
    valeur: function (brut) { return lire(brut).valeur || 0; }
  };

  // Écoute au niveau du document : les lignes de répartition ajoutées après
  // coup sont contrôlées comme les autres.
  document.addEventListener("input", function (e) {
    if (e.target.matches && e.target.matches(CHAMPS)) controler(e.target);
  });
  // « Retirer » vide un champ sans événement « input » : on recontrôle au clic,
  // qui précède aussi l'envoi, sinon l'ancien refus bloquerait un champ vide.
  document.addEventListener("click", function () {
    champsControles(document).forEach(controler);
  });
  document.addEventListener("focusin", function (e) {
    if (e.target.matches && e.target.matches(CHAMPS)) {
      setTimeout(function () { e.target.select(); }, 0);
    }
  });
  // Un champ refusé dans un bloc replié bloquerait l'envoi sans rien montrer.
  document.addEventListener("invalid", function (e) {
    var repli = e.target.closest && e.target.closest("details:not([open])");
    if (repli) repli.open = true;
  }, true);
  document.addEventListener("submit", function (e) {
    champsControles(e.target).forEach(function (champ) {
      if (!champ.hasAttribute("data-money-input")) return;  // 33,333 % part tel quel
      var lu = lire(champ.value, regles(champ));
      if (lu.valeur !== null) champ.value = lu.valeur.toFixed(2);
    });
  }, true);

  function demarrer() { champsControles(document).forEach(controler); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer);
  else demarrer();
})();
