# Flow Finance 7.0.0-rc.1 · Recette isolée

Branche `feat/v7-cashflow-core`, départ `76027e7`. Utiliser une machine de recette, une origine et un répertoire dédiés. Ne pas monter un volume de production, utiliser une base bancaire réelle ou lancer le helper historique. Le laboratoire reste un processus distinct.

Pour une répétition fondée sur la structure d’une sauvegarde fermée, suivre [la procédure de reconstruction privée V6.6.10](V6_ANONYMISATION.md). Seule la fixture reconstruite entre dans les conteneurs.

## Démarrage local avec Python

Depuis une copie dédiée de la branche, dans un environnement virtuel Python 3.12 activé, installer les dépendances avec `python -m pip install -r requirements.txt`. Sous PowerShell, choisir une nouvelle base synthétique et fournir le secret uniquement au processus de recette.

```powershell
$env:FLOW_DB_PATH = Join-Path $env:TEMP ("flow-rc-" + [guid]::NewGuid() + ".sqlite")
$env:FLOW_ORIGIN = "http://127.0.0.1:8010"
$env:FLOW_PASSWORD = Read-Host "Secret ASCII aléatoire de 20 caractères minimum" -MaskInput
python -m uvicorn app.main:app --host 127.0.0.1 --port 8010 --no-access-log
```

Ouvrir http://127.0.0.1:8010/ avec le compte `flow`. Garder le même chemin pour tester les redémarrages. Sans mot de passe valide, les ressources protégées renvoient 503. Le GET public `/api/health` indique seulement la vie du serveur et sa version. Vérifier séparément la connexion et `/api/accounts`. Les clients HTTP doivent fournir Basic et, pour toute écriture, un en-tête Origin identique à FLOW_ORIGIN. Toute origine fournie doit correspondre. Hors boucle locale, exiger HTTPS avec un proxy de confiance conservant Host et transmettant le schéma. Ne pas exposer directement le service. Utiliser un profil de navigateur privé dédié et le fermer après la recette.

## Variante Docker à valider

Sur un hôte de recette vierge uniquement, vérifier que le nom de conteneur flow-finance et le port 8010 sont libres. Dans une copie neuve, vérifier que ./data est absent ou réservé aux fixtures. Renseigner FLOW_PASSWORD hors Git et conserver FLOW_ORIGIN ci-dessus. Lancer `docker compose -p flowrc config --quiet`, puis `docker compose -p flowrc up -d --build`. Vérifier `docker compose -p flowrc ps`, la santé et la connexion. Le port est publié sur la boucle locale. Aucun montage du helper. Les demandes de mise à jour sont bloquées même si une ancienne variable les active. La version est choisie par l'opérateur. Aucun changement de branche automatique.

## Contrôles de recette

1. Vérifier l'accueil V7, la navigation vers /legacy/ et le retour. Le manifeste et le worker sont à la racine. Vérifier après une mise à niveau que les anciens caches de version Flow ont disparu et qu'aucune réponse API n'est enregistrée. Hors ligne, seule l'interface peut rester accessible.
2. Sur base vierge, créer un compte courant puis confirmer explicitement le périmètre de la réserve globale. Un périmètre existant ne peut pas être remplacé par cette action. Si plusieurs comptes sont déjà inclus, la projection reste bloquée. Aucun chargement automatique du snapshot Notion.
3. Vérifier le refus sans solde daté, avec date future, solde de plus de sept jours, rapprochement non confirmé ou calendrier insuffisant. La date de référence est celle de Paris. Les confirmations de rapprochement et de calendrier restent déclaratives. Le tableau de situation ne certifie pas le disponible.
4. Analyser puis confirmer un lot synthétique. Le report utilise la date de clôture explicite du relevé, jamais celle du dernier mouvement. Vérifier arithmétique, qualité, fin de revue, absence de doublons et date strictement postérieure au solde enregistré. Une clôture ancienne garde son âge. Aucun rattrapage automatique des anciens imports sans date bancaire documentée. Vérifier le rejeu, la revue et la protection du solde manuel.
5. Pour le laboratoire uniquement, lancer `python -m app.v7_lab --demo` dans un second processus sur un hôte isolé, port 8013 libre. Utiliser http://127.0.0.1:8013/v7/. Le laboratoire écoute sur toutes les interfaces pour Docker et filtre les hôtes. Restreindre le réseau au poste local. Ne pas le publier sur l'origine de la RC.

## Sauvegarde et rollback de recette

Avant toute migration, arrêter les écritures. Relever le commit précédent, la configuration, les comptes, soldes datés, nombres de mouvements et séquences de la fixture. Exécuter sur la base de recette uniquement `python -m maintenance.backup_flow_database --db CHEMIN_FIXTURE --backup-dir DOSSIER_PRIVE`, puis répéter avec `--apply` après contrôle des chemins. Conserver la sauvegarde hors du dépôt avec accès privé. Contrôler son intégrité et tester la restauration vers un répertoire neuf avant de migrer.

En cas d'écart, arrêter Uvicorn ou utiliser `docker compose -p flowrc stop`. Conserver la base RC et ses journaux séparément. Relancer le code précédent depuis une copie distincte avec une copie restaurée de la sauvegarde dans un dossier vide. Ne jamais écraser flow.db, réutiliser les journaux SQLite d'une autre base ou supprimer des colonnes. Les écritures postérieures à la sauvegarde ne figurent pas dans la restauration. Les inventorier avant reprise. Vérifier `PRAGMA integrity_check` (ok), `PRAGMA foreign_key_check` (aucune ligne), les totaux et les dates relevés. Réinitialiser le worker et les caches de cette seule origine, puis contrôler la version et les écrans. Ne pas réactiver le helper.

## Résultats locaux du 27 décembre 2026

Windows, Python 3.12.14, Node 24.12.0, Edge sans fenêtre. Bases temporaires synthétiques uniquement.

- `python -m pytest -q --tb=short` avec PYTHONUTF8=1 et FLOW_DB_PATH temporaire neuf. **453 réussis, 19 xfail historiques, 0 échec inattendu, 1 avertissement**, 47,61 s. Les 19 contrats d'interface retirés figurent déjà dans tests/conftest.py. Avertissement de dépréciation AnyIO dans Starlette TestClient. Les assertions de mode Unix 0600 ne sont pas exécutées sous Windows.
- `python -m compileall -q app maintenance tests` et `node --check` sur sw.js, v4-ui.js et v7-lab.js réussis.
- `node --test tests/test_monthly_recurring_ui.cjs tests/test_quality_workbench_ui.cjs` a réussi 38 tests. `node tests/v7_allocation.cjs` a validé 11 répartitions et 9 destinations. `node tests/preview_v7_ui.cjs` avec le HTML produit par `python -m app.preview_v7` a validé les quatre onglets sur DOM simulé.
- `node tests/rc7_browser.cjs` avec Playwright, PYTHON et CHROMIUM_EXECUTABLE configurés. Parcours mobile 393 × 852 réussi sur port aléatoire, depuis une base vide jusqu'au refus missing_balance_date puis à la projection confirmée, au cache sans API et à la navigation V6.
- `node tests/v7_lab_browser.cjs` réussi sur une instance de démonstration temporaire créée avec create_app(..., demo=True, port=58137) et FLOW_TEST_LAB_PORT=58137. Port 8013 déjà occupé, service existant laissé intact. Dépense, correction, échéance, import CSV, revue, comparaison sur 36 mois, six largeurs de 320 à 1280 pixels et cache sans API.
- Les premiers essais ont révélé des fichiers SQLite ouverts sous Windows, des assertions de version sans suffixe RC, un périmètre vide et un sélecteur de revue ambigu. Les relances ci-dessus sont postérieures aux corrections.

**À valider avant promotion** — Docker Linux Python 3.13, droits POSIX et ACL Windows, proxy TLS, installation et mise à niveau depuis une PWA V6 sur appareils physiques, restauration opérationnelle complète, migrations sur copie V6 représentative anonymisée, import PDF bancaire synthétique de bout en bout. Le test HTTP de clôture simule le décodage PDF. Aucun déploiement, tag ni validation bancaire réelle.
