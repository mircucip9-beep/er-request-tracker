from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd

from db import get_conn, init_db

BASE_DIR = Path(__file__).resolve().parents[1]
IMPORT_DIR = BASE_DIR / "data" / "rite_imports"
IMPORT_DIR.mkdir(parents=True, exist_ok=True)

COLUMN_ALIASES = {
    "equipment_id": ["Equipment ID", "Equipment Id", "EquipmentID", "Equipment"],
    "equip_code": ["Equip Code", "Equipment Code", "EquipCode", "Code", "File Code"],
    "serial_no": ["Serial No", "Serial Number", "Serial", "SN", "S/N"],
    "description": ["Description", "Desc", "Equipment Description", "Tool Description"],
    "located": ["Located", "Location", "Current Location", "Located At"],
    "pau": ["PAU", "P.A.U", "Physical Accounting Unit", "Physical AU", "Physical Acct Unit", "Physical AccountingUnit", "Physical Acc Unit", "Physical Acctg Unit"],
    "au": ["AU", "A.U", "Accounting Unit", "Acct Unit", "AccountingUnit", "Acc Unit", "Acctg Unit"],
    "mvt": ["Mvt", "Movement", "Movement Status", "Move Status"],
    "tec": ["Tec", "Tech", "Tech Status", "Technical Status"],
    "life": ["Life", "Life %", "Life%", "Remaining Life", "Remaining Life %"],
    "cert": ["Cert", "Certification", "Certification Status"],
    "rep": ["Rep", "Repair", "Repair Status"],
    "serv": ["Serv", "Service", "Service Status"],
    "mod": ["Mod", "Modification", "Modification Status"],
    "unit_fa": ["Unit FA", "Fixed Asset ID", "FA", "Asset ID", "Asset Number"],
    "assoc_id": ["Equipment Association Id", "Equipment Association ID", "Equipment Association", "Association Id", "Association ID", "Assoc Id", "Assoc ID", "Equipment Assoc Id", "Equip Association Id"],
    "rite_status_type": ["Status Type Description", "Status", "Status Description"],
}

REQUIRED_KEYS = ["equipment_id", "equip_code", "serial_no", "description", "mvt", "tec", "life", "cert", "rep", "serv", "mod"]


def normalize_col_name(name: str) -> str:
    return " ".join(str(name).strip().lower().replace("\n", " ").split())


def resolve_columns(df: pd.DataFrame) -> tuple[dict[str, str], list[str]]:
    normalized = {normalize_col_name(c): c for c in df.columns}
    mapping: dict[str, str] = {}
    missing: list[str] = []

    for key, aliases in COLUMN_ALIASES.items():
        found = None
        for alias in aliases:
            candidate = normalize_col_name(alias)
            if candidate in normalized:
                found = normalized[candidate]
                break

        if not found and key == "pau":
            for norm, original in normalized.items():
                if norm == "pau" or ("physical" in norm and "accounting" in norm and "unit" in norm):
                    found = original
                    break
        if not found and key == "au":
            for norm, original in normalized.items():
                if norm == "au" or ("accounting" in norm and "unit" in norm and "physical" not in norm):
                    found = original
                    break

        if found:
            mapping[key] = found
        elif key in REQUIRED_KEYS:
            missing.append(key)
    return mapping, missing


def clean_value(value):
    if pd.isna(value):
        return ""
    return str(value).strip()


def parse_life(value) -> float | None:
    if pd.isna(value):
        return None
    text = str(value).strip().replace("%", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        return None


def calculate_readiness(row: dict) -> tuple[str, str]:
    mvt = str(row.get("mvt", "")).strip().upper()
    tec = str(row.get("tec", "")).strip().upper()
    cert = str(row.get("cert", "")).strip().upper()
    rep = str(row.get("rep", "")).strip().upper()
    serv = str(row.get("serv", "")).strip().upper()
    mod = str(row.get("mod", "")).strip().upper()
    life = row.get("life")
    reasons = []

    if mvt == "S":
        return "BLOCKED", "Tool is on rig / field location"
    if mvt == "I":
        return "BLOCKED", "Tool is in transit"
    if mvt and mvt != "L":
        reasons.append(f"Movement status is {mvt}")

    if tec and tec != "O":
        reasons.append(f"Technical status is {tec}")

    for label, value in [("Repair", rep), ("Certification", cert), ("Service", serv), ("Modification", mod)]:
        if value and value != "O":
            return "BLOCKED", f"{label} status is {value}"

    if life is None:
        return "UNKNOWN", "Life value is missing or unreadable"
    if life <= 0:
        return "BLOCKED", "Life is 0% or overdue"
    if life <= 20:
        return "WARNING", f"Low remaining life: {life:g}%"
    if reasons:
        return "WARNING", "; ".join(reasons)
    return "READY", "On base and operational"


def import_rite_file(uploaded_file) -> dict:
    init_db()
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    safe_name = f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{uploaded_file.name}"
    saved_path = IMPORT_DIR / safe_name

    with open(saved_path, "wb") as f:
        shutil.copyfileobj(uploaded_file, f)

    df = pd.read_excel(saved_path, engine="openpyxl")
    df.columns = [str(c).strip() for c in df.columns]
    mapping, missing = resolve_columns(df)
    if missing:
        return {"success": False, "message": "Missing required columns", "missing": missing, "columns": list(df.columns)}

    conn = get_conn()
    cur = conn.cursor()
    cur.execute("INSERT INTO rite_imports(file_name, saved_path, uploaded_at, row_count) VALUES (?, ?, ?, ?)", (uploaded_file.name, str(saved_path), now, len(df)))
    import_id = cur.lastrowid

    upserted = 0
    for _, src in df.iterrows():
        located = clean_value(src.get(mapping.get("located"))) if mapping.get("located") else ""
        row = {
            "equipment_id": clean_value(src.get(mapping.get("equipment_id"))),
            "equip_code": clean_value(src.get(mapping.get("equip_code"))),
            "serial_no": clean_value(src.get(mapping.get("serial_no"))),
            "description": clean_value(src.get(mapping.get("description"))),
            "located": located,
            "pau": clean_value(src.get(mapping.get("pau"))) if mapping.get("pau") else located,
            "au": clean_value(src.get(mapping.get("au"))) if mapping.get("au") else "",
            "mvt": clean_value(src.get(mapping.get("mvt"))).upper(),
            "tec": clean_value(src.get(mapping.get("tec"))).upper(),
            "life": parse_life(src.get(mapping.get("life"))),
            "cert": clean_value(src.get(mapping.get("cert"))).upper(),
            "rep": clean_value(src.get(mapping.get("rep"))).upper(),
            "serv": clean_value(src.get(mapping.get("serv"))).upper(),
            "mod": clean_value(src.get(mapping.get("mod"))).upper(),
            "unit_fa": clean_value(src.get(mapping.get("unit_fa"))) if mapping.get("unit_fa") else "",
            "assoc_id": clean_value(src.get(mapping.get("assoc_id"))) if mapping.get("assoc_id") else "",
            "rite_status_type": clean_value(src.get(mapping.get("rite_status_type"))) if mapping.get("rite_status_type") else "",
        }
        if not row["serial_no"] and not row["equipment_id"]:
            continue
        readiness_status, readiness_reason = calculate_readiness(row)
        cur.execute("""
        INSERT INTO equipment(
            import_id, equipment_id, equip_code, serial_no, description, located, pau, au,
            mvt, tec, life, cert, rep, serv, mod, unit_fa, assoc_id, rite_status_type,
            readiness_status, readiness_reason, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(serial_no, equipment_id) DO UPDATE SET
            import_id=excluded.import_id,
            equip_code=excluded.equip_code,
            description=excluded.description,
            located=excluded.located,
            pau=excluded.pau,
            au=excluded.au,
            mvt=excluded.mvt,
            tec=excluded.tec,
            life=excluded.life,
            cert=excluded.cert,
            rep=excluded.rep,
            serv=excluded.serv,
            mod=excluded.mod,
            unit_fa=excluded.unit_fa,
            assoc_id=excluded.assoc_id,
            rite_status_type=excluded.rite_status_type,
            readiness_status=excluded.readiness_status,
            readiness_reason=excluded.readiness_reason,
            updated_at=excluded.updated_at
        """, (
            import_id, row["equipment_id"], row["equip_code"], row["serial_no"], row["description"], row["located"], row["pau"], row["au"],
            row["mvt"], row["tec"], row["life"], row["cert"], row["rep"], row["serv"], row["mod"], row["unit_fa"], row["assoc_id"], row["rite_status_type"],
            readiness_status, readiness_reason, now,
        ))
        upserted += 1

    conn.commit()
    conn.close()
    return {"success": True, "import_id": import_id, "rows_in_file": len(df), "rows_imported": upserted, "mapping": mapping, "saved_path": str(saved_path)}
