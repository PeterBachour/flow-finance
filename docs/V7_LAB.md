# V7 — laboratoire opérationnel (étape 11, incrément 1)

**Ce n'est pas une release ni une migration de production.** La V6 et son
service existant restent inchangés. Le seul nouveau point d'entrée est
`python3 -m app.v7_lab`. L'app Main, Docker Compose, version de production,
manifest et service worker actuels ne sont pas basculés vers V7.

Depuis le clone de test, installer les dépendances dans un venv si nécessaire.
Exemple sur une machine de développement, données fictives ou copie fermée
autorisée seulement :

```sh
python3 -m app.v7_lab
# ou, sur le Pi, avec une sauvegarde indépendante déjà vérifiée :
python3 -m app.v7_lab --backup "$HOME/flow-finance-backups/flow-20270101-120000-000001.db"
```

Le nom de sauvegarde est un exemple. Le module refuse flow.db, les liens et
les sauvegardes avec journal. Une nouvelle copie privée est créée dans un
dossier distinct à chaque lancement. Ne pas transférer la copie vers GitHub
ni le cloud si elle contient des données réelles. Le serveur se limite à
127.0.0.1:8013 ; sur iPhone utiliser un tunnel SSH local vers ce port. Ne pas
exposer ce serveur au réseau. Ouvrir http://127.0.0.1:8013/v7/ ; sans sauvegarde,
créer d'abord un compte de test dans les opérations existantes et l'inclure
dans le calcul du disponible (un seul compte EUR à ce stade).

## Recette
- Actualiser le solde comptabilisé du jour (historique manuel, aucun mouvement
  bancaire créé).
- Attester séparément le rapprochement et la couverture du calendrier,
  calculer le disponible, le point bas et la clôture conditionnelle ; absence
  d'attestation ou anomalie : aucun montant affiché.
- Saisir une dépense réellement débitée et absente du registre ; le solde
  bancaire observé n'est pas recalculé. Rapprocher de nouveau. Une nouvelle
  saisie de même montant/date sur ce compte est bloquée pour revue ; une
  répétition de la même requête est idempotente.
- Les écrans historiques (lien « opérations existantes ») permettent de
  tester les imports, modifications, catégorisation, échéances et patrimoine
  sur la copie. Le port est distinct et les mises à jour de production
  désactivées. Ces écrans ne sont pas encore une nouvelle interface V7 unifiée.
- Arrêter le processus avec Ctrl+C. La sauvegarde source reste intacte ; pour
  recommencer, lancer une nouvelle copie. Ne jamais substituer la copie à
  la base de production.

Tests :
```sh
python3 -m unittest discover -s tests -p 'test_cashflow_v7*.py'
pytest -q tests/test_v7_lab.py
node --check app/static/v7-lab.js
```

Étape 10 : la cohérence interne est testée sous données fictives. Le statut
JSON anonymisé `reviewed` du contrôle local sur les données réelles reste
nécessaire. Ne transmettre ni montants ni sauvegardes.

À poursuivre : intégration native V7 des parcours V6 (édition sécurisée
des mouvements, imports et leur revue, engagement, répartition de revenus,
virements et épargne), tests de navigation effective sur iPhone et PWA,
validation réelle et migration de release sur copie, critères et procédure
de déploiement/retour arrière. Pas de mise en production à ce stade.

## Incrément 2

- Saisie de flux datés (charges, entrées conditionnelles, virement, épargne
  et investissement) par compte, séparée du registre et du solde observé.
- Import natif de relevés et fiches de paie par lot, avec analyse, contrôle
  d'incohérence et confirmation distincte. L'analyse n'insère pas de transactions.
- Revue de 100 mouvements maximum par sélection exacte, avec empreinte de
  la prévisualisation : si les mouvements ou la classification changent,
  nouvelle revue obligatoire. Les débits et crédits de nature différente
  ne sont pas classés ensemble. Les anciennes règles d'auto-catégorisation
  restent disponibles via les parcours existants.
- Manifest et worker séparés, scope /v7/. Seuls les fichiers statiques de la
  page sont mis en cache ; les API et données ne sont jamais mises en cache
  par le worker V7. Le calcul et les écritures exigent une connexion locale.
  L'installation réelle iPhone reste à tester.

Le test d'intégration couvre l'analyse et la validation d'un CSV fictif, deux
mouvements à revoir, l'empreinte périmée, la répétition de requêtes et la
conservation du solde. Une fiche de paie réelle, la validation de la base réelle
et les parcours tactiles ne sont pas certifiés.

### Revue mensuelle manuelle
Si la projection bloque sur la mensualité manuelle identifiée à l'étape 10,
sélectionner la série de débit du compte et renseigner la première échéance
restant due (mois actuel ou suivant) ou confirmer sa fin sans impayé. Le
choix est strictement limité à la projection et n'écrit pas dans SQLite ;
les autres incohérences restent bloquantes. La projection rejette aussi
désormais les mouvements comptabilisés datés dans le futur.

## Simulation longue expérimentale (hors release de base)

Le nouveau calcul à horizon de 1 à 36 mois ne lit ni ne modifie SQLite.
Entrer les phases de flux de trésorerie souhaitées, avec premier et dernier
mois inclus. Exemple : revenu de remplacement jusqu'à mars, salaire à partir
d'avril, loyer jusqu'à juin, mensualité de crédit à partir de novembre, achats
fractionnés et versements d'épargne avec leur propre période. Les montants
restent des hypothèses saisies ; aucune estimation d'ARE, de taux, de TAEG
ou de fiscalité n'est calculée. Ne compter qu'une jambe d'un transfert sur
le compte analysé. La réserve est une protection, pas un débit mensuel.
Le point bas mensuel suppose les débits avant tous crédits : prudent mais
pas une prévision quotidienne. Une comparaison en mémoire est disponible
entre deux scénarios de même horizon. Actualiser les hypothèses avant de
prendre une décision réelle. Aucune sauvegarde de scénario dans le registre.

## Recette navigateur et décision de mise en service

Pour reproduire la recette automatisée sur un **nouveau compte fictif**
(lancer le serveur et le test sur la même machine) :

```sh
python3 -m app.v7_lab --demo
# autre terminal : Playwright et Chromium installés localement
node tests/v7_lab_browser.cjs
# ou CHROMIUM_EXECUTABLE=/chemin/chromium node tests/v7_lab_browser.cjs
```

Le test vérifie la projection, le solde, la dépense, le flux d'épargne, le
staging de relevé CSV, la revue groupée et le comparatif de scénario sur
36 mois. Il contrôle le débordement horizontal à six tailles et vérifie
que le cache PWA ne contient pas de réponse API. Cette recette utilise sa
propre base fictive, jamais une sauvegarde personnelle.

### Conditions restantes avant release
1. Obtenir le résultat anonymisé `{"status":"reviewed",...}` de l'étape 10
   sur le Pi ; absence de preuve = contrôle réel non validé.
2. Sur une sauvegarde locale fermée, lancer le laboratoire sur une nouvelle
   copie. Tester la cohérence du disponible et du calendrier après chaque
   création, modification et import, sans recopier la base en production.
3. Vérifier les parcours sur l'iPhone physique (Safari, installation écran
   d'accueil, clavier, actions accessibles, redémarrage, mise à jour et
   indisponibilité réseau). Le navigateur Chromium mobile ne suffit pas.
4. Recetter les fiches de paie PDF autorisées, les cas récurrents et les
   virements entre comptes, ainsi que l'édition de mouvements existants.
   Les chemins V6 existent sur la copie, mais la V7 native n'est pas encore
   un remplacement complet, notamment pour la répartition multi-comptes.
5. Pour une future mise en service seulement, choisir une cible de release,
   aligner version backend, frontend, manifest, worker et changelog,
   tester sauvegarde/entrée et retour arrière sur un clone distinct. Exiger
   l'accord explicite de l'utilisateur avant toute modification du service
   Raspberry Pi ou de la base réelle.

La recette automatisée ne certifie ni les données financières réelles, ni
l'exhaustivité des échéances. La branche est un candidat de laboratoire ;
la validation de mise en production reste distincte.

La correction de dépenses manuelles créées par V7 est maintenant disponible
avec une vérification explicite et un jeton de révision. Une opération
importée ou rapprochée d'une échéance ne peut pas être corrigée depuis ce
formulaire. La modification et la trace d'audit sont dans la même
transaction. Le solde observé reste indépendant.

**Recette exécutée** : Chromium headless, compte fictif, parcours de projection,
solde, création et correction, plan d'épargne, import CSV, revue exacte,
simulation et comparaison 36 mois ; six largeurs (320/375/393/430/768/1280 px)
sans débordement horizontal et vérification de l'absence de cache API PWA.
Ce test ne remplace pas Safari physique ni le parcours local sur les données
de Peter.

## Répartition du salaire sur la copie

Dans Projection V7, choisir le compte payeur et vérifier son rapprochement,
son budget quotidien et son calendrier. Déplier « Répartir mon salaire ».
Le salaire saisi doit déjà être crédité dans le solde. Il limite les
virements proposés et ne s'ajoute jamais au disponible.

Les comptes Flow actifs en euros sont proposés hors compte payeur.
Le solde de la copie est lu à la sélection et à nouveau avant le calcul.
La date doit correspondre au jour à Paris et à la projection. Un changement
de montant ou de date impose une nouvelle sélection. La lecture de la copie
ne synchronise pas la banque. Un compte externe peut être saisi à la main.

Indiquer le solde cible et les virements déjà réservés, encore absents du
solde comptabilisé. Ces virements restent déclaratifs. Le complément est
le maximum entre zéro et la cible diminuée du solde et des virements non reçus.
Les comptes sont servis dans l'ordre de saisie. Chaque complément consomme
le minimum du salaire reçu et du disponible V7 encore mobilisable.
Aucune opération ou réservation n'est créée. Changer de payeur réinitialise
les destinations. Vérifier les doublons entre comptes externes et comptes Flow.

Exemple fictif avec un plafond de 295 € et un salaire reçu de 3 200 €.
Le premier compte vise 1 200 € et dispose de 1 100 € après virements prévus.
Le second vise 300 € et part de zéro. Les compléments proposés sont de
100 € et 195 €. Il manque 105 € au second compte.

Test du calcul depuis la racine du dépôt avec `node tests/v7_allocation.cjs`.

### Rapprocher les virements sur la copie

Lancer la détection dans le laboratoire. Vérifier les deux comptes, les dates, les libellés et les montants avant de confirmer chaque paire. Deux comptes actifs en euros, des montants opposés au centime, un indice de virement de chaque côté et un écart maximal de trois jours sont nécessaires. Seules les écritures confirmées encore à examiner ou déjà identifiées comme internes sont candidates. Une correspondance multiple dans un sens ou dans l'autre reste en revue.

La confirmation revérifie la proposition sous verrou et relie les écritures sans modifier les soldes. En cas de conflit, relancer la détection. Aucun ordre bancaire. Test isolé avec `python3 -m unittest discover -s tests -p test_v7_transfers.py`.

### Suggestions de classement sur la copie

Dans la revue, charger les 100 premières opérations en attente. Une suggestion apparaît pour une dépense sur un compte actif en euros après deux dates distinctes de validation concordante dans cette version du laboratoire. Le libellé doit être identique hors casse et espaces, avec au moins quatre caractères. Les chiffres restent significatifs. Une contradiction parmi les exemples retenus bloque la suggestion. Les indices de virement, crédits et catégories patrimoniales sont écartés.

Le bouton par catégorie remplace la sélection parmi les lignes affichées. Vérifier les lignes, prévisualiser puis confirmer. Aucun classement au chargement. Les décisions automatiques des imports et les anciennes validations sans preuve explicite sont ignorées. La table v7_review_examples associe empreinte d'import, catégorie et nature dans la copie uniquement. Repartir d'une copie neuve efface cet apprentissage.

Tests avec `python3 -m unittest discover -s tests -p test_v7_learning.py`.

### Contrôle des prélèvements mensuels

Sur la copie, sélectionner un compte actif en euros puis contrôler les relevés. Lecture seule, sans impact sur le solde, le calendrier ou le disponible. Le contrôle rétrospectif examine les règles mensuelles actives validées et acceptées, hors virements. Il retient le dernier jour théorique dont la fenêtre de trois jours avant et après est close, en ramenant le 31 au dernier jour du mois si nécessaire. Il ne reconstitue pas la date de début du contrat. Vérifier les contrats récents et les changements de libellé.

Une alerte d'absence exige une couverture de toute la fenêtre par des imports terminés de qualité ok ou verified dont les soldes sont arithmétiquement cohérents. Un import terminé en anomalie sur la fenêtre suspend la conclusion. Deux absences successives invitent à contrôler le contrat. Une différence au-delà de tolerance_cents signale un changement. Les doublons restent à examiner.

Un libellé PRLV, PRELEVEMENT ou PRÉLÈVEMENT sans règle récurrente connue observé une fois par mois sur les trois derniers mois civils complets et couverts, avec six jours d'écart maximum entre les jours du mois, invite à vérifier le planning. La recherche ignore la casse et les espaces superflus. Elle ne rapproche pas les échéances ponctuelles ni les libellés variables. Tests avec `python3 -m unittest discover -s tests -p test_v7_debits.py`.
