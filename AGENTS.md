# AGENTS.md — Buyback Index

Règles pour tout agent de code (Codex) qui travaille dans ce dépôt. Réponds en français, simplement.
Claude est chef de projet et relecteur ; Geoffrey décide ; tu exécutes.

## Le projet

Buyback Index est un site gratuit qui classe les tokens crypto dont une part mesurable des revenus revient aux détenteurs : rachat, burn, distribution aux stakers ou autre mécanisme vérifiable on-chain.
Il affiche pour chaque projet un P/E (valorisation ÷ rachats annuels) et un « score de soutien du token » sur 100,
calculé avec une grille publique. Devise du site : « Don't trust, verify ».

Le site est en ligne sur GitHub Pages (https://la-chatte-a-dd.github.io/Buyback-Index/), dépôt public, branche `main`.

## Fichiers

| Fichier | Rôle | Qui le modifie |
| --- | --- | --- |
| `index.html` | Toute la page : HTML, CSS et JavaScript dans un seul fichier | Toi, sur demande |
| `build.py` | Script Python qui recalcule `data.json` (DefiLlama + CoinGecko) | Toi, sur demande |
| `data.json` | Données de marché, régénérées toutes les heures par GitHub Actions | Personne à la main |
| `fiches.json` | Fiches projets rédigées et vérifiées par Claude et Geoffrey (scores, textes, sources) | Jamais toi, sauf le format si demandé |
| `.github/workflows/update.yml` | Lance `python build.py` toutes les heures | Seulement sur demande explicite |
| `README.md` | Guide de mise en ligne | Sur demande |
| `AGENTS.md` | Ce fichier | Jamais toi |

Format de `data.json` : `{"updated": ISO, "items": [[nom, symbole, groupe, catégorie, geckoId, slug, prix, var24h,
marketcap, fdv, %circulation, %brûlé, rachats30j, rachats7j, rachats30jPrécédents, mécanisme, méthodologie], ...]}`.
Format de `fiches.json` : `{"version", "maj", "grille", "fiches": [ {id, gecko_id, nom, symbole, secteur,
sources_revenus, resume, score, score_detail[{critere, points, max, raison}], ratio_rachats_deblocages,
stock_bloque, equity{niveau, note, investisseurs_avec_equity}, equipe, alertes[], programme[], preuves[{label, valeur}],
sources[{label, url, type}], verifie_le, statut} ] }`. Le lien entre les deux fichiers se fait par `gecko_id` = `geckoId`. Les champs `sources_revenus`, `resume`, `ratio_rachats_deblocages`, `stock_bloque`, `equipe`, `equity.note`, `equity.investisseurs_avec_equity`, `alertes[]`, `programme[]`, `score_detail[].raison`, `preuves[].label` et `sources[].label` acceptent un texte ou un objet `{"fr", "en"}`, avec repli sur l’autre langue si la langue d’affichage manque.

## Règles critiques (toujours)

1. **Ne jamais modifier les données** : ni le contenu de `fiches.json` (scores, points, textes, sources), ni `data.json`
   à la main. Le code affiche les données, il ne les change pas, ne les arrondit pas de façon trompeuse et ne recalcule
   jamais un score.
2. **Site statique et gratuit** : pas de framework, pas de bibliothèque JavaScript externe, pas d'étape de build,
   pas de serveur, pas de clé API ni aucun secret. `build.py` n'utilise que la bibliothèque standard de Python.
   Le format de `data.json` ne change pas sans demande explicite.
3. **Neutralité** : aucun texte d'opinion, de recommandation d'achat ou de vente, aucun adjectif « bon / mauvais »
   ni couleur verte / rouge pour juger un projet. Les mentions « Pas un conseil en investissement » et
   « Liens affiliés sans effet sur le classement » restent visibles. Le classement suit uniquement les chiffres.

## Autres règles

- Mobile d'abord : tout doit être utilisable sur un écran de 375 px de large, sans survol (le survol n'est qu'un plus).
- Garder le style existant (refonte du 11/12/2026) : polices Space Grotesk (titres) + Inter (texte), fond clair #F6F7FB, texte #12162B, accent bleu #3B5BFF, accent secondaire #14B8A6 réservé au logo et au badge Beta, cartes arrondies, pas de noir plein ni de dégradé.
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
puis ouvrir http://localhost:8000 (ordinateur et largeur 375 px). `build.py` a besoin d'Internet ; s'il échoue
faute de réseau, tester avec le `data.json` déjà présent et le signaler.
