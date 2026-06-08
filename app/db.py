import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DB_PATH = BASE_DIR / "database.sqlite3"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _columns(cur, table: str) -> set[str]:
    cur.execute(f"PRAGMA table_info({table})")
    return {row[1] for row in cur.fetchall()}


def _add_col(cur, table: str, col: str, ddl: str):
    if col not in _columns(cur, table):
        cur.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def init_db():
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("PRAGMA foreign_keys = ON")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS rite_imports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_name TEXT NOT NULL,
        saved_path TEXT NOT NULL,
        uploaded_at TEXT NOT NULL,
        row_count INTEGER NOT NULL
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS equipment (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        import_id INTEGER,
        equipment_id TEXT,
        equip_code TEXT,
        serial_no TEXT,
        description TEXT,
        located TEXT,
        pau TEXT,
        au TEXT,
        assoc_id TEXT,
        mvt TEXT,
        tec TEXT,
        life REAL,
        cert TEXT,
        rep TEXT,
        serv TEXT,
        mod TEXT,
        unit_fa TEXT,
        rite_status_type TEXT,
        readiness_status TEXT,
        readiness_reason TEXT,
        updated_at TEXT,
        UNIQUE(serial_no, equipment_id)
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS er_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        er_number TEXT UNIQUE NOT NULL,
        job_name TEXT NOT NULL,
        client TEXT,
        well TEXT,
        location TEXT,
        load_out_date TEXT,
        responsible TEXT,
        status TEXT NOT NULL,
        comment TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS er_request_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        er_request_id INTEGER NOT NULL,
        item_source TEXT DEFAULT 'RITE',
        equipment_category TEXT,
        equipment_type TEXT NOT NULL,
        description TEXT,
        required_qty INTEGER DEFAULT 1,
        assigned_serial_no TEXT,
        assigned_equipment_id TEXT,
        assigned_unit_fa TEXT,
        assigned_pau TEXT,
        assigned_au TEXT,
        assignment_status TEXT DEFAULT 'Required',
        comment TEXT,
        FOREIGN KEY(er_request_id) REFERENCES er_requests(id) ON DELETE CASCADE
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        er_request_id INTEGER NOT NULL,
        item_id INTEGER,
        serial_no TEXT NOT NULL,
        equipment_id TEXT,
        unit_fa TEXT,
        pau TEXT,
        au TEXT,
        booking_status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        released_at TEXT,
        FOREIGN KEY(er_request_id) REFERENCES er_requests(id) ON DELETE CASCADE,
        FOREIGN KEY(item_id) REFERENCES er_request_items(id) ON DELETE SET NULL
    )
    """)

    cur.execute("""
    CREATE TABLE IF NOT EXISTS change_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        user_name TEXT,
        action TEXT NOT NULL,
        er_request_id INTEGER,
        details TEXT
    )
    """)

    # migrations for earlier MVP databases
    for table, col, ddl in [
        ("equipment", "pau", "TEXT"),
        ("equipment", "au", "TEXT"),
        ("equipment", "assoc_id", "TEXT"),
        ("er_requests", "updated_at", "TEXT"),
        ("er_requests", "mobilisation_date", "TEXT"),
        ("er_requests", "client_required_on_site_date", "TEXT"),
        ("er_requests", "country", "TEXT"),
        ("er_requests", "rig", "TEXT"),
        ("er_requests", "fdp_activity_number", "TEXT"),
        ("er_requests", "fdp_link_to_jra_prepare", "TEXT"),
        ("er_requests", "server_link_to_job_design_folder", "TEXT"),
        ("er_requests", "estimated_job_duration", "TEXT"),
        ("er_requests", "requested_date", "TEXT"),
        ("er_requests", "tlm_accepted_date", "TEXT"),
        ("er_requests", "subject", "TEXT"),
        ("er_requests", "chemical_sources", "TEXT DEFAULT 'No'"),
        ("er_requests", "dual_use", "TEXT DEFAULT 'No'"),
        ("er_requests", "explosives", "TEXT DEFAULT 'No'"),
        ("er_requests", "lithium_batteries", "TEXT DEFAULT 'No'"),
        ("er_requests", "other_dg", "TEXT DEFAULT 'No'"),
        ("er_requests", "assigned_technician", "TEXT"),
        ("er_requests", "job_overview", "TEXT"),
        ("er_requests", "third_party_equipment", "TEXT"),
        ("er_requests", "client_tpi_required", "TEXT DEFAULT 'No'"),
        ("er_requests", "client_tpi_details", "TEXT"),
        ("er_requests", "client_release_required", "TEXT DEFAULT 'No'"),
        ("er_requests", "client_release_details", "TEXT"),
        ("er_requests", "rig_tpi_required", "TEXT DEFAULT 'No'"),
        ("er_requests", "rig_tpi_details", "TEXT"),
        ("er_requests", "rig_release_required", "TEXT DEFAULT 'No'"),
        ("er_requests", "rig_release_details", "TEXT"),
        ("er_requests", "selected_pau", "TEXT"),
        ("er_request_items", "item_source", "TEXT DEFAULT 'RITE'"),
        ("er_request_items", "equipment_category", "TEXT"),
        ("er_request_items", "description", "TEXT"),
        ("er_request_items", "assigned_pau", "TEXT"),
        ("er_request_items", "assigned_au", "TEXT"),
        ("bookings", "pau", "TEXT"),
        ("bookings", "au", "TEXT"),
        ("bookings", "released_at", "TEXT"),
    ]:
        _add_col(cur, table, col, ddl)

    conn.commit()
    conn.close()
