# Validation V7 sur copie

Cette procédure ne modifie jamais `/data/flow.db`.

## 1. Créer une sauvegarde

```bash
python3 maintenance/backup_flow.py --db /data/flow.db --output /home/pi/flow-finance-backups
```

Vérifier que la sortie indique `integrity=ok`.

## 2. Lancer le laboratoire

```bash
python3 -m app.v7_lab --backup /home/pi/flow-finance-backups/flow-AAAAmmjj-HHMMSS.db --lab-parent /home/pi
```

Ouvrir `http://127.0.0.1:8013/v7/` depuis le téléphone connecté au même réseau, en utilisant l'adresse IP de la Raspberry Pi et le tunnel autorisé. Le laboratoire reste volontairement limité à localhost côté serveur.

## 3. Contrôles obligatoires

- Comparer le solde observé avec le dernier relevé bancaire.
- Vérifier la date de couverture des relevés.
- Contrôler le calendrier sur 60 jours.
- Contrôler les prélèvements mensuels.
- Rechercher les paires de virements internes.
- Vérifier les suggestions de catégorisation avant toute confirmation.
- Comparer le disponible, les échéances et le point bas avec la V6.

## 4. Critères d'arrêt

Arrêter la validation si un solde diffère, si un débit est classé deux fois, si une écriture interne devient une dépense, si un relevé est incomplet ou si une projection est calculée à partir d'un solde obsolète.

La V7 ne doit pas remplacer la V6 tant que chaque écart n'est pas expliqué par une différence de formule ou par une donnée absente.
