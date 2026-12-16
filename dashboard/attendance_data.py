"""Читання журналу присутності з Google Sheets у зручну "довгу" таблицю (pandas).

Окремий модуль без Streamlit і без Telegram, щоб його можна було
використовувати і в дашборді, і (за потреби) в боті.
"""
import datetime
import json
import os
import re

import gspread
import pandas as pd
from oauth2client.service_account import ServiceAccountCredentials

DATE_RE = re.compile(r"^\d{1,2}\.\d{1,2}$")


def get_gspread_client():
    scope = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/drive",
    ]
    creds_json = os.environ.get("GOOGLE_CREDENTIALS_JSON")
    if not creds_json:
        raise RuntimeError("GOOGLE_CREDENTIALS_JSON is not set")
    creds = ServiceAccountCredentials.from_json_keyfile_dict(json.loads(creds_json), scope)
    return gspread.authorize(creds)


def parse_sheet_name(title: str) -> dict:
    """'Python/СБ/12:30/Роман' -> {subject, day, time, teacher}."""
    parts = [p.strip() for p in title.split("/")]
    if len(parts) >= 4:
        return {"subject": parts[0], "day": parts[1], "time": parts[2], "teacher": parts[3]}
    return {"subject": title, "day": "", "time": "", "teacher": ""}


def parse_date(label: str, academic_year_start: int) -> datetime.date:
    """У журналі дати без року ('20.09'). Вересень-грудень = рік початку, решта = наступний."""
    day, month = (int(x) for x in label.split("."))
    year = academic_year_start if month >= 8 else academic_year_start + 1
    return datetime.date(year, month, day)


def _is_true(cell) -> bool:
    return str(cell).strip().upper() == "TRUE"


def build_dataframe(tabs: dict, academic_year_start: int) -> pd.DataFrame:
    """tabs: {назва вкладки: список рядків (get_all_values)}.

    Повертає рядок на кожну пару (учень, заняття):
    group, subject, day, time, teacher, student, date, attended, hw
    (hw = None, якщо поруч з датою немає колонки 'дз').
    Заняття, на яких ще ніхто не відмічений (майбутні), відкидаються.
    """
    records = []
    for title, values in tabs.items():
        if not values or len(values) < 2:
            continue

        meta = parse_sheet_name(title)
        headers = [str(h).strip() for h in values[0]]
        rows = [r for r in values[1:] if len(r) > 1 and str(r[1]).strip()]
        if not rows:
            continue

        group = " ".join(x for x in (meta["subject"], meta["day"], meta["time"]) if x)

        for idx, h in enumerate(headers):
            if not DATE_RE.match(h):
                continue
            hw_idx = idx + 1 if idx + 1 < len(headers) and headers[idx + 1].lower() == "дз" else None
            att = [_is_true(r[idx]) if len(r) > idx else False for r in rows]
            hw = [(_is_true(r[hw_idx]) if len(r) > hw_idx else False) if hw_idx else None for r in rows]

            held = any(att) or any(x for x in hw if x is not None)
            if not held:
                continue

            date = parse_date(h, academic_year_start)
            for r, a, w in zip(rows, att, hw):
                records.append({
                    "group": group,
                    "subject": meta["subject"],
                    "day": meta["day"],
                    "time": meta["time"],
                    "teacher": meta["teacher"],
                    "student": str(r[1]).strip(),
                    "date": pd.Timestamp(date),
                    "attended": a,
                    "hw": w,
                })

    df = pd.DataFrame(records)
    if not df.empty:
        df["hw"] = df["hw"].astype("boolean")
    return df


def load_attendance(sheet_name: str, academic_year_start: int) -> pd.DataFrame:
    spreadsheet = get_gspread_client().open(sheet_name)
    tabs = {ws.title: ws.get_all_values() for ws in spreadsheet.worksheets()}
    return build_dataframe(tabs, academic_year_start)
