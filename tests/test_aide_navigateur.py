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
