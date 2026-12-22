// Champs d'argent des dépenses : ce qui est illisible est signalé AVANT l'envoi.
//
// Pourquoi : « 12o » ou « 1.255,50 » partait au serveur, qui enregistrait
// 0,00 € sans le dire. Le serveur refuse désormais ces saisies ; ce script
// évite en plus de perdre tout le formulaire pour une faute de frappe.
//
// Montants.lire() reproduit lire_montant_strict() (app/utils/montants.py).
// Toute règle changée ici se change là-bas : un test compare les deux.
//
// Attributs reconnus :
//   data-money-input          champ d'argent (facultatif s'il est vide)
//   data-montant-depense      le montant de la dépense : négatif = avoir
//   data-avoir-bloc           case de confirmation, montrée si négatif
(function () {
  var MAXI = 1000000;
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

  function lire(brut) {
    var saisi = String(brut == null ? "" : brut).trim();
    var affiche = saisi.length <= 30 ? saisi : saisi.slice(0, 30) + "…";
    var s = saisi.replace(/[\u2212\u2013]/g, "-").replace(/\s+/g, "")
      .replace(/^([+-]?\d+)€(\d{2})$/, "$1,$2").replace(/^€/, "").replace(/€$/, "");
    if (!s) return { valeur: null, vide: true, erreur: "Le montant est à indiquer." };
    if (AMBIGU.test(s)) {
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
      return { valeur: null, vide: false, erreur: "« " + affiche + " » n'est pas un montant lisible. Écrivez par exemple 1255,50." };
    }
    s = s.replace(",", ".").replace(/\.$/, "");
    var valeur = Math.abs(Number(s)) <= MAXI ? arrondir(s) : null;
    if (valeur === null || Math.abs(valeur) > MAXI) {
      return { valeur: null, vide: false, erreur: "« " + affiche + " » dépasse un million d'euros : vérifiez la saisie." };
    }
    return { valeur: valeur, vide: false, erreur: "" };
  }

  function controler(champ) {
    var lu = lire(champ.value);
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

  function champsArgent(racine) {
    return Array.prototype.slice.call(racine.querySelectorAll("[data-money-input]"));
  }

  window.Montants = {
    lire: lire,
    // Pour les totaux affichés pendant la saisie : 0 tant que c'est illisible.
    valeur: function (brut) { return lire(brut).valeur || 0; }
  };

  // Écoute au niveau du document : les lignes de répartition ajoutées après
  // coup sont contrôlées comme les autres.
  document.addEventListener("input", function (e) {
    if (e.target.matches && e.target.matches("[data-money-input]")) controler(e.target);
  });
  // « Retirer » vide un champ sans événement « input » : on recontrôle au clic,
  // qui précède aussi l'envoi, sinon l'ancien refus bloquerait un champ vide.
  document.addEventListener("click", function () {
    champsArgent(document).forEach(controler);
  });
  document.addEventListener("focusin", function (e) {
    if (e.target.matches && e.target.matches("[data-money-input]")) {
      setTimeout(function () { e.target.select(); }, 0);
    }
  });
  // Un champ refusé dans un bloc replié bloquerait l'envoi sans rien montrer.
  document.addEventListener("invalid", function (e) {
    var repli = e.target.closest && e.target.closest("details:not([open])");
    if (repli) repli.open = true;
  }, true);
  document.addEventListener("submit", function (e) {
    champsArgent(e.target).forEach(function (champ) {
      var lu = lire(champ.value);
      if (lu.valeur !== null) champ.value = lu.valeur.toFixed(2);
    });
  }, true);

  function demarrer() { champsArgent(document).forEach(controler); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", demarrer);
  else demarrer();
})();
