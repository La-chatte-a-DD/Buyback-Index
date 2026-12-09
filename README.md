# P/E des rachats crypto

Site qui classe les tokens crypto qui rachètent ou brûlent leur propre token, selon leur P/E :
**valorisation ÷ argent consacré aux rachats sur un an** (30 derniers jours × 12,2).

- `index.html` : la page (classement général + classement par catégorie)
- `data.json` : les données affichées
- `build.py` : le script qui recalcule `data.json` (Python, aucune bibliothèque à installer)
- `.github/workflows/update.yml` : relance `build.py` toutes les heures, gratuitement

Sources : DefiLlama (Holders Revenue) et CoinGecko (prix, market cap, FDV, offres).

## Mettre le site en ligne gratuitement (GitHub Pages)

1. Crée un compte sur github.com (gratuit) si tu n'en as pas.
2. En haut à droite : **+ → New repository**. Nom : `buyback-pe`. Coche **Public**. Clique **Create repository**.
3. Sur la page du dépôt, clique **uploading an existing file**. Glisse `index.html`, `data.json`, `build.py` et `README.md`, puis **Commit changes**.
4. Le fichier de mise à jour automatique : **Add file → Create new file**. Dans le nom, tape exactement
   `.github/workflows/update.yml` (les `/` créent les dossiers), colle le contenu du fichier `update.yml`, puis **Commit changes**.
5. Autorise la mise à jour automatique : **Settings → Actions → General → Workflow permissions** → coche
   **Read and write permissions** → **Save**.
6. Active le site : **Settings → Pages → Source : Deploy from a branch → Branch : main, dossier / (root)** → **Save**.
7. Teste la mise à jour : onglet **Actions → Mise à jour des données → Run workflow**. Au bout d'une minute, `data.json` est remplacé par des données fraîches.
8. Ton site est à l'adresse `https://TON-PSEUDO.github.io/buyback-pe/` (prêt 1 à 2 minutes après l'étape 6).

Ensuite, tout est automatique : les données sont recalculées toutes les heures.

## Tester sur ton PC

Dans le dossier, avec VS Code ou PowerShell :

```
python build.py
python -m http.server 8000
```

Puis ouvre http://localhost:8000 dans ton navigateur.

## Réglages dans build.py

- `MIN_30D` : rachats minimum sur 30 jours pour apparaître (20 000 $ par défaut)
- `PERP_OVERRIDE` : projets à classer de force dans « Perp DEX »
- `MECH_OVERRIDE` : mécanisme corrigé à la main quand la description de DefiLlama est trompeuse
  (`r` rachat, `rb` rachat + burn, `b` burn, `d` distribution)
