# Flow V7 — Calcul du disponible par compte

Première étape de développement après les ateliers 1 à 10. Le module
`app/cashflow_v7.py` est isolé. La V6.6.10 continue de servir les écrans.
Aucune route, migration, écriture ou nouvelle dépendance. Pour revenir au
comportement V6, aucune action sur la base de données n'est nécessaire.

## Contrat de lecture

`calculate_cashflow(snapshot)` traite un seul compte en centimes d'euro.
Le producteur doit fournir un solde qui inclut exactement une fois toutes
les écritures passées, un jour de décision explicite et une attestation
de rapprochement. Une ligne en attente n'est jamais déjà incluse dans le solde.
Les dates sont des jours bancaires locaux. Aucun montant ne provient de
l'horloge du serveur.

- `source_id` désigne une occurrence stable sur le compte. Le producteur doit
  rapprocher les différentes sources avant calcul. Deux achats identiques ont
  deux identifiants. Deux copies identiques avec le même identifiant comptent
  une fois. Deux états contradictoires bloquent le calcul.
- `planned` réserve une sortie. Pour un crédit, seul le scénario prévisionnel
  change. Une sortie en retard reste due immédiatement. Un crédit en retard
  est exclu jusqu'à confirmation d'une nouvelle date.
- `posted` est déjà dans le solde. Pour une dépense `variable` datée
  d'aujourd'hui, seule la partie du budget quotidien encore inutilisée reste
  à prévoir. Un achat en plus relève de `commitment`.
- `proposed` et `cancelled` n'ont aucun effet. Une cible d'épargne seule
  ne constitue pas un ordre de virement.
- Les virements sont signés du point de vue du compte. L'autre jambe est
  exclue. Les versements d'épargne et les investissements gardent leur nature.
  Si le PEA est alimenté via un autre compte, seul le complément vers ce
  compte est réservé sur le compte payeur.

La fenêtre inclut le jour de décision et se termine au plus tardif des trois
repères suivants, fin du mois, trentième jour inclus et prochain salaire ou
revenu de remplacement annoncé. Ne pas déduire une date de salaire de
l'historique sans validation. Une entrée exceptionnelle ne prolonge pas la fenêtre.
Au-delà de 366 jours le calcul quotidien est bloqué.

Un solde absent de date, futur, de plus de sept jours ou non rapproché, une
couverture insuffisante ou une contradiction donnent un statut explicite
avec `projection=None`. Aucun montant de secours. Les erreurs de type ou de
signe lèvent `ValueError` et doivent être traitées avant affichage.

## Lecture des résultats

| Champ | Sens |
| --- | --- |
| `remaining_cents` | Solde moins sorties restantes et réserve. Peut être négatif. |
| `daily_budget_cents` | Reste positif divisé par le nombre de jours inclus, arrondi vers le bas. |
| `margin_cents` | Reste après vie courante, signé. |
| `extra_purchase_cents` | Partie positive de la marge, hors crédits futurs. |
| `month_end_cents` | Clôture conditionnelle du mois civil, réserve comprise. |
| `month_end_without_credits_cents` | Même clôture sans crédits futurs. |
| `low_cents`, `low_on` | Minimum de la fenêtre incluant les débits avant crédits du même jour. |
| `days` | Échéances avec identifiants, débits, vie courante, crédits et soldes quotidiens. |

Le résultat est une simulation conditionnelle. Le calcul ne vérifie à lui seul
ni l'exhaustivité d'un relevé, ni la qualité du rapprochement fourni.

## Reproduction F01 à F07

Depuis la racine du dépôt, sur données fictives uniquement.

```sh
python -m unittest discover -s tests -p test_cashflow_v7.py -v
```

La comparaison appelle la trajectoire V6 avec une fenêtre explicite du 1er au
31 janvier 2027 sur SQLite en mémoire, en lecture seule après construction des
données. La V7 reçoit les mêmes occurrences sous forme normalisée. Les tests V6
utilisent les sorties datées dans `planned_transactions`, en conservant les types
`commitment`, `transfer` et `saving`. Aucun historique variable n'est fourni à la V6.
La V7 reçoit un budget explicite de 15 € par jour.

| Cas de référence | Résultat et interprétation |
| --- | --- |
| F01 | V6 total 2 710 €. Les charges retenues valent 390 €. La V7 inclut aussi 1 350 € de virements et 600 € d'épargne confirmée. Reste de 760 €, puis 295 € après 465 € de vie courante. |
| F02 | Après débit d'un virement réservé de 1 200 €, le total V6 passe à 1 510 €. Le reste V7 conserve sa valeur de 760 €. |
| F03 et F04 | Un achat supplémentaire de 100 € ramène le plafond à 195 €. Une dépense courante de 10 € laisse le plafond à 295 €. |
| F05 | La confirmation du salaire remplace le crédit prévu. La clôture reste à 3 795 €. |
| F06 | Avec 2 600 € à l'ouverture, solde nul le 20 janvier, premier découvert le 21, minimum de −160 € et clôture de 2 995 €. |
| F07 | Les deux versions masquent un montant fondé sur un solde trop ancien. |

Le total V6 et le plafond supplémentaire V7 ont des définitions différentes.
L'écart ne mesure pas une erreur sur un compte réel. Un cas distinct teste
100 € au départ, un débit de 160 € et un crédit de 300 € le même jour. Les
deux clôtures valent 240 €. Le minimum V6 est de 100 € après agrégation par
jour, le minimum V7 de −60 € en appliquant les débits en premier.

## Condition de raccordement

Construire ensuite un adaptateur en lecture seule qui matérialise les
occurrences datées des séries, échéances et réservations confirmées.
Réconcilier leurs identifiants avec les écritures bancaires et vérifier la
couverture par compte. Comparer les montants en parallèle sur des fixtures
avant de basculer le moindre écran. Ne pas activer un résultat si une
différence ne peut pas être reliée à ses sources.
