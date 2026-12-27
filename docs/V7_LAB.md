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
