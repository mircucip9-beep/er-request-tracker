from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from io import BytesIO
import base64
import hashlib
import html as html_lib
import sqlite3
from urllib.parse import quote

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from db import DB_PATH, get_conn, init_db
from rite_import import import_rite_file

ACTIVE_BOOKING_STATUSES = ("Assigned", "In Preparation", "Ready", "Dispatched", "On Job")
ACTIVE_ER_STATUSES = ("Draft", "Submitted", "Approved", "In Preparation", "Ready", "Dispatched")
ER_STATUSES = ["Draft", "Submitted", "Approved", "In Preparation", "Ready", "Dispatched", "Closed", "Cancelled"]
ITEM_STATUSES = ["Required", "Assigned", "In Preparation", "Ready", "Dispatched", "On Job", "Returned", "Cancelled", "Closed"]
YES_NO = ["No", "Yes"]
APPROVAL_STATUSES = ["Pending", "Approved", "Rejected"]
CONTACT_ROLES = ["Admin", "Engineer", "TLM Supervisor", "RPE BLM Manager", "GU TLM Manager", "Other"]
MANUAL_CATEGORIES = ["Ready Boxes", "Rig Up", "Surface Equipment", "Cables", "Accessories", "Seismic", "Peak", "WHE", "RSA", "Consumables", "Third Party", "Other"]
ASSEMBLY_IMAGE_DIR = DB_PATH.parent / "data" / "assembly_images"
ASSEMBLY_IMAGE_DIR.mkdir(parents=True, exist_ok=True)
USERS_DIR = DB_PATH.parent / "data" / "users"
USERS_DIR.mkdir(parents=True, exist_ok=True)
USERS_XLSX_PATH = USERS_DIR / "users.xlsx"

st.set_page_config(page_title="ER Request Tracker", layout="wide")
init_db()


def ensure_app_migrations():
    """Small UI-level migrations that do not require changing db.py."""
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("PRAGMA table_info(er_requests)")
    cols = {row[1] for row in cur.fetchall()}
    request_cols = {
        "assembly_image_path": "TEXT",
        "requester_name": "TEXT",
        "requester_email": "TEXT",
        "requester_phone": "TEXT",
        "tlm_supervisor_name": "TEXT",
        "tlm_supervisor_email": "TEXT",
        "tlm_supervisor_phone": "TEXT",
        "blm_manager_name": "TEXT",
        "blm_manager_email": "TEXT",
        "blm_manager_phone": "TEXT",
        "gu_tlm_manager_name": "TEXT",
        "gu_tlm_manager_email": "TEXT",
        "gu_tlm_manager_phone": "TEXT",
        "blm_approval_status": "TEXT DEFAULT 'Pending'",
        "blm_approved_at": "TEXT",
        "blm_approval_comment": "TEXT",
        "gu_tlm_approval_status": "TEXT DEFAULT 'Pending'",
        "gu_tlm_approved_at": "TEXT",
        "gu_tlm_approval_comment": "TEXT",
        "workflow_status": "TEXT DEFAULT 'Draft'",
        "workflow_completed_at": "TEXT",
    }
    for col, ddl in request_cols.items():
        if col not in cols:
            cur.execute(f"ALTER TABLE er_requests ADD COLUMN {col} {ddl}")

    # Combo model: engineer requests equipment by run/configuration (Combo),
    # while TLM still assigns individual serial-number slots.
    cur.execute("PRAGMA table_info(er_request_items)")
    item_cols = {row[1] for row in cur.fetchall()}
    if "combo_no" not in item_cols:
        cur.execute("ALTER TABLE er_request_items ADD COLUMN combo_no TEXT")
    if "string_type" not in item_cols:
        cur.execute("ALTER TABLE er_request_items ADD COLUMN string_type TEXT DEFAULT 'Main'")

    cur.execute("""
    CREATE TABLE IF NOT EXISTS role_contacts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        role TEXT NOT NULL,
        name TEXT NOT NULL,
        login TEXT,
        email TEXT,
        phone TEXT,
        active TEXT DEFAULT 'Yes',
        password_hash TEXT,
        comment TEXT,
        imported_at TEXT NOT NULL
    )
    """)

    cur.execute("PRAGMA table_info(role_contacts)")
    contact_cols = {row[1] for row in cur.fetchall()}
    if "login" not in contact_cols:
        cur.execute("ALTER TABLE role_contacts ADD COLUMN login TEXT")
    if "password_hash" not in contact_cols:
        cur.execute("ALTER TABLE role_contacts ADD COLUMN password_hash TEXT")

    conn.commit()
    conn.close()


ensure_app_migrations()



def inject_app_css():
    """Apply the enterprise dark theme. Works together with .streamlit/config.toml
    (base=dark) which fixes light widget surfaces at the source; this CSS refines
    typography, spacing, dropdown/menu portals, tables and the process stepper."""
    st.markdown(
        """
        <style>
            :root {
                --er-bg: #0b1220;
                --er-bg2: #0f172a;
                --er-panel: #111a2e;
                --er-panel-soft: #16223c;
                --er-field: #0f1b30;
                --er-border: rgba(148, 163, 184, 0.20);
                --er-border-strong: rgba(148, 163, 184, 0.34);
                --er-text: #e6edf6;
                --er-muted: #9fb0c7;
                --er-blue: #38bdf8;
                --er-blue-2: #2563eb;
                --er-green: #22c55e;
                --er-yellow: #f59e0b;
                --er-red: #ef4444;
            }

            .stApp {
                background:
                    radial-gradient(1200px 480px at 88% -8%, rgba(56,189,248,0.10), transparent 60%),
                    linear-gradient(180deg, #0b1220 0%, #0d1526 55%, #0b1220 100%);
                color: var(--er-text);
            }

            /* Enterprise system font stack (no external CDN, corporate-network safe) */
            html, body, .stApp, input, textarea, button, select,
            div[data-testid="stMarkdownContainer"], div[data-baseweb="select"] {
                font-family: "Segoe UI", -apple-system, BlinkMacSystemFont, Roboto,
                    "Helvetica Neue", Arial, "Noto Sans", system-ui, sans-serif !important;
                font-feature-settings: "cv02","cv03","cv04","ss01";
            }
            h1, h2, h3, .er-hero-title {
                font-family: "Segoe UI Semibold", "Segoe UI", -apple-system, Roboto, system-ui, sans-serif !important;
            }

            /* Tighter, more concise main container */
            .block-container { padding-top: 1.4rem; padding-bottom: 3rem; max-width: 1400px; }

            h1, h2, h3 { letter-spacing: -0.015em; color: #f4f8ff; }
            h1 { font-weight: 800; } h2, h3 { font-weight: 700; }
            .stApp, p, span, label, li, div[data-testid="stMarkdownContainer"] { color: var(--er-text); }
            .stCaption, small, [data-testid="stCaptionContainer"] { color: var(--er-muted) !important; }

            /* ---------- Sidebar ---------- */
            section[data-testid="stSidebar"] {
                background: linear-gradient(180deg, #070d1a 0%, #0c1424 100%);
                border-right: 1px solid var(--er-border);
            }
            section[data-testid="stSidebar"] * { color: var(--er-text); }

            /* Sidebar nav radio -> menu cards */
            section[data-testid="stSidebar"] div[role="radiogroup"] { gap: 2px; }
            section[data-testid="stSidebar"] div[role="radiogroup"] > label {
                background: rgba(148,163,184,0.05);
                border: 1px solid transparent;
                border-radius: 10px;
                padding: 7px 11px;
                margin-bottom: 4px;
                transition: background .15s ease, border-color .15s ease;
            }
            section[data-testid="stSidebar"] div[role="radiogroup"] > label:hover {
                background: rgba(56,189,248,0.10);
                border-color: rgba(56,189,248,0.40);
            }

            /* ---------- Inputs / selects / textareas ---------- */
            input, textarea,
            div[data-baseweb="input"] input,
            div[data-baseweb="textarea"] textarea,
            div[data-baseweb="select"] > div,
            div[data-baseweb="base-input"] {
                color: var(--er-text) !important;
                -webkit-text-fill-color: var(--er-text) !important;
                caret-color: var(--er-blue) !important;
                background-color: var(--er-field) !important;
                border-radius: 10px !important;
            }
            div[data-baseweb="input"], div[data-baseweb="textarea"], div[data-baseweb="select"] > div {
                border: 1px solid var(--er-border) !important;
            }
            input::placeholder, textarea::placeholder {
                color: var(--er-muted) !important; -webkit-text-fill-color: var(--er-muted) !important; opacity: 1 !important;
            }

            /* ---------- Dropdown / menu portals (the white-on-white culprits) ---------- */
            div[data-baseweb="popover"],
            div[data-baseweb="popover"] > div,
            div[data-baseweb="menu"],
            ul[role="listbox"], ul[data-testid="stVirtualDropdown"] {
                background-color: var(--er-panel) !important;
                color: var(--er-text) !important;
                border: 1px solid var(--er-border-strong) !important;
                border-radius: 12px !important;
            }
            li[role="option"], div[data-baseweb="menu"] li {
                background-color: var(--er-panel) !important;
                color: var(--er-text) !important;
            }
            li[role="option"]:hover, li[role="option"][aria-selected="true"],
            div[data-baseweb="menu"] li:hover {
                background-color: rgba(56,189,248,0.16) !important;
                color: #ffffff !important;
            }
            /* Multiselect chips */
            span[data-baseweb="tag"] { background-color: rgba(56,189,248,0.20) !important; color: #eaf6ff !important; }

            /* ---------- Buttons ---------- */
            .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button {
                border-radius: 11px;
                border: 1px solid rgba(56,189,248,0.35);
                background: linear-gradient(135deg, rgba(14,165,233,0.95), rgba(37,99,235,0.95));
                color: #ffffff; font-weight: 650;
                box-shadow: 0 8px 20px rgba(37,99,235,0.22);
            }
            .stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover {
                filter: brightness(1.06);
                border-color: rgba(56,189,248,0.65);
            }
            .stButton > button:disabled, .stDownloadButton > button:disabled, .stFormSubmitButton > button:disabled {
                background: rgba(30,41,59,0.65); color: rgba(226,232,240,0.45);
                border-color: var(--er-border); box-shadow: none;
            }

            /* ---------- Metrics ---------- */
            div[data-testid="stMetric"] {
                background: linear-gradient(180deg, rgba(17,26,46,0.92), rgba(12,20,36,0.92));
                border: 1px solid var(--er-border);
                border-radius: 16px; padding: 14px 16px;
                box-shadow: 0 10px 26px rgba(0,0,0,0.25);
            }
            div[data-testid="stMetricValue"] { color: #f4f8ff; }
            div[data-testid="stMetricLabel"] { color: var(--er-muted); }

            /* ---------- Tables / data editor ---------- */
            div[data-testid="stDataFrame"], div[data-testid="stDataEditor"] {
                border-radius: 14px; overflow: hidden; border: 1px solid var(--er-border);
            }
            div[data-testid="stDataFrame"] thead tr th, div[data-testid="stDataEditor"] thead tr th {
                background: #0a1120 !important; color: var(--er-text) !important; font-weight: 700;
            }

            /* ---------- Expanders / tabs / misc ---------- */
            div[data-testid="stExpander"] {
                border: 1px solid var(--er-border); border-radius: 12px; background: rgba(17,26,46,0.55);
            }
            button[data-baseweb="tab"] { font-weight: 650; }
            div[data-baseweb="tab-highlight"] { background-color: var(--er-blue) !important; }
            hr { border-color: var(--er-border) !important; }
            div[data-testid="stProgress"] > div > div > div {
                background: linear-gradient(90deg, var(--er-blue), var(--er-green)) !important;
            }
            /* Streamlit status boxes a touch more legible on dark */
            div[data-testid="stAlert"] { border-radius: 12px; }

            /* ---------- Hero (kept) ---------- */
            .er-hero {
                padding: 22px 26px; border-radius: 20px;
                border: 1px solid rgba(56,189,248,0.22);
                background:
                    linear-gradient(135deg, rgba(15,23,42,0.96), rgba(22,34,60,0.78)),
                    radial-gradient(circle at 92% 8%, rgba(56,189,248,0.18), transparent 18rem);
                box-shadow: 0 16px 44px rgba(0,0,0,0.30); margin-bottom: 18px;
            }
            .er-hero-title { font-size: 1.9rem; line-height: 1.1; font-weight: 800; color: #f8fafc; margin-bottom: 6px; }
            .er-hero-subtitle { color: var(--er-muted); font-size: 0.98rem; }

            /* ---------- RITE freshness cards (kept) ---------- */
            .rite-card { border-radius: 14px; padding: 13px 14px; border: 1px solid var(--er-border);
                background: rgba(17,26,46,0.7); margin: 10px 0 14px 0; }
            .rite-card-title { font-size: 0.74rem; color: var(--er-muted); text-transform: uppercase; letter-spacing: 0.08em; margin-bottom: 6px; }
            .rite-card-value { font-size: 1.02rem; font-weight: 750; color: #f8fafc; }
            .rite-card-detail { font-size: 0.82rem; color: var(--er-muted); margin-top: 4px; }
            .rite-fresh { border-color: rgba(34,197,94,0.45); }
            .rite-aging { border-color: rgba(245,158,11,0.55); }
            .rite-old { border-color: rgba(239,68,68,0.65); }
            .rite-missing { border-color: rgba(148,163,184,0.35); }

            /* ---------- Status pills (kept) ---------- */
            .er-pill { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 0.78rem; font-weight: 700; letter-spacing: 0.02em; border: 1px solid transparent; }
            .er-pill-ready   { background: rgba(34,197,94,0.16);  color: #4ade80; border-color: rgba(34,197,94,0.45); }
            .er-pill-warning { background: rgba(245,158,11,0.16); color: #fbbf24; border-color: rgba(245,158,11,0.5); }
            .er-pill-blocked { background: rgba(239,68,68,0.16);  color: #f87171; border-color: rgba(239,68,68,0.5); }
            .er-pill-neutral { background: rgba(148,163,184,0.16);color: #cbd5e1; border-color: rgba(148,163,184,0.4); }

            /* ---------- Vertical process stepper (sidebar) ---------- */
            .er-steps { margin: 6px 2px 10px 2px; }
            .er-steps .row { position: relative; display: flex; align-items: flex-start; gap: 10px; padding: 2px 0 12px 0; }
            .er-steps .row:last-child { padding-bottom: 0; }
            .er-steps .row::before {
                content: ""; position: absolute; left: 9px; top: 22px; bottom: -2px; width: 2px;
                background: var(--er-border-strong);
            }
            .er-steps .row:last-child::before { display: none; }
            .er-steps .dot {
                flex: 0 0 auto; width: 20px; height: 20px; border-radius: 50%;
                display: flex; align-items: center; justify-content: center;
                font-size: 11px; font-weight: 800; z-index: 1;
                border: 2px solid var(--er-border-strong); background: var(--er-panel); color: var(--er-muted);
            }
            .er-steps .meta { display: flex; flex-direction: column; line-height: 1.1; }
            .er-steps .name { font-size: 0.86rem; font-weight: 650; color: var(--er-text); }
            .er-steps .sub { font-size: 0.72rem; color: var(--er-muted); margin-top: 1px; }
            .er-steps .done .dot { background: var(--er-green); border-color: var(--er-green); color: #04210f; }
            .er-steps .done .name { color: var(--er-muted); }
            .er-steps .current .dot { background: var(--er-blue); border-color: var(--er-blue); color: #02131f; box-shadow: 0 0 0 4px rgba(56,189,248,0.18); }
            .er-steps .current .name { color: #ffffff; font-weight: 750; }
            .er-steps .done::before { background: var(--er-green); }
            .er-steps .cancelled .dot { background: var(--er-red); border-color: var(--er-red); color: #2a0606; }
            .er-step-link { text-decoration: none !important; display: block; border-radius: 8px; }
            .er-step-link:hover { background: rgba(56,189,248,0.08); }
            .er-step-link:hover .name { color: var(--er-blue); }
            .er-step-link .row { cursor: pointer; }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_app_header():
    st.markdown(
        """
        <div class="er-hero">
            <div class="er-hero-title">ER Request Tracker</div>
            <div class="er-hero-subtitle">
                RITE import · Equipment request · TLM assignment · Approvals · Readiness control · Printable report
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def latest_rite_import_info() -> dict:
    df = query_df("""
        SELECT file_name, uploaded_at, row_count
        FROM rite_imports
        ORDER BY id DESC
        LIMIT 1
    """)
    if df.empty:
        return {"exists": False}

    row = df.iloc[0].to_dict()
    uploaded_text = str(row.get("uploaded_at") or "")
    uploaded_dt = None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            uploaded_dt = datetime.strptime(uploaded_text[:19] if fmt.endswith("%S") else uploaded_text[:10], fmt)
            break
        except Exception:
            pass

    days_old = None
    if uploaded_dt:
        days_old = max(0, (datetime.now().date() - uploaded_dt.date()).days)

    return {
        "exists": True,
        "file_name": row.get("file_name") or "",
        "uploaded_at": uploaded_text,
        "row_count": row.get("row_count") or 0,
        "days_old": days_old,
    }


def render_rite_freshness_sidebar():
    info = latest_rite_import_info()
    if not info.get("exists"):
        st.sidebar.markdown(
            """
            <div class="rite-card rite-missing">
                <div class="rite-card-title">RITE Export freshness</div>
                <div class="rite-card-value">No RITE file loaded</div>
                <div class="rite-card-detail">Upload current RITE export before assigning equipment.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        return

    days_old = info.get("days_old")
    if days_old is None:
        css_class = "rite-aging"
        status = "Upload date unknown"
        detail = str(info.get("uploaded_at") or "")
    elif days_old <= 1:
        css_class = "rite-fresh"
        status = f"Fresh · {days_old} day(s) old"
        detail = "Current enough for daily work."
    elif days_old <= 3:
        css_class = "rite-aging"
        status = f"Check · {days_old} day(s) old"
        detail = "Consider uploading a newer RITE export."
    else:
        css_class = "rite-old"
        status = f"Old · {days_old} day(s) old"
        detail = "Risk of outdated equipment availability."

    file_name = html_lib.escape(str(info.get("file_name") or ""))
    uploaded_at = html_lib.escape(str(info.get("uploaded_at") or ""))
    row_count = html_lib.escape(str(info.get("row_count") or ""))
    st.sidebar.markdown(
        f"""
        <div class="rite-card {css_class}">
            <div class="rite-card-title">RITE Export freshness</div>
            <div class="rite-card-value">{status}</div>
            <div class="rite-card-detail">File: {file_name}</div>
            <div class="rite-card-detail">Uploaded: {uploaded_at}</div>
            <div class="rite-card-detail">Rows: {row_count}</div>
            <div class="rite-card-detail">{detail}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# Logical blocks of the whole ER process, shown as a vertical stepper on the left.
PROCESS_STAGES = [
    ("Draft", "Engineer drafts ER & Combos"),
    ("Submitted", "Sent for approval"),
    ("Approved", "RPE / GU TLM approved"),
    ("In Preparation", "TLM assigns equipment"),
    ("Ready", "ER Team prepared / baskets"),
    ("Dispatched", "Shipped to location"),
    ("Closed", "Job complete"),
]


def render_process_progress_sidebar(available_sections=None):
    """Interactive vertical progress of one ER Request through the whole process.

    Each stage links to the section where that step is performed (if the current
    role has access to it), using ?goto= query-param navigation.
    """
    available_sections = set(available_sections or [])
    # Stage -> section that handles this step (first available wins)
    stage_targets = {
        "Draft": ["Create ER Request", "Edit ER Request"],
        "Submitted": ["ER Approvals", "Edit ER Request"],
        "Approved": ["ER Approvals", "Assign Equipment"],
        "In Preparation": ["Assign Equipment", "Request Equipment"],
        "Ready": ["ER Report / Print View"],
        "Dispatched": ["ER Report / Print View"],
        "Closed": ["ER Report / Print View"],
    }

    ers = query_df(
        "SELECT id, er_number, job_name, status FROM er_requests ORDER BY id DESC LIMIT 200"
    )
    st.sidebar.markdown("### Process status")
    if ers.empty:
        st.sidebar.caption("No ER Requests yet.")
        return

    labels = {f"{r.er_number} — {r.job_name}": int(r.id) for r in ers.itertuples()}
    choice = st.sidebar.selectbox("Track ER", list(labels.keys()), key="track_er_progress")
    er = ers[ers["id"] == labels[choice]].iloc[0]
    status = str(er.get("status") or "Draft").strip()

    stage_names = [s for s, _ in PROCESS_STAGES]
    cancelled = status == "Cancelled"
    cur = stage_names.index(status) if status in stage_names else (len(stage_names) - 1 if status == "Closed" else 0)

    rows_html = []
    for i, (name, sub) in enumerate(PROCESS_STAGES):
        if cancelled:
            cls, mark = ("pending", "○")
        elif i < cur:
            cls, mark = ("done", "✓")
        elif i == cur:
            cls, mark = ("current", "●")
        else:
            cls, mark = ("pending", "○")

        target = next((t for t in stage_targets.get(name, []) if t in available_sections), None)
        row_inner = (
            f'<div class="row {cls}"><div class="dot">{mark}</div>'
            f'<div class="meta"><div class="name">{esc(name)}</div>'
            f'<div class="sub">{esc(sub)}</div></div></div>'
        )
        if target:
            rows_html.append(f'<a class="er-step-link" target="_self" href="?goto={quote(target)}">{row_inner}</a>')
        else:
            rows_html.append(row_inner)

    pct = 0 if not stage_names else int(round(100 * (cur + (0 if cancelled else 1)) / len(stage_names)))
    if cancelled:
        st.sidebar.markdown(
            '<span class="er-pill er-pill-blocked">CANCELLED</span>', unsafe_allow_html=True
        )
    st.sidebar.markdown(
        f'<div class="er-steps">{"".join(rows_html)}</div>', unsafe_allow_html=True
    )
    if not cancelled:
        st.sidebar.caption(f"Overall: {pct}% • current status: {status} • tap a step to jump")


def query_df(sql: str, params: tuple = ()) -> pd.DataFrame:
    conn = get_conn()
    df = pd.read_sql_query(sql, conn, params=params)
    conn.close()
    return df


def execute(sql: str, params: tuple = ()):
    conn = get_conn()
    cur = conn.cursor()
    cur.execute(sql, params)
    conn.commit()
    last_id = cur.lastrowid
    conn.close()
    return last_id


def execute_many(statements: list[tuple[str, tuple]]):
    conn = get_conn()
    cur = conn.cursor()
    for sql, params in statements:
        cur.execute(sql, params)
    conn.commit()
    conn.close()



def hash_password(password: str) -> str:
    """Return a stable hash for local password checking."""
    text = str(password or "")
    if not text:
        return ""
    return hashlib.sha256(("ER_REQUEST_LOCAL_SALT::" + text).encode("utf-8")).hexdigest()


def verify_password(password: str, password_hash: str) -> bool:
    return bool(password_hash) and hash_password(password) == str(password_hash or "")


def normalize_contact_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize Excel role/contact columns to role, name, email, phone, active, comment."""
    aliases = {
        "role": ["role", "роль", "position", "должность"],
        "name": ["name", "имя", "фио", "full name", "employee", "сотрудник"],
        "login": ["login", "логин", "user", "username", "user name", "account"],
        "email": ["email", "e-mail", "mail", "почта", "адрес"],
        "phone": ["phone", "телефон", "mobile", "рабочий телефон", "work phone"],
        "active": ["active", "активен", "enabled"],
        "password": ["password", "пароль", "pin", "pass"],
        "comment": ["comment", "комментарий", "notes", "note"],
    }
    normalized = {" ".join(str(c).strip().lower().split()): c for c in df.columns}
    out = pd.DataFrame()
    for target, names in aliases.items():
        source = None
        for name in names:
            key = " ".join(name.lower().split())
            if key in normalized:
                source = normalized[key]
                break
        out[target] = df[source].fillna("").astype(str).str.strip() if source else ""
    out["active"] = out["active"].replace("", "Yes")
    out = out[(out["role"].str.strip() != "") & (out["name"].str.strip() != "")]
    return out


def import_role_contacts(uploaded_file) -> int:
    """Import role matrix from Excel into local SQLite."""
    df = pd.read_excel(uploaded_file, engine="openpyxl")
    normalized = normalize_contact_columns(df)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_conn()
    cur = conn.cursor()
    cur.execute("DELETE FROM role_contacts")
    for _, row in normalized.iterrows():
        cur.execute(
            """
            INSERT INTO role_contacts(role, name, login, email, phone, active, password_hash, comment, imported_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (row["role"], row["name"], row.get("login", ""), row["email"], row["phone"], row["active"], hash_password(row.get("password", "")), row["comment"], now),
        )
    conn.commit()
    conn.close()
    return len(normalized)


def role_contacts_df(role_name: str | None = None) -> pd.DataFrame:
    if role_name:
        return query_df(
            "SELECT id, role, name, login, email, phone, active, comment FROM role_contacts WHERE role=? AND active!='No' ORDER BY name",
            (role_name,),
        )
    return query_df("SELECT id, role, name, login, email, phone, active, comment FROM role_contacts ORDER BY role, name")


def contact_label(row) -> str:
    email = str(row.get("email") or "").strip()
    phone = str(row.get("phone") or "").strip()
    extra = " | ".join([x for x in [email, phone] if x])
    return f"{row.get('name')}" + (f" | {extra}" if extra else "")


def contact_selectbox(label: str, role_name: str, key: str, default_name: str = "") -> dict:
    contacts = role_contacts_df(role_name)
    if contacts.empty:
        typed = st.text_input(label, value=default_name, key=key + "_manual")
        return {"name": typed, "email": "", "phone": ""}
    records = contacts.to_dict(orient="records")
    options = ["— not selected —"] + [contact_label(r) for r in records]
    default_index = 0
    if default_name:
        for idx, rec in enumerate(records, start=1):
            if str(rec.get("name") or "").strip() == str(default_name).strip():
                default_index = idx
                break
    selected = st.selectbox(label, options, index=default_index, key=key)
    if selected == "— not selected —":
        return {"name": "", "email": "", "phone": ""}
    rec = records[options.index(selected) - 1]
    return {"name": rec.get("name", ""), "email": rec.get("email", ""), "phone": rec.get("phone", "")}



def create_default_users_excel_if_missing() -> None:
    """Create first-start Excel user template with default Admin if it does not exist."""
    if USERS_XLSX_PATH.exists():
        return
    default_users = pd.DataFrame([
        {
            "Role": "Admin",
            "Name": "System Administrator",
            "Login": "admin",
            "Password": "admin123",
            "Email": "",
            "Phone": "",
            "Active": "Yes",
            "Comment": "Default first-start admin. Change password after first login.",
        },
        {
            "Role": "Engineer",
            "Name": "Engineer Name",
            "Login": "engineer1",
            "Password": "change_me",
            "Email": "engineer@company.com",
            "Phone": "",
            "Active": "No",
            "Comment": "Example row. Set Active=Yes when ready.",
        },
        {
            "Role": "TLM Supervisor",
            "Name": "TLM Supervisor Name",
            "Login": "tlm1",
            "Password": "change_me",
            "Email": "tlm@company.com",
            "Phone": "",
            "Active": "No",
            "Comment": "Example row. Set Active=Yes when ready.",
        },
        {
            "Role": "RPE BLM Manager",
            "Name": "BLM Manager Name",
            "Login": "blm1",
            "Password": "change_me",
            "Email": "blm@company.com",
            "Phone": "",
            "Active": "No",
            "Comment": "Example row. Set Active=Yes when ready.",
        },
        {
            "Role": "GU TLM Manager",
            "Name": "GU TLM Manager Name",
            "Login": "gutlm1",
            "Password": "change_me",
            "Email": "gutlm@company.com",
            "Phone": "",
            "Active": "No",
            "Comment": "Example row. Set Active=Yes when ready.",
        },
    ])
    with pd.ExcelWriter(USERS_XLSX_PATH, engine="openpyxl") as writer:
        default_users.to_excel(writer, index=False, sheet_name="Users")


def ensure_default_admin_user() -> None:
    """On first start, create users.xlsx and import it into SQLite if no users exist."""
    create_default_users_excel_if_missing()
    existing = query_df("SELECT COUNT(*) AS cnt FROM role_contacts")
    if not existing.empty and int(existing.iloc[0]["cnt"] or 0) > 0:
        return
    df = pd.read_excel(USERS_XLSX_PATH, engine="openpyxl")
    normalized = normalize_contact_columns(df)
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    conn = get_conn()
    cur = conn.cursor()
    for _, row in normalized.iterrows():
        cur.execute(
            """
            INSERT INTO role_contacts(role, name, login, email, phone, active, password_hash, comment, imported_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (row["role"], row["name"], row.get("login", ""), row["email"], row["phone"], row["active"], hash_password(row.get("password", "")), row["comment"], now),
        )
    conn.commit()
    conn.close()


def active_users_df() -> pd.DataFrame:
    return query_df("""
        SELECT id, role, name, login, email, phone, active, password_hash, comment
        FROM role_contacts
        WHERE COALESCE(active, 'Yes') != 'No'
        ORDER BY role, name
    """)


def user_label(row) -> str:
    role_text = str(row.get("role") or "").strip()
    name_text = str(row.get("name") or "").strip()
    login_text = str(row.get("login") or "").strip()
    email_text = str(row.get("email") or "").strip()
    login_part = f" | login: {login_text}" if login_text else ""
    return f"{name_text} | {role_text}{login_part}" + (f" | {email_text}" if email_text else "")


def require_login() -> dict:
    users = active_users_df()
    if users.empty:
        return {}

    if st.session_state.get("current_user"):
        current = st.session_state["current_user"]
        st.sidebar.success(f"Logged in: {current.get('name')} / {current.get('role')}")
        if st.sidebar.button("Logout"):
            st.session_state.pop("current_user", None)
            st.rerun()
        return current

    st.sidebar.subheader("Login")
    records = users.to_dict(orient="records")

    with st.sidebar.form("login_form", clear_on_submit=False):
        login = st.text_input("Login", value="", key="login_input", placeholder="Enter your login")
        password = st.text_input("Password", value="", type="password", key="password_input", placeholder="Enter password")
        submitted = st.form_submit_button("Login")

    if submitted:
        login_clean = str(login or "").strip().lower()
        selected = None
        for r in records:
            if str(r.get("login") or "").strip().lower() == login_clean:
                selected = r
                break
        if not login_clean:
            st.sidebar.error("Enter Login.")
        elif selected is None:
            st.sidebar.error("User not found or inactive.")
        elif verify_password(password, selected.get("password_hash", "")):
            st.session_state["current_user"] = {
                "id": int(selected.get("id")),
                "role": selected.get("role", ""),
                "name": selected.get("name", ""),
                "login": selected.get("login", ""),
                "email": selected.get("email", ""),
                "phone": selected.get("phone", ""),
            }
            st.rerun()
        else:
            st.sidebar.error("Wrong password or password is not set for this user.")
    return {}


def current_user_name() -> str:
    user = st.session_state.get("current_user") or {}
    return str(user.get("name") or "system")


def user_can_approve_blm(er) -> bool:
    user = st.session_state.get("current_user") or {}
    if str(user.get("role") or "") == "Admin":
        return True
    return str(user.get("role") or "") == "RPE BLM Manager" and str(user.get("name") or "").strip() == str(er.get("blm_manager_name") or "").strip()


def user_can_approve_gu_tlm(er) -> bool:
    user = st.session_state.get("current_user") or {}
    if str(user.get("role") or "") == "Admin":
        return True
    return str(user.get("role") or "") == "GU TLM Manager" and str(user.get("name") or "").strip() == str(er.get("gu_tlm_manager_name") or "").strip()


def recalc_er_workflow_status(er_id: int) -> str:
    er_df = query_df("SELECT blm_approval_status, gu_tlm_approval_status FROM er_requests WHERE id=?", (int(er_id),))
    if er_df.empty:
        return "Unknown"
    er = er_df.iloc[0]
    completed = str(er.get("blm_approval_status") or "Pending") == "Approved" and str(er.get("gu_tlm_approval_status") or "Pending") == "Approved"
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if completed:
        execute("UPDATE er_requests SET workflow_status='Completed', workflow_completed_at=COALESCE(workflow_completed_at, ?), updated_at=? WHERE id=?", (now, now, int(er_id)))
        return "Completed"
    execute("UPDATE er_requests SET workflow_status='In Approval', workflow_completed_at=NULL, updated_at=? WHERE id=?", (now, int(er_id)))
    return "In Approval"

def save_assembly_image(er_id: int, uploaded_file) -> str:
    """Save uploaded assembly sketch to disk and link it to selected ER Request."""
    raw = uploaded_file.getvalue()
    original_name = str(uploaded_file.name or "assembly.png")
    ext = Path(original_name).suffix.lower()
    if ext not in [".png", ".jpg", ".jpeg", ".webp", ".bmp"]:
        ext = ".png"
    digest = hashlib.md5(raw).hexdigest()[:10]
    file_path = ASSEMBLY_IMAGE_DIR / f"er_{int(er_id)}_assembly_{digest}{ext}"
    file_path.write_bytes(raw)
    execute("UPDATE er_requests SET assembly_image_path=?, updated_at=? WHERE id=?", (
        str(file_path), datetime.now().strftime("%Y-%m-%d %H:%M:%S"), int(er_id)
    ))
    return str(file_path)


def get_assembly_image_path(er_id: int) -> str:
    df = query_df("SELECT assembly_image_path FROM er_requests WHERE id=?", (int(er_id),))
    if df.empty:
        return ""
    path = str(df.iloc[0].get("assembly_image_path") or "")
    return path if path and Path(path).exists() else ""


def safe_text(value) -> str:
    """Return printable text for report cells."""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except Exception:
        pass
    return str(value)


def esc(value) -> str:
    return html_lib.escape(safe_text(value))


def image_to_data_uri(path: str) -> str:
    """Embed saved assembly image into the printable HTML report."""
    if not path or not Path(path).exists():
        return ""
    suffix = Path(path).suffix.lower()
    mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
        ".bmp": "image/bmp",
    }.get(suffix, "image/png")
    raw = Path(path).read_bytes()
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def report_xlsx_bytes(er: pd.Series, items: pd.DataFrame) -> bytes:
    """Create a multi-sheet Excel report for one ER Request without system change history."""
    output = BytesIO()
    header_rows = [{
        "ER Number": er.get("er_number"),
        "Job Name": er.get("job_name"),
        "Client": er.get("client"),
        "Well": er.get("well"),
        "Rig": er.get("rig"),
        "Location": er.get("location"),
        "Mobilisation Date": er.get("mobilisation_date"),
        "Load Out Date": er.get("load_out_date"),
        "Estimated Job Duration": er.get("estimated_job_duration"),
        "Client Required On Site": er.get("client_required_on_site_date"),
        "Responsible": er.get("responsible"),
        "Status": er.get("status"),
        "Subject": er.get("subject"),
        "Comment": er.get("comment"),
        "Requester": er.get("requester_name"),
        "Requester Email": er.get("requester_email"),
        "Requester Phone": er.get("requester_phone"),
        "TLM Supervisor": er.get("tlm_supervisor_name"),
        "TLM Supervisor Email": er.get("tlm_supervisor_email"),
        "RPE BLM Manager": er.get("blm_manager_name"),
        "RPE BLM Manager Email": er.get("blm_manager_email"),
        "GU TLM Manager": er.get("gu_tlm_manager_name"),
        "GU TLM Manager Email": er.get("gu_tlm_manager_email"),
        "BLM Approval": er.get("blm_approval_status"),
        "BLM Approved At": er.get("blm_approved_at"),
        "BLM Comment": er.get("blm_approval_comment"),
        "GU TLM Approval": er.get("gu_tlm_approval_status"),
        "GU TLM Approved At": er.get("gu_tlm_approved_at"),
        "GU TLM Comment": er.get("gu_tlm_approval_comment"),
        "Workflow Status": er.get("workflow_status"),
        "Workflow Completed At": er.get("workflow_completed_at"),
    }]
    tlm_comments = pd.DataFrame()
    if items is not None and not items.empty and "comment" in items.columns:
        comment_mask = items["comment"].fillna("").astype(str).str.strip() != ""
        tlm_cols = [
            "line_no", "equipment_type", "assigned_serial_no", "assigned_equipment_id",
            "assigned_pau", "assigned_au", "assignment_status", "Readiness Status", "comment"
        ]
        tlm_comments = items.loc[comment_mask, [c for c in tlm_cols if c in items.columns]].copy()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        pd.DataFrame(header_rows).to_excel(writer, index=False, sheet_name="ER Header")
        items.to_excel(writer, index=False, sheet_name="Request Items")
        tlm_comments.to_excel(writer, index=False, sheet_name="TLM Comments")
    return output.getvalue()

def build_er_report_html(er: pd.Series, items: pd.DataFrame, image_path: str = "") -> str:
    """Build a printable standalone HTML report for one ER Request."""
    status = safe_text(er.get("status")) or "Unknown"
    image_uri = image_to_data_uri(image_path)

    def badge_class(value: str) -> str:
        text = safe_text(value).upper()
        if "BLOCKED" in text:
            return "blocked"
        if "WARNING" in text:
            return "warning"
        if "READY" in text or "ASSIGNED" in text or "PREPARATION" in text:
            return "ready"
        return "neutral"

    header_fields = [
        ("ER Number", er.get("er_number")),
        ("Job Name", er.get("job_name")),
        ("Client", er.get("client")),
        ("Country", er.get("country")),
        ("Rig", er.get("rig")),
        ("Well", er.get("well")),
        ("Location", er.get("location")),
        ("Responsible", er.get("responsible")),
        ("Mobilisation Date", er.get("mobilisation_date")),
        ("Load Out Date", er.get("load_out_date")),
        ("Estimated Job Duration", er.get("estimated_job_duration")),
        ("Client Required On Site", er.get("client_required_on_site_date")),
        ("Selected PAU", er.get("selected_pau")),
        ("FDP Activity", er.get("fdp_activity_number")),
        ("Requester", er.get("requester_name")),
        ("Requester Email", er.get("requester_email")),
        ("TLM Supervisor", er.get("tlm_supervisor_name")),
        ("RPE BLM Manager", er.get("blm_manager_name")),
        ("GU TLM Manager", er.get("gu_tlm_manager_name")),
        ("BLM Approval", er.get("blm_approval_status")),
        ("GU TLM Approval", er.get("gu_tlm_approval_status")),
        ("Workflow Status", er.get("workflow_status")),
    ]

    header_html = "".join(
        f"<div class='field'><div class='label'>{esc(label)}</div><div class='value'>{esc(value)}</div></div>"
        for label, value in header_fields
    )

    item_columns = [
        "line_no", "combo_no", "item_source", "equipment_category", "equipment_type", "description",
        "assignment_status", "assigned_serial_no", "assigned_equipment_id", "assigned_unit_fa",
        "assigned_pau", "assigned_au", "Readiness Status", "assigned_readiness_reason",
        "Allocated", "mvt", "tec", "life", "rrep", "serv", "mod", "comment",
    ]
    visible_item_columns = [c for c in item_columns if c in items.columns]
    item_rows = []
    for _, row in items.iterrows():
        cells = []
        for col in visible_item_columns:
            value = row.get(col)
            if col in ["assignment_status", "Readiness Status"]:
                cells.append(f"<td><span class='badge {badge_class(value)}'>{esc(value)}</span></td>")
            else:
                cells.append(f"<td>{esc(value)}</td>")
        item_rows.append("<tr>" + "".join(cells) + "</tr>")
    items_table = f"""
        <table>
            <thead><tr>{''.join(f'<th>{esc(c)}</th>' for c in visible_item_columns)}</tr></thead>
            <tbody>{''.join(item_rows) if item_rows else '<tr><td colspan="20">No request items</td></tr>'}</tbody>
        </table>
    """

    tlm_comment_rows = []
    if items is not None and not items.empty and "comment" in items.columns:
        for _, row in items.iterrows():
            comment = safe_text(row.get("comment")).strip()
            if not comment:
                continue
            tlm_comment_rows.append(
                "<tr>"
                f"<td>{esc(row.get('line_no'))}</td>"
                f"<td>{esc(row.get('combo_no'))}</td>"
                f"<td>{esc(row.get('equipment_type'))}</td>"
                f"<td>{esc(row.get('assigned_serial_no'))}</td>"
                f"<td>{esc(row.get('assignment_status'))}</td>"
                f"<td>{esc(row.get('Readiness Status'))}</td>"
                f"<td>{esc(comment)}</td>"
                "</tr>"
            )
    tlm_comments_table = f"""
        <table>
            <thead><tr><th>Line</th><th>Combo</th><th>Equipment Type</th><th>Serial No</th><th>Assignment Status</th><th>Readiness</th><th>TLM Comment</th></tr></thead>
            <tbody>{''.join(tlm_comment_rows) if tlm_comment_rows else '<tr><td colspan="7">No TLM comments</td></tr>'}</tbody>
        </table>
    """

    image_html = ""
    if image_uri:
        image_html = f"<div class='image-card'><h2>Assembly graphic</h2><img src='{image_uri}' /></div>"

    today = datetime.now().strftime("%Y-%m-%d %H:%M")
    return f"""<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>ER Report {esc(er.get('er_number'))}</title>
<style>
    body {{ font-family: Arial, Helvetica, sans-serif; margin: 32px; color: #1f2933; background: #f6f8fb; }}
    .page {{ background: white; padding: 28px; border-radius: 16px; box-shadow: 0 8px 30px rgba(0,0,0,.08); }}
    .top {{ display: flex; justify-content: space-between; align-items: flex-start; gap: 24px; border-bottom: 3px solid #1f4e79; padding-bottom: 18px; }}
    h1 {{ margin: 0; font-size: 28px; color: #12395b; }}
    h2 {{ margin-top: 28px; color: #12395b; font-size: 18px; }}
    .subtitle {{ color: #5b6770; margin-top: 6px; }}
    .status {{ font-size: 18px; padding: 10px 16px; border-radius: 999px; font-weight: 700; }}
    .grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; margin-top: 22px; }}
    .field {{ border: 1px solid #d8dee9; border-radius: 10px; padding: 10px; background: #fbfcfe; }}
    .label {{ font-size: 11px; color: #687782; text-transform: uppercase; letter-spacing: .04em; }}
    .value {{ font-size: 14px; margin-top: 4px; font-weight: 600; min-height: 18px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 11px; }}
    th {{ background: #1f4e79; color: white; text-align: left; padding: 7px; }}
    td {{ border: 1px solid #dde3ea; padding: 6px; vertical-align: top; }}
    tr:nth-child(even) td {{ background: #f8fafc; }}
    .badge {{ display: inline-block; border-radius: 999px; padding: 3px 8px; font-weight: 700; font-size: 10px; }}
    .ready {{ background: #dff4e5; color: #176b35; }}
    .warning {{ background: #fff1c2; color: #8a5a00; }}
    .blocked {{ background: #ffe0e0; color: #9f1d1d; }}
    .neutral {{ background: #e8edf3; color: #405263; }}
    .image-card img {{ max-width: 100%; max-height: 520px; border: 1px solid #d8dee9; border-radius: 12px; }}
    .footer {{ margin-top: 24px; color: #687782; font-size: 11px; text-align: right; }}
    @media print {{ body {{ background: white; margin: 12mm; }} .page {{ box-shadow: none; padding: 0; }} .no-print {{ display: none; }} }}
</style>
</head>
<body>
<div class="page">
    <div class="top">
        <div>
            <h1>ER Request Report — {esc(er.get('er_number'))}</h1>
            <div class="subtitle">{esc(er.get('job_name'))}</div>
            <div class="subtitle">Generated: {esc(today)}</div>
        </div>
        <div class="status {badge_class(status)}">{esc(status)}</div>
    </div>

    <h2>Project header</h2>
    <div class="grid">{header_html}</div>

    <h2>Subject / overview</h2>
    <p><b>Subject:</b> {esc(er.get('subject'))}</p>
    <p><b>Job overview:</b> {esc(er.get('job_overview'))}</p>
    <p><b>Internal comment:</b> {esc(er.get('comment'))}</p>

    {image_html}

    <h2>Requested and assigned equipment</h2>
    {items_table}

    <h2>TLM Comments</h2>
    {tlm_comments_table}

    <div class="footer">ER Request Tracker report</div>
</div>
</body>
</html>"""


def df_to_xlsx_bytes(df: pd.DataFrame, sheet_name: str = "Data") -> bytes:
    output = BytesIO()
    safe_sheet_name = str(sheet_name or "Data")[:31]
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name=safe_sheet_name)
    return output.getvalue()


def export_xlsx_button(df: pd.DataFrame, file_name: str, label: str = "Download XLSX"):
    if df is None or df.empty:
        return
    final_name = file_name if file_name.lower().endswith(".xlsx") else f"{file_name}.xlsx"
    key_raw = f"{final_name}_{df.shape}_{str(list(df.columns))}"
    st.download_button(
        label=label,
        data=df_to_xlsx_bytes(df, sheet_name="Export"),
        file_name=final_name,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="xlsx_" + hashlib.md5(key_raw.encode("utf-8")).hexdigest(),
    )


def log_action(action: str, er_request_id=None, details: str = "", user_name: str | None = None):
    execute(
        "INSERT INTO change_history(created_at, user_name, action, er_request_id, details) VALUES (?, ?, ?, ?, ?)",
        (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), user_name or current_user_name(), action, er_request_id, details),
    )


def readiness_icon(status: str) -> str:
    return {"READY": "🟢", "WARNING": "🟡", "BLOCKED": "🔴", "UNKNOWN": "⚪"}.get(str(status), "⚪")


def local_icon(source: str) -> str:
    return {"HOME": "🏠", "LOCAL": "🏠", "EXTERNAL": "🚚"}.get(str(source), "")


def get_conflict(serial_no: str, current_item_id: int | None = None) -> pd.DataFrame:
    placeholders = ",".join(["?"] * len(ACTIVE_BOOKING_STATUSES))
    params: list = [serial_no, *ACTIVE_BOOKING_STATUSES]
    extra = ""
    if current_item_id is not None:
        extra = " AND COALESCE(b.item_id, -1) != ?"
        params.append(current_item_id)
    sql = f"""
    SELECT b.serial_no, r.er_number, r.job_name, r.load_out_date, r.status, b.booking_status
    FROM bookings b
    JOIN er_requests r ON r.id = b.er_request_id
    WHERE b.serial_no = ? AND b.booking_status IN ({placeholders}) {extra}
    """
    return query_df(sql, tuple(params))


def active_bookings_for_serial(serial_no: str, equipment_id: str | None = None, unit_fa: str | None = None) -> pd.DataFrame:
    """Return active bookings for the exact asset.

    Important: serial_no is not unique in RITE. When equipment_id/unit_fa is known,
    bookings must be matched by serial_no + equipment_id or serial_no + unit_fa.
    """
    placeholders = ",".join(["?"] * len(ACTIVE_BOOKING_STATUSES))
    params: list = [serial_no, *ACTIVE_BOOKING_STATUSES]
    asset_filter = ""
    equipment_id = str(equipment_id or "").strip()
    unit_fa = str(unit_fa or "").strip()
    if equipment_id:
        asset_filter += " AND COALESCE(b.equipment_id, '') = ?"
        params.append(equipment_id)
    elif unit_fa:
        asset_filter += " AND COALESCE(b.unit_fa, '') = ?"
        params.append(unit_fa)

    return query_df(f"""
        SELECT b.id AS booking_id, b.er_request_id, b.item_id, b.serial_no, b.equipment_id,
               b.unit_fa, b.pau, b.au, b.booking_status,
               r.er_number, r.job_name, r.load_out_date, r.status AS er_status,
               i.equipment_type AS linked_equipment_type,
               i.assigned_serial_no AS linked_assigned_serial_no,
               i.assigned_equipment_id AS linked_assigned_equipment_id,
               i.assigned_unit_fa AS linked_assigned_unit_fa,
               i.assignment_status AS linked_assignment_status
        FROM bookings b
        JOIN er_requests r ON r.id = b.er_request_id
        LEFT JOIN er_request_items i ON i.id = b.item_id
        WHERE b.serial_no = ?
          AND b.booking_status IN ({placeholders})
          {asset_filter}
        ORDER BY b.id DESC
    """, tuple(params))


def attach_current_er_allocation_to_line(er_id: int, item_id: int, serial_no: str, chosen, tlm_comment: str = "") -> int:
    """Attach an existing active booking from the current ER to the selected request line.

    This repairs cases where bookings already reserve the serial for this ER, but the visible
    Request Items line is still not assigned or the serial is linked to the wrong line.
    """
    active = active_bookings_for_serial(serial_no, str(chosen.get("equipment_id") or ""), str(chosen.get("unit_fa") or ""))
    active = active[active["er_request_id"].astype(int) == int(er_id)] if not active.empty else active
    if active.empty:
        return 0
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    chosen_equipment_id = str(chosen.get("equipment_id") or "")
    chosen_unit_fa = str(chosen.get("unit_fa") or "")
    chosen_pau = str(chosen.get("pau") or "")
    chosen_au = str(chosen.get("au") or "")
    execute_many([
        ("""
            UPDATE er_request_items
            SET assigned_serial_no=NULL, assigned_equipment_id=NULL, assigned_unit_fa=NULL,
                assigned_pau=NULL, assigned_au=NULL, assignment_status='Required'
            WHERE er_request_id=? AND id<>? AND COALESCE(assigned_serial_no, '')=?
        """, (int(er_id), int(item_id), serial_no)),
        ("""
            UPDATE er_request_items
            SET assigned_serial_no=?, assigned_equipment_id=?, assigned_unit_fa=?,
                assigned_pau=?, assigned_au=?, assignment_status='Assigned', comment=?
            WHERE id=?
        """, (serial_no, chosen_equipment_id, chosen_unit_fa, chosen_pau, chosen_au, tlm_comment, int(item_id))),
        ("""
            UPDATE bookings
            SET item_id=?, equipment_id=?, unit_fa=?, pau=?, au=?
            WHERE er_request_id=? AND serial_no=? AND booking_status IN ('Assigned', 'In Preparation', 'Ready', 'Dispatched', 'On Job')
        """, (int(item_id), chosen_equipment_id, chosen_unit_fa, chosen_pau, chosen_au, int(er_id), serial_no)),
        ("UPDATE er_requests SET updated_at=? WHERE id=?", (now, int(er_id))),
    ])
    log_action("Re-linked existing allocation", er_id, f"Item {item_id}: serial {serial_no}")
    return len(active)


def orphan_active_bookings(serial_no: str | None = None, equipment_id: str | None = None, unit_fa: str | None = None) -> pd.DataFrame:
    """Active bookings that reserve an asset, but no ER item actually has this exact asset assigned."""
    placeholders = ",".join(["?"] * len(ACTIVE_BOOKING_STATUSES))
    params: list = [*ACTIVE_BOOKING_STATUSES]
    asset_filter = ""
    if serial_no:
        asset_filter += " AND b.serial_no = ?"
        params.append(serial_no)
    equipment_id = str(equipment_id or "").strip()
    unit_fa = str(unit_fa or "").strip()
    if equipment_id:
        asset_filter += " AND COALESCE(b.equipment_id, '') = ?"
        params.append(equipment_id)
    elif unit_fa:
        asset_filter += " AND COALESCE(b.unit_fa, '') = ?"
        params.append(unit_fa)

    return query_df(f"""
        SELECT b.id AS booking_id, b.serial_no, b.equipment_id, b.unit_fa, b.item_id, b.booking_status,
               r.er_number, r.job_name, r.mobilisation_date, r.load_out_date, r.estimated_job_duration,
               r.status AS er_status
        FROM bookings b
        JOIN er_requests r ON r.id = b.er_request_id
        WHERE b.booking_status IN ({placeholders})
          {asset_filter}
          AND NOT EXISTS (
              SELECT 1
              FROM er_request_items i
              WHERE i.er_request_id = b.er_request_id
                AND COALESCE(i.assigned_serial_no, '') = COALESCE(b.serial_no, '')
                AND (
                    COALESCE(b.equipment_id, '') = ''
                    OR COALESCE(i.assigned_equipment_id, '') = COALESCE(b.equipment_id, '')
                )
          )
        ORDER BY r.er_number, b.serial_no, b.equipment_id
    """, tuple(params))


def release_orphan_active_bookings(serial_no: str | None = None, equipment_id: str | None = None, unit_fa: str | None = None) -> int:
    """Release stale active bookings that are not linked to any assigned ER item."""
    rows = orphan_active_bookings(serial_no, equipment_id, unit_fa)
    if rows.empty:
        return 0
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    ids = [int(x) for x in rows["booking_id"].tolist()]
    placeholders = ",".join(["?"] * len(ids))
    execute(
        f"UPDATE bookings SET booking_status='Released', released_at=? WHERE id IN ({placeholders})",
        (now, *ids),
    )
    log_action("Released orphan active bookings", None, f"Released {len(ids)} stale booking(s)")
    return len(ids)


def release_active_assignment_by_booking(booking_id: int, admin_comment: str = "") -> bool:
    """Admin release of one active equipment assignment from Equipment Registry.

    This releases the booking and clears the linked Request Item assignment when it points
    to the same serial. It does not delete ER Request, Request Item, or RITE equipment data.
    """
    rows = query_df("""
        SELECT b.id AS booking_id, b.er_request_id, b.item_id, b.serial_no, b.booking_status,
               r.er_number, r.job_name, i.assigned_serial_no
        FROM bookings b
        LEFT JOIN er_requests r ON r.id = b.er_request_id
        LEFT JOIN er_request_items i ON i.id = b.item_id
        WHERE b.id=?
          AND b.booking_status IN ('Assigned', 'In Preparation', 'Ready', 'Dispatched', 'On Job')
    """, (int(booking_id),))
    if rows.empty:
        return False

    row = rows.iloc[0]
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    serial_no = str(row.get("serial_no") or "")
    er_id = int(row.get("er_request_id")) if pd.notna(row.get("er_request_id")) else None
    item_id = int(row.get("item_id")) if pd.notna(row.get("item_id")) else None

    statements: list[tuple[str, tuple]] = [
        (
            "UPDATE bookings SET booking_status='Released', released_at=? WHERE id=?",
            (now, int(booking_id)),
        )
    ]
    if item_id is not None:
        statements.append((
            """
            UPDATE er_request_items
            SET assigned_serial_no=NULL, assigned_equipment_id=NULL, assigned_unit_fa=NULL,
                assigned_pau=NULL, assigned_au=NULL, assignment_status='Required'
            WHERE id=? AND COALESCE(assigned_serial_no, '')=?
            """,
            (item_id, serial_no),
        ))
    if er_id is not None:
        statements.append(("UPDATE er_requests SET updated_at=? WHERE id=?", (now, er_id)))

    execute_many(statements)
    detail = f"Serial {serial_no}; booking {booking_id}; ER {row.get('er_number') or er_id}; item {item_id}"
    if admin_comment:
        detail += f"; comment: {admin_comment}"
    log_action("Admin released equipment assignment", er_id, detail)
    return True


def create_er_number() -> str:
    df = query_df("SELECT COUNT(*) AS cnt FROM er_requests")
    return f"ER-{int(df.iloc[0]['cnt']) + 1:04d}"


def pau_options() -> list[str]:
    df = query_df("""
        SELECT value FROM (
            SELECT TRIM(pau) AS value FROM equipment WHERE pau IS NOT NULL AND TRIM(pau) != ''
            UNION SELECT TRIM(selected_pau) AS value FROM er_requests WHERE selected_pau IS NOT NULL AND TRIM(selected_pau) != ''
            UNION SELECT TRIM(au) AS value FROM equipment WHERE au IS NOT NULL AND TRIM(au) != ''
            UNION SELECT TRIM(located) AS value FROM equipment WHERE located IS NOT NULL AND TRIM(located) != ''
        ) WHERE value IS NOT NULL AND value != '' ORDER BY value
    """)
    return df["value"].astype(str).tolist() if not df.empty else []


def choose_pau_widget(label: str, default_value: str = "", key_prefix: str = "pau") -> str:
    options = pau_options()
    default_value = str(default_value or "").strip()
    select_options = ["— type manually —"] + options
    if default_value and default_value not in select_options:
        select_options.append(default_value)
    default_index = select_options.index(default_value) if default_value in select_options else 0
    selected = st.selectbox(label, select_options, index=default_index, key=f"{key_prefix}_select")
    typed_default = default_value if selected == "— type manually —" else selected
    typed = st.text_input(
        "PAU manual input",
        value=typed_default,
        key=f"{key_prefix}_manual",
        help="Input RAH for ASG Conventional, RMM for ASG Unconventional, RSH7 for SKG, etc.",
    )
    return str(typed or "").strip()



def parse_home_pau_patterns(text: str) -> list[str]:
    """Parse comma/semicolon separated PAU prefixes. Example: RAH, MUR, YUZ."""
    raw = str(text or "").replace(";", ",").split(",")
    return [x.strip().upper() for x in raw if x.strip()]


def is_home_pau_value(pau: str, patterns: list[str]) -> bool:
    value = str(pau or "").strip().upper()
    if not value or not patterns:
        return False
    return any(value.startswith(pattern) for pattern in patterns)


def pau_scope_label(pau: str, patterns: list[str]) -> str:
    return "HOME" if is_home_pau_value(pau, patterns) else "EXTERNAL"


def active_allocation_sql(alias: str = "e") -> str:
    """SQL fragment showing active allocation period and ER source for one equipment row."""
    start_date_sql = "COALESCE(NULLIF(r.mobilisation_date, ''), NULLIF(r.load_out_date, ''), '-')"
    end_date_sql = """
        CASE
            WHEN NULLIF(TRIM(COALESCE(r.mobilisation_date, r.load_out_date, '')), '') IS NOT NULL
             AND NULLIF(TRIM(COALESCE(r.estimated_job_duration, '')), '') IS NOT NULL
             AND CAST(r.estimated_job_duration AS INTEGER) > 0
            THEN date(COALESCE(NULLIF(r.mobilisation_date, ''), NULLIF(r.load_out_date, '')), '+' || CAST(r.estimated_job_duration AS INTEGER) || ' days')
            ELSE COALESCE(NULLIF(r.client_required_on_site_date, ''), 'not set')
        END
    """
    return f"""
        SELECT GROUP_CONCAT(
            r.er_number || ' | ' || r.job_name || ' | ' ||
            {start_date_sql} || ' → ' ||
            ({end_date_sql}) ||
            ' | ' || b.booking_status,
            '; '
        )
        FROM bookings b
        JOIN er_requests r ON r.id = b.er_request_id
        WHERE b.serial_no = {alias}.serial_no
          AND (
              (COALESCE(b.equipment_id, '') != '' AND COALESCE(b.equipment_id, '') = COALESCE({alias}.equipment_id, ''))
              OR (COALESCE(b.equipment_id, '') = '' AND COALESCE(b.unit_fa, '') != '' AND COALESCE(b.unit_fa, '') = COALESCE({alias}.unit_fa, ''))
              OR (COALESCE(b.equipment_id, '') = '' AND COALESCE(b.unit_fa, '') = '')
          )
          AND b.booking_status IN ('Assigned', 'In Preparation', 'Ready', 'Dispatched', 'On Job')
    """


def apply_assignment_readiness(candidates: pd.DataFrame, home_pau_patterns: list[str]) -> pd.DataFrame:
    """Calculate assignment-specific availability without hiding any equipment."""
    if candidates.empty:
        return candidates
    candidates = candidates.copy()
    candidates["source"] = candidates["pau"].apply(lambda x: pau_scope_label(x, home_pau_patterns))
    candidates["assignment_status"] = candidates["readiness_status"].fillna("UNKNOWN").astype(str)
    candidates["assignment_reason"] = candidates["readiness_reason"].fillna("").astype(str)

    active_mask = candidates["Alocated"].fillna("").astype(str).str.strip() != ""
    external_mask = candidates["source"] == "EXTERNAL"
    tec_text = candidates["tec"].fillna("").astype(str).str.upper().str.strip()
    tech_warning_mask = (candidates["source"] == "HOME") & (tec_text != "O") & (tec_text != "")

    candidates.loc[tech_warning_mask & ~active_mask, "assignment_status"] = "WARNING"
    candidates.loc[tech_warning_mask & ~active_mask, "assignment_reason"] = candidates.loc[tech_warning_mask & ~active_mask, "assignment_reason"].apply(
        lambda x: (x + "; " if x else "") + "HOME equipment has technical status issue"
    )

    def external_reason(r):
        base = str(r.get("assignment_reason") or "").strip()
        suffix = f"Availability External: PAU {r.get('pau') or '-'} is outside HOME PAU rules"
        return (base + "; " if base else "") + suffix

    candidates.loc[external_mask & ~active_mask, "assignment_status"] = "BLOCKED"
    candidates.loc[external_mask & ~active_mask, "assignment_reason"] = candidates.loc[external_mask & ~active_mask].apply(external_reason, axis=1)

    candidates.loc[active_mask, "assignment_status"] = "BLOCKED"
    candidates.loc[active_mask, "assignment_reason"] = candidates.loc[active_mask].apply(
        lambda r: "Already allocated to active ER: " + str(r.get("Alocated") or ""),
        axis=1,
    )

    candidates["source_order"] = candidates["source"].map({"HOME": 0, "EXTERNAL": 1}).fillna(1)
    candidates["assignment_order"] = candidates["assignment_status"].map({"READY": 1, "WARNING": 2, "UNKNOWN": 3, "BLOCKED": 4}).fillna(5)
    return candidates.sort_values(["source_order", "assignment_order", "equip_code", "serial_no"]).drop(columns=["source_order", "assignment_order"])


# ---------------------------------------------------------------------------
# Equipment associations (RITE "Equipment Association Id").
# Tools sharing the same non-empty association id are physically assembled /
# attached together. The id value itself is meaningless: only equality matters.
# Common RITE sentinels for "no association" are blank / 0 / nan.
# ---------------------------------------------------------------------------
ASSOC_NONE_VALUES = {"", "0", "0.0", "nan", "none", "null", "-", "n/a"}


def assoc_norm(value) -> str:
    """Normalize an association id; return '' when it means 'no association'."""
    text = str(value if value is not None else "").strip()
    if text.lower() in ASSOC_NONE_VALUES:
        return ""
    return text


def association_members(assoc_id) -> pd.DataFrame:
    """All equipment sharing the same (real) association id, with allocation info."""
    a = assoc_norm(assoc_id)
    if not a:
        return pd.DataFrame()
    return query_df(f"""
        SELECT equip_code, serial_no, equipment_id, unit_fa, assoc_id, description,
               located, pau, au,
               ({active_allocation_sql('e')}) AS Alocated,
               mvt, tec, life, cert, rep, serv, mod, readiness_status, readiness_reason
        FROM equipment e
        WHERE TRIM(COALESCE(assoc_id, '')) = ?
        ORDER BY equip_code, serial_no
    """, (a,))


def er_assigned_serials(er_id: int) -> set[str]:
    """Serial numbers currently assigned (any status) to request lines of this ER."""
    df = query_df(
        "SELECT assigned_serial_no FROM er_request_items "
        "WHERE er_request_id=? AND COALESCE(assigned_serial_no,'') <> ''",
        (int(er_id),),
    )
    if df.empty:
        return set()
    return {str(s).strip() for s in df["assigned_serial_no"].tolist() if str(s).strip()}


def open_slots_for_type(er_id: int, equip_code: str) -> pd.DataFrame:
    """Unassigned RITE request slots in this ER whose equipment_type matches a code."""
    code = str(equip_code or "").strip()
    if not code:
        return pd.DataFrame()
    return query_df(
        "SELECT id, equipment_type, combo_no FROM er_request_items "
        "WHERE er_request_id=? AND COALESCE(item_source,'RITE')='RITE' "
        "AND COALESCE(assigned_serial_no,'')='' "
        "AND UPPER(TRIM(equipment_type)) = UPPER(TRIM(?)) ORDER BY id",
        (int(er_id), code),
    )


def assign_equipment_to_item(er_id: int, item_id: int, eq: dict, comment: str = "") -> None:
    """Low-level assignment used for association partners. Same effect as the
    manual TLM assign path: update the request line and open an active booking.
    Caller is responsible for conflict / readiness checks beforehand."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    serial = str(eq.get("serial_no") or "")
    execute_many([
        ("""
            UPDATE er_request_items
            SET assigned_serial_no=?, assigned_equipment_id=?, assigned_unit_fa=?,
                assigned_pau=?, assigned_au=?, assignment_status='Assigned', comment=?
            WHERE id=?
        """, (serial, eq.get("equipment_id"), eq.get("unit_fa"), eq.get("pau"), eq.get("au"), comment, int(item_id))),
        ("""
            INSERT INTO bookings(er_request_id, item_id, serial_no, equipment_id, unit_fa, pau, au, booking_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (int(er_id), int(item_id), serial, eq.get("equipment_id"), eq.get("unit_fa"), eq.get("pau"), eq.get("au"), "Assigned", now)),
    ])
    log_action("Assigned association partner", er_id, f"Item {item_id}: serial {serial}, assoc {eq.get('assoc_id')}")


def split_associations_for_er(er_id: int) -> pd.DataFrame:
    """Detect associations that are only partially assigned to this ER.

    For every tool assigned to this ER that belongs to an association, list the
    association members that are NOT assigned to this same ER. Those rows tell the
    TLM which links must be broken in RITE (or which partners still need assigning).
    """
    assigned = query_df("""
        SELECT i.assigned_serial_no AS serial_no, e.assoc_id AS assoc_id, e.equip_code AS equip_code
        FROM er_request_items i
        JOIN equipment e
          ON e.serial_no = i.assigned_serial_no
         AND (i.assigned_equipment_id IS NULL OR i.assigned_equipment_id = '' OR e.equipment_id = i.assigned_equipment_id)
        WHERE i.er_request_id = ? AND COALESCE(i.assigned_serial_no,'') <> ''
    """, (int(er_id),))
    if assigned.empty:
        return pd.DataFrame()

    assigned["_assoc"] = assigned["assoc_id"].apply(assoc_norm)
    assoc_ids = sorted({a for a in assigned["_assoc"].tolist() if a})
    if not assoc_ids:
        return pd.DataFrame()

    in_er = er_assigned_serials(er_id)
    rows = []
    for a in assoc_ids:
        members = association_members(a)
        if members.empty:
            continue
        members = members.copy()
        members["in_this_er"] = members["serial_no"].astype(str).str.strip().isin(in_er)
        missing = members[~members["in_this_er"]]
        if missing.empty:
            continue  # whole association is assigned here → fine
        for _, m in missing.iterrows():
            raw_alloc = m.get("Alocated")
            alloc = "" if pd.isna(raw_alloc) else str(raw_alloc).strip()
            if alloc.lower() in {"", "nan", "none", "null"}:
                alloc = ""
            rows.append({
                "assoc_id": a,
                "equip_code": m.get("equip_code"),
                "serial_no": m.get("serial_no"),
                "equipment_id": m.get("equipment_id"),
                "pau": m.get("pau"),
                "partner_state": "Allocated elsewhere: " + alloc if alloc else "Not assigned to this ER",
                "readiness_status": m.get("readiness_status"),
            })
    return pd.DataFrame(rows)


def build_subject(country: str, client: str, rig: str, well: str, req_date: date | str, fdp: str) -> str:
    parts = ["ER Request", country, client, rig, well, str(req_date), fdp]
    return " | ".join([str(p).strip() for p in parts if str(p).strip()])


def status_index(value: str, options: list[str]) -> int:
    try:
        return options.index(value)
    except ValueError:
        return 0


def items_with_local_line_numbers(er_id: int) -> pd.DataFrame:
    """Return ER items with human line numbers starting from 1 inside the selected ER.

    Database id is global and never resets; line_no is what the engineer should use on screen.
    """
    items = query_df("SELECT * FROM er_request_items WHERE er_request_id = ? ORDER BY id", (er_id,))
    if not items.empty:
        items = items.reset_index(drop=True)
        items.insert(0, "line_no", range(1, len(items) + 1))
    return items


def combo_sort_key(value) -> tuple[int, str]:
    """Sort Combo labels naturally: Combo 1, Combo 2, ..., then free text."""
    text = str(value or "").strip()
    digits = "".join(ch for ch in text if ch.isdigit())
    if digits:
        return (int(digits), text)
    return (999999, text)


def normalize_combo_no(value) -> str:
    text = str(value or "").strip()
    if not text:
        return "Combo 1"
    if text.lower().startswith("combo"):
        return text
    if text.isdigit():
        return f"Combo {int(text)}"
    return text




def _is_real_combo_value(value) -> bool:
    text = str(value or "").strip()
    return bool(text) and text.lower() not in {"none", "nan", "null", "-"}


def tlm_assignable_items(er_id: int) -> pd.DataFrame:
    """Build TLM assignable slots using agreed business logic.

    Engineer rows may contain many Combo lines. Combo are never simultaneous.
    Therefore TLM must see only MAX quantity per equipment across Combo, not SUM.

    If old assigned rows with empty/None Combo exist, they are preserved first,
    but extra unassigned Combo rows are hidden from Assign Equipment.
    """
    items = items_with_readiness(int(er_id))
    if items.empty:
        return items

    items = items.copy()
    if "combo_no" not in items.columns:
        items["combo_no"] = ""
    items["_combo_norm"] = items["combo_no"].fillna("").astype(str).str.strip()

    key_cols = ["item_source", "equipment_category", "equipment_type"]
    for col in key_cols:
        if col not in items.columns:
            items[col] = ""

    selected_parts = []

    for _, grp in items.groupby(key_cols, dropna=False, sort=False):
        grp = grp.copy()

        # Count only real Combo rows for MAX logic.
        combo_rows = grp[grp["_combo_norm"].map(_is_real_combo_value)]

        if combo_rows.empty:
            required_qty = len(grp)
            candidate_pool = grp
        else:
            combo_counts = combo_rows.groupby("_combo_norm", dropna=False).size()
            required_qty = int(combo_counts.max())

            # Use the Combo with max qty as representative source of unassigned rows.
            max_combo = str(combo_counts.sort_values(ascending=False).index[0])
            candidate_pool = combo_rows[combo_rows["_combo_norm"] == max_combo]

        assigned = grp[grp["assigned_serial_no"].fillna("").astype(str).str.strip() != ""].sort_values("id")
        unassigned = candidate_pool[candidate_pool["assigned_serial_no"].fillna("").astype(str).str.strip() == ""].sort_values("id")

        selected = pd.concat([assigned, unassigned], ignore_index=False).head(required_qty)
        selected_parts.append(selected)

    if not selected_parts:
        return items.iloc[0:0].copy()

    out = pd.concat(selected_parts, ignore_index=False).sort_values(["equipment_type", "id"]).reset_index(drop=True)
    if "_combo_norm" in out.columns:
        out = out.drop(columns=["_combo_norm"])
    if "line_no" in out.columns:
        out = out.drop(columns=["line_no"])
    out.insert(0, "line_no", range(1, len(out) + 1))
    return out


def requested_equipment_summary_max_combo(er_id: int) -> pd.DataFrame:
    """TLM summary table using MAX across Combo."""
    items = items_with_readiness(int(er_id))
    if items.empty:
        return items

    items = items.copy()
    if "combo_no" not in items.columns:
        items["combo_no"] = ""
    items["_combo_norm"] = items["combo_no"].fillna("").astype(str).str.strip()

    key_cols = ["item_source", "equipment_category", "equipment_type", "description"]
    for col in key_cols:
        if col not in items.columns:
            items[col] = ""

    rows = []
    for keys, grp in items.groupby(key_cols, dropna=False, sort=False):
        combo_rows = grp[grp["_combo_norm"].map(_is_real_combo_value)]
        if combo_rows.empty:
            requested_qty = len(grp)
        else:
            requested_qty = int(combo_rows.groupby("_combo_norm").size().max())

        record = dict(zip(key_cols, keys if isinstance(keys, tuple) else (keys,)))
        record["requested_qty"] = requested_qty
        rows.append(record)

    result = pd.DataFrame(rows)
    tlm_items = tlm_assignable_items(int(er_id))
    if not result.empty and not tlm_items.empty:
        assigned = tlm_items.groupby(key_cols, dropna=False)["assigned_serial_no"].apply(
            lambda s: int(s.fillna("").astype(str).str.strip().ne("").sum())
        ).reset_index(name="assigned_qty")
        serials = tlm_items.groupby(key_cols, dropna=False)["assigned_serial_no"].apply(
            lambda s: ", ".join([x for x in s.fillna("").astype(str).str.strip().tolist() if x])
        ).reset_index(name="assigned_serials")
        result = result.merge(assigned, on=key_cols, how="left").merge(serials, on=key_cols, how="left")
    else:
        result["assigned_qty"] = 0
        result["assigned_serials"] = ""

    result["assigned_qty"] = result["assigned_qty"].fillna(0).astype(int)
    result["assigned_serials"] = result.get("assigned_serials", "").fillna("") if "assigned_serials" in result.columns else ""
    result["remaining_qty"] = result["requested_qty"].astype(int) - result["assigned_qty"].astype(int)
    return result.sort_values("equipment_type").reset_index(drop=True)


def requested_equipment_summary(er_id: int, by_combo: bool = False) -> pd.DataFrame:
    """Return engineer request summarized by equipment type and qty.

    This is the business view: one row means requested quantity, not one serial slot.
    TLM assignment remains slot-based underneath so every serial number is still tracked.
    """
    group_cols = ["item_source", "equipment_category", "equipment_type", "description"]
    if by_combo:
        group_cols = ["combo_no"] + group_cols
    df = query_df("""
        SELECT COALESCE(NULLIF(combo_no, ''), 'Combo 1') AS combo_no,
               item_source, equipment_category, equipment_type, description,
               COUNT(*) AS requested_qty,
               SUM(CASE WHEN COALESCE(assigned_serial_no, '') != '' THEN 1 ELSE 0 END) AS assigned_qty,
               GROUP_CONCAT(NULLIF(assigned_serial_no, ''), ', ') AS assigned_serials,
               GROUP_CONCAT(NULLIF(comment, ''), ' | ') AS comments
        FROM er_request_items
        WHERE er_request_id=?
        GROUP BY """ + ", ".join(group_cols) + """
        ORDER BY equipment_type, combo_no
    """, (int(er_id),))
    if not df.empty:
        if "combo_no" in df.columns:
            df = df.sort_values(["combo_no", "equipment_type"], key=lambda col: col.map(combo_sort_key) if col.name == "combo_no" else col).reset_index(drop=True)
        df["remaining_qty"] = df["requested_qty"].astype(int) - df["assigned_qty"].astype(int)
    return df


def items_with_readiness(er_id: int) -> pd.DataFrame:
    """Return ER request items with assigned equipment readiness from latest RITE snapshot."""
    items = query_df(f"""
        SELECT i.*,
               e.readiness_status AS assigned_readiness_status,
               e.readiness_reason AS assigned_readiness_reason,
               e.equip_code AS assigned_equip_code,
               e.description AS assigned_equipment_description,
               e.located AS assigned_location,
               ({active_allocation_sql('e')}) AS Allocated,
               e.mvt AS mvt,
               e.tec AS tec,
               e.life AS life,
               e.rep AS rrep,
               e.serv AS serv,
               e.mod AS mod
        FROM er_request_items i
        LEFT JOIN equipment e
          ON e.serial_no = i.assigned_serial_no
         AND (i.assigned_equipment_id IS NULL OR i.assigned_equipment_id = '' OR e.equipment_id = i.assigned_equipment_id)
        WHERE i.er_request_id = ?
        ORDER BY i.id
    """, (er_id,))
    if not items.empty:
        items = items.reset_index(drop=True)
        items.insert(0, "line_no", range(1, len(items) + 1))
        items["Readiness Status"] = items["assigned_readiness_status"].fillna("Not assigned")
        items["Readiness"] = items["Readiness Status"].apply(readiness_icon)
    return items


def expand_qty_rows_into_slots(er_id: int) -> int:
    """Convert legacy rows with required_qty > 1 into separate assignable slots.

    Returns number of new rows created. The original row is kept as slot #1 and required_qty is set to 1.
    Only unassigned rows are expanded automatically; assigned multi-qty rows need manual review.
    """
    rows = query_df("""
        SELECT * FROM er_request_items
        WHERE er_request_id=?
          AND COALESCE(required_qty, 1) > 1
          AND (assigned_serial_no IS NULL OR TRIM(assigned_serial_no) = '')
        ORDER BY id
    """, (er_id,))
    if rows.empty:
        return 0
    conn = get_conn()
    cur = conn.cursor()
    created = 0
    for row in rows.to_dict(orient="records"):
        qty = int(row.get("required_qty") or 1)
        cur.execute("UPDATE er_request_items SET required_qty=1 WHERE id=?", (int(row["id"]),))
        for slot in range(2, qty + 1):
            slot_comment = str(row.get("comment") or "").strip()
            suffix = f"Slot {slot} of {qty}"
            slot_comment = f"{slot_comment} | {suffix}" if slot_comment else suffix
            cur.execute("""
                INSERT INTO er_request_items(
                    er_request_id, combo_no, item_source, equipment_category, equipment_type, description,
                    required_qty, assignment_status, comment
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 'Required', ?)
            """, (
                er_id, normalize_combo_no(row.get("combo_no") or "Combo 1"), row.get("item_source") or "RITE", row.get("equipment_category") or "",
                row.get("equipment_type") or "", row.get("description") or "", slot_comment
            ))
            created += 1
    conn.commit()
    conn.close()
    if created:
        log_action("Expanded required quantity into assignable slots", er_id, f"Created {created} additional item slots")
    return created


def add_equipment_slots(er_id: int, item_source: str, equipment_category: str, equipment_type: str, description: str, qty: int, comment: str, combo_no: str = "Combo 1") -> int:
    """Create one assignable request item per required unit, linked to an engineer Combo."""
    qty = max(1, int(qty or 1))
    combo_no = normalize_combo_no(combo_no)
    conn = get_conn()
    cur = conn.cursor()
    for slot in range(1, qty + 1):
        slot_comment = str(comment or "").strip()
        if qty > 1:
            suffix = f"Slot {slot} of {qty}"
            slot_comment = f"{slot_comment} | {suffix}" if slot_comment else suffix
        cur.execute("""
            INSERT INTO er_request_items(
                er_request_id, combo_no, item_source, equipment_category, equipment_type, description, required_qty, comment
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
        """, (er_id, combo_no, item_source, equipment_category, equipment_type.strip(), description, slot_comment))
    conn.commit()
    conn.close()
    log_action("Added equipment slots", er_id, f"{combo_no}: {item_source}: {equipment_type} x {qty}")
    return qty


def combo_list_for_er(er_id: int) -> list[str]:
    """Distinct Combo labels already used in this ER, naturally sorted."""
    df = query_df(
        "SELECT DISTINCT COALESCE(NULLIF(TRIM(combo_no), ''), 'Combo 1') AS combo_no "
        "FROM er_request_items WHERE er_request_id=?",
        (int(er_id),),
    )
    combos = [str(c) for c in df["combo_no"].tolist()] if not df.empty else []
    return sorted(set(combos), key=combo_sort_key)


def combo_builder_grid(er_id: int, combo_no: str) -> pd.DataFrame:
    """Aggregate the slot rows of one Combo into an editable grid (one row per equip type).

    The on-disk model stays slot-based (one row per unit); this view just rolls slots up
    into 'Equipment Type + Qty' so the engineer can edit a whole Combo at once.
    """
    combo_no = normalize_combo_no(combo_no)
    rows = query_df(
        "SELECT equipment_type, description, comment, assigned_serial_no "
        "FROM er_request_items "
        "WHERE er_request_id=? AND COALESCE(NULLIF(TRIM(combo_no), ''), 'Combo 1')=? "
        "ORDER BY id",
        (int(er_id), combo_no),
    )
    cols = ["Equipment Type", "Qty", "Description", "Comment", "Assigned"]
    if rows.empty:
        return pd.DataFrame(columns=cols)
    rows["_type"] = rows["equipment_type"].fillna("").astype(str).str.strip()
    rows = rows[rows["_type"] != ""]
    if rows.empty:
        return pd.DataFrame(columns=cols)
    rows["_assigned"] = rows["assigned_serial_no"].fillna("").astype(str).str.strip().ne("")
    grouped = []
    for etype, grp in rows.groupby("_type", sort=False):
        grouped.append({
            "Equipment Type": etype,
            "Qty": int(len(grp)),
            "Description": next((str(x) for x in grp["description"].fillna("").tolist() if str(x).strip()), ""),
            "Comment": next((str(x) for x in grp["comment"].fillna("").tolist() if str(x).strip()), ""),
            "Assigned": int(grp["_assigned"].sum()),
        })
    return pd.DataFrame(grouped, columns=cols)


def reconcile_combo_items(er_id: int, combo_no: str, item_source: str, equipment_category: str, edited_df: pd.DataFrame) -> dict:
    """Save a whole Combo from the builder grid in one action.

    Storage stays slot-based (one er_request_items row per unit), so TLM MAX-across-Combo
    logic and serial tracking keep working unchanged. Safety rules:
      * assigned slots are NEVER deleted automatically (active TLM bookings stay intact);
      * only unassigned slots are created/removed to match the requested Qty;
      * reducing Qty below the already-assigned count is reported as a warning, not forced.
    """
    combo_no = normalize_combo_no(combo_no)
    category = "RITE Tool" if item_source == "RITE" else (equipment_category or "")
    summary = {"created": 0, "deleted": 0, "updated": 0, "warnings": []}

    current = query_df(
        "SELECT * FROM er_request_items "
        "WHERE er_request_id=? AND COALESCE(NULLIF(TRIM(combo_no), ''), 'Combo 1')=?",
        (int(er_id), combo_no),
    )
    if not current.empty:
        current["_type_up"] = current["equipment_type"].fillna("").astype(str).str.strip().str.upper()
        current["_assigned"] = current["assigned_serial_no"].fillna("").astype(str).str.strip().ne("")

    def slots_for(type_upper: str) -> pd.DataFrame:
        if current.empty:
            return current
        return current[current["_type_up"] == type_upper]

    targets: dict[str, dict] = {}
    for _, r in edited_df.iterrows():
        etype = str(r.get("Equipment Type") or "").strip()
        if not etype:
            continue
        try:
            qty = int(r.get("Qty") if r.get("Qty") not in (None, "") else 1)
        except (TypeError, ValueError):
            qty = 1
        targets[etype.upper()] = {
            "type": etype,
            "qty": max(1, qty),
            "description": str(r.get("Description") or "").strip(),
            "comment": str(r.get("Comment") or "").strip(),
        }

    conn = get_conn()
    cur = conn.cursor()
    handled: set[str] = set()

    for key, t in targets.items():
        handled.add(key)
        slots = slots_for(key)
        n_assigned = int(slots["_assigned"].sum()) if not slots.empty else 0
        unassigned = slots[~slots["_assigned"]] if not slots.empty else slots
        n_unassigned = 0 if (unassigned is None or unassigned.empty) else len(unassigned)

        # keep description/comment in sync on existing rows of this type
        if not slots.empty:
            for sid in slots["id"].tolist():
                cur.execute(
                    "UPDATE er_request_items SET description=?, comment=? WHERE id=?",
                    (t["description"], t["comment"], int(sid)),
                )
            summary["updated"] += len(slots)

        need_unassigned = max(0, t["qty"] - n_assigned)
        if t["qty"] < n_assigned:
            summary["warnings"].append(
                f"{t['type']}: requested {t['qty']} but {n_assigned} already assigned — "
                "assigned units kept, unassign them in 'Assign Equipment' first."
            )

        if need_unassigned > n_unassigned:
            for _ in range(need_unassigned - n_unassigned):
                cur.execute(
                    "INSERT INTO er_request_items(er_request_id, combo_no, item_source, "
                    "equipment_category, equipment_type, description, required_qty, comment) "
                    "VALUES (?, ?, ?, ?, ?, ?, 1, ?)",
                    (int(er_id), combo_no, item_source, category, t["type"], t["description"], t["comment"]),
                )
                summary["created"] += 1
        elif need_unassigned < n_unassigned:
            to_delete = n_unassigned - need_unassigned
            del_ids = unassigned.sort_values("id", ascending=False)["id"].tolist()[:to_delete]
            for did in del_ids:
                cur.execute("DELETE FROM er_request_items WHERE id=?", (int(did),))
                summary["deleted"] += 1

    # types removed from the grid: drop their unassigned slots, keep assigned with a warning
    if not current.empty:
        for key in [k for k in current["_type_up"].unique() if k and k not in handled]:
            slots = slots_for(key)
            unassigned = slots[~slots["_assigned"]]
            assigned = slots[slots["_assigned"]]
            for did in unassigned["id"].tolist():
                cur.execute("DELETE FROM er_request_items WHERE id=?", (int(did),))
                summary["deleted"] += 1
            if not assigned.empty:
                summary["warnings"].append(
                    f"{slots.iloc[0]['equipment_type']}: removed from list but "
                    f"{len(assigned)} assigned unit(s) kept — unassign first to remove fully."
                )

    conn.commit()
    conn.close()
    log_action("Combo builder save", er_id, f"{combo_no}: +{summary['created']} / -{summary['deleted']}")
    return summary


def delete_combo(er_id: int, combo_no: str) -> dict:
    """Delete a whole Combo's unassigned slots. Assigned slots are kept (must be unassigned first)."""
    combo_no = normalize_combo_no(combo_no)
    slots = query_df(
        "SELECT id, assigned_serial_no FROM er_request_items "
        "WHERE er_request_id=? AND COALESCE(NULLIF(TRIM(combo_no), ''), 'Combo 1')=?",
        (int(er_id), combo_no),
    )
    summary = {"deleted": 0, "kept_assigned": 0}
    if slots.empty:
        return summary
    conn = get_conn()
    cur = conn.cursor()
    for _, r in slots.iterrows():
        if str(r.get("assigned_serial_no") or "").strip():
            summary["kept_assigned"] += 1
        else:
            cur.execute("DELETE FROM er_request_items WHERE id=?", (int(r["id"]),))
            summary["deleted"] += 1
    conn.commit()
    conn.close()
    log_action("Deleted combo (unassigned slots)", er_id, f"{combo_no}: -{summary['deleted']}")
    return summary


def item_select_labels(items: pd.DataFrame) -> dict[str, int]:
    """Dropdown labels: only line number and equipment type, as requested."""
    labels = {}
    for r in items.itertuples():
        labels[f"{int(r.line_no):03d} | {getattr(r, 'combo_no', '') or '-'} | {getattr(r, 'equipment_type', '')}"] = int(r.id)
    return labels


def selected_er_widget(label="ER Request", include_closed=True) -> tuple[int | None, pd.DataFrame]:
    where = "" if include_closed else "WHERE status NOT IN ('Closed', 'Cancelled')"
    ers = query_df(f"SELECT id, er_number, job_name, load_out_date, status, selected_pau FROM er_requests {where} ORDER BY id DESC")
    if ers.empty:
        st.info("Create ER Request first.")
        return None, ers
    labels = {f"{r.er_number} | {r.job_name} | {r.load_out_date} | {r.status} | PAU: {r.selected_pau or '-'}": int(r.id) for r in ers.itertuples()}
    er_label = st.selectbox(label, list(labels.keys()))
    return labels[er_label], ers


def delete_item_with_release(item_id: int, er_id: int):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    execute_many([
        ("UPDATE bookings SET booking_status='Released', released_at=? WHERE item_id=? AND booking_status IN ({})".format(",".join(["?"] * len(ACTIVE_BOOKING_STATUSES))), (now, item_id, *ACTIVE_BOOKING_STATUSES)),
        ("DELETE FROM er_request_items WHERE id=?", (item_id,)),
    ])
    log_action("Deleted ER item and released active booking", er_id, f"Item {item_id}")


def unassign_item(item_id: int, er_id: int):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    execute_many([
        ("UPDATE bookings SET booking_status='Released', released_at=? WHERE item_id=? AND booking_status IN ({})".format(",".join(["?"] * len(ACTIVE_BOOKING_STATUSES))), (now, item_id, *ACTIVE_BOOKING_STATUSES)),
        ("""
         UPDATE er_request_items
         SET assigned_serial_no=NULL, assigned_equipment_id=NULL, assigned_unit_fa=NULL,
             assigned_pau=NULL, assigned_au=NULL, assignment_status='Required'
         WHERE id=?
         """, (item_id,)),
    ])
    log_action("Unassigned equipment", er_id, f"Item {item_id}")


ensure_default_admin_user()
inject_app_css()
render_app_header()
render_rite_freshness_sidebar()

current_user = require_login()
if not current_user:
    if active_users_df().empty:
        st.warning("No users found. Default users.xlsx should be created automatically in data/users.")
        role = "Admin"
    else:
        st.info("Please select your user and enter password in the sidebar.")
        st.stop()
else:
    role = str(current_user.get("role") or "Other")

common_sections = [
    "Dashboard",
    "Upload RITE Export",
    "Equipment Registry",
    "ER Report / Print View",
    "ER Approvals",
    "Edit ER Request",
    "History",
]
admin_sections = ["Role Contacts", "Maintenance"]
psd_sections = ["Create ER Request", "Request Equipment"]
tlm_sections = ["Assign Equipment"]

menu_options = common_sections.copy()
if role == "Admin":
    menu_options[3:3] = psd_sections + tlm_sections
    menu_options.extend(admin_sections)
elif role == "Engineer":
    menu_options[3:3] = psd_sections
elif role == "TLM Supervisor":
    menu_options[3:3] = tlm_sections

# Click-through navigation coming from the process stepper (?goto=Section)
if "goto" in st.query_params:
    _goto = st.query_params["goto"]
    try:
        del st.query_params["goto"]
    except Exception:
        pass
    if _goto in menu_options:
        st.session_state["nav_menu"] = _goto

menu = st.sidebar.radio("Раздел", menu_options, key="nav_menu")

st.sidebar.markdown("---")
render_process_progress_sidebar(available_sections=menu_options)

if menu == "Upload RITE Export":
    st.header("Upload RITE Export")
    st.write("Загрузите файл RITE как есть. Система сама ищет нужные колонки, включая PAU и AU.")
    file = st.file_uploader("RITE Excel file", type=["xlsx", "xlsm", "xls"])
    if file and st.button("Import RITE file"):
        with st.spinner("Importing..."):
            result = import_rite_file(file)
        if result["success"]:
            st.success(f"Импорт завершен. Строк в файле: {result['rows_in_file']}. Загружено/обновлено: {result['rows_imported']}.")
            st.subheader("Найденная карта колонок")
            st.json(result["mapping"])
        else:
            st.error("Не удалось импортировать файл: не найдены обязательные колонки.")
            st.write("Missing:", result.get("missing"))
            st.write("Columns in file:", result.get("columns"))
    st.subheader("Последние импорты")
    imports = query_df("SELECT id, file_name, uploaded_at, row_count, saved_path FROM rite_imports ORDER BY id DESC LIMIT 10")
    st.dataframe(imports, use_container_width=True, hide_index=True)
    export_xlsx_button(imports, "rite_imports.xlsx")

elif menu == "Dashboard":
    st.markdown(
        '<div class="er-hero"><div class="er-hero-title">ER Operations Dashboard</div>'
        '<div class="er-hero-subtitle">Equipment readiness, active requests and approval workflow at a glance.</div></div>',
        unsafe_allow_html=True,
    )

    eq = query_df("SELECT readiness_status, COUNT(*) AS qty FROM equipment GROUP BY readiness_status")
    total_eq = int(eq["qty"].sum()) if not eq.empty else 0
    ready = int(eq.loc[eq["readiness_status"] == "READY", "qty"].sum()) if not eq.empty else 0
    warning = int(eq.loc[eq["readiness_status"] == "WARNING", "qty"].sum()) if not eq.empty else 0
    blocked = int(eq.loc[eq["readiness_status"] == "BLOCKED", "qty"].sum()) if not eq.empty else 0

    active_er_count = int(query_df(
        f"SELECT COUNT(*) AS c FROM er_requests WHERE status IN ({','.join(['?']*len(ACTIVE_ER_STATUSES))})",
        ACTIVE_ER_STATUSES,
    )["c"].iloc[0])
    active_bookings_count = int(query_df(
        "SELECT COUNT(*) AS c FROM bookings WHERE booking_status IN ('Assigned','In Preparation','Ready','Dispatched','On Job')"
    )["c"].iloc[0])

    k1, k2, k3, k4, k5, k6 = st.columns(6)
    k1.metric("Equipment", total_eq)
    k2.metric("Ready", ready)
    k3.metric("Warning", warning)
    k4.metric("Blocked", blocked)
    k5.metric("Active ERs", active_er_count)
    k6.metric("Active bookings", active_bookings_count)

    ch1, ch2 = st.columns(2)
    with ch1:
        st.markdown("##### Equipment readiness")
        if not eq.empty:
            st.bar_chart(eq.set_index("readiness_status")["qty"], height=240, color="#38bdf8")
        else:
            st.caption("No equipment loaded yet.")
    with ch2:
        st.markdown("##### ER Requests by status")
        er_by_status = query_df("SELECT status, COUNT(*) AS count FROM er_requests GROUP BY status ORDER BY count DESC")
        if not er_by_status.empty:
            st.bar_chart(er_by_status.set_index("status")["count"], height=240, color="#22c55e")
        else:
            st.caption("No ER Requests yet.")

    st.markdown("##### Load-out timeline — active ER Requests")
    lo = query_df(f"""
        SELECT er_number, job_name, status,
               COALESCE(NULLIF(load_out_date,''), NULLIF(mobilisation_date,'')) AS load_out_date
        FROM er_requests
        WHERE status IN ({','.join(['?']*len(ACTIVE_ER_STATUSES))})
    """, ACTIVE_ER_STATUSES)
    if not lo.empty:
        lo["load_out_dt"] = pd.to_datetime(lo["load_out_date"], errors="coerce")
        lo = lo.dropna(subset=["load_out_dt"]).copy()
    if lo.empty:
        st.caption("No active ER Requests with a valid load-out / mobilisation date.")
    else:
        today = pd.Timestamp(datetime.now().date())
        lo["days_to_loadout"] = (lo["load_out_dt"] - today).dt.days
        lo = lo.sort_values("days_to_loadout")
        chart_series = lo.set_index("er_number")["days_to_loadout"]
        st.bar_chart(chart_series, height=240, color="#f59e0b")

        def urgency(d):
            if d < 0:
                return "🔴 Overdue"
            if d <= 3:
                return "🔴 Critical"
            if d <= 7:
                return "🟠 Soon"
            return "🟢 On track"

        lo_table = lo.copy()
        lo_table["load_out"] = lo_table["load_out_dt"].dt.strftime("%d-%b-%Y")
        lo_table["urgency"] = lo_table["days_to_loadout"].apply(urgency)
        st.dataframe(
            lo_table[["er_number", "job_name", "status", "load_out", "days_to_loadout", "urgency"]],
            use_container_width=True, hide_index=True,
        )
        export_xlsx_button(lo_table[["er_number", "job_name", "status", "load_out", "days_to_loadout", "urgency"]], "loadout_timeline.xlsx")

    st.subheader("Active ER Requests")
    placeholders = ",".join(["?"] * len(ACTIVE_ER_STATUSES))
    requests = query_df(f"""
        SELECT r.id, r.er_number, r.job_name, r.client, r.well, r.rig, r.selected_pau,
               r.load_out_date, r.responsible, r.status, COUNT(i.id) AS items
        FROM er_requests r
        LEFT JOIN er_request_items i ON i.er_request_id = r.id
        WHERE r.status IN ({placeholders})
        GROUP BY r.id
        ORDER BY r.load_out_date
    """, ACTIVE_ER_STATUSES)
    st.dataframe(requests, use_container_width=True, hide_index=True)
    export_xlsx_button(requests, "active_er_requests.xlsx")

    tab_book, tab_pau, tab_appr, tab_util = st.tabs(
        ["Active bookings", "Equipment by PAU", "Approval workflow", "Utilization by type"]
    )
    with tab_book:
        bookings = query_df("""
            SELECT r.er_number, r.job_name, r.load_out_date, b.serial_no, b.equipment_id, b.unit_fa,
                   b.pau, b.au, b.booking_status, e.equip_code, e.description, e.readiness_status, e.readiness_reason
            FROM bookings b
            JOIN er_requests r ON r.id = b.er_request_id
            LEFT JOIN equipment e ON e.serial_no = b.serial_no
            WHERE b.booking_status IN ('Assigned', 'In Preparation', 'Ready', 'Dispatched', 'On Job')
            ORDER BY r.load_out_date
        """)
        st.dataframe(bookings, use_container_width=True, hide_index=True)
        export_xlsx_button(bookings, "active_bookings.xlsx")
    with tab_pau:
        by_pau = query_df("""
            SELECT COALESCE(NULLIF(pau, ''), 'NO PAU') AS pau, readiness_status, COUNT(*) AS qty
            FROM equipment
            GROUP BY COALESCE(NULLIF(pau, ''), 'NO PAU'), readiness_status
            ORDER BY pau, readiness_status
        """)
        st.dataframe(by_pau, use_container_width=True, hide_index=True)
        export_xlsx_button(by_pau, "equipment_by_pau.xlsx")
    with tab_appr:
        approvals = query_df("""
            SELECT er_number, job_name, status, workflow_status,
                   blm_approval_status, gu_tlm_approval_status,
                   requester_name, tlm_supervisor_name, blm_manager_name, gu_tlm_manager_name
            FROM er_requests
            ORDER BY id DESC
            LIMIT 200
        """)
        st.dataframe(approvals, use_container_width=True, hide_index=True)
        export_xlsx_button(approvals, "er_approval_workflow.xlsx")
    with tab_util:
        utilization = query_df("""
            SELECT e.equip_code,
                   COUNT(DISTINCT e.serial_no) AS total,
                   COUNT(DISTINCT CASE WHEN b.booking_status IN ('Assigned', 'In Preparation', 'Ready', 'Dispatched', 'On Job') THEN e.serial_no END) AS allocated,
                   COUNT(DISTINCT e.serial_no) - COUNT(DISTINCT CASE WHEN b.booking_status IN ('Assigned', 'In Preparation', 'Ready', 'Dispatched', 'On Job') THEN e.serial_no END) AS free
            FROM equipment e
            LEFT JOIN bookings b ON b.serial_no = e.serial_no
            GROUP BY e.equip_code
            ORDER BY allocated DESC, total DESC
            LIMIT 200
        """)
        st.dataframe(utilization, use_container_width=True, hide_index=True)
        export_xlsx_button(utilization, "equipment_utilization.xlsx")

elif menu == "Role Contacts":
    st.header("Role Contacts")
    st.write("Users file is created automatically on first start: data/users/users.xlsx. Roles: Admin, Engineer, TLM Supervisor, RPE BLM Manager, GU TLM Manager. Columns: Role, Name, Login, Password, Email, Phone, Active, Comment.")
    st.code(str(USERS_XLSX_PATH))
    roles_file = st.file_uploader("Upload role/contact Excel", type=["xlsx", "xlsm", "xls"], key="role_contacts_upload")
    if roles_file and st.button("Import role contacts"):
        try:
            imported = import_role_contacts(roles_file)
            st.success(f"Imported {imported} contact(s).")
        except Exception as exc:
            st.error(f"Could not import contacts: {exc}")
    contacts = role_contacts_df()
    st.dataframe(contacts, use_container_width=True, hide_index=True)
    export_xlsx_button(contacts, "role_contacts.xlsx")

elif menu == "ER Approvals":
    st.header("ER Approvals")
    st.write("BLM подтверждает корректность запроса инженера. GU TLM Manager подтверждает финальную готовность со стороны TLM. Когда оба подтверждения Approved, ER workflow считается Completed.")
    er_id, ers = selected_er_widget("Select ER Request for approval", include_closed=True)
    if er_id:
        er_df = query_df("SELECT * FROM er_requests WHERE id=?", (int(er_id),))
        if er_df.empty:
            st.error("Selected ER Request was not found.")
        else:
            er = er_df.iloc[0]
            c1, c2, c3 = st.columns(3)
            c1.metric("Current ER status", safe_text(er.get("status")))
            c2.metric("BLM approval", safe_text(er.get("blm_approval_status") or "Pending"))
            c3.metric("GU TLM approval", safe_text(er.get("gu_tlm_approval_status") or "Pending"))
            st.info(f"Workflow status: {safe_text(er.get('workflow_status') or 'Draft')}")

            people = pd.DataFrame([{
                "Requester": er.get("requester_name"),
                "Requester Email": er.get("requester_email"),
                "Requester Phone": er.get("requester_phone"),
                "TLM Supervisor": er.get("tlm_supervisor_name"),
                "TLM Email": er.get("tlm_supervisor_email"),
                "BLM Manager": er.get("blm_manager_name"),
                "BLM Email": er.get("blm_manager_email"),
                "GU TLM Manager": er.get("gu_tlm_manager_name"),
                "GU TLM Email": er.get("gu_tlm_manager_email"),
            }])
            st.subheader("People / approvers")
            st.dataframe(people, use_container_width=True, hide_index=True)

            items = items_with_readiness(int(er_id))
            st.subheader("Request readiness preview")
            preview_cols = ["line_no", "equipment_type", "assignment_status", "assigned_serial_no", "Readiness Status", "assigned_readiness_reason", "Allocated", "mvt", "tec", "life", "rrep", "serv", "mod", "comment"]
            if not items.empty:
                st.dataframe(items[[c for c in preview_cols if c in items.columns]], use_container_width=True, hide_index=True)
            else:
                st.warning("No request items for this ER.")

            st.subheader("Approval actions")
            a1, a2 = st.columns(2)
            with a1:
                st.markdown("**RPE BLM Manager approval**")
                blm_comment = st.text_area("BLM approval comment", value=safe_text(er.get("blm_approval_comment")), key=f"blm_comment_{er_id}")
                b1, b2 = st.columns(2)
                if b1.button("Approve by BLM", disabled=not user_can_approve_blm(er), key=f"approve_blm_{er_id}"):
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    execute("UPDATE er_requests SET blm_approval_status='Approved', blm_approved_at=?, blm_approval_comment=?, updated_at=? WHERE id=?", (now, blm_comment, now, int(er_id)))
                    recalc_er_workflow_status(int(er_id))
                    log_action("BLM approved ER Request", er_id, blm_comment)
                    st.success("BLM approval saved")
                if b2.button("Reject by BLM", disabled=not user_can_approve_blm(er), key=f"reject_blm_{er_id}"):
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    execute("UPDATE er_requests SET blm_approval_status='Rejected', blm_approved_at=?, blm_approval_comment=?, workflow_status='Rejected', updated_at=? WHERE id=?", (now, blm_comment, now, int(er_id)))
                    log_action("BLM rejected ER Request", er_id, blm_comment)
                    st.warning("BLM rejection saved")
            with a2:
                st.markdown("**GU TLM Manager approval**")
                gu_comment = st.text_area("GU TLM approval comment", value=safe_text(er.get("gu_tlm_approval_comment")), key=f"gu_comment_{er_id}")
                g1, g2 = st.columns(2)
                if g1.button("Approve by GU TLM", disabled=not user_can_approve_gu_tlm(er), key=f"approve_gu_{er_id}"):
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    execute("UPDATE er_requests SET gu_tlm_approval_status='Approved', gu_tlm_approved_at=?, gu_tlm_approval_comment=?, updated_at=? WHERE id=?", (now, gu_comment, now, int(er_id)))
                    status_now = recalc_er_workflow_status(int(er_id))
                    log_action("GU TLM approved ER Request", er_id, gu_comment)
                    st.success(f"GU TLM approval saved. Workflow: {status_now}")
                if g2.button("Reject by GU TLM", disabled=not user_can_approve_gu_tlm(er), key=f"reject_gu_{er_id}"):
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    execute("UPDATE er_requests SET gu_tlm_approval_status='Rejected', gu_tlm_approved_at=?, gu_tlm_approval_comment=?, workflow_status='Rejected', updated_at=? WHERE id=?", (now, gu_comment, now, int(er_id)))
                    log_action("GU TLM rejected ER Request", er_id, gu_comment)
                    st.warning("GU TLM rejection saved")

elif menu == "Equipment Registry":
    st.header("Equipment Registry")
    search = st.text_input("Search by serial, equipment type, description, PAU, AU, location")
    status_filter = st.multiselect("Readiness", ["READY", "WARNING", "BLOCKED", "UNKNOWN"], default=[])
    pau_filter = st.multiselect("PAU", pau_options(), default=[])

    sql = f"""
        SELECT equip_code, serial_no, equipment_id, unit_fa, description, located, pau, au,
               ({active_allocation_sql('e')}) AS Alocated,
               mvt, tec, life, cert, rep, serv, mod, readiness_status, readiness_reason, updated_at
        FROM equipment e WHERE 1=1
    """
    params: list[str] = []
    if search:
        sql += " AND (serial_no LIKE ? OR equip_code LIKE ? OR description LIKE ? OR located LIKE ? OR unit_fa LIKE ? OR pau LIKE ? OR au LIKE ?)"
        q = f"%{search}%"
        params.extend([q, q, q, q, q, q, q])
    if status_filter:
        sql += " AND readiness_status IN (" + ",".join(["?"] * len(status_filter)) + ")"
        params.extend(status_filter)
    if pau_filter:
        sql += " AND pau IN (" + ",".join(["?"] * len(pau_filter)) + ")"
        params.extend(pau_filter)
    sql += " ORDER BY equip_code, serial_no LIMIT 1000"
    df = query_df(sql, tuple(params))
    if not df.empty:
        df.insert(0, "indicator", df["readiness_status"].apply(readiness_icon))
    st.dataframe(df, use_container_width=True, hide_index=True)
    export_xlsx_button(df, "table_export.xlsx")

    if role == "Admin":
        st.markdown("---")
        st.subheader("Admin: release equipment assignment")
        st.caption("Снимает активное назначение оборудования из Equipment Registry. ER Request и RITE данные не удаляются. Booking переводится в Released, а связанная строка Request Items становится Required.")

        allocated_df = df[df.get("Alocated", pd.Series(dtype=str)).fillna("").astype(str).str.strip() != ""].copy() if not df.empty and "Alocated" in df.columns else pd.DataFrame()
        if allocated_df.empty:
            st.info("В текущей выборке нет allocated equipment. Используй Search, чтобы найти нужный serial.")
        else:
            allocated_df = allocated_df.reset_index(drop=True)
            release_asset_labels = {}
            for idx, r in allocated_df.iterrows():
                label = (
                    f"{idx + 1:03d} | {r.get('equip_code') or '-'} | SN {r.get('serial_no') or '-'} | "
                    f"Equipment ID {r.get('equipment_id') or '-'} | FA {r.get('unit_fa') or '-'} | PAU {r.get('pau') or '-'}"
                )
                release_asset_labels[label] = idx
            selected_release_asset = st.selectbox("Select allocated asset to release", list(release_asset_labels.keys()), key="admin_release_serial_registry")
            release_row = allocated_df.iloc[int(release_asset_labels[selected_release_asset])]
            release_serial = str(release_row.get("serial_no") or "")
            release_equipment_id = str(release_row.get("equipment_id") or "")
            release_unit_fa = str(release_row.get("unit_fa") or "")
            active_allocations = active_bookings_for_serial(release_serial, release_equipment_id, release_unit_fa)
            if active_allocations.empty:
                st.warning("No active booking found for selected serial. Refresh table or check another serial.")
            else:
                show_cols = [
                    "booking_id", "er_number", "job_name", "linked_equipment_type",
                    "serial_no", "equipment_id", "unit_fa", "linked_assigned_serial_no", "linked_assigned_equipment_id",
                    "booking_status", "er_status", "pau", "au"
                ]
                st.dataframe(active_allocations[[c for c in show_cols if c in active_allocations.columns]], use_container_width=True, hide_index=True)
                booking_labels = {
                    f"Booking {int(r.booking_id)} | {r.er_number} | {r.job_name} | Line: {getattr(r, 'linked_equipment_type', '')} | {r.booking_status}": int(r.booking_id)
                    for r in active_allocations.itertuples()
                }
                selected_booking_label = st.selectbox("Select assignment booking to release", list(booking_labels.keys()), key="admin_release_booking_registry")
                selected_booking_id = booking_labels[selected_booking_label]
                admin_comment = st.text_input("Admin release comment", key="admin_release_registry_comment")
                confirm_release = st.checkbox("I confirm: release this equipment assignment", key=f"admin_confirm_release_{selected_booking_id}")
                if st.button("Release selected equipment assignment", disabled=not confirm_release, key="admin_release_registry_button"):
                    ok = release_active_assignment_by_booking(selected_booking_id, admin_comment)
                    if ok:
                        st.success("Equipment assignment released. Refresh Equipment Registry / Assign Equipment to see updated status.")
                        st.rerun()
                    else:
                        st.error("Could not release assignment. It may already be released by another action.")

elif menu == "ER Report / Print View":
    st.header("ER Report / Print View")
    st.write("Отчетная страница по выбранному ER Request: красиво читается, скачивается как HTML/XLSX и печатается через браузер.")
    er_id, ers = selected_er_widget("Select ER Request for report", include_closed=True)
    if er_id:
        er_df = query_df("SELECT * FROM er_requests WHERE id=?", (int(er_id),))
        if er_df.empty:
            st.error("Selected ER Request was not found.")
        else:
            er = er_df.iloc[0]
            items = items_with_readiness(int(er_id))
            image_path = get_assembly_image_path(int(er_id))

            c1, c2, c3, c4 = st.columns(4)
            c1.metric("ER", safe_text(er.get("er_number")))
            c2.metric("Status", safe_text(er.get("status")))
            c3.metric("Items", len(items))
            assigned_count = 0 if items.empty else int(items["assigned_serial_no"].fillna("").astype(str).str.strip().ne("").sum())
            c4.metric("Assigned", assigned_count)

            st.subheader("Preview")
            preview_cols = [
                "line_no", "combo_no", "equipment_type", "assignment_status", "assigned_serial_no", "Readiness Status",
                "assigned_readiness_reason", "Allocated", "mvt", "tec", "life", "rrep", "serv", "mod", "comment"
            ]
            if not items.empty:
                st.dataframe(items[[c for c in preview_cols if c in items.columns]], use_container_width=True, hide_index=True)
            else:
                st.warning("No request items for this ER.")

            if image_path:
                st.subheader("Assembly graphic")
                st.image(image_path, use_container_width=True)

            html_report = build_er_report_html(er, items, image_path)
            safe_er_number = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in safe_text(er.get("er_number")) or "ER_Report")
            st.download_button(
                "Download printable HTML report",
                data=html_report.encode("utf-8"),
                file_name=f"{safe_er_number}_report.html",
                mime="text/html",
                key=f"download_html_report_{er_id}",
            )
            st.download_button(
                "Download Excel report",
                data=report_xlsx_bytes(er, items),
                file_name=f"{safe_er_number}_report.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"download_xlsx_report_{er_id}",
            )
            with st.expander("Open printable HTML inside app"):
                components.html(html_report, height=900, scrolling=True)
            st.info("Для PDF: скачай HTML, открой его в браузере и нажми Ctrl+P → Save as PDF.")


elif menu == "Create ER Request":
    st.header("Create ER Request")
    st.write("Step 1: create ER header / cover page. Equipment is requested on the next page: Request Equipment.")
    with st.form("new_er"):
        st.subheader("1. Header — Cover Page fields")
        col_a, col_b, col_c = st.columns(3)
        with col_a:
            er_number = st.text_input("ER Number", value=create_er_number())
            country = st.text_input("Country", value="RF")
            client = st.text_input("Client")
            rig = st.text_input("Rig")
            well = st.text_input("Well")
        with col_b:
            job_name = st.text_input("Job Name *")
            fdp_activity_number = st.text_input("FDP Activity Number")
            mobilisation_date = st.date_input("Mobilisation Date / Ready Date", value=date.today())
            client_required_on_site_date = st.date_input("Client Required on Site Date", value=date.today())
            requested_date = st.date_input("Requested Date", value=date.today())
        with col_c:
            selected_pau = ""  # PAU is set later in Request Equipment / Assign Equipment workflow
            location = st.text_input("Job Location / Base")
            load_out_date = st.date_input("Load Out Date", value=date.today())
            estimated_job_duration = st.text_input("Estimated Job Duration")
            responsible = st.text_input("Responsible")

        st.subheader("1A. People / approval route")
        p1, p2 = st.columns(2)
        with p1:
            requester = contact_selectbox("Engineer / requester", "Engineer", "new_requester")
            blm_manager = contact_selectbox("RPE BLM Manager approver", "RPE BLM Manager", "new_blm_manager")
        with p2:
            tlm_supervisor = contact_selectbox("TLM Supervisor", "TLM Supervisor", "new_tlm_supervisor")
            gu_tlm_manager = contact_selectbox("GU TLM Manager approver", "GU TLM Manager", "new_gu_tlm_manager")

        fdp_link_to_jra_prepare = st.text_input("FDP Link to JRA Prepare")
        server_link_to_job_design_folder = st.text_input("Server Link to Job Design Folder")
        subject_default = build_subject(country, client, rig, well, requested_date, fdp_activity_number)
        subject = st.text_input("Subject", value=subject_default)
        tlm_accepted_date = st.text_input("TLM Accepted Date")

        st.subheader("2. Dangerous goods / compliance")
        c1, c2, c3, c4, c5 = st.columns(5)
        chemical_sources = c1.selectbox("Chemical Sources", YES_NO, index=0)
        dual_use = c2.selectbox("Dual Use", YES_NO, index=0)
        explosives = c3.selectbox("Explosives", YES_NO, index=0)
        lithium_batteries = c4.selectbox("Lithium Batteries", YES_NO, index=0)
        other_dg = c5.selectbox("Other DGs", YES_NO, index=0)

        st.subheader("3. Job overview / third party / QAQC")
        assigned_technician = st.text_input("Assigned Technician")
        job_overview = st.text_area("Job Overview")
        third_party_equipment = st.text_area("Third Party Equipment")

        st.subheader("4. QAQC Requirements and Contact Details")
        c1, c2 = st.columns(2)
        with c1:
            client_tpi_required = st.selectbox("CLIENT — Third party inspection required", YES_NO, index=0)
            client_tpi_details = st.text_area("CLIENT — TPI details / contact")
            client_release_required = st.selectbox("CLIENT — Release or install forms required", YES_NO, index=0)
            client_release_details = st.text_area("CLIENT — Release/install forms details")
        with c2:
            rig_tpi_required = st.selectbox("RIG — Third party inspection required", YES_NO, index=0)
            rig_tpi_details = st.text_area("RIG — TPI details / contact")
            rig_release_required = st.selectbox("RIG — Release or install forms required", YES_NO, index=0)
            rig_release_details = st.text_area("RIG — Release/install forms details")

        status = st.selectbox("Status", ER_STATUSES, index=0)
        comment = st.text_area("Internal Comment")
        submitted = st.form_submit_button("Create ER Request")

        if submitted:
            if not job_name.strip():
                st.error("Job Name is required")
            else:
                try:
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    er_id = execute("""
                        INSERT INTO er_requests(
                            er_number, job_name, client, well, location, load_out_date, responsible, status, comment, created_at, updated_at,
                            mobilisation_date, client_required_on_site_date, country, rig, fdp_activity_number,
                            fdp_link_to_jra_prepare, server_link_to_job_design_folder, estimated_job_duration,
                            requested_date, tlm_accepted_date, subject, chemical_sources, dual_use, explosives,
                            lithium_batteries, other_dg, assigned_technician, job_overview, third_party_equipment,
                            client_tpi_required, client_tpi_details, client_release_required, client_release_details,
                            rig_tpi_required, rig_tpi_details, rig_release_required, rig_release_details, selected_pau,
                            requester_name, requester_email, requester_phone,
                            tlm_supervisor_name, tlm_supervisor_email, tlm_supervisor_phone,
                            blm_manager_name, blm_manager_email, blm_manager_phone,
                            gu_tlm_manager_name, gu_tlm_manager_email, gu_tlm_manager_phone,
                            blm_approval_status, gu_tlm_approval_status, workflow_status
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        er_number.strip(), job_name.strip(), client, well, location, str(load_out_date), responsible, status, comment, now, now,
                        str(mobilisation_date), str(client_required_on_site_date), country, rig, fdp_activity_number,
                        fdp_link_to_jra_prepare, server_link_to_job_design_folder, estimated_job_duration,
                        str(requested_date), tlm_accepted_date, subject, chemical_sources, dual_use, explosives,
                        lithium_batteries, other_dg, assigned_technician, job_overview, third_party_equipment,
                        client_tpi_required, client_tpi_details, client_release_required, client_release_details,
                        rig_tpi_required, rig_tpi_details, rig_release_required, rig_release_details, selected_pau,
                        requester.get("name"), requester.get("email"), requester.get("phone"),
                        tlm_supervisor.get("name"), tlm_supervisor.get("email"), tlm_supervisor.get("phone"),
                        blm_manager.get("name"), blm_manager.get("email"), blm_manager.get("phone"),
                        gu_tlm_manager.get("name"), gu_tlm_manager.get("email"), gu_tlm_manager.get("phone"),
                        "Pending", "Pending", "Draft",
                    ))
                    log_action("Created ER Request", er_id, f"{er_number} / {job_name}")
                    st.success(f"Created {er_number}. Next step: open Request Equipment and add requested units.")
                except Exception as exc:
                    st.error(f"Could not create ER Request: {exc}")

elif menu == "Edit ER Request":
    st.header("Edit ER Request")
    er_id, ers = selected_er_widget("Select ER to edit", include_closed=True)
    if er_id:
        er = query_df("SELECT * FROM er_requests WHERE id=?", (er_id,)).iloc[0]
        st.info("Draft можно редактировать полностью. Для Submitted/Approved тоже разрешено редактирование в MVP, но все изменения пишутся в History.")

        with st.form("edit_er_form"):
            st.subheader("Header")
            c1, c2, c3 = st.columns(3)
            with c1:
                er_number = st.text_input("ER Number", value=str(er.get("er_number") or ""))
                country = st.text_input("Country", value=str(er.get("country") or ""))
                client = st.text_input("Client", value=str(er.get("client") or ""))
                rig = st.text_input("Rig", value=str(er.get("rig") or ""))
                well = st.text_input("Well", value=str(er.get("well") or ""))
            with c2:
                job_name = st.text_input("Job Name *", value=str(er.get("job_name") or ""))
                fdp_activity_number = st.text_input("FDP Activity Number", value=str(er.get("fdp_activity_number") or ""))
                mobilisation_date = st.text_input("Mobilisation Date / Ready Date", value=str(er.get("mobilisation_date") or ""))
                client_required_on_site_date = st.text_input("Client Required on Site Date", value=str(er.get("client_required_on_site_date") or ""))
                requested_date = st.text_input("Requested Date", value=str(er.get("requested_date") or ""))
            with c3:
                selected_pau = choose_pau_widget("PAU / Physical Accounting Unit", default_value=str(er.get("selected_pau") or ""), key_prefix="edit_er_pau")
                location = st.text_input("Job Location / Base", value=str(er.get("location") or ""))
                load_out_date = st.text_input("Load Out Date", value=str(er.get("load_out_date") or ""))
                estimated_job_duration = st.text_input("Estimated Job Duration", value=str(er.get("estimated_job_duration") or ""))
                responsible = st.text_input("Responsible", value=str(er.get("responsible") or ""))

            fdp_link_to_jra_prepare = st.text_input("FDP Link to JRA Prepare", value=str(er.get("fdp_link_to_jra_prepare") or ""))
            server_link_to_job_design_folder = st.text_input("Server Link to Job Design Folder", value=str(er.get("server_link_to_job_design_folder") or ""))
            subject = st.text_input("Subject", value=str(er.get("subject") or ""))
            tlm_accepted_date = st.text_input("TLM Accepted Date", value=str(er.get("tlm_accepted_date") or ""))

            st.subheader("Dangerous goods / compliance")
            d1, d2, d3, d4, d5 = st.columns(5)
            chemical_sources = d1.selectbox("Chemical Sources", YES_NO, index=status_index(str(er.get("chemical_sources") or "No"), YES_NO))
            dual_use = d2.selectbox("Dual Use", YES_NO, index=status_index(str(er.get("dual_use") or "No"), YES_NO))
            explosives = d3.selectbox("Explosives", YES_NO, index=status_index(str(er.get("explosives") or "No"), YES_NO))
            lithium_batteries = d4.selectbox("Lithium Batteries", YES_NO, index=status_index(str(er.get("lithium_batteries") or "No"), YES_NO))
            other_dg = d5.selectbox("Other DGs", YES_NO, index=status_index(str(er.get("other_dg") or "No"), YES_NO))

            assigned_technician = st.text_input("Assigned Technician", value=str(er.get("assigned_technician") or ""))
            job_overview = st.text_area("Job Overview", value=str(er.get("job_overview") or ""))
            third_party_equipment = st.text_area("Third Party Equipment", value=str(er.get("third_party_equipment") or ""))

            st.subheader("QAQC")
            q1, q2 = st.columns(2)
            with q1:
                client_tpi_required = st.selectbox("CLIENT — Third party inspection required", YES_NO, index=status_index(str(er.get("client_tpi_required") or "No"), YES_NO))
                client_tpi_details = st.text_area("CLIENT — TPI details / contact", value=str(er.get("client_tpi_details") or ""))
                client_release_required = st.selectbox("CLIENT — Release or install forms required", YES_NO, index=status_index(str(er.get("client_release_required") or "No"), YES_NO))
                client_release_details = st.text_area("CLIENT — Release/install forms details", value=str(er.get("client_release_details") or ""))
            with q2:
                rig_tpi_required = st.selectbox("RIG — Third party inspection required", YES_NO, index=status_index(str(er.get("rig_tpi_required") or "No"), YES_NO))
                rig_tpi_details = st.text_area("RIG — TPI details / contact", value=str(er.get("rig_tpi_details") or ""))
                rig_release_required = st.selectbox("RIG — Release or install forms required", YES_NO, index=status_index(str(er.get("rig_release_required") or "No"), YES_NO))
                rig_release_details = st.text_area("RIG — Release/install forms details", value=str(er.get("rig_release_details") or ""))

            status = st.selectbox("Status", ER_STATUSES, index=status_index(str(er.get("status") or "Draft"), ER_STATUSES))
            comment = st.text_area("Internal Comment", value=str(er.get("comment") or ""))
            save = st.form_submit_button("Save ER changes")

            if save:
                if not job_name.strip():
                    st.error("Job Name is required")
                else:
                    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    execute("""
                        UPDATE er_requests SET
                            er_number=?, job_name=?, client=?, well=?, location=?, load_out_date=?, responsible=?, status=?, comment=?, updated_at=?,
                            mobilisation_date=?, client_required_on_site_date=?, country=?, rig=?, fdp_activity_number=?,
                            fdp_link_to_jra_prepare=?, server_link_to_job_design_folder=?, estimated_job_duration=?,
                            requested_date=?, tlm_accepted_date=?, subject=?, chemical_sources=?, dual_use=?, explosives=?,
                            lithium_batteries=?, other_dg=?, assigned_technician=?, job_overview=?, third_party_equipment=?,
                            client_tpi_required=?, client_tpi_details=?, client_release_required=?, client_release_details=?,
                            rig_tpi_required=?, rig_tpi_details=?, rig_release_required=?, rig_release_details=?, selected_pau=?
                        WHERE id=?
                    """, (
                        er_number, job_name, client, well, location, load_out_date, responsible, status, comment, now,
                        mobilisation_date, client_required_on_site_date, country, rig, fdp_activity_number,
                        fdp_link_to_jra_prepare, server_link_to_job_design_folder, estimated_job_duration,
                        requested_date, tlm_accepted_date, subject, chemical_sources, dual_use, explosives,
                        lithium_batteries, other_dg, assigned_technician, job_overview, third_party_equipment,
                        client_tpi_required, client_tpi_details, client_release_required, client_release_details,
                        rig_tpi_required, rig_tpi_details, rig_release_required, rig_release_details, selected_pau, er_id,
                    ))
                    log_action("Edited ER Request", er_id, f"{er_number} / {job_name}")
                    st.success("ER Request updated")

        st.subheader("Equipment lines in this ER")
        legacy_multi_qty = query_df("""
            SELECT id, equipment_type, required_qty, assigned_serial_no
            FROM er_request_items
            WHERE er_request_id=? AND COALESCE(required_qty, 1) > 1
            ORDER BY id
        """, (er_id,))
        if not legacy_multi_qty.empty:
            st.warning("Old multi-quantity rows found. Convert unassigned rows into separate slots for correct serial assignment.")
            st.dataframe(legacy_multi_qty, use_container_width=True, hide_index=True)
            export_xlsx_button(legacy_multi_qty, "legacy_multi_qty_rows.xlsx")
            if st.button("Convert qty rows to individual slots", key="edit_convert_qty_slots"):
                created = expand_qty_rows_into_slots(int(er_id))
                st.success(f"Created {created} additional slot(s).")

        items = items_with_readiness(int(er_id))
        if not items.empty:
            display_cols = [
                "line_no", "combo_no", "item_source", "equipment_category", "equipment_type", "description",
                "assignment_status", "assigned_serial_no", "assigned_equipment_id", "assigned_equip_code", "Readiness", "Readiness Status",
                "assigned_readiness_reason", "assigned_pau", "assigned_au", "comment"
            ]
            items_display = items[[c for c in display_cols if c in items.columns]]
            st.dataframe(items_display, use_container_width=True, hide_index=True)
            export_xlsx_button(items_display, "request_items.xlsx")
            labels = item_select_labels(items)
            selected_label = st.selectbox("Select item line to edit/delete/unassign", list(labels.keys()), key="edit_item_select")
            item_id = labels[selected_label]
            item = items[items["id"] == item_id].iloc[0]
            c1, c2 = st.columns(2)
            with c1:
                with st.form("edit_item_form"):
                    item_source = st.selectbox("Item source", ["RITE", "MANUAL"], index=status_index(str(item.get("item_source") or "RITE"), ["RITE", "MANUAL"]))
                    categories = ["RITE Tool"] + MANUAL_CATEGORIES if item_source == "RITE" else MANUAL_CATEGORIES
                    equipment_category = st.selectbox("Category", categories, index=status_index(str(item.get("equipment_category") or categories[0]), categories))
                    combo_no = normalize_combo_no(st.text_input("Combo", value=str(item.get("combo_no") or "Combo 1")))
                    equipment_type = st.text_input("Equipment Type / Item Name", value=str(item.get("equipment_type") or ""))
                    description = st.text_area("Description", value=str(item.get("description") or ""))
                    st.caption("One row = one assignable slot. Combo is used for engineer request grouping; TLM sees summarized demand separately.")
                    required_qty = st.number_input("Required Qty per slot", min_value=1, max_value=1, value=1, disabled=True)
                    assignment_status = st.selectbox("Line status", ITEM_STATUSES, index=status_index(str(item.get("assignment_status") or "Required"), ITEM_STATUSES))
                    comment = st.text_input("Comment", value=str(item.get("comment") or ""))
                    if st.form_submit_button("Save line changes"):
                        execute("""
                            UPDATE er_request_items
                            SET combo_no=?, item_source=?, equipment_category=?, equipment_type=?, description=?, required_qty=?, assignment_status=?, comment=?
                            WHERE id=?
                        """, (combo_no, item_source, equipment_category, equipment_type, description, int(required_qty), assignment_status, comment, int(item_id)))
                        log_action("Edited ER item", er_id, f"Item {item_id}: {equipment_type}")
                        st.success("Line updated")
            with c2:
                st.warning("Danger zone")
                if item.get("assigned_serial_no"):
                    if st.button("Unassign selected equipment from this line"):
                        unassign_item(int(item_id), int(er_id))
                        st.success("Equipment unassigned and booking released")
                else:
                    st.info("This line has no assigned serial.")
                confirm_delete = st.checkbox("I confirm deleting this line", key=f"confirm_delete_{item_id}")
                if st.button("Delete selected line", disabled=not confirm_delete):
                    delete_item_with_release(int(item_id), int(er_id))
                    st.success("Line deleted; related active booking released")


elif menu == "Request Equipment":
    st.header("Request Equipment")
    st.write("Field engineer requests equipment types and quantities here. TLM assigns real serial numbers later in Assign Equipment.")
    er_id, ers = selected_er_widget("Select ER Request", include_closed=False)
    if er_id:
        er_row = ers[ers["id"] == er_id].iloc[0]
        st.info(f"Selected: {er_row['er_number']} | {er_row['job_name']} | Status: {er_row['status']}")
        left_col, right_col = st.columns([2, 1])
        with right_col:
            st.subheader("Assembly graphic")
            saved_assembly_path = get_assembly_image_path(int(er_id))
            if saved_assembly_path:
                st.image(saved_assembly_path, caption="Saved graphical assembly view", use_container_width=True)

            assembly_image = st.file_uploader(
                "Upload / replace assembly image",
                type=["png", "jpg", "jpeg", "webp", "bmp"],
                key=f"request_assembly_image_{er_id}",
            )
            if assembly_image is not None:
                st.image(assembly_image, caption="Preview before saving", use_container_width=True)
                if st.button("Save assembly image", key=f"save_assembly_image_{er_id}"):
                    saved_path = save_assembly_image(int(er_id), assembly_image)
                    log_action("Saved assembly image", er_id, saved_path)
                    st.success("Assembly image saved for this ER Request.")
                    st.rerun()
            elif not saved_assembly_path:
                st.info("Upload a graphical file and press Save assembly image.")

        with left_col:
            # ----------------------------------------------------------------
            # COMBO BUILDER: edit a whole Combo at once in one editable grid.
            # Storage stays slot-based underneath; only the editing UX changed.
            # ----------------------------------------------------------------
            st.subheader("Combo builder")

            existing_combos = combo_list_for_er(int(er_id))
            NEW_COMBO = "➕ New Combo…"
            combo_choices = existing_combos + [NEW_COMBO]
            pick = st.selectbox("Combo to edit", combo_choices, key=f"combo_pick_{er_id}")
            if pick == NEW_COMBO:
                default_name = f"Combo {len(existing_combos) + 1}"
                combo_no = normalize_combo_no(
                    st.text_input("New Combo name", value=default_name, key=f"combo_new_name_{er_id}",
                                  help="Например: Combo 1, MDT Combo, Backup Combo")
                )
            else:
                combo_no = normalize_combo_no(pick)

            c1, c2 = st.columns([1, 1])
            with c1:
                item_source = st.radio("Item source", ["RITE", "MANUAL"], horizontal=True, key=f"combo_src_{er_id}")
            with c2:
                if item_source == "MANUAL":
                    equipment_category = st.selectbox("Category", MANUAL_CATEGORIES, key=f"combo_cat_{er_id}")
                else:
                    equipment_category = "RITE Tool"
                    st.text_input("Category", value="RITE Tool", disabled=True, key=f"combo_cat_ro_{er_id}")

            st.markdown(f"**Editing: {combo_no}** — add a row per tool, set Qty, then press *Save Combo*.")
            combo_ver = st.session_state.get(f"combo_ver_{er_id}", 0)
            grid = combo_builder_grid(int(er_id), combo_no)
            edited_combo = st.data_editor(
                grid,
                num_rows="dynamic",
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Equipment Type": st.column_config.TextColumn("Equipment Type / Equip Code", required=True, width="medium"),
                    "Qty": st.column_config.NumberColumn("Qty", min_value=1, max_value=100, step=1, default=1, width="small"),
                    "Description": st.column_config.TextColumn("Description", width="large"),
                    "Comment": st.column_config.TextColumn("Comment", width="medium"),
                    "Assigned": st.column_config.NumberColumn(
                        "Assigned", help="Units already given a serial number by TLM. Read-only and protected.",
                        disabled=True, width="small",
                    ),
                },
                key=f"combo_editor_{er_id}_{combo_no}_{combo_ver}",
            )

            bcol1, bcol2, _ = st.columns([1, 1, 2])
            with bcol1:
                if st.button("💾 Save Combo", key=f"combo_save_{er_id}", type="primary"):
                    res = reconcile_combo_items(int(er_id), combo_no, item_source, equipment_category, edited_combo)
                    st.success(f"Saved {combo_no}: +{res['created']} added, -{res['deleted']} removed.")
                    for w in res["warnings"]:
                        st.warning(w)
                    st.session_state[f"combo_ver_{er_id}"] = combo_ver + 1
                    st.rerun()
            with bcol2:
                if pick != NEW_COMBO and existing_combos:
                    if st.button("🗑 Delete Combo", key=f"combo_del_{er_id}"):
                        res = delete_combo(int(er_id), combo_no)
                        st.success(f"Deleted {res['deleted']} slot(s) from {combo_no}.")
                        if res["kept_assigned"]:
                            st.warning(f"{res['kept_assigned']} assigned slot(s) kept — unassign in 'Assign Equipment' first.")
                        st.session_state[f"combo_ver_{er_id}"] = combo_ver + 1
                        st.rerun()
            st.caption(
                "Combos are NOT simultaneous: the TLM requirement equals the MAX quantity of each type "
                "across all Combos. Assigned units are protected and never auto-removed."
            )

            with st.expander("Mass upload from TXT (one module per line)", expanded=False):
                txt_file = st.file_uploader("TXT file", type=["txt"], key=f"request_txt_upload_{er_id}")
                txt_combo_no = normalize_combo_no(
                    st.text_input("Target Combo for TXT", value=combo_no, key=f"request_txt_combo_{er_id}")
                )
                txt_comment = st.text_input("Comment for TXT lines", key=f"request_txt_comment_{er_id}")
                if st.button("Add modules from TXT", disabled=txt_file is None, key=f"request_txt_add_{er_id}"):
                    try:
                        raw_text = txt_file.getvalue().decode("utf-8-sig")
                    except UnicodeDecodeError:
                        raw_text = txt_file.getvalue().decode("cp1251", errors="ignore")
                    modules = [line.strip().split(maxsplit=1)[0] for line in raw_text.splitlines() if line.strip()]
                    if not modules:
                        st.error("TXT file does not contain module names.")
                    else:
                        created = 0
                        for module in modules:
                            created += add_equipment_slots(int(er_id), "RITE", "RITE Tool", module, "", 1, txt_comment, txt_combo_no)
                        log_action("Requested equipment from TXT", er_id, f"{created} line(s) from TXT")
                        st.success(f"Added {created} requested equipment line(s) from TXT")
                        st.rerun()

            st.divider()

            sm1, sm2 = st.columns(2)
            with sm1:
                st.subheader("By Combo")
                combo_summary = requested_equipment_summary(int(er_id), by_combo=True)
                if not combo_summary.empty:
                    st.dataframe(combo_summary, use_container_width=True, hide_index=True)
                    export_xlsx_button(combo_summary, "request_equipment_by_combo.xlsx")
                else:
                    st.info("No Combo lines yet.")
            with sm2:
                st.subheader("Total for TLM (MAX across Combos)")
                total_summary = requested_equipment_summary_max_combo(int(er_id))
                if not total_summary.empty:
                    st.dataframe(total_summary, use_container_width=True, hide_index=True)
                    export_xlsx_button(total_summary, "request_equipment_total_for_tlm.xlsx")
                else:
                    st.info("Nothing requested yet.")

            with st.expander("Advanced: per-slot table, edit / delete a single line", expanded=False):
                items = items_with_readiness(int(er_id))
                if items.empty:
                    st.warning("No equipment requested yet.")
                else:
                    display_cols = [
                        "line_no", "combo_no", "item_source", "equipment_category", "equipment_type", "description",
                        "required_qty", "assignment_status", "assigned_serial_no", "Readiness", "Readiness Status", "comment"
                    ]
                    items_display = items[[c for c in display_cols if c in items.columns]]
                    st.dataframe(items_display, use_container_width=True, hide_index=True)
                    export_xlsx_button(items_display, "request_items.xlsx")
                    labels = item_select_labels(items)
                    selected_label = st.selectbox("Select line to edit/delete", list(labels.keys()), key="request_item_select")
                    item_id = labels[selected_label]
                    item = items[items["id"] == item_id].iloc[0]
                    with st.form("request_item_edit"):
                        e_combo_no = normalize_combo_no(st.text_input("Combo", value=str(item.get("combo_no") or "Combo 1")))
                        e_equipment_type = st.text_input("Equipment Type / Item Name", value=str(item.get("equipment_type") or ""))
                        e_description = st.text_area("Description", value=str(item.get("description") or ""))
                        e_comment = st.text_input("Remarks", value=str(item.get("comment") or ""))
                        if st.form_submit_button("Save requested line"):
                            execute("""
                                UPDATE er_request_items
                                SET combo_no=?, equipment_type=?, description=?, comment=?
                                WHERE id=?
                            """, (e_combo_no, e_equipment_type, e_description, e_comment, int(item_id)))
                            log_action("Edited requested equipment line", er_id, f"Item {item_id}: {e_equipment_type}")
                            st.success("Requested line updated")
                            st.rerun()
                    confirm_delete = st.checkbox("I confirm deleting this requested line", key=f"request_confirm_delete_{item_id}")
                    if st.button("Delete requested line", disabled=not confirm_delete, key="request_delete_line"):
                        delete_item_with_release(int(item_id), int(er_id))
                        st.success("Requested line deleted")
                        st.rerun()

elif menu == "Assign Equipment":
    st.header("Assign Equipment")
    er_id, ers = selected_er_widget("ER Request", include_closed=False)
    if er_id:
        er_row = ers[ers["id"] == er_id].iloc[0]
        default_pau = str(er_row.get("selected_pau") or "")
        st.info("TLM screen: review requested equipment, assign real serial numbers, add comments, then press 'Equipment assigned'.")

        st.subheader("Assignment progress")
        tlm_summary = requested_equipment_summary_max_combo(int(er_id))
        if tlm_summary.empty:
            st.warning("No equipment requested yet.")
        else:
            req_total = int(tlm_summary["requested_qty"].sum())
            asg_total = int(tlm_summary["assigned_qty"].sum())
            rem_total = max(0, req_total - asg_total)
            pct = int(round(100 * asg_total / req_total)) if req_total else 0
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Required", req_total)
            m2.metric("Assigned", asg_total)
            m3.metric("Remaining", rem_total)
            m4.metric("Complete", f"{pct}%")
            st.progress(pct / 100 if req_total else 0.0)

            prog = tlm_summary.copy()
            prog["Status"] = prog["remaining_qty"].apply(
                lambda r: "✅ Done" if int(r) <= 0 else f"⏳ {int(r)} left"
            )
            show_cols = [c for c in ["equipment_type", "description", "requested_qty",
                                     "assigned_qty", "remaining_qty", "Status", "assigned_serials"]
                         if c in prog.columns]
            st.dataframe(prog[show_cols], use_container_width=True, hide_index=True)
            export_xlsx_button(tlm_summary, "tlm_requested_equipment_total.xlsx")

        with st.expander("Engineer Combo breakdown", expanded=False):
            combo_summary = requested_equipment_summary(int(er_id), by_combo=True)
            if combo_summary.empty:
                st.info("No Combo lines yet.")
            else:
                st.dataframe(combo_summary, use_container_width=True, hide_index=True)
                export_xlsx_button(combo_summary, "tlm_combo_breakdown.xlsx")

        st.subheader("Assignable serial slots for TLM (MAX across Combo)")
        legacy_multi_qty = query_df("""
            SELECT id, equipment_type, required_qty, assigned_serial_no
            FROM er_request_items
            WHERE er_request_id=? AND COALESCE(required_qty, 1) > 1
            ORDER BY id
        """, (er_id,))
        if not legacy_multi_qty.empty:
            st.warning("There are old request lines with Required Qty > 1. Convert them to individual assignable slots so each serial number has its own row.")
            st.dataframe(legacy_multi_qty, use_container_width=True, hide_index=True)
            export_xlsx_button(legacy_multi_qty, "legacy_multi_qty_rows.xlsx")
            if st.button("Convert qty rows to individual slots", key="assign_convert_qty_slots"):
                created = expand_qty_rows_into_slots(int(er_id))
                st.success(f"Created {created} additional slot(s). Refresh this section if needed.")

        items = tlm_assignable_items(int(er_id))
        if not items.empty:
            display_cols = [
                "line_no", "combo_no", "item_source", "equipment_category", "equipment_type", "description",
                "assignment_status", "assigned_serial_no", "assigned_equipment_id", "assigned_equip_code", "Readiness", "Readiness Status",
                "Allocated", "mvt", "tec", "life", "rrep", "serv", "mod",
                "assigned_readiness_reason", "assigned_pau", "assigned_au", "comment"
            ]
            items_display = items[[c for c in display_cols if c in items.columns]]
            st.dataframe(items_display, use_container_width=True, hide_index=True)
            export_xlsx_button(items_display, "request_items.xlsx")
            selectable_items = items[items["assigned_serial_no"].fillna("").astype(str).str.strip() == ""].copy()
            if selectable_items.empty:
                st.success("All request lines already have assigned equipment. Nothing left to select.")
            else:
                labels = item_select_labels(selectable_items)
                selected_label = st.selectbox("Select line", list(labels.keys()), key="assign_item_select")
                item_id = labels[selected_label]
                selected_item = selectable_items[selectable_items["id"] == item_id].iloc[0]
                st.write(f"Selected: **{selected_item.get('combo_no') or 'Combo 1'}** / **{selected_item['item_source']}** / **{selected_item['equipment_type']}**")

                if selected_item["item_source"] == "MANUAL":
                    st.info("Manual item is not searched in RITE. Use this for Ready Boxes, Rig Up Equipment, accessories, consumables, third-party items, etc.")
                    manual_status = st.selectbox("Manual line status", ITEM_STATUSES, index=status_index(str(selected_item.get("assignment_status") or "Required"), ITEM_STATUSES))
                    manual_comment = st.text_input("Update remarks", value=str(selected_item.get("comment") or ""))
                    if st.button("Update manual line"):
                        execute("UPDATE er_request_items SET assignment_status=?, comment=? WHERE id=?", (manual_status, manual_comment, int(item_id)))
                        log_action("Updated manual equipment line", er_id, f"Item {item_id}: {manual_status}")
                        st.success("Manual line updated")
                else:
                    with st.sidebar.expander("Home PAU Settings", expanded=False):
                        selected_pau = st.text_input(
                            "Main / default PAU",
                            value=default_pau or str(st.session_state.get("assign_default_pau", "")),
                            key="assign_default_pau",
                            help="Example: RAH, RMM, RSH7. This setting is used only to classify HOME / EXTERNAL availability.",
                        )
                        home_pau_text = st.text_input(
                            "Home PAU prefixes",
                            value=selected_pau,
                            key="assign_home_pau_prefixes",
                            help="Можно указать несколько префиксов через запятую. Пример: RAH, MUR, YUZ. Все PAU, начинающиеся с RAH, будут HOME.",
                        )
                        home_pau_patterns = parse_home_pau_patterns(home_pau_text)
                        if home_pau_patterns:
                            st.caption("HOME PAU rules: " + ", ".join([p + "*" for p in home_pau_patterns]))
                        else:
                            st.warning("Home PAU prefixes are empty. All candidates will be treated as EXTERNAL.")

                    search = st.text_input("Search equipment to assign", value=str(selected_item["equipment_type"]))
                    strict_code_search = st.checkbox(
                        "Strict Equip Code search",
                        value=True,
                        help="Recommended. Searches by Equip Code / Serial No / Equipment ID. Description search is disabled to avoid assigning wrong equipment with similar description.",
                    )
                    if strict_code_search:
                        candidates = query_df(f"""
                            SELECT equip_code, serial_no, equipment_id, unit_fa, assoc_id, description, located, pau, au,
                                   ({active_allocation_sql('e')}) AS Alocated,
                                   mvt, tec, life, cert, rep, serv, mod, readiness_status, readiness_reason
                            FROM equipment e
                            WHERE equip_code LIKE ? OR serial_no LIKE ? OR equipment_id LIKE ?
                            ORDER BY
                                CASE WHEN UPPER(TRIM(equip_code)) = UPPER(TRIM(?)) THEN 0 ELSE 1 END,
                                equip_code, serial_no, equipment_id, unit_fa
                            LIMIT 500
                        """, (f"%{search}%", f"%{search}%", f"%{search}%", search))
                    else:
                        st.warning("Description search is enabled. Check Equip Code carefully before assignment.")
                        candidates = query_df(f"""
                            SELECT equip_code, serial_no, equipment_id, unit_fa, assoc_id, description, located, pau, au,
                                   ({active_allocation_sql('e')}) AS Alocated,
                                   mvt, tec, life, cert, rep, serv, mod, readiness_status, readiness_reason
                            FROM equipment e
                            WHERE equip_code LIKE ? OR description LIKE ? OR serial_no LIKE ? OR equipment_id LIKE ?
                            ORDER BY
                                CASE WHEN UPPER(TRIM(equip_code)) = UPPER(TRIM(?)) THEN 0 ELSE 1 END,
                                equip_code, serial_no, equipment_id, unit_fa
                            LIMIT 500
                        """, (f"%{search}%", f"%{search}%", f"%{search}%", f"%{search}%", search))

                    if candidates.empty:
                        st.info("No candidates found in RITE for this search.")
                    else:
                        candidates = apply_assignment_readiness(candidates, home_pau_patterns)
                        candidates.insert(0, "readiness", candidates["assignment_status"].apply(readiness_icon))
                        candidates.insert(1, "availability", candidates["source"].apply(lambda x: f"{local_icon(x)} {x}"))

                        fcol1, fcol2 = st.columns([1, 1])
                        with fcol1:
                            only_ready = st.checkbox(
                                "Only READY", value=False,
                                key=f"filter_ready_{er_id}_{item_id}",
                                help="Hide WARNING / BLOCKED / UNKNOWN candidates.",
                            )
                        with fcol2:
                            only_exact = st.checkbox(
                                "Only exact Equip Code match", value=False,
                                key=f"filter_exact_{er_id}_{item_id}",
                                help=f"Show only assets whose Equip Code equals '{selected_item.get('equipment_type')}'.",
                            )
                        if only_ready:
                            candidates = candidates[candidates["assignment_status"] == "READY"]
                        if only_exact:
                            want = str(selected_item.get("equipment_type") or "").strip().upper()
                            candidates = candidates[
                                candidates["equip_code"].fillna("").astype(str).str.strip().str.upper() == want
                            ]
                        if candidates.empty:
                            st.info("No candidates match the current filters. Clear the filters above.")
                            st.stop()

                        display_order = [
                            "readiness", "availability", "assignment_status", "assignment_reason", "Alocated",
                            "equip_code", "serial_no", "equipment_id", "unit_fa", "assoc_id", "description", "located", "pau", "au",
                            "mvt", "tec", "life", "cert", "rep", "serv", "mod", "readiness_status", "readiness_reason",
                        ]
                        candidates = candidates.reset_index(drop=True)
                        view_cols = [c for c in display_order if c in candidates.columns]
                        selector_df = candidates[view_cols].copy()
                        selector_df.insert(0, "Select", False)

                        edited_candidates = st.data_editor(
                            selector_df,
                            use_container_width=True,
                            hide_index=True,
                            disabled=[c for c in selector_df.columns if c != "Select"],
                            column_config={"Select": st.column_config.CheckboxColumn("Select", help="Select exactly one asset for assignment")},
                            key=f"equipment_candidate_selector_{er_id}_{item_id}",
                        )
                        export_xlsx_button(candidates[view_cols], "equipment_candidates.xlsx")

                        selected_rows = edited_candidates[edited_candidates["Select"] == True]
                        if selected_rows.empty:
                            st.info("Select exactly one asset in the Search Equipment table before assignment.")
                            st.stop()
                        if len(selected_rows) > 1:
                            st.error("Only one asset can be selected for assignment. Clear extra checkboxes and leave only one selected asset.")
                            st.stop()

                        selected_idx = int(selected_rows.index[0])
                        chosen = candidates.iloc[selected_idx]
                        serial = str(chosen.get("serial_no") or "")
                        chosen_equipment_id = str(chosen.get("equipment_id") or "")
                        chosen_unit_fa = str(chosen.get("unit_fa") or "")

                        st.markdown("#### Selected Asset")
                        st.info(
                            f"{chosen.get('equip_code') or '-'} | SN {serial or '-'} | "
                            f"Equipment ID {chosen_equipment_id or '-'} | FA {chosen_unit_fa or '-'} | "
                            f"PAU {chosen.get('pau') or '-'} | {chosen.get('assignment_status') or '-'}"
                        )

                        # ---- Equipment association (RITE Equipment Association Id) ----
                        chosen_assoc = assoc_norm(chosen.get("assoc_id"))
                        if chosen_assoc:
                            members = association_members(chosen_assoc)
                            partners = members[
                                members["serial_no"].astype(str).str.strip() != serial
                            ].copy() if not members.empty else members
                            if not partners.empty:
                                partners = apply_assignment_readiness(partners, home_pau_patterns)
                                in_er = er_assigned_serials(int(er_id))
                                partners["in_this_er"] = partners["serial_no"].astype(str).str.strip().isin(in_er)
                                st.markdown(f"#### 🔗 Association {chosen_assoc}")
                                st.warning(
                                    f"This tool is assembled / linked with {len(partners)} other tool(s) "
                                    f"(same Equipment Association Id = {chosen_assoc}). "
                                    "Assign the whole association together, or plan to break the link in RITE."
                                )
                                partner_view = partners[[c for c in [
                                    "in_this_er", "assignment_status", "assignment_reason", "Alocated",
                                    "equip_code", "serial_no", "equipment_id", "pau", "readiness_status"
                                ] if c in partners.columns]].rename(columns={"in_this_er": "Assigned in this ER"})
                                st.dataframe(partner_view, use_container_width=True, hide_index=True)

                                # Auto-assign convenience: READY partners that have a matching open slot
                                assignable_partners = []
                                blockers = []
                                for _, p in partners.iterrows():
                                    if bool(p.get("in_this_er")):
                                        continue
                                    p_serial = str(p.get("serial_no") or "").strip()
                                    p_code = str(p.get("equip_code") or "").strip()
                                    if p.get("assignment_status") == "BLOCKED":
                                        blockers.append(f"{p_code} / SN {p_serial}: {p.get('assignment_reason') or 'BLOCKED'}")
                                        continue
                                    other = active_bookings_for_serial(p_serial, str(p.get("equipment_id") or ""), str(p.get("unit_fa") or ""))
                                    if not other.empty and (other["er_request_id"].astype(int) != int(er_id)).any():
                                        blockers.append(f"{p_code} / SN {p_serial}: already booked in another ER")
                                        continue
                                    slots = open_slots_for_type(int(er_id), p_code)
                                    if slots.empty:
                                        blockers.append(f"{p_code} / SN {p_serial}: no open request slot for this code in this ER")
                                        continue
                                    assignable_partners.append((int(slots.iloc[0]["id"]), p))

                                if assignable_partners:
                                    if st.button(
                                        f"🔗 Assign {len(assignable_partners)} association partner(s) to matching open slots",
                                        key=f"assoc_assign_{er_id}_{item_id}_{chosen_assoc}",
                                    ):
                                        for slot_id, p in assignable_partners:
                                            assign_equipment_to_item(int(er_id), slot_id, {
                                                "serial_no": p.get("serial_no"),
                                                "equipment_id": p.get("equipment_id"),
                                                "unit_fa": p.get("unit_fa"),
                                                "pau": p.get("pau"),
                                                "au": p.get("au"),
                                            }, comment=f"Association {chosen_assoc}")
                                        st.success(f"Assigned {len(assignable_partners)} association partner(s).")
                                        st.rerun()
                                if blockers:
                                    st.info("Partners that need manual handling (assign by hand or break link in RITE):\n- " + "\n- ".join(blockers))

                        if str(chosen.get("equip_code") or "").strip().upper() != str(selected_item.get("equipment_type") or "").strip().upper():
                            st.warning(
                                f"Selected asset Equip Code is {chosen.get('equip_code')}, but selected Request Item is {selected_item.get('equipment_type')}. "
                                "Check carefully before assignment."
                            )

                        stale_bookings = orphan_active_bookings(serial, chosen_equipment_id, chosen_unit_fa)
                        if not stale_bookings.empty:
                            st.warning("This serial has stale/orphan active booking: it is shown as allocated, but no Request Item has this serial assigned.")
                            st.dataframe(stale_bookings, use_container_width=True, hide_index=True)
                            if st.button("Release stale booking for selected serial", key=f"release_stale_{item_id}_{serial}"):
                                released = release_orphan_active_bookings(serial, chosen_equipment_id, chosen_unit_fa)
                                st.success(f"Released {released} stale booking(s). Refresh the page and assign the serial again.")
                                st.stop()

                        if chosen["source"] == "EXTERNAL":
                            st.error(f"Availability External: this tool is BLOCKED for this HOME PAU. Current PAU: {chosen['pau']}. AU owner: {chosen['au']}.")

                        active_for_serial = active_bookings_for_serial(serial, chosen_equipment_id, chosen_unit_fa)
                        current_er_allocations = active_for_serial[active_for_serial["er_request_id"].astype(int) == int(er_id)] if not active_for_serial.empty else active_for_serial
                        other_er_conflicts = active_for_serial[active_for_serial["er_request_id"].astype(int) != int(er_id)] if not active_for_serial.empty else active_for_serial

                        if not other_er_conflicts.empty:
                            st.error("Conflict: this equipment is already assigned to another active ER Request and cannot be assigned again.")
                            st.dataframe(other_er_conflicts, use_container_width=True, hide_index=True)
                            export_xlsx_button(other_er_conflicts, "assignment_conflict.xlsx")

                        tlm_comment = st.text_input("TLM assignment comment", value=str(selected_item.get("comment") or ""))

                        if not current_er_allocations.empty and selected_item.get("assigned_serial_no") != serial:
                            st.warning("This serial is already allocated to the CURRENT ER, but it is not attached to the selected Request Item line.")
                            st.dataframe(current_er_allocations, use_container_width=True, hide_index=True)
                            if st.button("Attach existing allocation to selected line", key=f"attach_current_{item_id}_{serial}"):
                                attached = attach_current_er_allocation_to_line(int(er_id), int(item_id), serial, chosen, tlm_comment)
                                st.success(f"Attached existing allocation to selected line. Updated active booking(s): {attached}.")
                                st.rerun()

                        if chosen["assignment_status"] == "BLOCKED":
                            st.error(f"Blocked: {chosen['assignment_reason']}")
                        elif chosen["assignment_status"] == "WARNING":
                            st.warning(f"Warning: {chosen['assignment_reason']}")
                        elif chosen["assignment_status"] == "UNKNOWN":
                            st.warning(f"Unknown readiness: {chosen['assignment_reason']}")
                        else:
                            st.success("Equipment is HOME / READY and not assigned to another active request.")

                        allow_warning = st.checkbox("Allow assignment with WARNING", value=False)
                        allow_unknown = st.checkbox("Allow assignment with UNKNOWN readiness", value=False)
                        manager_override_blocked = st.checkbox("Manager override for BLOCKED equipment", value=False)

                        reasons = []
                        if not other_er_conflicts.empty:
                            reasons.append("serial already has active booking in another ER")
                        if not current_er_allocations.empty:
                            reasons.append("serial is already allocated to this ER; use Attach existing allocation instead")
                        if chosen["assignment_status"] == "WARNING" and not allow_warning:
                            reasons.append("WARNING requires confirmation")
                        if chosen["assignment_status"] == "UNKNOWN" and not allow_unknown:
                            reasons.append("UNKNOWN requires confirmation")
                        if chosen["assignment_status"] == "BLOCKED" and not manager_override_blocked:
                            reasons.append("BLOCKED requires manager override")

                        can_assign = len(reasons) == 0
                        if not can_assign:
                            st.info("Assign button disabled because: " + "; ".join(reasons))

                        if selected_item.get("assigned_serial_no"):
                            st.warning(f"This line already has assigned serial: {selected_item.get('assigned_serial_no')}. Assigning another serial will release the old booking.")

                        if st.button("Assign selected equipment", disabled=not can_assign):
                            if selected_item.get("assigned_serial_no"):
                                unassign_item(int(item_id), int(er_id))
                            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                            execute_many([
                                ("""
                                    UPDATE er_request_items
                                    SET assigned_serial_no=?, assigned_equipment_id=?, assigned_unit_fa=?, assigned_pau=?, assigned_au=?, assignment_status='Assigned', comment=?
                                    WHERE id=?
                                """, (serial, chosen["equipment_id"], chosen["unit_fa"], chosen["pau"], chosen["au"], tlm_comment, int(item_id))),
                                ("""
                                    INSERT INTO bookings(er_request_id, item_id, serial_no, equipment_id, unit_fa, pau, au, booking_status, created_at)
                                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """, (er_id, int(item_id), serial, chosen["equipment_id"], chosen["unit_fa"], chosen["pau"], chosen["au"], "Assigned", now)),
                            ])
                            log_action("Assigned equipment", er_id, f"Item {item_id}: serial {serial}, PAU {chosen['pau']}, AU {chosen['au']}")
                            st.success(f"Assigned {serial}")

        st.subheader("Association check")
        split_assoc = split_associations_for_er(int(er_id))
        if split_assoc.empty:
            st.success("No split associations: every assigned tool has its association partners assigned to this ER (or has no association).")
        else:
            n_groups = split_assoc["assoc_id"].nunique()
            st.warning(
                f"{n_groups} association(s) are only partially assigned to this ER. "
                "The partners below are linked in RITE but NOT assigned here — assign them too, "
                "or break the association in RITE before load-out."
            )
            st.dataframe(split_assoc, use_container_width=True, hide_index=True)
            export_xlsx_button(split_assoc, "split_associations.xlsx")

        st.subheader("TLM completion")
        current_items = tlm_assignable_items(int(er_id))
        if current_items.empty:
            st.warning("No requested equipment lines yet. Field Engineer should add them in Request Equipment.")
        else:
            rite_required = current_items[current_items["item_source"].fillna("RITE") == "RITE"]
            unassigned = rite_required[rite_required["assigned_serial_no"].fillna("").astype(str).str.strip() == ""]
            if not unassigned.empty:
                st.info(f"RITE items still unassigned: {len(unassigned)}. Assign all serial numbers before marking equipment as assigned.")
            if st.button("Equipment assigned", disabled=not unassigned.empty):
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                execute_many([
                    ("UPDATE er_requests SET status='In Preparation', updated_at=? WHERE id=?", (now, int(er_id))),
                    ("UPDATE bookings SET booking_status='In Preparation' WHERE er_request_id=? AND booking_status='Assigned'", (int(er_id),)),
                    ("UPDATE er_request_items SET assignment_status='In Preparation' WHERE er_request_id=? AND assignment_status='Assigned'", (int(er_id),)),
                ])
                log_action("Equipment assigned by TLM", er_id, "ER Request moved to In Preparation")
                st.success("Equipment assigned. ER Request moved to In Preparation.")

elif menu == "History":
    st.header("Change History")
    df = query_df("""
        SELECT h.created_at, h.user_name, h.action, r.er_number, r.job_name, h.details
        FROM change_history h
        LEFT JOIN er_requests r ON r.id = h.er_request_id
        ORDER BY h.id DESC
        LIMIT 500
    """)
    st.dataframe(df, use_container_width=True, hide_index=True)
    export_xlsx_button(df, "table_export.xlsx")

elif menu == "Maintenance":
    st.header("Maintenance / cleanup")
    st.warning("Эти действия удаляют данные из локальной SQLite базы. Перед очисткой закройте второй открытый браузер/терминал с этим приложением.")
    st.code(str(DB_PATH))

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Очистить только тестовые ER")
        st.write("Удаляет ER Requests, строки заявок, bookings и history. RITE Equipment Registry останется.")
        confirm = st.checkbox("I understand: delete ER test data")
        if st.button("Clear ER requests / bookings / history", disabled=not confirm):
            conn = get_conn()
            cur = conn.cursor()
            cur.execute("DELETE FROM bookings")
            cur.execute("DELETE FROM er_request_items")
            cur.execute("DELETE FROM er_requests")
            cur.execute("DELETE FROM change_history")
            conn.commit()
            conn.close()
            st.cache_data.clear()
            st.success("ER test data cleared. Refresh the browser page.")
    st.divider()
    st.subheader("Repair stale active bookings")
    st.write("Исправляет ситуацию, когда Equipment Registry показывает Allocation, но в Request Items этот serial уже не назначен. Данные ER и RITE не удаляются.")
    stale_all = orphan_active_bookings()
    if stale_all.empty:
        st.success("No stale/orphan active bookings found.")
    else:
        st.warning(f"Found {len(stale_all)} stale/orphan active booking(s).")
        st.dataframe(stale_all, use_container_width=True, hide_index=True)
        repair_confirm = st.checkbox("I confirm: release stale/orphan active bookings only", key="confirm_repair_orphans")
        if st.button("Repair stale bookings", disabled=not repair_confirm):
            released = release_orphan_active_bookings()
            st.success(f"Released {released} stale booking(s). Refresh the page.")

    with c2:
        st.subheader("Полный сброс базы")
        st.write("Удаляет всё: RITE imports, equipment, ER, bookings, history.")
        confirm_all = st.checkbox("I understand: full database reset")
        if st.button("Full reset database", disabled=not confirm_all):
            conn = get_conn()
            cur = conn.cursor()
            for table in ["bookings", "er_request_items", "er_requests", "equipment", "rite_imports", "change_history"]:
                cur.execute(f"DELETE FROM {table}")
            conn.commit()
            conn.close()
            st.cache_data.clear()
            st.success("Database content deleted. Re-import RITE file and refresh the browser page.")
