/* Mon espace, Équipe, Bénévoles : les durées avancent d'une demi-heure, le
   trajet habituel remplit la distance, et on prévient avant l'envoi s'il manque
   la signature (une page rechargée perdrait le dessin). Sans ce fichier, tout
   s'envoie quand même : c'est le serveur qui vérifie. À charger avant
   finances.js, qui bloque le deuxième envoi. */
(function () {
  'use strict';
  function un(ou, quoi) { return ou.querySelector(quoi); }
  function tous(ou, quoi) { return Array.prototype.slice.call(ou.querySelectorAll(quoi)); }
  /* À la descente, depuis la fenêtre : feedback-kit.js grise le bouton dès que le
     document reçoit l'envoi. Refuser après lui laissait un bouton mort. */
  function avantEnvoi(form, manque, dire) {
    window.addEventListener('submit', function (ev) {
      if (ev.target !== form) { return; }
      var phrase = manque();
      dire.hidden = !phrase;
      if (!phrase) { return; }
      ev.preventDefault();
      ev.stopImmediatePropagation();
      dire.textContent = phrase;
      dire.scrollIntoView({ block: 'center' });
    }, true);
  }
  function changer(champ) { champ.dispatchEvent(new Event('change', { bubbles: true })); }

  tous(document, '[data-ni-pas]').forEach(function (pas) {
    var liste = un(pas, 'select'), moins = un(pas, '[data-ni-pas-moins]'), plus = un(pas, '[data-ni-pas-plus]');
    function dresser() { moins.disabled = liste.selectedIndex < 1; plus.disabled = liste.selectedIndex === liste.options.length - 1; }
    function bouger(de) {
      liste.selectedIndex = Math.max(0, Math.min(liste.options.length - 1, liste.selectedIndex + de));
      changer(liste);
    }
    moins.hidden = plus.hidden = false;
    // La liste va par quart d'heure : deux crans font une demi-heure.
    moins.addEventListener('click', function () { bouger(-2); });
    plus.addEventListener('click', function () { bouger(2); });
    liste.addEventListener('change', dresser);
    window.addEventListener('pageshow', dresser);
    dresser();
  });

  tous(document, '[data-ni-trajet]').forEach(function (form) {
    form.addEventListener('change', function (ev) {
      if (ev.target.name !== 'trajet') { return; }
      form.elements.distance_km.value = ev.target.dataset.km;
      form.elements.motif.value = ev.target.dataset.motif;
      if (ev.target.value === 'ailleurs') { form.elements.lieu.focus(); }
    });
  });

  /* Plusieurs réponses, une signature : le bouton dit combien partent. */
  tous(document, '[data-ni-reponses]').forEach(function (form) {
    var bouton = un(form, '[data-ni-bouton]');
    function dresser() {
      var n = tous(form, '[type=radio]:checked').filter(function (r) { return r.value; }).length;
      bouton.textContent = n > 1 ? 'Envoyer mes ' + n + ' réponses' : 'Envoyer ma réponse';
    }
    form.addEventListener('change', dresser);
    window.addEventListener('pageshow', dresser);
    dresser();
  });
  function manqueReponse(form) {
    if (!form.matches('[data-ni-reponses]')) { return ''; }
    var choisies = tous(form, '[type=radio]:checked').filter(function (r) { return r.value; });
    if (!choisies.length) { return 'Répondez au moins à une demande.'; }
    var muet = choisies.filter(function (r) {
      return r.value === 'refuser' && !un(r.closest('fieldset'), '.ni-si-refus input').value.trim();
    })[0];
    if (muet) { un(muet.closest('fieldset'), '.ni-si-refus input').focus(); }
    return muet ? 'Un refus doit être expliqué : écrivez la raison.' : '';
  }

  /* Bénévoles : le bouton dit la durée et le nombre de personnes. */
  tous(document, '[data-ni-groupe]').forEach(function (form) {
    var bouton = un(form, '[data-ni-bouton]'), dire = un(form, '[data-ni-personne-cochee]');
    function combien() { return tous(form, '[name=qui]:checked').length + (form.elements.en_plus.value.trim() ? 1 : 0); }
    function dresser() {
      var n = combien(), liste = form.elements.duree;
      bouton.textContent = n ? 'Noter ' + liste.options[liste.selectedIndex].text + ' pour ' + n + (n > 1 ? ' personnes' : ' personne') : 'Noter ces heures';
      if (n) { dire.hidden = true; }
    }
    form.addEventListener('input', dresser);
    form.addEventListener('change', dresser);
    avantEnvoi(form, function () { return combien() ? '' : 'Cochez au moins une personne.'; }, dire);
    window.addEventListener('pageshow', dresser);
    dresser();
  });

  tous(document, '[data-ni-signer]').forEach(function (form) {
    avantEnvoi(form, function () {
      var champ = un(form, '[data-signature-input]'), coche = un(form, '[name=je_signe]');
      return manqueReponse(form)
        || (champ && !champ.value && !(coche && coche.checked) ? 'Signez dans le cadre avant d\'envoyer.' : '');
    }, un(form, '[data-ni-non-signe]'));
  });
})();
