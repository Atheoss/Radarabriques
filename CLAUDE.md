# CLAUDE.md — Projet « Bons plans LEGO »

## Objectif

Générer un petit revenu complémentaire (objectif : jusqu'à ~100 €/mois) grâce à un vieux PC qui tourne 24 h/24, en automatisant au maximum (~85-90 %) la détection et la publication de bons plans LEGO avec des liens affiliés.

Le projet a trois volets, à construire dans cet ordre :

1. **Chaîne Telegram de bons plans** : publication automatique des grosses baisses de prix avec lien affilié.
2. **Site de suivi de prix** : historique et graphiques par set, guides « quand acheter », monétisés par affiliation.
3. **(Plus tard) Automatisations pour commerces locaux** : projet séparé, hors de ce dépôt.

## Niche

LEGO, surtout la gamme adulte (Star Wars, Technic, Icons, Ideas…), parce que :

- les prix varient beaucoup (souvent -20 à -40 % sous le prix public) ;
- les collectionneurs sont nombreux et actifs ;
- le panier est élevé (50-500 €), donc la commission par vente est correcte ;
- il est facile d'en tirer du contenu (sets bientôt retirés du catalogue, historique des prix).

## Règles à respecter (non négociables)

- **Ne jamais scraper Amazon.** Le contrat Amazon Partenaires interdit l'accès automatisé au site, et le compte peut être fermé. Pour Amazon, n'utiliser que l'API officielle, qui n'est accessible qu'après quelques ventes.
- **Sources de prix autorisées** : les flux produits des réseaux d'affiliation (Awin « Create-a-Feed », etc.), les API officielles et les bases publiques de sets comme Brickset (avec une clé API gratuite).
- **Ne pas recopier les deals d'autres sites** (Dealabs…). On produit ses propres données de prix.
- **Mention « lien affilié » obligatoire** sur chaque publication et sur chaque page du site.
- **Aucun secret dans le code ni dans git** : token Telegram et clés API dans `config.yaml` ou `.env`, tous deux listés dans `.gitignore`.
- Respecter les limites de requêtes des flux et API (un passage par heure suffit).

## Architecture prévue

```
sources (flux affiliés CSV/XML, API)
   → collecte (Python, cron toutes les heures)
   → SQLite : historique des prix par set / marchand
   → règles de détection (remise vs prix public, plus bas prix sur 30 jours, délai entre deux posts)
   → publication Telegram (Bot API)
   → génération du site statique (graphiques) → hébergement gratuit (GitHub Pages, etc.)
```

- **Langage** : Python 3, avec peu de dépendances (`requests`, `pyyaml`).
- **Stockage** : SQLite (un seul fichier, facile à sauvegarder).
- **Planification** : cron ou timer systemd sur le PC (Debian/Ubuntu Server).
- **Configuration** : `config.yaml` (sets suivis, seuils, flux) et `config.example.yaml` versionné.
- **Identifiant d'un set** : son numéro LEGO (ex. `75313`), extrait du titre ou de l'EAN.

## Règles de détection (point de départ)

- Publier si le prix est **au moins 25 % sous le prix public**, ou **au moins 5 % sous le plus bas des 30 derniers jours** (à condition d'avoir au moins 7 jours d'historique).
- Ne retenir que les produits en stock.
- Pas deux publications sur le même set en moins de 72 h, sauf nouvelle baisse d'au moins 3 %.
- Au maximum 5 publications par passage, pour ne pas inonder la chaîne.

Ces seuils doivent rester configurables.

## Conventions

- Code et commentaires en français.
- Un mode `--dry-run` qui affiche les publications sans rien envoyer, à tester avant chaque mise en production.
- Un flux qui tombe en panne ne doit pas bloquer les autres : journaliser l'erreur et continuer.
- Logs simples sur la sortie standard (cron les redirige vers un fichier).

## Feuille de route

- [ ] Installer Linux sur le PC, puis Python et git
- [ ] Créer les comptes Awin (et autres réseaux) et Amazon Partenaires, puis postuler auprès des marchands jouets
- [ ] Créer le bot (@BotFather) et la chaîne Telegram
- [ ] Collecte des flux + historique SQLite
- [ ] Règles de détection + publication Telegram (tester d'abord en `--dry-run`)
- [ ] Mise en place du cron et des sauvegardes de la base
- [ ] Promotion de la chaîne (Reddit, Discord, forums LEGO)
- [ ] Site statique de suivi des prix + premiers guides
- [ ] Bilan après 3 mois : abonnés, clics, commissions et coût d'électricité (~10-18 €/mois)
