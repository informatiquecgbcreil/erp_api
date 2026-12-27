"""L'encadré d'aide vu dans un vrai navigateur : à l'écran oui, sur le papier non."""
from test_depense_navigateur import navigateur  # noqa: F401 (fixture partagée)
from test_selecteur_ateliers import _client_role


def test_la_fiche_ne_s_imprime_pas(app, navigateur):
    """Un bilan ou un reçu part chez un financeur ou une famille : l'encadré
    d'aide ne doit pas sortir de l'imprimante, dans aucune présentation."""
    client, _ = _client_role(app, "admin_tech", None)

    for choix in ("ancienne", "nouvelle"):
        client.post("/nouvelle-interface", data={"choix": choix})
        page = navigateur.new_page()

        def servir(route):
            reponse = client.get(route.request.url.split("http://erp.test", 1)[-1])
            route.fulfill(status=reponse.status_code, body=reponse.data,
                          headers={"content-type": reponse.content_type or "text/plain"})

        page.route("http://erp.test/**", servir)
        page.goto("http://erp.test/salles/")
        encadre = page.locator(".aide-page, .ni-aide")
        assert encadre.count() == 1 and encadre.is_visible(), choix
        page.emulate_media(media="print")
        assert not encadre.is_visible(), choix
        page.close()


def test_le_sommaire_de_la_notice_mene_au_titre_du_chapitre(app, navigateur):
    """Un clic sur « Les salles » arrivait au milieu du chapitre : la page
    centrait la cible, or un chapitre est bien plus haut que l'écran."""
    client, _ = _client_role(app, "admin_tech", None)

    for choix in ("ancienne", "nouvelle"):
        client.post("/nouvelle-interface", data={"choix": choix})
        page = navigateur.new_page(viewport={"width": 1280, "height": 800}, reduced_motion="reduce")

        def servir(route):
            reponse = client.get(route.request.url.split("http://erp.test", 1)[-1])
            route.fulfill(status=reponse.status_code, body=reponse.data,
                          headers={"content-type": reponse.content_type or "text/plain"})

        page.route("http://erp.test/**", servir)
        page.goto("http://erp.test/aide/")
        for chapitre in ("salles", "questionnaires", "transitions"):
            page.locator(f'.notice-sommaire a[href="#{chapitre}"]').click()
            # Le défilement est animé : on attend que la page ne bouge plus.
            page.wait_for_function(
                "() => { const y = scrollY, stable = window.__y === y; window.__y = y; return stable && y > 0; }",
                polling=300)
            # Visible pour de bon : ni sous l'en-tête fixe, ni hors de l'écran.
            visible = page.evaluate("""id => {
                const t = document.querySelector('#' + id + ' h2'), r = t.getBoundingClientRect();
                return r.top < 400 && t.contains(document.elementFromPoint(r.left + 40, r.top + r.height / 2));
            }""", chapitre)
            assert visible, (choix, chapitre)
            page.evaluate("() => { window.__y = null; scrollTo({top: 0, behavior: 'instant'}); }")
        page.close()
