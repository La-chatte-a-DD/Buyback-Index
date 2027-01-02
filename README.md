# Buyback Index

**Who buys back their tokens, and how much?** → **https://la-chatte-a-dd.github.io/Buyback-Index/**

[English](#english) · [Français](#français)

## English

Buyback Index is a free, independent and neutral website. It shows how much crypto projects spend on buying back their tokens, burning them or paying their holders, and what happens to those tokens.

- **Ranking**: amounts over the last 30 days, largest first. It can also be sorted by P/E (the token's value divided by one year of buybacks).
- **Sectors**: the same projects, grouped by main activity.
- **Profiles**: one page per project, with facts and sources. Where the money comes from, where $100 of fees goes, what happens to the tokens, who can withdraw them.

The site gives no score, no opinion and no investment advice. It has no affiliate links and accepts no money from the projects listed. The same rules apply to every project.

### Where the figures come from

- **DefiLlama**: fees, revenue and amounts returned to holders.
- **CoinGecko**: prices, market cap, FDV and supply.
- **Blockchains**: our own readings. When a reading is precise enough and differs by more than 10% from DefiLlama's figure, it replaces that figure.

The full rules, the exceptions and the limits are on the site's [Method](https://la-chatte-a-dd.github.io/Buyback-Index/#/method) page.

### Check it yourself

| File | What it contains |
| --- | --- |
| `index.html` | The whole page (HTML, CSS and JavaScript), with no framework |
| `data.json` | The figures shown, recalculated every hour |
| `build.py` | The script that calculates `data.json` |
| `fiches.json` | The project profiles and their sources |
| `notes_e21.json` | Who can withdraw the tokens held, and the supply in circulation over up to a year |
| `onchain.json`, `verifs.json` | Figures read on-chain by the robot, and the contracts checked |
| `recherche/` | On-chain measurement scripts, their results and tests |
| `archivage/` | One archive per day, and the list of profiles to check again |

We tested a score out of 100, then set it aside: the site no longer shows it. Old scores remain in `fiches.json`, `notes_e21.json` and `recherche/`, and should not be used.

Found a mistake? [Open an issue](https://github.com/La-chatte-a-DD/Buyback-Index/issues) with the project's name and a source.

### Run it on your computer

Python 3.12 or later is enough, with nothing else to install.

```
python build.py
python -m http.server 8000
```

Then open http://localhost:8000. The first command recalculates the figures. It needs the Internet and can take several minutes; skip it to use the figures already in the repository.

The site loads its fonts from Google Fonts and counts visits with Cloudflare Web Analytics.

The code and the rules for changing it ([AGENTS.md](AGENTS.md)) are in French.

### Rights

© 2027 Buyback Index. All rights reserved. The code is public so that everyone can check the figures; no licence to reuse it is granted, beyond what GitHub's terms allow on GitHub itself. Market data comes from DefiLlama and CoinGecko and remains subject to their terms.

## Français

Buyback Index est un site gratuit, indépendant et neutre. Il montre combien les projets crypto consacrent au rachat de leurs tokens, à leur destruction (burn) ou aux versements à leurs détenteurs, et ce que deviennent ces tokens.

- **Classement** : les montants des 30 derniers jours, les plus gros d'abord. On peut aussi trier par P/E (la valeur du token divisée par un an de rachats).
- **Secteurs** : les mêmes projets, rangés par activité principale.
- **Fiches** : une page par projet, avec des faits et leurs sources. D'où vient l'argent, où vont 100 $ de frais, ce que deviennent les tokens, qui peut les retirer.

Le site ne donne ni note, ni avis, ni conseil en investissement. Il n'a aucun lien de parrainage et n'accepte aucun argent des projets affichés. Les mêmes règles s'appliquent à tous les projets.

### D'où viennent les chiffres

- **DefiLlama** : frais, revenus et montants reversés aux détenteurs.
- **CoinGecko** : prix, market cap, FDV et nombre de tokens.
- **Blockchains** : nos propres lectures. Quand une lecture est assez précise et s'écarte de plus de 10 % du chiffre de DefiLlama, elle le remplace.

Les règles complètes, les exceptions et les limites sont sur la page [Méthode](https://la-chatte-a-dd.github.io/Buyback-Index/?lang=fr#/method) du site.

### Vérifier soi-même

| Fichier | Ce qu'il contient |
| --- | --- |
| `index.html` | Toute la page (HTML, CSS et JavaScript), sans framework |
| `data.json` | Les chiffres affichés, recalculés toutes les heures |
| `build.py` | Le script qui calcule `data.json` |
| `fiches.json` | Les fiches des projets et leurs sources |
| `notes_e21.json` | Qui peut retirer les tokens gardés, et le nombre de tokens en circulation sur un an au plus |
| `onchain.json`, `verifs.json` | Les chiffres lus on-chain par le robot, et les contrats contrôlés |
| `recherche/` | Les scripts de mesure on-chain, leurs résultats et les tests |
| `archivage/` | Une archive par jour, et la liste des fiches à relire |

Nous avons testé une note sur 100, puis nous l'avons mise de côté : le site ne l'affiche plus. D'anciennes notes restent dans `fiches.json`, `notes_e21.json` et `recherche/` ; elles ne doivent pas être utilisées.

Une erreur ? [Ouvrez un ticket](https://github.com/La-chatte-a-DD/Buyback-Index/issues) avec le nom du projet et une source.

### Lancer le site sur son ordinateur

Python 3.12 ou plus récent suffit, sans rien installer d'autre.

```
python build.py
python -m http.server 8000
```

Ouvrez ensuite http://localhost:8000. La première commande recalcule les chiffres. Elle a besoin d'Internet et peut prendre plusieurs minutes ; on peut la sauter pour garder les chiffres déjà présents dans le dépôt.

Le site charge ses polices depuis Google Fonts et compte ses visites avec Cloudflare Web Analytics.

Les règles pour modifier le code sont dans [AGENTS.md](AGENTS.md).

### Droits

© 2027 Buyback Index. Tous droits réservés. Le code est public pour que chacun puisse vérifier les chiffres ; aucune licence de réutilisation n'est accordée, au-delà de ce que les conditions de GitHub permettent sur GitHub même. Les données de marché viennent de DefiLlama et de CoinGecko et restent soumises à leurs conditions.
