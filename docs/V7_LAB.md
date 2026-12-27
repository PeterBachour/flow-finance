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
