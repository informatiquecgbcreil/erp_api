// Sélecteur d'ateliers des statistiques (tableau de bord, page Exports).
//
// Pourquoi : à la recette, « Tout décocher » vidait les cases mais l'en-tête
// annonçait toujours l'ancienne sélection, et l'on ne savait plus ce qui
// serait calculé. Le compteur dit maintenant ce qui est coché, et rappelle
// que rien n'est appliqué avant « Appliquer ».
(function () {
  function pluriel(n, mot) {
    return n + " " + mot + (n > 1 ? "s" : "");
  }

  function initialiser(bloc) {
    var cases = function () {
      return Array.prototype.slice.call(bloc.querySelectorAll('input[name="atelier_ids"]'));
    };
    var visibles = function () {
      return cases().filter(function (c) { return !c.closest("label").hidden; });
    };
    var compteur = bloc.querySelector("[data-atelier-compteur]");
    var initial = cases().filter(function (c) { return c.checked; }).map(function (c) { return c.value; }).sort().join(",");

    function majCompteur() {
      if (!compteur) return;
      var coches = cases().filter(function (c) { return c.checked; });
      var actuel = coches.map(function (c) { return c.value; }).sort().join(",");
      var texte = coches.length
        ? pluriel(coches.length, "atelier") + " " + (coches.length > 1 ? "cochés" : "coché") + "."
        : "Aucun atelier coché : les chiffres porteront sur tous les ateliers du périmètre.";
      // Tout cocher ne coche que l'affiché : sans ce rappel, les venues des
      // ateliers arrêtés sortiraient du total sans prévenir.
      var caches = cases().filter(function (c) { return c.closest("label").hidden; }).length;
      if (coches.length && caches) texte += " Ateliers arrêtés laissés de côté : " + caches + ".";
      if (actuel !== initial) texte += " Cliquez sur « Appliquer » pour recalculer.";
      compteur.textContent = texte;
    }

    bloc.querySelectorAll("[data-atelier-check]").forEach(function (bouton) {
      bouton.addEventListener("click", function () {
        var tout = bouton.getAttribute("data-atelier-check") === "all";
        // Seuls les ateliers affichés sont cochés : un inactif masqué ne
        // doit pas entrer dans la sélection à l'insu de la personne.
        (tout ? visibles() : cases()).forEach(function (c) { c.checked = tout; });
        majCompteur();
      });
    });

    var inactifs = bloc.querySelector("[data-atelier-inactifs]");
    if (inactifs) {
      inactifs.addEventListener("change", function () {
        bloc.querySelectorAll("[data-atelier-inactif]").forEach(function (label) {
          var coche = label.querySelector('input[name="atelier_ids"]').checked;
          label.hidden = !inactifs.checked && !coche;
        });
      });
    }

    bloc.addEventListener("change", function (e) {
      if (e.target && e.target.name === "atelier_ids") majCompteur();
    });
  }

  function demarrer() {
    document.querySelectorAll("[data-selecteur-ateliers]").forEach(initialiser);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", demarrer);
  } else {
    demarrer();
  }
})();
