# Bons plans LEGO

Collecte les prix LEGO dans les flux des réseaux d'affiliation, garde l'historique dans SQLite, détecte les vraies baisses et les publie sur une chaîne Telegram. Les règles du projet sont dans [CLAUDE.md](CLAUDE.md).

## Essai rapide, sans aucun compte

```bash
pip install -r requirements.txt
python -m bonsplans --config exemples/config.demo.yaml --dry-run
```

La démo lit [exemples/flux_exemple.csv](exemples/flux_exemple.csv) (format Awin) et affiche les 3 messages qui seraient publiés.

## Mise en route

1. Copier `config.example.yaml` en `config.yaml` et `.env.example` en `.env`, puis remplir `.env` (token Telegram, clés). Ces deux fichiers sont ignorés par git.
2. `python -m bonsplans test-telegram` : vérifie que le bot peut publier dans la chaîne.
3. `python -m bonsplans catalogue` : importe depuis Brickset les sets des 3 dernières années (noms, EAN, prix publics). Quelques appels API seulement.
4. Dans `config.yaml`, coller l'URL du flux Awin (Toolbox > Create-a-Feed, CSV compressé gzip), remplacer la clé par `${AWIN_API_KEY}` et passer `actif: true`.
5. Lancer `python -m bonsplans --dry-run` jusqu'à ce que les messages soient bons, puis sans `--dry-run`.

## Commandes

| Commande | Effet |
|---|---|
| `python -m bonsplans` | Un passage : collecte, détection, publication |
| `python -m bonsplans --dry-run` | Affiche les publications sans rien envoyer ni enregistrer |
| `python -m bonsplans catalogue [--annees 2025 2026]` | Importe le catalogue Brickset |
| `python -m bonsplans test-telegram` | Envoie un message de test dans la chaîne |
| `python -m unittest` | Lance les tests |

Options : `--config chemin.yaml`, `-v` (journaux détaillés).
Codes retour : `0` tout va bien ; `1` un flux en échec (les autres ont été traités) ou configuration invalide ; `2` aucun flux actif n'a pu être lu (sans flux actif, simple avertissement et code `0`).

## Production sur le PC (Debian / Ubuntu Server)

```bash
sudo apt install python3-venv git sqlite3
git clone https://github.com/Atheoss/Radarabriques.git ~/Radarabriques
cd ~/Radarabriques
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
mkdir -p logs sauvegardes
```

Puis `crontab -e` :

```cron
# Un passage par heure (à la minute 17 pour éviter les heures pleines)
17 * * * * cd $HOME/Radarabriques && .venv/bin/python -m bonsplans >> logs/bonsplans.log 2>&1
# Sauvegarde quotidienne de la base, 30 jours gardés
30 4 * * * cd $HOME/Radarabriques && sqlite3 donnees/bonsplans.db ".backup sauvegardes/bonsplans-$(date +\%F).db" && find sauvegardes -name '*.db' -mtime +30 -delete
# Mise à jour hebdomadaire du catalogue Brickset
45 4 * * 0 cd $HOME/Radarabriques && .venv/bin/python -m bonsplans catalogue >> logs/bonsplans.log 2>&1
```

## Page de présentation (GitHub Pages)

[docs/index.html](docs/index.html) présente le projet aux réseaux d'affiliation et aux marchands : fonctionnement, exemple de publication, engagements, mention « lien affilié » et mentions légales. Elle n'a ni script ni police externe, et ne dépose donc aucun cookie.

1. Vérifier que l'adresse `radarabriques@gmail.com` et la chaîne `t.me/radarabriques` existent bien. Les mentions légales sont anonymes, ce qui n'est valable que pour un site non professionnel : en cas de micro-entreprise, y mettre le nom de l'éditeur et son numéro SIRET.
2. Pousser le dépôt sur GitHub. GitHub Pages est gratuit pour les dépôts publics ; les secrets restent hors de git grâce au `.gitignore`.
3. Dans le dépôt : Settings > Pages > Deploy from a branch, choisir `main` et le dossier `/docs`.
4. La page est en ligne à l'adresse `https://<compte>.github.io/<depot>/` : c'est l'URL à donner dans les candidatures.

Évite le mot « LEGO » dans le nom du dépôt ou d'un futur nom de domaine : la politique de LEGO envers les sites de fans l'interdit dans les noms de domaine.

## Fonctionnement

- **Identification du set** : par l'EAN si le catalogue Brickset est importé, sinon par le numéro trouvé dans le titre (en ignorant pièces, années et prix). Les accessoires « pour LEGO » (éclairages, vitrines, briques compatibles) sont écartés.
- **Historique** : une ligne par période de prix stable chez un marchand, ce qui garde la base petite.
- **Détection** : faite avant d'enregistrer le passage en cours, pour comparer au passé. Les seuils sont dans la section `detection` de `config.yaml`. Une remise de plus de 70 % est ignorée, car c'est probablement une erreur (mauvais set ou prix faux).
- **Prix public** : Brickset ne donne que les prix LEGO.com US, UK, CA et DE. Le prix DE en euros sert de référence ; `prix_publics_manuels` permet de le corriger set par set.
- **Robustesse** : un flux en panne est journalisé sans bloquer les autres ; les clés et le token sont masqués dans les journaux.

## À vérifier avec les vraies clés

- **Colonnes Awin** : le préréglage `google` lit le nouveau format des flux Awin (`title`, `price` « 36.99 EUR », `sale_price` et sa période, `availability`, `aw_deep_link`…) ; le préréglage `awin` lit l'ancien format Create-a-Feed (`product_name`, `search_price`, `aw_deep_link`…). Si un flux diffère, décrire ses colonnes dans `colonnes`.
- **Brickset** : le client suit la documentation de l'API v3. Le premier `catalogue` confirmera le format réel des réponses.

## Structure

```
bonsplans/
  __main__.py   ligne de commande
  config.py     config.yaml + .env
  flux.py       lecture des flux CSV/XML (gzip, zip), filtrage LEGO
  sets.py       numéro de set depuis le titre ou l'EAN
  brickset.py   catalogue et prix publics
  db.py         SQLite : sets, relevés, publications
  detection.py  règles de détection
  telegram.py   mise en forme et envoi
  passage.py    enchaînement d'un passage
  journal.py    journaux avec masquage des secrets
exemples/       flux et configuration de démonstration
tests/          tests unitaires et de bout en bout
```
