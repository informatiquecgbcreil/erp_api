/* Survoler ou toucher une colonne écrit son détail au-dessus du graphique.
   Sans ce fichier : l'infobulle du navigateur et « Voir les nombres ». */
(function () {
  'use strict';
  var graphique = document.querySelector('[data-ni-rythme]'), lecture = document.querySelector('[data-ni-lecture]');
  if (!graphique || !lecture) { return; }
  var repos = lecture.textContent, choisie = null;
  function montrer(colonne) {
    if (choisie) { choisie.classList.remove('ni-choisie'); }
    choisie = colonne;
    if (colonne) { colonne.classList.add('ni-choisie'); }
    lecture.textContent = colonne ? colonne.dataset.phrase : repos;
  }
  graphique.querySelectorAll('[data-phrase]').forEach(function (c) { c.removeAttribute('title'); });
  function viser(ev) { var c = ev.target.closest('[data-phrase]'); if (c && c !== choisie) { montrer(c); } }
  graphique.addEventListener('pointerover', viser);
  graphique.addEventListener('click', viser);
  // Au doigt, le détail reste affiché ; à la souris, il suit.
  graphique.addEventListener('pointerleave', function (ev) { if (ev.pointerType === 'mouse') { montrer(null); } });
})();
