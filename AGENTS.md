# AGENTS.md — Buyback Index

Règles pour tout agent de code (Codex) qui travaille dans ce dépôt. Réponds en français, simplement.
Claude est chef de projet et relecteur ; Geoffrey décide ; tu exécutes.

## Le projet

Buyback Index est un site gratuit qui classe les tokens crypto dont une part mesurable des revenus revient aux détenteurs : rachat, burn, distribution aux stakers ou autre mécanisme vérifiable on-chain.
Il répond à la question « Qui rachète ses tokens, et combien ? » : classement par montant racheté, brûlé ou versé sur 30 jours
(ordre d'ouverture), second tri par P/E (valorisation ÷ rachats annuels), et une fiche de faits par projet, sans jugement.
La note sur 100 est en pause depuis le 31/12/2026 et n'est plus affichée ; ses calculs restent dans `recherche/`.
Devise du site : « Don't trust, verify ».

Le site est en ligne sur GitHub Pages (https://la-chatte-a-dd.github.io/Buyback-Index/), dépôt public, branche `main`.

## Fichiers

| Fichier | Rôle | Qui le modifie |
| --- | --- | --- |
| `index.html` | Toute la page : HTML, CSS et JavaScript dans un seul fichier | Toi, sur demande |
| `build.py` | Script Python qui recalcule `data.json` (DefiLlama + CoinGecko) | Toi, sur demande |
| `data.json` | Données de marché, régénérées toutes les heures par GitHub Actions | Personne à la main |
| `fiches.json` | Fiches projets rédigées et vérifiées par Claude et Geoffrey (textes, sources) | Jamais toi, sauf le format si demandé |
| `notes_e21.json` | Résultats de `recherche/notes_e21.py` ; la page n'y lit que l'offre en circulation, les montants gardés et qui peut les retirer | Personne à la main |
| `recherche/` | Scripts de mesure, saisies sourcées et tests | Sur demande |
| `.github/workflows/update.yml` | Lance `python build.py` toutes les heures | Seulement sur demande explicite |
| `README.md` | Présentation publique du site, en anglais et en français | Sur demande |
| `AGENTS.md` | Ce fichier | Jamais toi |

Format de `data.json` : `{"updated": ISO, "items": [[nom, symbole, groupe, catégorie, geckoId, slug, prix, var24h,
marketcap, fdv, %circulation, %brûlé, rachats30j, rachats7j, rachats30jPrécédents, mécanisme, méthodologie], ...]}`.
Format de `fiches.json` : `{"version", "maj", "grille", "fiches": [ {id, gecko_id, nom, symbole, secteur,
sources_revenus, resume, devenir{garde, texte}, score, score_detail[{critere, points, max, raison}], ratio_rachats_deblocages,
stock_bloque, equity{niveau, note, investisseurs_avec_equity}, equipe, alertes[], programme[], preuves[{label, valeur}],
sources[{label, url, type}], verifie_le, statut} ] }`. Le lien entre les deux fichiers se fait par `gecko_id` = `geckoId`. Les champs `sources_revenus`, `resume`, `ratio_rachats_deblocages`, `stock_bloque`, `equipe`, `equity.note`, `equity.investisseurs_avec_equity`, `alertes[]`, `programme[]`, `score_detail[].raison`, `preuves[].label` et `sources[].label` acceptent un texte ou un objet `{"fr", "en"}`, avec repli sur l’autre langue si la langue d’affichage manque.
Une fiche courte (`"format": "courte"`) remplace `ratio_rachats_deblocages`, `stock_bloque`, `equity`, `equipe` et les champs de score par `detention` (qui détient les tokens).
`devenir` est obligatoire dans chaque fiche (la page refuse le fichier sinon) : `texte` {"fr", "en"} dit ce que deviennent les tokens, sans point final,
et `garde` vaut `"non"` (brûlés ou versés aux détenteurs), `"attente"` (gardés en attendant un burn fait moins d'une fois par mois environ),
`"en_partie"` ou `"oui"` (gardés par le projet). Même règle pour tous les projets ; contrôle : `recherche/test_devenir.py`.
Clé `frais` de `data.json`, à côté de `items` : `{geckoId: [frais, revenus, montant reversé d'après DefiLlama]}` en dollars sur 30 jours, pour le bloc « Où vont 100 $ de frais ? ».
Champ `frais` de chaque fiche : `service` (qui fournit le service), ou `sans` (pourquoi le partage n'est pas affiché) ; en option `autre_token`, `reste`, `ecart`, `note`. Contrôle : `recherche/test_frais.py`.
Champ facultatif `frais.detail` des fiches : `sources` (noms des produits chez DefiLlama) et `parts` (`libelles` de DefiLlama, `nom` FR/EN du groupe qui touche l'argent) ; même règle pour tous : au moins deux groupes de 0,50 $ ou plus sur 100 $.
Clé `detail` de `data.json` : `{geckoId: {libellé DefiLlama: dollars sur 30 jours}}`, écrite par le robot (`detail_du_service` dans `build.py`) ; la page ne montre le détail que s'il colle à 10 % près avec frais − revenus.

## Règles critiques (toujours)

1. **Ne jamais modifier les données** : ni le contenu de `fiches.json` (textes, sources, champ `devenir`), ni `data.json`
   à la main. Le code affiche les données, il ne les change pas, ne les arrondit pas de façon trompeuse et n'ajoute
   aucune note ni aucun score.
2. **Site statique et gratuit** : pas de framework, pas de bibliothèque JavaScript externe, pas d'étape de build,
   pas de serveur, pas de clé API ni aucun secret. `build.py` n'utilise que la bibliothèque standard de Python.
   Le format de `data.json` ne change pas sans demande explicite.
3. **Neutralité** : aucun texte d'opinion, de recommandation d'achat ou de vente, aucun adjectif « bon / mauvais »
   ni couleur verte / rouge pour juger un projet. Les mentions « Pas un conseil en investissement » et
   « Aucun lien de parrainage, et le site n'accepte aucun argent des projets affichés » restent visibles. Le classement suit uniquement les chiffres.

## Autres règles

- Mobile d'abord : tout doit être utilisable sur un écran de 375 px de large, sans survol (le survol n'est qu'un plus).
- Garder le style existant (refonte du 31/12/2026) : polices Bricolage Grotesque (titres, montants) + Figtree (texte), une seule mise en page et deux thèmes de couleurs, clair (bleu #2437D6, jaune #FFD84D, encre #10163F, fond blanc) et sombre (aubergine #21123A, lilas #9D86FF, abricot #FFB98A). Les couleurs passent toujours par les variables CSS du début de `index.html`, définies pour les deux thèmes ; pas de noir plein ni de dégradé. Tout changement se vérifie dans les deux thèmes.
- Barres : pleine = brûlé ou versé aux détenteurs, hachurée = gardé par le projet au moins en partie, contour vide = pas encore vérifié. Jamais une couleur pour juger.
- Nommer chaque chiffre : « market cap », « FDV », « rachats sur 30 jours » ; ne pas écrire « valeur » ou « montant » seuls dans le classement. Garder le terme « P/E », sans le traduire en « années de rachats » ni en « rachats pour 100 $ ».
- Accessibilité : boutons et liens au clavier, contrastes suffisants, `aria-*` sur les panneaux.
- Anglais par défaut, français complet ; toutes les phrases de l'interface sont dans l'objet de traductions par langue (une langue sans traduction affiche l'anglais avec un bandeau « coming soon »).
- N'installe rien. Ne touche pas aux réglages GitHub (Pages, Actions, permissions).
- Pas de commit direct sur `main` : propose une pull request.
- En cas d'imprévu ou de doute sur une règle : t'arrêter et l'expliquer.

## Tester

```
python build.py
python -m http.server 8000
```
puis ouvrir http://localhost:8000 (ordinateur et largeur 375 px, thèmes clair et sombre). Tests : `python -m unittest` dans `recherche/` et dans `archivage/`. `build.py` a besoin d'Internet ; s'il échoue
faute de réseau, tester avec le `data.json` déjà présent et le signaler.
