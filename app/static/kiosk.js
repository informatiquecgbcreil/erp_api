/* Ce que partagent les pages du kiosque : « Mieux lire », « Écouter », le
   passage d'un écran à l'autre, le cadre de signature, le réseau coupé et le
   retour automatique pour la personne suivante. */
window.Kiosque = (function () {
  'use strict';
  var racine = document.documentElement;
  function tous(quoi, ou) { return Array.prototype.slice.call((ou || document).querySelectorAll(quoi)); }
  function visible(e) { return !!(e.offsetWidth || e.offsetHeight || e.getClientRects().length); }

  /* Jusqu'en janvier 2027, les noms cherchés étaient gardés dans le navigateur.
     Une tablette déjà en service les a peut-être encore : on les efface. */
  try {
    Object.keys(localStorage).forEach(function (cle) { if (cle.indexOf('kiosk_search_cache_') === 0) { localStorage.removeItem(cle); } });
  } catch (e) {}

  /* ---------- Mieux lire ----------
     Gardé le temps d'une personne (sessionStorage), jamais pour la suivante. */
  var CLE = 'kiosk-lecture';
  var DEPART = { ambiance: racine.getAttribute('data-ambiance-depart') || 'clair', ecriture: '', taille: '' };
  function reglages() {
    var r = {};
    Object.keys(DEPART).forEach(function (k) { r[k] = racine.getAttribute('data-' + k) || DEPART[k]; });
    return r;
  }
  function appliquer(r) {
    Object.keys(DEPART).forEach(function (k) {
      if (r[k]) { racine.setAttribute('data-' + k, r[k]); } else { racine.removeAttribute('data-' + k); }
    });
    tous('[data-k-regle]').forEach(function (b) {
      b.setAttribute('aria-pressed', (r[b.dataset.kRegle] || '') === b.dataset.kValeur ? 'true' : 'false');
    });
    document.dispatchEvent(new Event('kiosque:taille'));
  }
  function retenir(r) { try { r.t = Date.now(); sessionStorage.setItem(CLE, JSON.stringify(r)); } catch (e) {} }
  function oublierReglages() { try { sessionStorage.removeItem(CLE); } catch (e) {} appliquer(DEPART); }
  var panneau = document.getElementById('k-lecture'), ouvrir = document.querySelector('[data-k-lecture]');
  if (panneau && ouvrir) {
    ouvrir.hidden = false;
    ouvrir.addEventListener('click', function () {
      panneau.hidden = !panneau.hidden;
      ouvrir.setAttribute('aria-expanded', panneau.hidden ? 'false' : 'true');
      ouvrir.querySelector('[data-k-mot]').textContent = panneau.hidden ? 'Mieux lire' : 'Fermer';
      document.dispatchEvent(new Event('kiosque:taille'));
    });
    panneau.addEventListener('click', function (ev) {
      var b = ev.target.closest('[data-k-regle]');
      if (!b) { return; }
      var r = reglages();
      r[b.dataset.kRegle] = b.dataset.kValeur;
      appliquer(r);
      retenir(r);
    });
    appliquer(reglages());
    // Tant que la personne touche l'écran, ses réglages restent ; dix minutes après
    // le dernier geste, ils s'effacent (voir base.html).
    ['pointerdown', 'keydown'].forEach(function (n) {
      document.addEventListener(n, function () { try { if (sessionStorage.getItem(CLE)) { retenir(reglages()); } } catch (e) {} }, true);
    });
  }

  /* ---------- Écouter ----------
     Deux garde-fous : seulement une voix INSTALLÉE sur l'appareil (les autres
     envoient le texte à un service extérieur), et seulement les textes marqués
     « data-k-dire » : un nom de personne n'est donc jamais lu à voix haute. */
  var voix = window.speechSynthesis, ecouter = document.querySelector('[data-k-ecouter]'), lit = false;
  function voixInstallee() {
    return voix.getVoices().filter(function (v) { return v.localService && /^fr/i.test(v.lang); })[0] || null;
  }
  function taire() {
    lit = false;
    if (!ecouter || !voix) { return; }
    voix.cancel();
    ecouter.setAttribute('aria-pressed', 'false');
    ecouter.querySelector('[data-k-mot]').textContent = 'Écouter';
  }
  function texteALire() {
    return tous('[data-k-dire]').filter(visible).map(function (e) {
      var t = (e.getAttribute('data-k-dire') || e.textContent).replace(/\s+/g, ' ').trim();
      return t && !/[.?!:…]$/.test(t) ? t + '.' : t;
    }).filter(Boolean).join(' ');
  }
  if (ecouter && voix && window.SpeechSynthesisUtterance) {
    var proposer = function () { ecouter.hidden = !voixInstallee(); };
    proposer();
    if (voix.addEventListener) { voix.addEventListener('voiceschanged', proposer); }  // la liste arrive souvent après coup
    ecouter.addEventListener('click', function () {
      if (lit) { taire(); return; }
      taire();
      var v = voixInstallee(), t = texteALire();
      if (!v || !t) { return; }
      var phrase = new SpeechSynthesisUtterance(t);
      phrase.lang = 'fr-FR'; phrase.rate = 0.9; phrase.voice = v;
      phrase.onend = phrase.onerror = taire;
      lit = true;
      ecouter.setAttribute('aria-pressed', 'true');
      ecouter.querySelector('[data-k-mot]').textContent = 'Arrêter';
      voix.speak(phrase);
    });
    window.addEventListener('pagehide', taire);
  }

  /* ---------- Un écran à la fois ---------- */
  function montrer(nom) {
    taire();
    tous('[data-k-ecran]').forEach(function (e) { e.hidden = e.dataset.kEcran !== nom; });
    var la = document.querySelector('[data-k-ecran="' + nom + '"]');
    var titre = la && la.querySelector('.k-titre');
    if (titre) { titre.tabIndex = -1; titre.focus({ preventScroll: true }); }
    window.scrollTo(0, 0);
    document.dispatchEvent(new Event('kiosque:taille'));
  }

  /* ---------- Le réseau ---------- */
  function joignable() {
    var adresse = document.body.dataset.kEssai || location.href, arret = null, options = { cache: 'no-store', credentials: 'same-origin' };
    if (window.AbortController) {
      var c = new AbortController();
      options.signal = c.signal;
      arret = setTimeout(function () { c.abort(); }, 8000);
    }
    // 502, 503 : le centre répond, mais l'application est arrêtée. C'est « coupé » aussi.
    return fetch(adresse, options).then(function (r) { clearTimeout(arret); return r.status < 500; },
                                        function () { clearTimeout(arret); return false; });
  }
  var coupe = false;
  function horsReseau(oui) {
    if (coupe === oui) { return; }
    coupe = oui;
    tous('[data-k-hors]').forEach(function (e) { e.hidden = !oui; });
    document.dispatchEvent(new CustomEvent('kiosque:reseau', { detail: { coupe: oui } }));
    if (oui) { guetter(); }
  }
  function guetter() {
    setTimeout(function () {
      if (!coupe) { return; }
      joignable().then(function (ok) { if (ok) { horsReseau(false); } else { guetter(); } });
    }, 5000);
  }
  if (document.querySelector('[data-k-hors]')) {
    window.addEventListener('offline', function () { horsReseau(true); });
    window.addEventListener('online', function () { joignable().then(function (ok) { horsReseau(!ok); }); });
    if (navigator.onLine === false) { horsReseau(true); }
  }

  /* ---------- Cadre de signature ----------
     On garde le TRACÉ, pas l'image : tourner la tablette ou agrandir le texte
     ne fait plus perdre la signature. L'image envoyée garde la taille et la
     forme d'avant (700 × 200) : la feuille d'émargement ne bouge pas. */
  function cadreSignature(canvas, surTrace) {
    var ctx = canvas.getContext('2d'), traits = [], trait = null, large = 0, haut = 0, dpr = 1;
    function dessiner(c, epaisseur) {
      c.lineCap = c.lineJoin = 'round'; c.strokeStyle = c.fillStyle = '#111827'; c.lineWidth = epaisseur;
      traits.forEach(function (t) {
        c.beginPath();
        if (t.length === 1) { c.arc(t[0].x, t[0].y, epaisseur / 2, 0, 7); c.fill(); return; }
        c.moveTo(t[0].x, t[0].y);
        for (var i = 1; i < t.length; i++) { c.lineTo(t[i].x, t[i].y); }
        c.stroke();
      });
    }
    function peindre() {
      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      dessiner(ctx, 4);
    }
    function resizeCanvas() {
      var l = canvas.clientWidth, h = canvas.clientHeight;
      if (!l || !h) { return; }
      if (large && (l !== large || h !== haut)) {
        var e = Math.min(l / large, h / haut);
        traits.forEach(function (t) { t.forEach(function (p) { p.x *= e; p.y *= e; }); });
      }
      large = l; haut = h; dpr = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = Math.round(l * dpr); canvas.height = Math.round(h * dpr);
      peindre();
    }
    function point(e) {
      var r = canvas.getBoundingClientRect(), d = (e.touches && e.touches[0]) || e;
      return { x: (d.clientX - r.left) * (large / r.width), y: (d.clientY - r.top) * (haut / r.height) };
    }
    function debut(e) {
      if (!large) { resizeCanvas(); }
      trait = [point(e)];
      traits.push(trait);
      if (e.pointerId != null) { try { canvas.setPointerCapture(e.pointerId); } catch (_) {} }
      e.preventDefault();
      if (surTrace) { surTrace(); }
    }
    function suite(e) { if (!trait) { return; } trait.push(point(e)); peindre(); e.preventDefault(); }
    function fin() { if (trait) { trait = null; peindre(); } }
    if (window.PointerEvent) {
      canvas.addEventListener('pointerdown', debut);
      canvas.addEventListener('pointermove', suite);
      ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (n) { canvas.addEventListener(n, fin); });
    } else {  // très vieux navigateurs
      canvas.addEventListener('mousedown', debut); canvas.addEventListener('mousemove', suite); window.addEventListener('mouseup', fin);
      canvas.addEventListener('touchstart', debut, { passive: false }); canvas.addEventListener('touchmove', suite, { passive: false });
      canvas.addEventListener('touchend', fin);
    }
    window.addEventListener('resize', resizeCanvas);
    document.addEventListener('kiosque:taille', resizeCanvas);
    resizeCanvas();
    return {
      // Un doigt posé par mégarde n'est pas une signature : il faut un tracé.
      signe: function () { return traits.some(function (t) { return t.length > 1; }); },
      effacer: function () { traits = []; trait = null; peindre(); },
      image: function () {
        var x0 = Infinity, y0 = Infinity, x1 = 0, y1 = 0;
        traits.forEach(function (t) { t.forEach(function (p) {
          x0 = Math.min(x0, p.x); y0 = Math.min(y0, p.y); x1 = Math.max(x1, p.x); y1 = Math.max(y1, p.y);
        }); });
        var c = document.createElement('canvas'), L = 700, H = 200, marge = 10;
        c.width = L; c.height = H;
        var s = c.getContext('2d'), e = Math.min((L - 2 * marge) / Math.max(x1 - x0, 1), (H - 2 * marge) / Math.max(y1 - y0, 1), 1);
        s.fillStyle = '#ffffff'; s.fillRect(0, 0, L, H);
        s.translate((L - (x1 - x0) * e) / 2, (H - (y1 - y0) * e) / 2);
        s.scale(e, e); s.translate(-x0, -y0);
        dessiner(s, 3 / e);
        return c.toDataURL('image/png');
      }
    };
  }

  /* Envoi d'une signature : on vérifie d'abord que le serveur répond. Sinon le
     navigateur afficherait sa page d'erreur et la signature serait perdue. */
  function formulaireSignature(form, cadre, avant) {
    var bouton = form.querySelector('[data-k-valider]'), rappel = form.querySelector('[data-k-rappel]'), mot = bouton.textContent, parti = false;
    function etat() { bouton.disabled = coupe || parti; bouton.textContent = parti ? 'Envoi…' : (coupe ? 'On attend le réseau' : mot); }
    document.addEventListener('kiosque:reseau', etat);
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (parti || coupe || (avant && !avant())) { return; }
      if (!cadre.signe()) { rappel.textContent = 'Signez d’abord dans le cadre.'; return; }
      parti = true;  // un deuxième appui n'envoie pas deux fois
      etat();
      joignable().then(function (ok) {
        if (!ok) { parti = false; horsReseau(true); etat(); return; }
        form.querySelector('[name="signature_data"]').value = cadre.image();
        form.submit();
      });
    });
    etat();
    return { rappeler: function (t) { rappel.textContent = t || ''; } };
  }

  /* ---------- La personne suivante ---------- */
  function suivante(adresse) { oublierReglages(); location.replace(adresse); }  // « Retour » ne ramène pas le prénom d'avant
  document.addEventListener('click', function (ev) {
    var a = ev.target.closest && ev.target.closest('[data-k-suivante]');
    if (a) { ev.preventDefault(); suivante(a.href); }
  });
  var retour = document.querySelector('[data-k-retour]'), minuteur = null;
  function compter(ms) {
    clearTimeout(minuteur);
    minuteur = setTimeout(function () {
      if (lit) { compter(5000); return; }
      joignable().then(function (ok) { if (ok) { suivante(retour.dataset.kRetour); } else { compter(5000); } });
    }, ms);
  }
  if (retour) {
    var delai = (+retour.dataset.kDelai || 20) * 1000;
    compter(delai);
    ['pointerdown', 'keydown'].forEach(function (n) { document.addEventListener(n, function () { compter(delai); }); });
  }

  /* ---------- Parti sans terminer ----------
     Quelqu'un choisit son nom, puis s'en va : au bout de deux minutes sans geste,
     l'écran repart à neuf. Vingt secondes avant, on prévient : lire, hésiter ou
     chercher ses lunettes prend du temps. */
  function oublierSiAbandon(options) {
    var boite = document.querySelector('[data-k-oubli]'), minuteur = null, prevenu = false;
    if (!boite) { return; }
    function dans(s, quoi) { clearTimeout(minuteur); minuteur = setTimeout(quoi, s * 1000); }
    function repartir() { prevenu = false; boite.hidden = true; dans(100, prevenir); }
    function attendre() { return lit || (options.garder && options.garder()); }
    function prevenir() {
      if (!options.commence() || attendre()) { repartir(); return; }
      prevenu = true;
      boite.hidden = false;
      boite.scrollIntoView({ block: 'nearest' });
      dans(20, effacer);
    }
    function effacer() {
      if (attendre()) { repartir(); return; }
      joignable().then(function (ok) {
        if (!prevenu) { return; }  // un geste est arrivé pendant la vérification
        if (ok) { suivante(boite.dataset.kOubli); return; }
        // Réseau coupé : recharger afficherait la page d'erreur du navigateur.
        oublierReglages();
        options.surPlace();
        repartir();
      });
    }
    ['pointerdown', 'keydown', 'input'].forEach(function (n) { document.addEventListener(n, repartir, true); });
    repartir();
  }

  // Page ressortie de la mémoire du navigateur (bouton « Retour ») : on repart à neuf.
  window.addEventListener('pageshow', function (ev) {
    if (!ev.persisted) { return; }
    if (retour) { suivante(retour.dataset.kRetour); } else { location.reload(); }
  });

  /* Un choix facultatif se retire en le touchant une deuxième fois. */
  tous('[data-k-retirable] input[type="radio"]').forEach(function (r) {
    var etait = false;
    function avant() { etait = r.checked; }
    r.addEventListener('pointerdown', avant); r.addEventListener('mousedown', avant);
    r.addEventListener('click', function () {
      if (etait) { r.checked = false; r.dispatchEvent(new Event('change', { bubbles: true })); }
      etait = false;
    });
  });

  return { montrer: montrer, cadreSignature: cadreSignature, formulaireSignature: formulaireSignature, horsReseau: horsReseau, oublierSiAbandon: oublierSiAbandon,
           estCoupe: function () { return coupe; }, joignable: joignable, taire: taire, parle: function () { return lit; }, oublierReglages: oublierReglages };
})();
