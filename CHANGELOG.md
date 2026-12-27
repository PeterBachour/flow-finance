## 7.0.0-rc.1 — 27 décembre 2026

- Accueil V7 dans FastAPI, écrans historiques sous `/legacy/` et laboratoire séparé.
- Initialisation commune sans import automatique Notion. Les catégories présentes conservent leurs identifiants et leur configuration.
- Clôtures bancaires datées et rapprochées synchronisées après validation. Priorité au solde de même date ou plus récent.
- Sélection explicite du premier compte courant. Les contrôles de fraîcheur, de rapprochement et de calendrier restent obligatoires.
- Authentification Basic, origine exacte, écritures de mise à jour désactivées et PWA limitée aux ressources déclarées.
- [Recette, restrictions et rollback](docs/RC7.md).

## 6.6.10 — Contrat preflight complet
- Le preflight applicatif expose `missing_months` et `missing_month_count`.
- Le CLI corpus reutilise ce contrat commun au lieu d'un calcul separe.
- Les tests verifient les mois manquants au niveau backend et UI.

## 6.6.9 — Mois manquants visibles
- L'interface d'import affiche les mois manquants du preflight.
- Le parcours historique V4.8 et le module d'import generique partagent le meme signal.
- Les tests verifient l'exposition UI de `missing_months`.

## 6.6.8 — Mois manquants du corpus
- Le rapport de corpus expose maintenant `missing_months` et `missing_month_count`.
- Les trous de releves deviennent directement exploitables par les scripts et l'UI.
- Les tests couvrent les gaps simples et multi-mois.

## 6.6.7 — Application corpus gardée
- Le mode `--apply` du corpus bloque les incohérences du preflight avant toute écriture.
- Les trous de période exigent maintenant `--confirm-warnings`, comme dans l'interface.
- Les tests couvrent la confirmation des gaps et le blocage des overlaps.

## 6.6.6 — Preflight corpus aligné
- Le dry-run d'import de corpus réutilise la décision du preflight applicatif.
- Les audits de releves exposent maintenant `status`, `can_commit`, `requires_confirmation` et les compteurs bloquants/avertissements.
- Validation sur les 23 releves joints : parsing complet, un avertissement attendu pour octobre 2025 manquant.

## 6.6.5 — Comparaisons mensuelles prudentes

- Conserve des écarts neutres pour le mois en cours, encore partiel.
- Affiche les montants et comparaisons absents comme indisponibles.
- Ne transforme plus une couverture de classification absente en 0 %.

## 6.6.4 — Composition mensuelle lisible

- Sépare dans l'écran Mois les dépenses fixes, variables et autres dépenses courantes.
- Isole l'épargne et les dépenses exceptionnelles pour éviter de les confondre avec la consommation.
- Compare chaque composante au mois précédent et affiche la couverture de classification.
- Signale les sorties encore à qualifier sans les affecter artificiellement à une catégorie.

## 6.6.3 — Import historique contrôlé

- Affiche le contrôle de continuité directement dans le parcours de fiabilisation actif.
- Bloque la validation si un relevé est illisible, chevauche une période ou rompt un solde contigu.
- Exige une confirmation explicite pour importer un historique qui conserve une période manquante.
- Évite de signaler un faux écart de solde lorsque le relevé intermédiaire est absent.

## 6.6.2 — Plan de fiabilisation accessible

- Raccorde le moteur d'actions qualité V5.7 à l'écran Mouvements réellement chargé.
- Affiche les actions historiques par priorité avec preuve, impact et document attendu.
- Permet d'analyser les relevés et fiches de paie manquants en staging avant validation explicite.
- Conserve Mouvements utilisable lorsque le diagnostic historique est indisponible.

## 6.6.1 — Évolution des dépenses lisible

- Compare les dépenses du mois sélectionné au mois précédent et aux moyennes sur trois et six mois.
- Affiche l'écart au mois précédent et distingue une baisse d'une hausse.
- Signale explicitement qu'un mois en cours reste partiel et dépend des mouvements déjà importés.
- Maintient l'exclusion des transferts internes dans les montants comparés.

## 6.6.0 — Trajectoire du solde visible

- Affiche sur l'accueil la trajectoire du solde issue du moteur V6 existant.
- Compare le scénario réaliste au scénario prudent et matérialise la zone d'incertitude.
- Donne le solde à l'horizon et le point bas, avec dates, confiance et hypothèses explicites.
- Conserve un état indisponible lorsque le solde de référence n'est pas fiable.

## 6.5.14 — Montants alignés sur les mouvements affichés

- Calcule le résumé après les filtres Dépenses et Revenus.
- Explique la limite de 250 mouvements lorsque la sélection l'atteint.
- Restaure les styles de survol et de focus des catégories accessibles au clavier.

## 6.5.13 — Classement accessible dans l'application

- Charge réellement le panneau de qualité et ses styles dans l'interface active.
- Raccorde les actions aux contrôles Mouvements et protège les réponses devenues obsolètes.
- Signale les diagnostics indisponibles et sécurise les motifs préremplis.
- Teste le chargement, l'affichage et l'ouverture du formulaire sans écriture automatique.

## 6.5.12 — Catégorie suggérée sécurisée

- Propose une catégorie lorsqu'un groupe marchand possède une catégorie unique déjà observée.
- Préremplit uniquement le formulaire de traitement groupé, avant prévisualisation et confirmation.
- Aucun mouvement n'est modifié automatiquement.

## 6.5.11 — Groupes de libellés prêts à classer

- Affiche les groupes de libellés récurrents encore non confirmés dans Mouvements.
- Ouvre la catégorisation groupée avec le motif prérempli.
- Une indisponibilité de l'analyse des groupes ne bloque pas l'écran Mouvements.

## 6.5.10 — Détail des catégories accessible

- Les catégories de la page Mois ouvrent directement les mouvements correspondants.
- Le filtre de catégorie actif est visible et peut être effacé.
- Navigation clavier ajoutée sur les catégories.

## 6.5.9 — Accès direct aux opérations à classer

- Ajoute un accès direct au filtre des mouvements non catégorisés depuis le panneau de qualité.
- Conserve la prévisualisation et la confirmation avant toute catégorisation groupée.

## 6.5.8 — Sélection des mouvements expliquée

- Relie les dépenses, revenus et le solde net aux mouvements réellement affichés.
- Signale les transferts internes et exclusions hors calcul.
- Distingue le résumé filtré du nombre de mouvements à classer sur le mois.

## 6.5.7 — Dépenses par catégorie lisibles

- Affiche les dépenses et leur part dans les catégories du budget, avec périmètre explicite.
- Sépare le budget prévu, le dépassement et le reste recommandé.
- Regroupe les catégories au-delà des six premières et conserve leur montant.
- Aucun changement des calculs financiers.

## 6.5.6 — Navigation mensuelle cohérente

- Ajoute un sélecteur direct de mois et conserve la navigation pendant le chargement.
- Capture le mois, la recherche et le filtre pour chaque chargement des écrans Mois et Mouvements.
- Ignore les réponses et erreurs de requêtes dépassées par une sélection plus récente.
- Empêche d'afficher les montants d'un ancien mois sous le titre du mois sélectionné.

## 6.5.5 — Financement des objectifs lisible

- La barre de progression affiche le financement actuel plutôt que le financement projeté.
- Explicite les montants financés, cible, reste à financer, versement prévu et rythme requis.
- Sépare la projection à l'échéance dans un détail : elle ne représente pas de l'argent déjà financé.
- Affiche des explications adaptées aux objectifs atteints, sans échéance ou en retard.
- Préserve les avoirs si le suivi des objectifs ou la stratégie échoue ; état indisponible explicite et réessai.
- Aucun changement des calculs financiers ou des allocations.

## 6.5.4 — Rapprochement des charges régulières

- Exige une correspondance de libellé en plus du compte, du montant et de la date pour détecter un paiement.
- Exclut les mouvements non confirmés du suivi des charges payées.
- Laisse les correspondances de même qualité à vérifier plutôt que de choisir arbitrairement un mouvement.
- Aucun mouvement historique modifié ; le rapprochement reste estimatif et en lecture seule.

## 6.5.3 — Disponible certifié sur l'accueil

- Respecte la disponibilité du contrat V6 et conserve les montants inconnus sans conversion en zéro.
- Masque la simulation tant que le disponible n'est pas fiable.
- Corrige les clés des composantes : engagements confirmés et récurrences probables.
- Distingue le disponible plafonné à zéro du déficit après réserves.

## 6.5.2 — Fin de mois explicable

- Calcule le solde de clôture au dernier jour du mois courant à partir de la trajectoire réaliste V6.
- Expose le solde de référence, les revenus et échéances attendus et les dépenses variables estimées.
- Remplace l'ajustement implicite de l'interface par les composantes du moteur, sans déduire à nouveau les mouvements constatés.
- Préserve les montants indisponibles pour les autres mois et les soldes obsolètes : `null` n'est plus converti en zéro.
- Le coussin de sécurité reste distinct du solde bancaire projeté.

## 6.5.1 — Détail des échéances régulières du mois

- Affiche les occurrences du mois sélectionné, leurs montants prévus et les mouvements rapprochés.
- Distingue prévu, rapproché et restant attendu, sans assimiler l'équivalent mensuel aux échéances réelles.
- Signale les échéances passées sans paiement détecté comme à vérifier, sans conclure à un impayé.
- Affiche un état indisponible et une action de réessai lorsque le suivi ne peut pas être chargé.
- Lecture seule : aucun changement des transactions ou des calculs de rapprochement.

## 6.5.0 — Fondation V7 : dépenses régulières

- Navigation principale simplifiée à quatre entrées : Accueil, Mois, Mouvements et Patrimoine.
- Accueil recentré sur le montant réellement disponible, son calcul et les prochaines sorties.
- Page Mois simplifiée autour du solde de fin de mois, des flux, des réguliers et des principales catégories.
- Simulation de dépense déplacée sur l'accueil comme action contextuelle, sans écriture dans le ledger.
- Mouvements refondu en historique type bancaire, filtrable par mois, recherche et type d'opération.
- Édition d'un mouvement simplifiée : nom, catégorie, type, transfert interne, exceptionnel et exclusion des analyses.
- Création d'une dépense régulière directement depuis un mouvement débiteur existant.
- Prévisions corrigées pour respecter les fréquences hebdomadaire, mensuelle, trimestrielle et annuelle ainsi que la prochaine occurrence configurée.
- Safe to Spend et moteur V2 alignés sur la même logique de récurrence, avec tests déterministes des occurrences et montants réservés.
- Suivi mensuel des réguliers : payé, restant et en retard à partir des mouvements constatés.
- Mise en pause et réactivation d'un régulier sans suppression de l'historique.
- Ajout d'un écran de gestion des dépenses régulières accessible depuis le mois.
- Modification du montant, du jour, de la prochaine date, de la fréquence, de la catégorie et du compte.
- Création de nouvelles dépenses régulières sans modifier le ledger bancaire historique.
- API des récurrences enrichie avec édition et désactivation contrôlées.

## 6.4.20 — Fiabilité des prévisions

- Ajout d'une comparaison visuelle entre projections quotidiennes et soldes confirmés de relevés.
- Affichage des erreurs moyennes pour les scénarios engagé, réaliste et prudent.
- Mesures masquées explicitement tant que les relevés ne couvrent pas les dates projetées.
- Cache PWA renouvelé pour charger le nouvel écran.

## Unreleased — Contrôle de continuité des relevés

- Audit en lecture seule des périodes de relevés par compte.
- Signalement des lacunes de dates, chevauchements et ruptures entre soldes de clôture et d'ouverture.
- Ajout de tests de non-régression pour ces anomalies, dont un mois complet manquant sans faux écart de solde.

## 6.4.18 - 2026-09-18

- Ajout d'une modal mobile pour prévisualiser les validations groupées.
- Confirmation explicite avant modification des mouvements sélectionnés.
- Synchronisation complète du cache PWA avec la version 6.4.18.

## 6.4.17 - 2026-09-18

- Ajout de la sélection de plusieurs groupes dans la revue des imports.
- Aperçu global avant validation avec comptage des mouvements, débits, crédits et impact net.
- Mise en page mobile des contrôles de revue groupée.

## 6.4.16 - 2026-09-18

- Correction du rendu de la carte Revue groupée dans Mouvements.
- Synchronisation du cache PWA.

## 6.4.15 - 2026-09-18

- Revue groupée conservée visible même si une source de données échoue.
- Affichage explicite de l'indisponibilité de l'API des groupes.
- Renouvellement forcé du cache PWA.

## 6.4.14 - 2026-09-18

- Ajout d'un aperçu obligatoire avant validation groupée des mouvements importés.
- Validation groupée limitée au libellé sélectionné, avec confirmation explicite.
- Conservation des montants et dates, sans création de transaction.

## 6.4.13 - 2026-09-18

- Correction de l'erreur `q('#taxMonthly')` dans Planifier.
- Affichage de toutes les échéances du mois sélectionné.
- Ajout du calcul détaillé du montant restant.
- Les échéances fiscales sont filtrées selon le mois réel.

## 6.4.12 - 2026-09-18

- Ajout des prélèvements fiscaux dans les prochaines échéances.
- Échéances fiscales visibles dans Accueil et Planifier.
- Suppression de l'ancien calcul fiscal générique.

## 6.4.11 - 2026-09-18

- Échéancier fiscal aligné sur les quatre prélèvements réels.
- Montants : 113 €, 113 €, 113 € et 116 €.
- Total affiché : 455 €.

## 6.4.10 - 2026-09-18

- Correction du calcul fiscal.
- Régularisation basée sur un montant fixe de 113 € par mois.
- Projection sur quatre mois : 452 € à réserver.
- Montant mensuel modifiable depuis Planifier.

## 6.4.9 - 2026-09-18

- Le mois affiche maintenant le solde estimé en fin de mois.
- Calcul explicite à partir du solde réel, des flux enregistrés et des prévisions restantes.
- Suppression de l'ambiguïté avec l'ancien solde revenus moins dépenses.

## 6.4.8 - 2026-09-18

- Ajout d'une projection des impôts sur les quatre prochains mois.
- Taux d'impôt configurable et calcul détaillé par mois.
- Montant présenté comme réserve prévisionnelle, sans modifier le solde réel.

## 6.4.7 - 2026-09-18

- Sélecteur de mois ajouté directement dans Mouvements.
- Confirmation des suggestions de marchands rendue fonctionnelle.
- Rechargement automatique des données après validation d'une suggestion.

## 6.4.6 - 2026-09-18

- Alignement des montants et actions dans les récurrences de Planifier.
- Affichage mobile compact de la carte des charges récurrentes.

## 6.4.5 - 2026-09-18

- Containment stricte de la page Mouvements sur mobile.
- Cache PWA renouvelé pour forcer le chargement du correctif.

## 6.4.4 - 2026-09-17

- Passe de lisibilité sur Mouvements, Mois et Patrimoine.
- Explications visibles des calculs : solde du mois, budget restant et patrimoine net.
- Ordre de lecture des mouvements simplifié et cache PWA renouvelé.

## 6.4.3 - 2026-09-17

- Correction de la carte Prévision vérifiée sur mobile.
- Libellés et montants désormais lisibles sans retours ligne artificiels.
- Cache PWA renouvelé.

## 6.4.2 - 2026-09-17

- Passe visuelle responsive complète du shell actif.
- Navigation basse corrigée pour les cinq écrans affichés.
- Layout mobile compact renforcé pour petits écrans.
- Tests UI alignés sur le shell canonique v4-ui.js.
- Cache PWA renouvelé.

## 6.4.1 - 2026-09-17

- Interface Planifier avec récurrences, objectifs, allocations et simulations.
- Actions de validation/rejet des engagements récurrents.
- Explication Safe-to-spend réconciliée avec ses sources.
- Suppression des anciens modules cockpit du shell actif.
- Cache PWA renouvelé pour éviter les écrans obsolètes.
- Les simulations et allocations ne créent aucun mouvement bancaire.

## 6.4.0 — Safe to Spend explicable

- Contrat d'explication réconcilié au centime.
- Sources, statuts et exclusions visibles par composante.
- Comparaison historique qualifiée sans invention de données.
- Interface mobile `Comprendre ce montant`.
- Lecture seule et ledger inchangé.

## 6.3.0 — Cockpit prédictif

- Safe to Spend certifié dans le héros d'accueil.
- Trajectoires engagée, réaliste et prudente jusqu'au prochain salaire.
- Bande d'incertitude, seuil protégé et détail quotidien interactif.
- Vues 7 jours et cycle, navigation tactile et clavier.
- Blocage du montant lorsque le solde bancaire est obsolète.

# Flow Finance — Changelog

## 6.2.0 — 2026-09-14
- Ajout d'une trajectoire quotidienne unifiée jusqu'à l'horizon du Safe to Spend.
- Trois scénarios alignés : engagé, réaliste et prudent.
- Zone d'incertitude issue des dépenses variables historiques, avec méthode et confiance exposées.
- Déduplication des échéances planifiées et récurrences correspondantes.
- La marge de sécurité reste une protection de solde et n'est jamais traitée comme une dépense.

## 6.1.0 — 2026-09-14
- Nouveau contrat certifié `GET /api/v6/safe-to-spend` fondé sur le moteur financier existant.
- Décomposition complète du solde, des échéances, récurrences, objectifs et marge de sécurité.
- Trois projections distinctes : engagée, réaliste et prudente.
- Point bas daté pour les événements confirmés, budget quotidien et confiance explicitée.
- Aucun montant disponible n'est exposé lorsque le solde est absent ou obsolète.

## 6.0.0 — 2026-09-14
- Ajout d'un référentiel documentaire unifié en lecture seule pour les relevés, fiches de paie et transactions importées.
- Nouvelle matrice mensuelle complète / à revoir / partielle / manquante sur une fenêtre configurable.
- Traçabilité transaction vers relevé, identité documentaire, empreinte de ligne et payload brut.
- Nouveaux endpoints `GET /api/v6/documentary-evidence` et `GET /api/v6/transactions/{id}/evidence`.
- Aucun document personnel n'est stocké dans Git ni répliqué par la nouvelle API.

## 5.7.0 — 2026-09-12
- Ajout du Data Quality Action Center dans le parcours Mouvements.
- Priorisation déterministe des relevés récents manquants, relevés à revoir, doublons puis fiches de paie manquantes.
- Chaque action expose sa preuve, le document attendu, son impact et les analyses débloquées après correction.
- Navigation directe vers l'import ou la revue concernée, sans correction financière automatique.
- Synchronisation du backend, du runtime principal, du manifest, des assets et du cache PWA en 5.7.0.

## 5.6.0 — 2026-09-12
- Ajout du History Readiness Gate pour mesurer si l'historique peut alimenter tendances, revenus et prévisions.
- Score de fiabilité sur 100 et contrôle renforcé des six derniers mois.
- Identification des bloqueurs et de la prochaine action de remédiation sans modification des données financières.

## 5.5.0 — 2026-09-12
- Ajout d'une vue de couverture historique configurable, sur 24 mois par défaut, pour les relevés bancaires et fiches de paie.
- Identification explicite des mois manquants, périodes complètes, relevés à revoir et doublons potentiels.
- Intégration de l'import multi-documents PDF/CSV dans le parcours Mouvements avec staging sans écriture avant validation explicite.
- Ajout de `GET /api/v5.5/history-coverage` et de `maintenance/audit_history_coverage.py` en lecture seule.
- Synchronisation du backend, du runtime principal, du manifest et du cache PWA en 5.5.0.

## 5.4.0 — 2026-09-12
- Synchronisation des revues d'import avec les catégorisations explicites et fermeture automatique des lignes réellement traitées.
- Promotion d'un relevé en `verified` uniquement lorsque sa revue est terminée et que l'équation comptable reste cohérente.
- Ajout d'un outil de rapprochement des revues d'import en dry-run par défaut.
- Durcissement de la mise à jour : l'image Docker construite est testée avant tout redémarrage du runtime.
- Audit financier quotidien strictement en lecture seule, avec échec uniquement sur les anomalies financières dures.
- Version applicative, cache PWA et assets frontend synchronisés en 5.4.0.

## 5.3.0 — 2026-09-11
- Snapshot financier unique partagé par l'Accueil, le centre de décision et le pilotage prédictif.
- Calcul du cockpit, du plan et des recommandations exécuté une seule fois par requête.
- Suppression des appels frontend redondants et invalidation coordonnée après une décision.
- Contrat V5.3 strictement en lecture seule, sans modification automatique des données financières.
- Release validée par 103 tests.

Ce fichier miroir le changelog embarqué dans l'application (`app/static/changelog.json`). Le changelog visible dans Flow est enrichi à l'exécution avec la release courante lorsque nécessaire.

## 4.2.0 — 2026-09-10
- Audit comptable des relevés importés avec contrôle `solde d'ouverture + crédits - débits = solde de clôture`.
- Vérification de la présence des snapshots bancaires de clôture et détection des écarts entre relevé et ledger importé.
- Séparation stricte des transferts internes, remboursements, épargne, dépenses exceptionnelles et consommation.
- Nouvelle carte `Pourquoi ce montant ?` reconstruisant le Safe to Spend composant par composant.
- Vue des dépenses de consommation sur les six derniers mois et compteur d'anomalies de données.
- Ajout de `maintenance/audit_financial_integrity.py` pour auditer directement la base SQLite du Raspberry Pi.

## 4.1.2 — 2026-09-10
- Fiabilisation du mois courant lorsque l'historique de transactions n'est pas encore suffisant : mode `balance-only` explicite à partir du dernier solde confirmé et des échéances connues.
- Exposition du mode de calcul et de son niveau de confiance dans l'interface pour éviter de présenter une estimation comme une donnée observée.
- Ajout d'un backfill idempotent des snapshots de solde manquants à partir des relevés bancaires déjà validés dans les imports.
- Alignement de la documentation, de la version applicative, du changelog embarqué et du cache PWA.

## 4.1.0 — 2026-09-10
- Parcours principal recentré sur quatre espaces : Accueil, Mois, Mouvements et Patrimoine.
- Accueil réorganisé autour du montant disponible aujourd'hui, du prochain décaissement et de la décision prioritaire.
- Hiérarchie visuelle, navigation, cartes, listes, formulaires et états responsive entièrement revus.
- Écran Mois restructuré autour du solde mensuel, du reste pilotable et des enveloppes adaptatives.
- Mouvements et Patrimoine simplifiés pour accélérer la recherche, la correction et la lecture de la trajectoire.
- Routines, décisions secondaires, apparence, diagnostic et mises à jour regroupés dans Réglages.

## 4.0.0 — 2026-09-09
- Frontend consolidé autour d'un seul runtime `v4-ui.js` et d'un seul design system `app.css`.
- Les modules frontend V3.1 à V3.6 ne sont plus chargés par l'application.
- Accueil, Mois, Mouvements, Patrimoine et Plus réunissent les moteurs décisionnels V3 dans une architecture cohérente.
- Data Intelligence V3.7 et stratégie financière V3.8 intégrées directement aux parcours V4.
- PWA V4 avec cache unique, contrôle de version 4.0.0 et service worker sans dépendance aux anciennes couches UI.

## 3.8.0 — 2026-09-09
- Allocation déterministe : réserve, objectifs obligatoires, autres objectifs puis surplus non affecté.
- Prise en compte de la marge minimale du forecast avant de proposer une capacité disponible.
- Surplus stratégique affiché sans exécution d'investissement ni choix automatique d'instrument financier.
- Méthode et ordre de priorité affichés explicitement.

## 3.7.0 — 2026-09-09
- Score de qualité basé sur catégorisation, exclusions, qualité de source et anomalies.
- Détection de dépenses atypiques et mouvements à faible confiance.
- Normalisation de marchands avec suggestions et alias confirmables explicitement.
- Aucune modification silencieuse des transactions à partir des suggestions de données.

## 3.6.0 — 2026-09-09
- Ouverture mensuelle et clôture du mois précédent déclenchées de manière idempotente depuis l'application.
- Rapprochement automatique des échéances planifiées avec les mouvements réels uniquement lorsque la confiance est élevée et non ambiguë.
- Decision Inbox consolidant imports à revoir, récurrences détectées, échéances non rapprochées, soldes obsolètes et objectifs à risque.
- Validation explicite obligatoire avant toute création de récurrence détectée.
- Routine financière quotidienne et suivi persistant des décisions sans création silencieuse de transaction bancaire.

## 3.5.0 — 2026-09-09
- Budget restant recalculé à partir des dépenses réelles et de la marge Safe to Spend.
- Redistribution uniquement des catégories en mode limite, sans toucher aux montants réservés.
- Reste conseillé et budget quotidien par catégorie jusqu'à la fin du mois.
- Clôture analytique avec écart budget/réel, taux d'épargne et catégories dépassées.
- Aucune modification automatique des budgets ni création de transaction.

## 3.4.0 — 2026-09-09
- Plan du mois généré à partir du forecast, des objectifs, des soldes et des règles de protection.
- Priorisation des risques de liquidité, sorties prévues, objectifs sous-financés et soldes à actualiser.
- Montants proposés explicables sans création automatique de transaction ni déplacement d'argent.
- Actions marquables comme faites, ignorées ou rouvertes avec état persistant.
- Journalisation des changements de statut dans l'Activity Log.

## 3.3.0 — 2026-09-09
- Projection déterministe des objectifs selon montant actuel, contribution mensuelle et date cible.
- Écart projeté, effort mensuel requis et signal de liquidité pour chaque objectif.
- Projection du patrimoine net sur 6 ou 12 mois à partir de la trajectoire de liquidité.
- Application d'un scénario V3.2 aux objectifs et au patrimoine.
- Hypothèses de projection explicites pour distinguer trajectoire calculée et valorisation future réelle.

## 3.2.0 — 2026-09-09
- Prévision financière explicite sur 3, 6 ou 12 mois.
- Clôture, point bas, entrées, sorties et marge sécurisée calculés mois par mois.
- Scénarios persistants séparés des données réelles.
- Hypothèses ponctuelles ou mensuelles avec comparaison baseline/scénario.
- Impact consolidé sur la clôture, le point bas et la marge minimale sans création de transaction réelle.

## 3.1.0 — 2026-09-09
- Édition directe des mouvements : libellé, catégorie, transfert, exceptionnel et exclusion analytique.
- Création d'une règle de catégorisation depuis un mouvement avec application rétroactive optionnelle.
- Filtres qualité pour mouvements non catégorisés, transferts non liés, exceptionnels et exclus.
- Centre de notifications financières : Safe to Spend, grosses sorties, soldes obsolètes et imports à revoir.
- Préférences de notifications persistantes et Activity Log enrichi.

## 3.0.1 — 2026-09-09
- Validation syntaxique de tout le backend avant qu'une mise à jour soit proposée.
- Compilation Python obligatoire pendant le build Docker.
- Healthcheck Docker et smoke tests sur `/api/health`, `/api/version` et `/api/v3/system`.
- Validation de l'image construite avant redémarrage du service actif.
- Rollback automatique vers l'image précédente si la nouvelle version échoue au runtime.

## 3.0.0 — 2026-09-09
- Nouveau shell applicatif unique et design system consolidé.
- Suppression du chargement frontend des couches historiques v14/v21/v22/v23/v24.
- Financial Health Score, alertes, Activity Log, System Center, feature flags et changelog intégrés.
- Recherche globale et centre d'ingestion conservés dans la nouvelle architecture.
- PWA renforcée : cache unique V3, contrôle de version frontend/backend et rechargement contrôlé.

## 2.7.0 — 2026-09-09
- Consolidation UI préparatoire à V3.

## 2.6.0 — 2026-09-09
- System Center et diagnostics centralisés.

## 2.5.0 — 2026-09-09
- Financial Health Score, alertes et Activity Log.

## 2.4.1 — 2026-09-09
- Changelog intégré et durcissement PWA.

## 2.4.0 — 2026-09-09
- Recherche globale et imports intelligents.

## 2.3.0 — 2026-09-09
- Simulation et prévision avancée.

## 2.2.0 — 2026-09-09
- Patrimoine et objectifs.

## 2.1.0 — 2026-09-09
- Decision Cockpit.

## 2.0.1 — 2026-09-09
- Correctifs responsive et cache PWA.

## 2.0.0 — 2026-09-09
- Fondations V2.
