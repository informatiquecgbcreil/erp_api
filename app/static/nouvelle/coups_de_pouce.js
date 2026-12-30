/* Copier les adresses du groupe. Sans ce fichier, la liste se sélectionne à la main. */
(function () {
  'use strict';
  var zone = document.querySelector('[data-ni-courriels]'), bouton = document.querySelector('[data-ni-copier]');
  if (!zone || !bouton) { return; }
  bouton.hidden = false;
  bouton.addEventListener('click', function () {
    // Sur le réseau du centre (http), le presse-papiers moderne est refusé :
    // la copie par sélection, elle, marche partout.
    zone.focus(); zone.select();
    var fait = false;
    try { fait = document.execCommand('copy'); } catch (e) { /* sélectionné : reste Ctrl+C */ }
    document.querySelector('[data-ni-copie]').textContent = fait
      ? 'Copié. Collez dans la case « Copie cachée » ou « Cci » de votre message.'
      : 'Les adresses sont sélectionnées : faites Ctrl+C.';
  });
})();
