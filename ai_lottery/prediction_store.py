"""AI 预测历史：SQLite 存储每日预测，并在查询时计算命中情况。"""

import json
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

from football_history import find_result

DB_FILE = Path(__file__).resolve().parent / "data" / "predictions.db"
_LOCK = threading.Lock()

CRS_SCORES = {
    "1:0", "2:0", "2:1", "3:0", "3:1", "3:2", "4:0", "4:1", "4:2",
    "5:0", "5:1", "5:2",
    "0:0", "1:1", "2:2", "3:3",
    "0:1", "0:2", "1:2", "0:3", "1:3", "2:3", "0:4", "1:4", "2:4",
    "0:5", "1:5", "2:5",
}


def _upset_stars(prob):
    if prob >= 35:
        return 5
    if prob >= 30:
        return 4
    if prob >= 25:
        return 3
    if prob >= 20:
        return 2
    return 1


def _connect():
    DB_FILE.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_FILE, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn


def _init(conn):
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_predictions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            prediction_date TEXT NOT NULL,
            created_at TEXT NOT NULL,
            match_num TEXT NOT NULL,
            match_date TEXT NOT NULL,
            league TEXT,
            home TEXT,
            away TEXT,
            hhad_line TEXT,
            had_json TEXT,
            hhad_json TEXT,
            hafu_json TEXT,
            ttg_json TEXT,
            crs_json TEXT,
            summary TEXT,
            model TEXT,
            upset_json TEXT,
            UNIQUE(prediction_date, match_num, match_date)
        )
        """
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(ai_predictions)")}
    if "upset_json" not in columns:
        conn.execute("ALTER TABLE ai_predictions ADD COLUMN upset_json TEXT")


def save_prediction(match, result):
    now = datetime.now()
    payload = (
        now.strftime("%Y-%m-%d"),
        now.strftime("%Y-%m-%d %H:%M:%S"),
        match.get("num", ""),
        match.get("date", ""),
        match.get("league", ""),
        match.get("home", ""),
        match.get("away", ""),
        (match.get("hhad") or {}).get("line", ""),
        json.dumps(result.get("had") or {}, ensure_ascii=False),
        json.dumps(result.get("hhad") or {}, ensure_ascii=False),
        json.dumps(result.get("hafu") or [], ensure_ascii=False),
        json.dumps(result.get("ttg") or [], ensure_ascii=False),
        json.dumps(result.get("crs") or [], ensure_ascii=False),
        json.dumps(result.get("upset") or None, ensure_ascii=False) if result.get("upset") else None,
        result.get("summary", ""),
        result.get("model", ""),
    )
    with _LOCK:
        with _connect() as conn:
            _init(conn)
            conn.execute(
                """
                INSERT INTO ai_predictions (
                    prediction_date, created_at, match_num, match_date, league,
                    home, away, hhad_line, had_json, hhad_json, hafu_json,
                    ttg_json, crs_json, upset_json, summary, model
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(prediction_date, match_num, match_date) DO UPDATE SET
                    created_at = excluded.created_at,
                    league = excluded.league,
                    home = excluded.home,
                    away = excluded.away,
                    hhad_line = excluded.hhad_line,
                    had_json = excluded.had_json,
                    hhad_json = excluded.hhad_json,
                    hafu_json = excluded.hafu_json,
                    ttg_json = excluded.ttg_json,
                    crs_json = excluded.crs_json,
                    upset_json = excluded.upset_json,
                    summary = excluded.summary,
                    model = excluded.model
                """,
                payload,
            )


def _load_json(value, fallback):
    if not value:
        return fallback
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, type(fallback)) else fallback
    except (TypeError, ValueError):
        return fallback


def _outcome(gf, ga):
    return "胜" if gf > ga else "平" if gf == ga else "负"


def _top_label(values):
    if not values:
        return None
    return max(values, key=lambda key: values[key])


def _prob_text(values):
    return " / ".join(f"{label} {prob}%" for label, prob in values.items())


def _list_text(items):
    return " / ".join(f"{item['label']} {item['prob']}%" for item in items)


def _crs_label(gf, ga):
    exact = f"{gf}:{ga}"
    if exact in CRS_SCORES:
        return exact
    return "胜其他" if gf > ga else "平其他" if gf == ga else "负其他"


def _market(name, predicted, actual, hit, top=None, options=None):
    return {
        "name": name,
        "predicted": predicted,
        "actual": actual or "—",
        "hit": hit,
        "top": top,
        "options": options or [],
    }


def evaluate(row):
    had = _load_json(row["had_json"], {})
    hhad = _load_json(row["hhad_json"], {})
    hafu = _load_json(row["hafu_json"], [])
    ttg = _load_json(row["ttg_json"], [])
    crs = _load_json(row["crs_json"], [])

    try:
        result = find_result(row["home"], row["away"], row["match_date"], row["league"])
    except Exception:
        result = None
    actual_score = None
    actual_half = None
    gf = ga = ht_home = ht_away = None
    if result:
        gf = result["home_score"]
        ga = result["away_score"]
        ht_home = result.get("ht_home")
        ht_away = result.get("ht_away")
        actual_score = f"{gf}-{ga}"
        if ht_home is not None and ht_away is not None:
            actual_half = f"{ht_home}-{ht_away}"

    markets = []

    if had and sum(had.values()) > 0:
        top = _top_label(had)
        actual = _outcome(gf, ga) if result else None
        markets.append(_market(
            "胜平负", _prob_text(had), actual, (top == actual) if actual else None, top,
            [{"label": label, "prob": had[label]} for label in ("胜", "平", "负") if label in had],
        ))
    else:
        markets.append(_market("胜平负", "未开售", "—", None))

    line_text = str(row["hhad_line"] or "0").replace("+", "")
    try:
        line = int(line_text)
    except ValueError:
        line = 0
    if hhad and sum(hhad.values()) > 0:
        top = _top_label(hhad)
        actual = _outcome(gf + line, ga) if result else None
        markets.append(_market(
            f"让球({line_text})", _prob_text(hhad), actual, (top == actual) if actual else None, top,
            [{"label": label, "prob": hhad[label]} for label in ("胜", "平", "负") if label in hhad],
        ))
    else:
        markets.append(_market("让球胜平负", "未开售", "—", None))

    if hafu:
        predicted = _list_text(hafu)
        labels = [item["label"] for item in hafu]
        actual = None
        if result and ht_home is not None and ht_away is not None:
            actual = _outcome(ht_home, ht_away) + _outcome(gf, ga)
        markets.append(_market("半全场", predicted, actual, (actual in labels) if actual else None, options=hafu))
    else:
        markets.append(_market("半全场", "无预测", "—", None))

    if ttg:
        predicted = _list_text(ttg)
        labels = [item["label"] for item in ttg]
        actual = None
        if result:
            total = gf + ga
            actual = str(total) if total < 7 else "7+"
        markets.append(_market("总进球", predicted, actual, (actual in labels) if actual else None, options=ttg))
    else:
        markets.append(_market("总进球", "无预测", "—", None))

    if crs:
        predicted = _list_text(crs)
        labels = [item["label"] for item in crs]
        actual = _crs_label(gf, ga) if result else None
        markets.append(_market("比分", predicted, actual, (actual in labels) if actual else None, options=crs))
    else:
        markets.append(_market("比分", "无预测", "—", None))

    upset = _load_json(row["upset_json"], {})
    if isinstance(upset, dict) and upset.get("label"):
        upset["stars"] = int(upset.get("stars") or _upset_stars(upset.get("prob") or 0))
        actual_upset = None
        if result:
            if upset.get("market") == "让球胜平负":
                actual_upset = _outcome(gf + line, ga)
            else:
                actual_upset = _outcome(gf, ga)
        upset["actual"] = actual_upset
        upset["hit"] = (upset.get("label") == actual_upset) if actual_upset else None
    else:
        upset = None

    evaluated_count = sum(1 for item in markets if item["hit"] is not None)
    hit_count = sum(1 for item in markets if item["hit"] is True)
    return {
        "match_num": row["match_num"],
        "prediction_date": row["prediction_date"],
        "created_at": row["created_at"],
        "match_date": row["match_date"],
        "league": row["league"],
        "home": row["home"],
        "away": row["away"],
        "summary": row["summary"],
        "model": row["model"],
        "actual_score": actual_score,
        "actual_half": actual_half,
        "status": "已结束" if result else "待开奖",
        "markets": markets,
        "upset": upset,
        "hit_count": hit_count,
        "evaluated_count": evaluated_count,
    }


def list_history(date):
    with _connect() as conn:
        _init(conn)
        rows = conn.execute(
            "SELECT * FROM ai_predictions WHERE prediction_date = ? ORDER BY match_date, match_num",
            (date,),
        ).fetchall()
    return [evaluate(row) for row in rows]


def clear_history():
    with _LOCK:
        with _connect() as conn:
            _init(conn)
            count = conn.execute("SELECT COUNT(*) FROM ai_predictions").fetchone()[0]
            conn.execute("DELETE FROM ai_predictions")
            try:
                conn.execute("DELETE FROM sqlite_sequence WHERE name = 'ai_predictions'")
            except sqlite3.OperationalError:
                pass
            return count
