# AutoLoc

Application de gestion pour une agence de location de véhicules : clients, flotte, réservations, paiements, assurances et contrôles techniques. Elle fonctionne en local, sur le PC de l'agence, sans connexion Internet obligatoire.

> Les captures d'écran utilisent des données fictives. Aucune base de données réelle n'est publiée dans ce dépôt.

## Contexte

Beaucoup de petites agences de location gèrent encore leurs véhicules et leurs réservations sur papier ou dans Excel. Les erreurs sont fréquentes : un véhicule réservé deux fois sur la même période, un paiement oublié, une assurance expirée. AutoLoc regroupe tout dans une seule application, avec des montants en dinars.

## Fonctionnalités

- **Clients** : fiche client avec téléphone, e-mail, permis et date de validité.
- **Véhicules** : immatriculation, marque, modèle, carburant, prix par jour, kilométrage, dates d'assurance et de contrôle technique.
- **Réservations** : refus automatique si le véhicule est déjà réservé sur la période.
- **Statut automatique** : le véhicule passe « En location » ou « Disponible » selon les dates de réservation (le statut « Maintenance » saisi à la main est respecté).
- **Paiements** : suivi des montants encaissés et du reste à payer, caution séparée du chiffre d'affaires.
- **Tableau de bord** : clients, véhicules disponibles, locations en cours, chiffre d'affaires.
- **Alertes** : assurances et contrôles techniques qui expirent dans moins de 30 jours.
- **Documents** : contrat de location et reçu imprimables, export Excel et PDF.
- **Sauvegarde automatique** de la base toutes les 15 minutes (20 dernières copies conservées).

## Architecture

| Élément | Rôle |
|---|---|
| `index.html` | Interface (HTML, CSS, JavaScript) |
| `app.py` | Serveur Flask : API REST pour les clients, véhicules, réservations, paiements et statistiques |
| `autoloc.db` | Base SQLite créée automatiquement au premier lancement (non publiée) |
| `DEMARER.vbs` | Lanceur Windows : vérifie Python, installe les dépendances, démarre le serveur et ouvre le navigateur |
| `libs/` | Bibliothèques et polices embarquées (SheetJS, jsPDF, Font Awesome, DM Sans) : l'interface fonctionne sans Internet. Licences dans `libs/licences/` |

**Base de données** : 4 tables reliées par des clés étrangères, `clients`, `vehicules`, `reservations` et `paiements`. Une réservation référence un client et un véhicule ; un paiement référence une réservation.

**Fiabilité** : mode WAL de SQLite (protection en cas de coupure de courant), vérification d'intégrité au démarrage, journal des opérations, alerte si le dossier est placé dans OneDrive ou Dropbox.

## Technologies

Python (Flask, Waitress), SQLite, HTML, CSS, JavaScript, SheetJS, jsPDF.

## Captures d'écran

**Tableau de bord**

![Tableau de bord](captures/dashboard.png)

**Réservations**

![Réservations](captures/reservations.png)

**Véhicules**

![Véhicules](captures/vehicules.png)

## Installation (Windows)

1. Installer Python 3 depuis python.org, en cochant « Add Python to PATH ».
2. Télécharger ce dépôt et le placer dans `C:\AutoLoc` (pas dans OneDrive).
3. Double-cliquer sur `DEMARER.vbs`. L'application s'ouvre sur `http://localhost:5000`.

Lancement manuel :

```
pip install -r requirements.txt
python app.py
```

À noter : au premier lancement, `DEMARER.vbs` ajoute un raccourci dans le dossier de démarrage de Windows et lance un petit script de surveillance qui redémarre le serveur s'il s'arrête.
