# Flow V7 — Démonstration du mois de janvier 2027

Cette démonstration isolée utilise exclusivement des exemples fictifs.
Elle ne charge ni l'application FastAPI V6, ni son service worker, ni SQLite.
Aucun déploiement, accès bancaire ou rapprochement réel. Toutes les saisies
sont perdues au rechargement. Ne saisir aucune donnée personnelle.

## Essai local

Depuis la racine du dépôt avec les dépendances Python de Flow installées,
choisir un mode.

- Avec serveur local, lancer `python3 -m uvicorn app.preview_v7:app --host 127.0.0.1 --port 8011`
  puis ouvrir `http://127.0.0.1:8011/`. Chaque modification envoie le scénario fictif
  complet à `POST /scenario`. Aucun état de session côté serveur. Les dépenses
  du jour sont des totaux par catégorie, une nouvelle saisie remplace la précédente.
- Hors ligne, lancer `python3 -m app.preview_v7 > /tmp/Flow_V7_Demo.html`
  et ouvrir ce fichier dans un navigateur avec JavaScript. Les projections de
  `cashflow_v7.calculate_cashflow` sont intégrées à la génération. Les deux soldes
  initiaux, le total courant de 10 € et le montant hors budget de 100 € sont
  prédéfinis. Le montant du test d'achat reste libre. Ne pas versionner l'export.

Le solde initial précède les opérations de la démo. Confirmer une opération la
déplace à la date de référence, le 1er janvier, et retire sa réservation ou sa
prévision. Pour revenir au début, choisir **Démo → Mois standard**.
Les dates et montants servent uniquement à tester l'interface.

## Vérifications manuelles

Chaque ligne part du mois standard réinitialisé.

| Action | Résultat attendu |
| --- | --- |
| Accueil → Voir le calcul | 3 400 € moins 2 340 € de sorties et 300 € de réserve donnent 760 €. Après 465 € de quotidien, il reste 295 €. |
| Tester un achat de 400 € | Manque de 105 € sans revenu futur. Point bas prévu de 240 €. Fermer conserve le plafond de 295 €. |
| Compte commun → Marquer comme débité | Le solde baisse à 2 200 €. Les débits restants passent à 1 140 €. Le plafond reste à 295 €. Annuler depuis Mouvements → Passés. |
| Ajouter 10 € de vie courante | La dépense réduit aussi le budget restant du jour. Le plafond reste à 295 €. |
| Ajouter 100 € hors budget | Le plafond tombe à 195 €. |
| Prévoir → Salaire → Marquer comme crédité | La prévision du 28 disparaît. La clôture reste à 3 795 €. |
| Démo → Risque de découvert | Réserve entamée dès le 10, premier découvert le 21, minimum de −160 € le 28 avant crédit, clôture de 2 995 €. |
| Démo → Solde ancien ou Calendrier incomplet | Aucun plafond ni simulation avant correction fictive du solde ou du calendrier. |

Les prévisions supposent 15 € par jour et le versement du salaire prévu,
sauf dans les montants explicitement calculés sans revenu futur. Un achat
supplémentaire est un débit immédiat qui décale tous les soldes suivants.
La simulation ne crée aucune opération. Le manque correspond au montant à
couvrir pour protéger la réserve sans anticiper le revenu annoncé.

## Contrôles automatisés

```sh
python3 -m unittest discover -s tests -p test_preview_v7.py
python3 -m app.preview_v7 > /tmp/Flow_V7_Demo.html
node tests/preview_v7_ui.cjs /tmp/Flow_V7_Demo.html
```

Le test Python contrôle l'API et reconstruit les soldes des 31 jours des
2 048 combinaisons du fichier autonome. Deux autres états bloquent le calcul.
Le test Node exécute le script embarqué avec un DOM simulé.

### Recette dans un navigateur

Depuis la racine du dépôt, servir uniquement la démo et la page de test.

```sh
preview_dir=$(mktemp -d) &&
python3 -m app.preview_v7 > "$preview_dir/Flow_V7_Demo.html" &&
cp tests/preview_v7_browser.html "$preview_dir/index.html" &&
python3 -m http.server 8012 --bind 127.0.0.1 --directory "$preview_dir"
```

Ouvrir `http://127.0.0.1:8012/` et choisir **Tester tous les formats**.
La recette contrôle les dimensions effectives, les débordements horizontaux,
les cibles interactives de 44 px, le menu bas et les actions principales.
Les 18 états incluent les quatre vues, les échéances dépliées, les dialogues
et les deux blocages. Le résultat attendu est de 126 états sans alerte.

Contrôles spécifiques sur le mois fictif réinitialisé.

- L'accueil détaille 2 190 € sur cinq lignes puis 150 € sur deux lignes
  dépliables. Les sept lignes doivent expliquer les 2 340 € de sorties.
- Le lecteur de la courbe annonce le 28 janvier les soldes avant crédit
  (640 €) et en clôture (3 840 €). Le solde au 31 janvier est de 3 795 €.
- Pour 400 €, le solde de fin de mois sans revenu futur vaut 195 €.
  Il manque donc 105 € pour protéger les 300 € de réserve.
- Avec le salaire attendu le 28, un achat de 640 € amène le minimum à
  zéro. À 640,01 €, le premier découvert survient le 28 janvier.

Recette exécutée dans Chrome aux formats 320 × 568, 375 × 667, 393 × 852,
430 × 932, 768 × 1 024, 861 × 780 et 1 280 × 900. Ces mesures en pixels CSS
ne valident ni Safari sur appareil physique, ni le clavier tactile, ni
VoiceOver, ni le temps de compréhension par une personne.

## Limites de cette étape

Un seul compte payeur et un seul mois. Les destinataires des virements
n'ont pas de solde propre. Aucun import, rattachement bancaire, mode PWA
installable ou prévision pluriannuelle. Les résultats d'une comparaison
V6/V7 sur données transformées ne certifient pas le solde de la sauvegarde.
Les conditions de raccordement de [V7_CASHFLOW.md](V7_CASHFLOW.md) restent
applicables. L'arrêt de la démonstration ne demande aucune migration.
