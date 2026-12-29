/* « Le centre » : l'aperçu suit la saisie. Sans ce fichier, la page s'enregistre pareil. */
(function () {
  'use strict';
  document.querySelectorAll('[data-ni-copie]').forEach(function (champ) {
    var cible = document.querySelector('[data-ni-colle="' + champ.dataset.niCopie + '"]');
    champ.addEventListener('input', function () { cible.textContent = champ.value.trim() || '…'; });
  });
  var logo = document.querySelector('[data-ni-logo]'), image = document.querySelector('[data-ni-image]');
  if (!logo || !image) { return; }
  logo.addEventListener('change', function () {
    var fichier = logo.files[0];
    if (!fichier) { return; }
    var lecteur = new FileReader();
    lecteur.onload = function () { image.src = lecteur.result; image.hidden = false; };
    lecteur.readAsDataURL(fichier);
  });
})();
