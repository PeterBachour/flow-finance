# Reconstruire une base de recette privée depuis V6.6.10

L’outil sert à tester les structures et les liens SQLite pendant le passage à V7 puis le retour à V6. **Ne pas utiliser les chiffres reconstruits pour prendre une décision financière.** Les montants, les dates, les contrôles de rapprochement et les indicateurs calculés ne reproduisent pas la situation bancaire initiale.

## Avant de commencer

- Utiliser le poste local, un compte utilisateur privé, un disque chiffré et un répertoire hors Git et hors synchronisation cloud. Ne pas mettre la sauvegarde dans le dépôt, le dossier data, le contexte de construction Docker ou GitHub Actions.
- Choisir une sauvegarde indépendante et fermée produite par Flow V6.6.10, nommée flow-AAAAMMJJ-HHMMSS-ffffff.db. Ne jamais renommer une base active pour satisfaire le contrôle. Ne jamais retirer les fichiers WAL, SHM ou journal pour forcer son ouverture. L’outil vérifie la compatibilité structurelle, la provenance exacte de la version doit être connue par ailleurs.
- À la racine du dépôt, utiliser Python 3.12 ou 3.13 avec les dépendances de requirements.txt. La simulation et l’export fonctionnent sans Docker. Les commandes ci-dessous sont pour PowerShell, avec l’environnement virtuel actif.

## Simulation sans fichier de sortie

```powershell
$backup = Read-Host "Chemin absolu de la sauvegarde fermée V6.6.10"
python -m maintenance.anonymize_v6 --backup "$backup"
```

Le résultat attendu est un objet JSON avec status égal à dry_run et les effectifs reconstruits par table. Le programme ouvre le fichier en mode SQLite ro, immutable et query_only. Il contrôle les liens, l’intégrité et le schéma, puis compare les empreintes SHA-256 du fichier avant et après lecture. La reconstruction se fait dans une base neuve en mémoire. Prévoir de la mémoire disponible pour cette base, sa sérialisation et les correspondances d’identifiants. Les effectifs restent confidentiels.

Le programme refuse notamment flow.db, le chemin configuré par FLOW_DB_PATH, les liens symboliques ou physiques, les fichiers annexes de journalisation, les vues et déclencheurs, les tables ou colonnes non reconnues et le marqueur de migration V7 dans imports. Si une variante est refusée, revoir sa structure sur une fixture artificielle. Ne pas partager le fichier source ni assouplir les protections pour le faire passer.

## Répétition locale sans export intermédiaire

Prérequis supplémentaires pour cette commande : dépôt propre sur la branche V7, historique Git contenant 635804e59259f4a1f975e717f783997370d64625, moteur Docker local en mode conteneurs Linux et Docker Compose v2 récent. La commande cible le tube local docker_engine sous Windows ou le socket local /var/run/docker.sock sous Linux. Elle n’utilise pas le contexte Docker distant. Les constructions peuvent nécessiter Internet pour les images de base et dépendances.

```powershell
python -m maintenance.anonymize_v6 --backup "$backup" --rehearse --apply
```

1. Le programme reconstitue la fixture et construit deux images à partir des fichiers versionnés de V6.6.10 et du HEAD local. La sauvegarde source ne fait partie ni des archives Git ni des montages Compose.
2. Il injecte uniquement les octets reconstruits par entrée standard dans un volume vide. Les conteneurs de recette ont le réseau désactivé et communiquent avec leur propre API par boucle locale. Le mot de passe de recette est généré pour cette exécution.
3. Il démarre V6, contrôle les comptes par HTTP, arrête V6, sauvegarde la fixture et vérifie l’intégrité et les droits POSIX. V7 migre la fixture et reçoit un compte témoin. Après recréation de V7, ce compte doit toujours exister.
4. Le rollback restaure la sauvegarde de la fixture dans un volume distinct. V6 doit retrouver les tables et les comptes précédents sans le témoin ajouté en V7. Le test tient compte de l’ancien comportement de sqlite_sequence pour les catégories au redémarrage de V6. Les contrôles portent sur la fixture reconstruite.
5. Le résultat attendu est rollback_verified avec un code de sortie nul. Les volumes, conteneurs et images de test sont retirés en fin de parcours. En cas d’interruption brutale, vérifier uniquement le projet flow-private-… affiché à l’ouverture. Ne pas effectuer de nettoyage global Docker.

## Export facultatif

Si une inspection locale est nécessaire, utiliser un répertoire privé existant hors du dépôt.

```powershell
$private = Read-Host "Répertoire local privé existant"
python -m maintenance.anonymize_v6 --backup "$backup" --output-dir "$private" --apply
```

Chaque export crée un nouveau sous-dossier flow-v6-private-… et un fichier fixture.sqlite exclusif. Sous Unix, les modes demandés sont 0700 et 0600. Sous Windows, vérifier les droits hérités du répertoire parent. L’option --rehearse relit toujours la sauvegarde fermée pour fabriquer sa propre fixture. Elle n’accepte aucun fichier SQLite arbitraire à charger dans Docker.

## Données conservées et limites

- Les identifiants sont réattribués. Les relations principales entre comptes, opérations, échéances, récurrences, virements, budgets, objectifs, allocations et imports sont reconstruites. Certains états, types et signes sont sélectionnés dans une liste fermée. Les dates synthétiques commencent en 2001. Les soldes non datés restent non datés.
- Les noms et libellés sont générés, les montants sont factices. Aucun texte libre, numéro de compte, identifiant de source, URL, document, empreinte d’import, historique de journalisation, charge JSON ou réglage de la source n’est transféré. Les catégories par défaut et la révision empêchant le chargement automatique de Notion viennent du code. Les familles de tables auxiliaires sont recréées sans leurs données privées ou ignorées. La structure des tables optionnelles est normalisée.
- Les volumes, l’ordre relatif, la topologie des relations et certains types peuvent suffire à reconnaître un jeu de données. **La sortie reste privée.** Ne pas la publier ni la considérer comme une anonymisation irréversible garantie. Utiliser uniquement des fixtures artificielles en CI.

Les tests ciblés se lancent avec `python -m pytest -q tests/test_anonymize_v6.py`. Ils n’utilisent aucune sauvegarde bancaire réelle.
