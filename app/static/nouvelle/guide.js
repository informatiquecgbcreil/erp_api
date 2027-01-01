/* « Présenter votre centre » : ajouter un secteur à la liste, et redire ce qui est choisi.
   Sans ce script, le champ « Un autre secteur » part avec le formulaire. */
(function () {
  'use strict';
  var cadre = document.querySelector('[data-ni-presenter]');
  if (!cadre) { return; }
  var liste = cadre.querySelector('[data-ni-secteurs]'), autre = cadre.querySelector('[data-ni-autre]');
  var bouton = cadre.querySelector('[data-ni-ajouter]'), bilan = cadre.querySelector('[data-ni-bilan]');
  function cle(nom) { return nom.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/\s+/g, ' ').trim(); }

  function redire() {
    var n = liste.querySelectorAll('input[type="checkbox"]:checked').length;
    bilan.textContent = (cadre.elements.ville.value.trim() || 'Ville à indiquer') + ', ' + (n ? n + ' secteur' + (n > 1 ? 's' : '') : 'aucun secteur');
  }
  function ajouter() {
    var nom = autre.value.replace(/\s+/g, ' ').trim();
    if (!nom) { autre.focus(); return; }
    var deja = Array.prototype.find.call(liste.querySelectorAll('input[type="checkbox"]'), function (c) { return cle(c.value) === cle(nom); });
    if (deja) { deja.checked = true; } else {
      var ligne = document.createElement('li'), etiquette = document.createElement('label'), texte = document.createElement('span');
      var boite = document.createElement('input');
      boite.type = 'checkbox'; boite.name = 'secteurs'; boite.value = nom; boite.checked = true;
      texte.textContent = nom;
      etiquette.appendChild(boite); etiquette.appendChild(texte); ligne.appendChild(etiquette); liste.appendChild(ligne);
    }
    autre.value = ''; autre.focus(); redire();
  }
  bouton.hidden = false;
  bouton.addEventListener('click', ajouter);
  // Entrée, dans ce champ, ajoute le secteur au lieu d'envoyer un formulaire à moitié rempli.
  autre.addEventListener('keydown', function (ev) { if (ev.key === 'Enter' && autre.value.trim()) { ev.preventDefault(); ajouter(); } });
  cadre.addEventListener('input', redire);
  cadre.addEventListener('change', redire);
  redire();
})();
