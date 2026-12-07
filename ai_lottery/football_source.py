"""竞彩足球数据源：从中国体彩官方接口获取当前在售比赛。"""

import json
import ssl
import time
import urllib.request
from datetime import datetime
from pathlib import Path

import certifi

API_URL = (
    "https://webapi.sporttery.cn/gateway/jc/football/getMatchCalculatorV1.qry"
    "?poolCode=hhad,had&channel=c"
)
CACHE_FILE = Path(__file__).resolve().parent / "data" / "football_cache.json"
CACHE_TTL = 300
_MEMORY = {"data": None, "ts": 0.0}

STATUS_TEXT = {
    "Selling": "在售",
    "Ended": "已结束",
    "Cancelled": "已取消",
    "Paused": "暂停",
}


def _odd(value):
    value = str(value).strip() if value is not None else ""
    return value if value and value not in {"0", "0.0"} else "—"


def _rank(value):
    return (value or "").strip("[]")


def _fetch_groups():
    request = urllib.request.Request(
        API_URL,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            ),
            "Referer": "https://www.sporttery.cn/",
            "Origin": "https://www.sporttery.cn",
        },
    )
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, timeout=12, context=context) as response:
        payload = json.loads(response.read().decode("utf-8"))

    if not payload.get("success"):
        raise ValueError(payload.get("errorMessage") or "竞彩足球接口返回异常")

    groups = [
        _normalize_group(group)
        for group in (payload.get("value") or {}).get("matchInfoList") or []
    ]
    groups = [group for group in groups if group["matches"]]
    groups.sort(key=lambda group: group["date"])
    return groups


def _normalize_group(group):
    matches = []
    for item in group.get("subMatchList") or []:
        had = item.get("had") or {}
        hhad = item.get("hhad") or {}
        status = item.get("matchStatus") or ""
        had_odds = {
            "h": _odd(had.get("h")),
            "d": _odd(had.get("d")),
            "a": _odd(had.get("a")),
        }
        hhad_odds = {
            "line": (hhad.get("goalLine") or "").strip(),
            "h": _odd(hhad.get("h")),
            "d": _odd(hhad.get("d")),
            "a": _odd(hhad.get("a")),
        }
        matches.append(
            {
                "num": item.get("matchNumStr") or "",
                "league": item.get("leagueAbbName") or "",
                "home": item.get("homeTeamAbbName") or "",
                "away": item.get("awayTeamAbbName") or "",
                "home_rank": _rank(item.get("homeRank")),
                "away_rank": _rank(item.get("awayRank")),
                "date": item.get("matchDate") or "",
                "time": (item.get("matchTime") or "")[:5],
                "status": status,
                "status_text": STATUS_TEXT.get(status, status or "—"),
                "selling": status == "Selling" and item.get("sellStatus") == 1,
                "had": had_odds,
                "hhad": hhad_odds,
                "had_available": any(value != "—" for value in had_odds.values()),
                "hhad_available": any(value != "—" for value in hhad_odds.values()),
            }
        )

    matches.sort(key=lambda item: (item["date"], item["time"], item["num"]))
    return {
        "date": group.get("businessDate") or "",
        "weekday": group.get("weekday") or "",
        "matches": matches,
    }


def _build_view(groups):
    all_matches = [match for group in groups for match in group["matches"]]
    selling = [match for match in all_matches if match["selling"]]
    kickoffs = sorted(
        f"{match['date']} {match['time']}" for match in selling if match["date"]
    )
    earliest = "—"
    if kickoffs:
        date_part, time_part = kickoffs[0].split(" ")
        earliest = f"{date_part[5:]} {time_part}"

    return {
        "groups": groups,
        "total": len(all_matches),
        "selling": len(selling),
        "leagues": len({match["league"] for match in all_matches}),
        "days": len(groups),
        "earliest": earliest,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "stale": False,
    }


def _save_cache(view):
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = CACHE_FILE.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(view, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(CACHE_FILE)


def _load_cache():
    if not CACHE_FILE.exists():
        return None
    try:
        return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def get_current_matches(force=False):
    now = time.time()
    if not force and _MEMORY["data"] and now - _MEMORY["ts"] < CACHE_TTL:
        return _MEMORY["data"]

    try:
        view = _build_view(_fetch_groups())
        _MEMORY["data"] = view
        _MEMORY["ts"] = now
        try:
            _save_cache(view)
        except OSError:
            pass
        return view
    except Exception as exc:
        cached = _MEMORY["data"] or _load_cache()
        if cached:
            stale = dict(cached)
            stale["stale"] = True
            stale["error"] = str(exc)
            return stale
        raise
