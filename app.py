"""
AutoLoc - Serveur Flask
Gestion de Location de Véhicules - Version Professionnelle SQLite
"""

import sys
import os
import json
from datetime import datetime
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
import sqlite3
import threading
import time
import shutil
import logging
from logging.handlers import RotatingFileHandler

# Tentative d'import waitress (serveur production stable)
try:
    from waitress import serve as waitress_serve
    USE_WAITRESS = True
except ImportError:
    USE_WAITRESS = False

# ============================================================
# GESTION DES CHEMINS
# ============================================================
if getattr(sys, 'frozen', False):
    BASE_DIR = sys._MEIPASS
    DATA_DIR = os.path.dirname(sys.executable)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    DATA_DIR = BASE_DIR

# BACKUP forcé hors OneDrive — même dossier que app.py
BACKUP_DIR = os.path.join(DATA_DIR, 'backups')

# ============================================================
# LOGGING — UTF-8, rotatif 5 Mo × 3, sans codes ANSI
# ============================================================
log_path = os.path.join(DATA_DIR, 'autoloc.log')

# Handler rotatif : max 5 Mo, 3 fichiers de rotation
_handler = RotatingFileHandler(
    log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding='utf-8'
)
_handler.setFormatter(logging.Formatter('%(asctime)s - %(levelname)s - %(message)s'))

logging.basicConfig(level=logging.INFO, handlers=[_handler])

# Supprimer TOUS les handlers werkzeug (source des codes ANSI)
for _lgr_name in ('werkzeug', 'werkzeug.serving', 'werkzeug.request'):
    _lgr = logging.getLogger(_lgr_name)
    _lgr.handlers.clear()
    _lgr.propagate = False
    _lgr.setLevel(logging.CRITICAL)  # Silence complet

app = Flask(__name__, static_folder=BASE_DIR)
CORS(app)

# ============================================================
# BASE DE DONNEES SQLITE
# ============================================================
DB_PATH = os.path.join(DATA_DIR, 'autoloc.db')

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_db()
    cursor = conn.cursor()

    # CORRECTION: WAL mode = protection contre coupure courant
    cursor.execute("PRAGMA journal_mode=WAL")
    # CORRECTION: Vérification intégrité au démarrage
    result = cursor.execute("PRAGMA integrity_check").fetchone()
    if result and result[0] != 'ok':
        logging.critical(f"ALERTE: Base de données corrompue! Résultat: {result[0]}")
        logging.critical("Veuillez restaurer un backup depuis le dossier backups/")
    else:
        logging.info("Intégrité de la base de données: OK")

    # Table CLIENTS
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS clients (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nom TEXT NOT NULL,
            prenom TEXT NOT NULL,
            telephone TEXT,
            email TEXT,
            permis TEXT,
            validite TEXT
        )
    ''')

    # Table VEHICULES
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS vehicules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            immat TEXT NOT NULL UNIQUE,
            marque TEXT NOT NULL,
            modele TEXT NOT NULL,
            annee INTEGER,
            carburant TEXT,
            prix REAL NOT NULL,
            km INTEGER,
            statut TEXT DEFAULT 'Disponible',
            assurance TEXT,
            ct TEXT
        )
    ''')

    # MIGRATION: ajouter les colonnes assurance/ct si elles n'existent pas encore (DB existante)
    existing_cols = [row[1] for row in cursor.execute("PRAGMA table_info(vehicules)").fetchall()]
    if 'assurance' not in existing_cols:
        cursor.execute("ALTER TABLE vehicules ADD COLUMN assurance TEXT")
        logging.info("Migration: colonne 'assurance' ajoutée à la table vehicules")
    if 'ct' not in existing_cols:
        cursor.execute("ALTER TABLE vehicules ADD COLUMN ct TEXT")
        logging.info("Migration: colonne 'ct' ajoutée à la table vehicules")

    # Table RESERVATIONS
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS reservations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            clientId INTEGER NOT NULL,
            vehiculeId INTEGER NOT NULL,
            dateDebut TEXT NOT NULL,
            dateFin TEXT NOT NULL,
            dateRetour TEXT,
            prixTotal REAL NOT NULL,
            caution REAL DEFAULT 0,
            statut TEXT DEFAULT 'Confirmee',
            FOREIGN KEY (clientId) REFERENCES clients(id) ON DELETE RESTRICT,
            FOREIGN KEY (vehiculeId) REFERENCES vehicules(id) ON DELETE RESTRICT
        )
    ''')

    # Table PAIEMENTS
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS paiements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resaId INTEGER NOT NULL,
            montant REAL NOT NULL,
            date TEXT NOT NULL,
            mode TEXT DEFAULT 'Espèces',
            type TEXT DEFAULT 'Location',
            FOREIGN KEY (resaId) REFERENCES reservations(id) ON DELETE CASCADE
        )
    ''')

    conn.commit()
    conn.close()
    logging.info("Base de données initialisée")
    logging.info("=== AutoLoc v2.2 — Sync auto + Logs propres ===")

def sync_statut_vehicule(conn, vehiculeId):
    cursor = conn.cursor()
    today = datetime.now().strftime('%Y-%m-%d')

    # Ne jamais écraser un statut Maintenance saisi manuellement
    cursor.execute('SELECT statut FROM vehicules WHERE id = ?', (vehiculeId,))
    row = cursor.fetchone()
    if row and row[0] == 'Maintenance':
        return  # Respecter le choix manuel de l'utilisateur

    # Auto-transition : Confirmee → En cours si dateDebut <= aujourd'hui
    cursor.execute(
        '''UPDATE reservations SET statut = 'En cours'
           WHERE vehiculeId = ? AND statut = 'Confirmee'
           AND dateDebut <= ?''',
        (vehiculeId, today)
    )

    # Recalcul statut véhicule
    cursor.execute(
        '''SELECT COUNT(*) FROM reservations
           WHERE vehiculeId = ? AND statut = 'En cours'
           AND dateDebut <= ? AND dateFin >= ?''',
        (vehiculeId, today, today)
    )
    en_cours = cursor.fetchone()[0]
    nouveau_statut = 'En location' if en_cours > 0 else 'Disponible'
    cursor.execute('UPDATE vehicules SET statut = ? WHERE id = ?', (nouveau_statut, vehiculeId))

def auto_sync_tous_vehicules():
    """Au démarrage : synchronise le statut de TOUS les véhicules."""
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT id FROM vehicules')
    ids = [row[0] for row in cursor.fetchall()]
    for vid in ids:
        sync_statut_vehicule(conn, vid)
    conn.commit()
    conn.close()
    if ids:
        logging.info(f"Sync démarrage : {len(ids)} véhicule(s) synchronisé(s)")

init_db()
auto_sync_tous_vehicules()

# ============================================================
# FONCTIONS UTILES
# ============================================================

def verifier_chevauchement(vehiculeId, dateDebut, dateFin, exclude_id=None):
    """Vérifie si un véhicule est déjà réservé sur une période"""
    conn = get_db()
    try:
        cursor = conn.cursor()

        query = '''
            SELECT * FROM reservations
            WHERE vehiculeId = ?
            AND statut NOT IN ('Termine', 'Annule')
            AND dateDebut < ?
            AND dateFin > ?
        '''
        params = [vehiculeId, dateFin, dateDebut]

        if exclude_id:
            query += ' AND id != ?'
            params.append(exclude_id)

        cursor.execute(query, params)
        result = cursor.fetchall()
        return len(result) > 0
    finally:
        # CORRECTION: connexion toujours fermée même en cas d'erreur
        conn.close()

def sauvegarde_auto():
    """Sauvegarde la base de données dans le dossier local backups/.
    Utilise une connexion SQLite pour forcer un checkpoint WAL avant la copie,
    garantissant un fichier .db propre et cohérent."""
    os.makedirs(BACKUP_DIR, exist_ok=True)

    # Checkpoint WAL avant copie = fichier cohérent garanti
    try:
        conn_ck = sqlite3.connect(DB_PATH)
        conn_ck.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn_ck.close()
    except Exception:
        pass

    date = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_file = os.path.join(BACKUP_DIR, f'autoloc_backup_{date}.db')
    shutil.copy2(DB_PATH, backup_file)

    # Garder seulement les 20 dernières sauvegardes
    backups = sorted([f for f in os.listdir(BACKUP_DIR) if f.startswith('autoloc_backup_')])
    for old in backups[:-20]:
        try:
            os.remove(os.path.join(BACKUP_DIR, old))
        except Exception:
            pass

    logging.info(f"Sauvegarde effectuée: {backup_file}")

def backup_loop():
    while True:
        time.sleep(900)  # Toutes les 15 minutes
        try:
            sauvegarde_auto()
        except Exception as e:
            logging.error(f"Erreur sauvegarde auto: {e}")

threading.Thread(target=backup_loop, daemon=True).start()

# ============================================================
# ROUTE PING (test connexion léger)
# ============================================================
@app.route('/api/ping', methods=['GET'])
def ping():
    return jsonify({'status': 'ok'})

# ============================================================
# ROUTES API
# ============================================================

@app.route('/')
def index():
    return send_from_directory(BASE_DIR, 'index.html')

# Ressources locales (polices, icônes, export) — indispensables hors ligne
@app.route('/libs/<path:filename>')
def libs(filename):
    return send_from_directory(os.path.join(BASE_DIR, 'libs'), filename)

# ---------- CLIENTS ----------
@app.route('/api/clients/all', methods=['GET'])
def get_clients():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM clients ORDER BY id')
    clients = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(clients)

@app.route('/api/clients/add', methods=['POST'])
def add_client():
    data = request.json
    required = ['nom', 'prenom']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'Champ {field} requis'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO clients (nom, prenom, telephone, email, permis, validite)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (data['nom'], data['prenom'], data.get('telephone', ''),
          data.get('email', ''), data.get('permis', ''), data.get('validite', '')))
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()

    logging.info(f"Client ajouté: {data['nom']} {data['prenom']}")
    return jsonify({'id': new_id, **data}), 201

@app.route('/api/clients/update/<int:item_id>', methods=['PUT'])
def update_client(item_id):
    data = request.json
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE clients
        SET nom=?, prenom=?, telephone=?, email=?, permis=?, validite=?
        WHERE id=?
    ''', (data['nom'], data['prenom'], data.get('telephone', ''),
          data.get('email', ''), data.get('permis', ''), data.get('validite', ''), item_id))
    conn.commit()
    conn.close()
    logging.info(f"Client modifié: id={item_id}")
    return jsonify({'id': item_id, **data})

@app.route('/api/clients/delete/<int:item_id>', methods=['DELETE'])
def delete_client(item_id):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('SELECT COUNT(*) as count FROM reservations WHERE clientId=?', (item_id,))
    count = cursor.fetchone()[0]
    if count > 0:
        conn.close()
        return jsonify({'error': 'Ce client a des réservations, impossible de supprimer'}), 400

    cursor.execute('DELETE FROM clients WHERE id=?', (item_id,))
    conn.commit()
    conn.close()
    logging.info(f"Client supprimé: id={item_id}")
    return jsonify({'success': True})

# ---------- VEHICULES ----------
@app.route('/api/vehicules/all', methods=['GET'])
def get_vehicules():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM vehicules ORDER BY id')
    vehicules = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(vehicules)

@app.route('/api/vehicules/add', methods=['POST'])
def add_vehicule():
    data = request.json
    required = ['immat', 'marque', 'modele', 'prix']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'Champ {field} requis'}), 400

    if float(data['prix']) <= 0:
        return jsonify({'error': 'Le prix doit être supérieur à 0'}), 400

    conn = get_db()
    cursor = conn.cursor()
    try:
        cursor.execute('''
            INSERT INTO vehicules (immat, marque, modele, annee, carburant, prix, km, statut, assurance, ct)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (data['immat'], data['marque'], data['modele'], data.get('annee', ''),
              data.get('carburant', 'Essence'), data['prix'], data.get('km', 0),
              data.get('statut', 'Disponible'),
              data.get('assurance') or None, data.get('ct') or None))
        conn.commit()
        new_id = cursor.lastrowid
        conn.close()
        logging.info(f"Véhicule ajouté: {data['immat']}")
        return jsonify({'id': new_id, **data}), 201
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({'error': 'Cette immatriculation existe déjà'}), 400

@app.route('/api/vehicules/update/<int:item_id>', methods=['PUT'])
def update_vehicule(item_id):
    data = request.json
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE vehicules
        SET immat=?, marque=?, modele=?, annee=?, carburant=?, prix=?, km=?, statut=?,
            assurance=?, ct=?
        WHERE id=?
    ''', (data['immat'], data['marque'], data['modele'], data.get('annee', ''),
          data.get('carburant', 'Essence'), data['prix'], data.get('km', 0),
          data.get('statut', 'Disponible'),
          data.get('assurance') or None, data.get('ct') or None,
          item_id))
    conn.commit()
    conn.close()
    logging.info(f"Véhicule modifié: id={item_id}")
    return jsonify({'id': item_id, **data})

@app.route('/api/vehicules/delete/<int:item_id>', methods=['DELETE'])
def delete_vehicule(item_id):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute(
        '''SELECT COUNT(*) FROM reservations
           WHERE vehiculeId=? AND statut NOT IN ('Termine','Annule')''',
        (item_id,)
    )
    count = cursor.fetchone()[0]
    if count > 0:
        conn.close()
        return jsonify({'error': 'Ce véhicule a des réservations actives, impossible de supprimer'}), 400

    cursor.execute('DELETE FROM vehicules WHERE id=?', (item_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

# ---------- RESERVATIONS ----------
@app.route('/api/reservations/all', methods=['GET'])
def get_reservations():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM reservations ORDER BY id')
    reservations = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(reservations)

@app.route('/api/reservations/add', methods=['POST'])
def add_reservation():
    data = request.json

    required = ['clientId', 'vehiculeId', 'dateDebut', 'dateFin', 'prixTotal']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'Champ {field} requis'}), 400

    if data['dateFin'] <= data['dateDebut']:
        return jsonify({'error': 'La date de fin doit être après la date de début'}), 400

    if verifier_chevauchement(data['vehiculeId'], data['dateDebut'], data['dateFin']):
        return jsonify({'error': 'Ce véhicule est déjà réservé sur cette période'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO reservations (clientId, vehiculeId, dateDebut, dateFin, dateRetour, prixTotal, caution, statut)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (data['clientId'], data['vehiculeId'], data['dateDebut'], data['dateFin'],
          data.get('dateRetour'), data['prixTotal'], data.get('caution', 0),
          data.get('statut', 'Confirmee')))
    conn.commit()
    new_id = cursor.lastrowid

    sync_statut_vehicule(conn, data['vehiculeId'])
    conn.commit()

    conn.close()
    logging.info(f"Réservation ajoutée: id={new_id}")
    return jsonify({'id': new_id, **data}), 201

@app.route('/api/reservations/update/<int:item_id>', methods=['PUT'])
def update_reservation(item_id):
    data = request.json

    if data.get('dateFin') and data.get('dateDebut') and data['dateFin'] <= data['dateDebut']:
        return jsonify({'error': 'La date de fin doit être après la date de début'}), 400

    if verifier_chevauchement(data['vehiculeId'], data['dateDebut'], data['dateFin'], item_id):
        return jsonify({'error': 'Ce véhicule est déjà réservé sur cette période'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE reservations
        SET clientId=?, vehiculeId=?, dateDebut=?, dateFin=?, dateRetour=?, prixTotal=?, caution=?, statut=?
        WHERE id=?
    ''', (data['clientId'], data['vehiculeId'], data['dateDebut'], data['dateFin'],
          data.get('dateRetour'), data['prixTotal'], data.get('caution', 0),
          data.get('statut', 'Confirmee'), item_id))
    conn.commit()

    sync_statut_vehicule(conn, data['vehiculeId'])
    conn.commit()
    conn.close()
    return jsonify({'id': item_id, **data})

@app.route('/api/reservations/delete/<int:item_id>', methods=['DELETE'])
def delete_reservation(item_id):
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('SELECT vehiculeId FROM reservations WHERE id=?', (item_id,))
    row = cursor.fetchone()
    vehiculeId = row[0] if row else None

    cursor.execute('DELETE FROM reservations WHERE id=?', (item_id,))
    conn.commit()

    if vehiculeId:
        sync_statut_vehicule(conn, vehiculeId)
        conn.commit()

    conn.close()
    return jsonify({'success': True})

# ---------- PAIEMENTS ----------
@app.route('/api/paiements/all', methods=['GET'])
def get_paiements():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM paiements ORDER BY id')
    paiements = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return jsonify(paiements)

@app.route('/api/paiements/add', methods=['POST'])
def add_paiement():
    data = request.json
    required = ['resaId', 'montant', 'date']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'Champ {field} requis'}), 400

    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO paiements (resaId, montant, date, mode, type)
        VALUES (?, ?, ?, ?, ?)
    ''', (data['resaId'], data['montant'], data['date'],
          data.get('mode', 'Espèces'), data.get('type', 'Location')))
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    logging.info(f"Paiement ajouté: {new_id} - {data['montant']} DA")
    return jsonify({'id': new_id, **data}), 201

@app.route('/api/paiements/update/<int:item_id>', methods=['PUT'])
def update_paiement(item_id):
    data = request.json
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('''
        UPDATE paiements
        SET resaId=?, montant=?, date=?, mode=?, type=?
        WHERE id=?
    ''', (data['resaId'], data['montant'], data['date'],
          data.get('mode', 'Espèces'), data.get('type', 'Location'), item_id))
    conn.commit()
    conn.close()
    return jsonify({'id': item_id, **data})

@app.route('/api/paiements/delete/<int:item_id>', methods=['DELETE'])
def delete_paiement(item_id):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute('DELETE FROM paiements WHERE id=?', (item_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

# ---------- STATS ----------
@app.route('/api/stats', methods=['GET'])
def get_stats():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute('SELECT COUNT(*) FROM clients')
    total_clients = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM vehicules WHERE statut='Disponible'")
    vehicules_disponibles = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM reservations WHERE statut='En cours'")
    reservations_en_cours = cursor.fetchone()[0]

    # Chiffre d'affaires = locations facturées (hors annulées) + frais encaissés.
    # Les cautions sont des dépôts restituables : elles n'en font pas partie.
    cursor.execute("SELECT COALESCE(SUM(prixTotal), 0) FROM reservations WHERE statut != 'Annule'")
    total_locations = cursor.fetchone()[0]

    cursor.execute("SELECT COALESCE(SUM(montant), 0) FROM paiements WHERE type = 'Frais'")
    total_frais = cursor.fetchone()[0]

    cursor.execute("SELECT COALESCE(SUM(montant), 0) FROM paiements WHERE type IN ('Location', 'Frais')")
    encaisse = cursor.fetchone()[0]

    # Reste à payer : par réservation, montant dû moins les paiements « Location »
    cursor.execute('''
        SELECT COALESCE(SUM(MAX(0, r.prixTotal - COALESCE(p.paye, 0))), 0)
        FROM reservations r
        LEFT JOIN (SELECT resaId, SUM(montant) AS paye FROM paiements
                   WHERE type = 'Location' GROUP BY resaId) p ON p.resaId = r.id
        WHERE r.statut != 'Annule'
    ''')
    reste_a_payer = cursor.fetchone()[0]

    conn.close()

    return jsonify({
        'total_clients': total_clients,
        'vehicules_disponibles': vehicules_disponibles,
        'reservations_en_cours': reservations_en_cours,
        'chiffre_affaires': total_locations + total_frais,
        'encaisse': encaisse,
        'reste_a_payer': reste_a_payer
    })

# ---------- BACKUP ----------
@app.route('/api/backup', methods=['POST'])
def do_backup():
    try:
        sauvegarde_auto()
        return jsonify({'success': True, 'message': 'Sauvegarde effectuée'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ============================================================
# LANCEMENT
# ============================================================
if __name__ == '__main__':
    print("=" * 55)
    print("  🚗  AutoLoc — Serveur démarré !")
    print("=" * 55)
    print(f"  📁 Base de données : {DB_PATH}")
    print(f"  📁 Backups : {BACKUP_DIR}")
    print("  👉  http://localhost:5000")
    print("  ⛔  Fermez cette fenêtre pour arrêter")
    if USE_WAITRESS:
        print("  ✅  Mode production (waitress)")
    else:
        print("  ⚠️  Mode développement (installez waitress pour la production)")
    print("=" * 55)

    try:
        sauvegarde_auto()
    except:
        pass

    if USE_WAITRESS:
        waitress_serve(app, host='127.0.0.1', port=5000, threads=4)
    else:
        app.run(debug=False, host='127.0.0.1', port=5000)
