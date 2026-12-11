# Bibliothèque de connecteurs : moisson du 2026-12-11

Script : `scripts/connectors_harvest.py` (fetch → probe → write). Revue humaine : `scripts/connectors_curation.json`.

## Sources

| Étape | Nombre |
|---|---:|
| registry | 89791 |
| remote https candidates | 61875 |
| dropped: not reviewed (unknown, personal, demo or duplicate publisher) | 61608 |
| publisher proven (domain) | 37636 |
| dropped: no remote (local install only) | 25971 |
| publisher proven (github-org) | 21631 |
| dropped: deprecated or deleted | 1322 |
| dropped: templated URL (per-tenant or per-region) | 491 |
| kept | 284 |
| dropped: a secret in the query string | 110 |
| dropped: credentials or non-standard port | 18 |
| dropped: IP address or bare host | 4 |
| kept, host outside the namespace domain (reviewed) | 2 |
| dropped by review: deprecated by its publisher | 1 |
| dropped by review: regional twin of com.docspring/mcp | 1 |
| dropped by review: sandbox (test) twin of com.paddle/mcp | 1 |

Retenus : 284 (264 du registre, 20 de la documentation des éditeurs).

## Vérification (poignée de main MCP depuis la machine de moisson)

| Résultat | Nombre |
|---|---:|
| refused_by_proxy | 266 |
| open | 17 |
| unauthorized | 1 |

Catalogue écrit : 284 entrées, 6 disponibles, 278 « bientôt ».

## Catégories

| Catégorie | Entrées |
|---|---:|
| Développement / Development | 20 |
| Documentation / Documentation | 15 |
| France / France | 2 |
| Données publiques / Public data | 9 |
| Science et recherche / Science and research | 3 |
| IA et modèles / AI and models | 11 |
| Productivité / Productivity | 21 |
| Gestion de projet / Project management | 10 |
| Automatisation / Automation | 6 |
| Documents et signature / Documents and e-signature | 5 |
| CRM et ventes / CRM and sales | 11 |
| Marketing / Marketing | 17 |
| Communication / Communication | 17 |
| Paiements et finance / Payments and finance | 7 |
| Marchés et crypto / Markets and crypto | 12 |
| E-commerce et livraison / E-commerce and shipping | 7 |
| Design et médias / Design and media | 28 |
| Cloud et infrastructure / Cloud and infrastructure | 18 |
| Bases de données / Databases | 18 |
| Observabilité / Observability | 11 |
| Sécurité / Security | 10 |
| Recherche web / Web search | 25 |
| Emploi et RH / Jobs and HR | 1 |

## Adresses hors registre, confirmées par la documentation de l'éditeur

- DeepWiki : `https://mcp.deepwiki.com/mcp` (https://mcp.deepwiki.com/)
- data.gouv.fr : `https://mcp.data.gouv.fr/mcp` (https://www.data.gouv.fr/posts/experimentation-autour-dun-serveur-mcp-pour-datagouv)
- Asana : `https://mcp.asana.com/v2/mcp` (https://developers.asana.com/docs/integrating-with-asanas-mcp-server)
- Intercom : `https://mcp.intercom.com/mcp` (https://developers.intercom.com/docs/guides/mcp)
- HubSpot : `https://mcp.hubspot.com/` (https://developers.hubspot.com/docs/build-with-ai/remote-mcp-server)
- Square : `https://mcp.squareup.com/mcp` (https://developer.squareup.com/docs/mcp)
- Plaid Dashboard : `https://api.dashboard.plaid.com/mcp/` (https://plaid.com/docs/resources/mcp/)
- Box : `https://mcp.box.com/` (https://developer.box.com/guides/box-mcp/remote/)
- Netlify : `https://mcp.netlify.com/mcp` (https://docs.netlify.com/build/build-with-ai/netlify-mcp-server/)
- Tavily : `https://mcp.tavily.com/mcp/` (https://docs.tavily.com/documentation/mcp)
- Mercado Pago : `https://mcp.mercadopago.com/mcp` (https://www.mercadopago.com.br/developers/es/docs/mcp-server/overview)
- AWS Knowledge : `https://knowledge-mcp.global.api.aws` (https://awslabs.github.io/mcp/servers/aws-knowledge-mcp-server)
- Semgrep : `https://mcp.semgrep.ai/mcp` (https://semgrep.dev/docs/mcp)
- Cloudflare Observability : `https://observability.mcp.cloudflare.com/mcp` (https://developers.cloudflare.com/agents/model-context-protocol/mcp-servers-for-cloudflare)
- Cloudflare Browser : `https://browser.mcp.cloudflare.com/mcp` (https://developers.cloudflare.com/agents/model-context-protocol/mcp-servers-for-cloudflare)
- Attio : `https://mcp.attio.com/mcp` (https://docs.attio.com/mcp/overview)
- Granola : `https://mcp.granola.ai/mcp` (https://docs.granola.ai/help-center/sharing/integrations/mcp)
- Gamma : `https://mcp.gamma.app/mcp` (https://developers.gamma.app/mcp/gamma-mcp-server)
- Dropbox : `https://mcp.dropbox.com/mcp` (https://help.dropbox.com/integrations/connect-dropbox-mcp-server)
- Dropbox Dash : `https://mcp.dropbox.com/dash` (https://help.dropbox.com/integrations/set-up-MCP-server)

## Hôte hors du domaine de l'espace de noms (accepté à la revue)

- `com.neon/mcp` → `mcp.neon.tech`
- `io.sanity.www/mcp` → `mcp.sanity.io`

## Listes d'outils ouvertes, appels sur compte (restent « bientôt »)

google-android-management, google-bigtable, google-composer, google-compute, google-gke, google-datastream, google-design, google-developer-knowledge, google-firestore, google-maps, google-memorystore, google-monitoring, google-cloud-run, google-cloud-sql, google-stitch

## Hôtes refusés par le proxy de sortie (248)

Non vérifiés (jamais déclarés morts) : l'entrée reste « bientôt » tant qu'une poignée de main n'a pas réussi.

`analysis.mcp.cloudinary.com`, `api-ssl.bitly.com`, `api.ahrefs.com`, `api.anchorbrowser.io`, `api.dashboard.plaid.com`, `api.fireflies.ai`, `api.githubcopilot.com`, `api.motherduck.com`, `api.raindrop.io`, `api.statsig.com`, `api.typeform.com`, `api.us.elevenlabs.io`, `api.xata.tech`, `app.opslevel.com`, `app.windmill.dev`, `asset-management.mcp.cloudinary.com`, `browser.mcp.cloudflare.com`, `cloud.medusajs.com`, `cloud.typesense.org`, `devtools-mcp.imagekit.io`, `docs.mcp.cloudflare.com`, `docs.medusajs.com`, `docsearch-mcp.algolia.com`, `environment-config.mcp.cloudinary.com`, `imagekit.io`, `langfuse.com`, `learn.microsoft.com`, `mcp-devkit.mapbox.com`, `mcp-docs.mapbox.com`, `mcp-server.egnyte.com`, `mcp.abstractapi.com`, `mcp.agilitycms.com`, `mcp.ai.teamwork.com`, `mcp.airbyte.com`, `mcp.airtable.com`, `mcp.alchemy.com`, `mcp.algolia.com`, `mcp.amplitude.com`, `mcp.apexcharts.com`, `mcp.api.getguru.com`, `mcp.api.xweather.com`, `mcp.apify.com`, `mcp.appfigures.com`, `mcp.appwrite.io`, `mcp.asana.com`, `mcp.assemblyai.com`, `mcp.atlassian.com`, `mcp.attio.com`, `mcp.axiom.co`, `mcp.balldontlie.io`, `mcp.basecamp.com`, `mcp.beehiiv.com`, `mcp.bgpkit.com`, `mcp.bigdata.com`, `mcp.bird.com`, `mcp.bitquery.io`, `mcp.blockscout.com`, `mcp.box.com`, `mcp.brandfetch.io`, `mcp.browserless.io`, `mcp.buffer.com`, `mcp.buildkite.com`, `mcp.canva.com`, `mcp.carbone.io`, `mcp.cartesia.ai`, `mcp.chainstack.com`, `mcp.circleci.com`, `mcp.clerk.com`, `mcp.close.com`, `mcp.coinmarketcap.com`, `mcp.coinpaprika.com`, `mcp.context7.com`, `mcp.coresignal.com`, `mcp.craft.do`, `mcp.cryptoquant.com`, `mcp.ctrader.com`, `mcp.currents.dev`, `mcp.customerly.io`, `mcp.data.gouv.fr`, `mcp.deepl.com`, `mcp.deepwiki.com`, `mcp.deliverect.com`, `mcp.devcycle.com`, `mcp.dexpaprika.com`, `mcp.diffbot.com`, `mcp.digitalocean.com`, `mcp.docspring.com`, `mcp.draw.io`, `mcp.dropbox.com`, `mcp.dynadot.com`, `mcp.easyship.com`, `mcp.edgegap.com`, `mcp.elasticemail.com`, `mcp.evernote.com`, `mcp.everstake.com`, `mcp.evidence.so`, `mcp.exa.ai`, `mcp.extend.ai`, `mcp.fiber.ai`, `mcp.figma.com`, `mcp.firecrawl.dev`, `mcp.fly.io`, `mcp.gamma.app`, `mcp.geekflare.com`, `mcp.geonode.com`, `mcp.getstream.io`, `mcp.gleap.ai`, `mcp.globalping.io`, `mcp.gocardless.com`, `mcp.grafana.com`, `mcp.granola.ai`, `mcp.green-api.com`, `mcp.growsurf.com`, `mcp.guide.sonatype.com`, `mcp.heygen.com`, `mcp.himalayas.app`, `mcp.honeycomb.io`, `mcp.hubspot.com`, `mcp.hypeauditor.com`, `mcp.icons8.com`, `mcp.infobip.com`, `mcp.instasent.com`, `mcp.intercom.com`, `mcp.jam.dev`, `mcp.jotform.com`, `mcp.jumpseller.com`, `mcp.leadmagic.io`, `mcp.leonardo.ai`, `mcp.linear.app`, `mcp.linkup.so`, `mcp.listennotes.com`, `mcp.longbridge.com`, `mcp.lovable.dev`, `mcp.ludo.ai`, `mcp.lusha.com`, `mcp.mabl.com`, `mcp.make.com`, `mcp.mapbox.com`, `mcp.mem0.ai`, `mcp.mercadopago.com`, `mcp.mermaidchart.com`, `mcp.meteosource.com`, `mcp.miro.com`, `mcp.moderationapi.com`, `mcp.monday.com`, `mcp.mothership.com`, `mcp.mux.com`, `mcp.neon.tech`, `mcp.netlify.com`, `mcp.newrelic.com`, `mcp.newscatcherapi.com`, `mcp.ngrok.com`, `mcp.niftypm.com`, `mcp.notion.com`, `mcp.octoparse.com`, `mcp.onkernel.com`, `mcp.openagenda.com`, `mcp.openalex.org`, `mcp.openlayer.com`, `mcp.openweathermap.org`, `mcp.orangescrum.com`, `mcp.oxylabs.io`, `mcp.paddle.com`, `mcp.padlet.com`, `mcp.pagerduty.com`, `mcp.pandadoc.com`, `mcp.paypal.com`, `mcp.pentest-tools.com`, `mcp.piloterr.com`, `mcp.porkbun.com`, `mcp.port.io`, `mcp.posthog.com`, `mcp.postman.com`, `mcp.prisma.io`, `mcp.productboard.com`, `mcp.producthunt.com`, `mcp.prospeo.io`, `mcp.pscale.dev`, `mcp.puter.com`, `mcp.qase.io`, `mcp.railway.com`, `mcp.resend.com`, `mcp.rocketreach.co`, `mcp.rootly.com`, `mcp.runwayml.com`, `mcp.sanity.io`, `mcp.schooldigger.com`, `mcp.scispot.io`, `mcp.scorecard.io`, `mcp.scrapingbee.com`, `mcp.semgrep.ai`, `mcp.sentry.dev`, `mcp.senzing.com`, `mcp.serpapi.com`, `mcp.sherweb.com`, `mcp.shippo.com`, `mcp.sim.ai`, `mcp.slides.com`, `mcp.smartlead.ai`, `mcp.smartling.com`, `mcp.socialchamp.com`, `mcp.squareup.com`, `mcp.stackoverflow.com`, `mcp.steel.dev`, `mcp.storydoc.com`, `mcp.streamkap.com`, `mcp.string-db.org`, `mcp.stripe.com`, `mcp.supabase.com`, `mcp.suprsend.com`, `mcp.svc.cloud.microsoft`, `mcp.svelte.dev`, `mcp.svgator.com`, `mcp.talkjs.com`, `mcp.tallyfy.com`, `mcp.tavily.com`, `mcp.tigerdata.com`, `mcp.transform.unstructured.io`, `mcp.trunk.io`, `mcp.twelvedata.com`, `mcp.unione.io`, `mcp.upstash.com`, `mcp.uptimerobot.com`, `mcp.us-east4.gcp.keboola.com`, `mcp.vaadin.com`, `mcp.vercel.com`, `mcp.videodb.io`, `mcp.vincario.com`, `mcp.webflow.com`, `mcp.whimsical.com`, `mcp.whop.com`, `mcp.windsor.ai`, `mcp.wix.com`, `mcp.wordlift.io`, `mcp.workos.com`, `mcp.zapier.com`, `mcp.zenrows.com`, `mcp.zerobounce.net`, `mcp.zigpoll.com`, `mcp.zoom.us`, `observability.mcp.cloudflare.com`, `perception.microsoft.com`, `search-mcp.parallel.ai`, `sentinel.microsoft.com`, `structured-metadata.mcp.cloudinary.com`, `task-mcp.parallel.ai`, `video.mcp.cloudinary.com`, `www.comet.com`
