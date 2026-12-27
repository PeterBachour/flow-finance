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

## Lecture seule d'une simulation SQLite

Ce second mode emprunte le même parcours que
[la comparaison sur copie](V7_CASHFLOW.md). Il génère une page autonome.
Il ne sert aucune route et n'ouvre aucune connexion depuis le navigateur.
Le navigateur ne reçoit ni base, ni libellés, ni identifiants de lignes.
Les montants sont remplacés et les dates deviennent des jours relatifs.
La structure des échéances reste potentiellement identifiable. Conserver
la page en privé et ne jamais la versionner.

Le remplacement des montants ne conserve ni les proportions ni le niveau
du solde. Un déficit simulé ne permet aucune conclusion sur le compte réel.
Le rapprochement, la couverture et le budget de 15 € par jour sont des
hypothèses du scénario synthétique. Le calcul du plafond porte sur tout
l'horizon et la clôture sur les seuls jours du mois courant. Le jour de
départ est J0. La courbe présente les débits avant les crédits.

### Essai sur le poste local

Depuis la racine de la branche V7, utiliser une sauvegarde indépendante,
fermée et autorisée, produite par le script de sauvegarde Flow.
Exemple de commande avec un nom fictif à adapter.

```sh
python3 -m maintenance.preview_cashflow_v7 \
  --backup "$HOME/flow-finance-backups/flow-20270101-120000-000001.db" \
  --as-of 2027-01-01
```

- Sans option, seul un diagnostic JSON est imprimé. Un résultat
  `preview=dry_run` indique que la page a pu être construite en mémoire.
- Pour enregistrer une page locale, ajouter
  `--apply --output "$HOME/Flow_V7_Lecture.html"`. Le fichier doit être
  nouveau et privé. Une destination existante est refusée. Ouvrir la page
  directement dans le navigateur, sans exposer de serveur à Internet.
- En cas de blocage, aucune page de secours n'est créée. Un ancien fichier
  reste inchangé. Vérifier `preview=created` avant d'interpréter le résultat.
- Pour une copie périmée, `--observe-balance` permet une observation locale
  vérifiée à la date de référence. Ajouter `--review-manual` uniquement pour
  la série manuelle déjà identifiée et vérifiée. Ces deux options suivent
  les mêmes règles et invites privées que la comparaison V7. Une date ou un
  solde incertain impose d'interrompre le test. Ne transmettre aucune saisie.
- Une confirmation temporaire et un solde de copie périmé restent signalés
  en haut de la page. Fermer le fichier termine la simulation. La copie
  SQLite et la V6 ne sont jamais modifiées.

Les actions de saisie et de rapprochement sont absentes. Le test d'achat
est un calcul éphémère. L'onglet Mouvements liste uniquement les flux retenus
pour la prévision. Il ne restitue pas l'historique bancaire.

### Non-régression

```sh
python3 -m unittest discover -s tests -p 'test_cashflow_v7*.py'
```

Les tests couvrent le refus de la base active et des fichiers annexes,
la lecture seule, la conservation de la copie octet par octet, le blocage
des doublons, la revue manuelle temporaire, la confidentialité du JSON,
la protection contre l'écrasement et la distinction entre clôture à J+5
et horizon à J+29 sur une copie intégralement fictive.

## Contrôle privé des montants sur sauvegarde

`maintenance.local_cashflow_v7` est indépendant de l'export fictif.
Il lit une copie fermée avec le lecteur SQLite V7, sans réécriture des
montants, sans démarrage de la production et sans export HTML. Il ne faut
pas utiliser la commande de partage de la démo pour des données réelles.

### Mode terminal depuis un téléphone

Utiliser un terminal SSH privé sans enregistrement de session, sur une
copie autorisée et à jour. Adapter le nom de l'exemple ci-dessous.

```sh
python3 -m maintenance.local_cashflow_v7 \
  --backup "$HOME/flow-finance-backups/flow-20270101-120000-000001.db"
```

1. Si une unique mensualité manuelle est en attente, contrôler le montant
   et le jour. Saisir la première date encore due ou FIN seulement si la
   série est terminée sans impayé. En cas de doute, interrompre le contrôle.
2. Saisir la date du jour à Paris puis le solde comptabilisé observé à cette
   date. L'ancien solde de la copie est écarté uniquement en mémoire.
   Le budget quotidien est saisi explicitement. Les deux montants sont masqués.
3. Donner la dernière date effectivement vérifiée. Le calcul demande au moins
   la fin du mois et trente jours inclus et peut aller jusqu'au prochain
   revenu structurant. Si la date est insuffisante, vérifier le calendrier
   avant de relancer. Aucune couverture ne doit être inventée.
4. Saisir RAPPROCHE seulement après contrôle des écritures comptabilisées
   auprès de la banque. Vérifier la liste privée et les opérations nouvelles
   depuis la sauvegarde, les paiements déjà débités, les impôts, le budget
   restant du jour et les changements de revenus. Si une échéance manque,
   est en double ou porte une mauvaise date, interrompre avec Entrée.
5. VALIDE atteste cette revue pour une session. Le moteur reconstitue aussi
   les soldes quotidiens à partir des flux sélectionnés. Il ne peut pas
   détecter par ce calcul seul un prélèvement totalement absent de la copie.
6. Fermer avec Entrée. Seule la ligne JSON finale sans montants est partageable.
   La vue utilise l'écran alternatif du terminal. Selon le client SSH, des
   informations privées peuvent subsister dans l'historique ou les captures.

Le statut `reviewed` confirme la cohérence interne et les attestations saisies.
Il ne certifie pas l'exhaustivité bancaire. La comparaison masquée V6/V7 ne
valide pas ces montants et aucune donnée n'est renvoyée à la V6.

### Vue navigateur facultative

Le mode terminal suffit. Si le client SSH permet un transfert de port local,
lier **sur le téléphone** 127.0.0.1:8012 à **sur le Raspberry Pi**
127.0.0.1:8012 via SSH. Garder la session active. Ajouter `--web` à la commande
de contrôle. Après la revue, ouvrir http://127.0.0.1:8012/ dans le navigateur
du téléphone et saisir le code privé du terminal. Ne pas exposer le port au
réseau local et ne jamais transmettre le code, la page ou une capture.

Le serveur écoute uniquement sur la boucle locale du Pi. Il sert une page
en mémoire une seule fois après contrôle du code, avec cinq tentatives et
deux minutes au maximum. La vue se ferme après cinq minutes ou au passage
en arrière-plan. Fermer l'onglet après usage. Sans tunnel SSH disponible,
conserver le mode terminal.
