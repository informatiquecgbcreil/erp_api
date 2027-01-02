/* Un clic sur un lien en pleine saisie : on demande avant de tout perdre.
   Les pages ne sont plus gardées sur le disque (voir _response_security) : le
   bouton « Retour » du navigateur ne rend donc plus ce qui était tapé.
   Un formulaire qui s'enregistre tout seul porte « data-saisie-libre ». */
(function () {
  'use strict';
  var touches = [], envoyes = new WeakMap();
  function etat(c) { return c.type === 'checkbox' || c.type === 'radio' ? c.checked : c.value; }
  function change(c) {
    if (envoyes.has(c)) { return etat(c) !== envoyes.get(c); }
    if (c.type === 'checkbox' || c.type === 'radio') { return c.checked !== c.defaultChecked; }
    if (c.tagName === 'SELECT') {
      var depart = Array.prototype.filter.call(c.options, function (o) { return o.defaultSelected; })[0] || c.options[0];
      return !!depart && c.value !== depart.value;
    }
    return c.value !== c.defaultValue;
  }
  function enCours() {
    return touches.some(function (c) { return c.isConnected && c.form && change(c); });
  }
  ['input', 'change'].forEach(function (n) {
    document.addEventListener(n, function (ev) {
      var c = ev.target, f = c.form;
      // isTrusted : seulement ce que la personne a fait, pas un script de la page.
      if (!ev.isTrusted || !f || (f.getAttribute('method') || '').toLowerCase() !== 'post' || f.closest('[data-saisie-libre]')) { return; }
      if (touches.indexOf(c) < 0) { touches.push(c); }
    }, true);
  });
  // Envoyé, même sans changer de page : on compare désormais à ce qui est parti
  // (le navigateur annonce encore un « change » en quittant le champ).
  document.addEventListener('submit', function (ev) {
    Array.prototype.forEach.call(ev.target.elements || [], function (c) { envoyes.set(c, etat(c)); });
  }, true);
  document.addEventListener('click', function (ev) {
    var a = ev.target.closest && ev.target.closest('a[href]');
    if (!a || ev.defaultPrevented || ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey) { return; }
    if ((a.target && a.target !== '_self') || a.hasAttribute('download') || !/^https?:$/.test(a.protocol)) { return; }
    if (a.href.split('#')[0] === location.href.split('#')[0] && a.hash) { return; }  // même page
    if (enCours() && !window.confirm('Vous avez commencé à remplir cette page. La quitter sans enregistrer ?')) { ev.preventDefault(); }
  });
})();
