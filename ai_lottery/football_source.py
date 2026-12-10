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
    "?poolCode=hhad,had,hafu,ttg,crs&channel=c"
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

HAFU_MARKETS = [
    ("hh", "胜胜"), ("hd", "胜平"), ("ha", "胜负"),
    ("dh", "平胜"), ("dd", "平平"), ("da", "平负"),
    ("ah", "负胜"), ("ad", "负平"), ("aa", "负负"),
]
TTG_MARKETS = [(f"s{goals}", str(goals)) for goals in range(7)] + [("s7", "7+")]
CRS_WIN = [
    ("s01s00", "1:0"), ("s02s00", "2:0"), ("s02s01", "2:1"),
    ("s03s00", "3:0"), ("s03s01", "3:1"), ("s03s02", "3:2"),
    ("s04s00", "4:0"), ("s04s01", "4:1"), ("s04s02", "4:2"),
    ("s05s00", "5:0"), ("s05s01", "5:1"), ("s05s02", "5:2"),
    ("s1sh", "胜其他"),
]
CRS_DRAW = [
    ("s00s00", "0:0"), ("s01s01", "1:1"), ("s02s02", "2:2"),
    ("s03s03", "3:3"), ("s1sd", "平其他"),
]
CRS_LOSS = [
    ("s00s01", "0:1"), ("s00s02", "0:2"), ("s01s02", "1:2"),
    ("s00s03", "0:3"), ("s01s03", "1:3"), ("s02s03", "2:3"),
    ("s00s04", "0:4"), ("s01s04", "1:4"), ("s02s04", "2:4"),
    ("s00s05", "0:5"), ("s01s05", "1:5"), ("s02s05", "2:5"),
    ("s1sa", "负其他"),
]


def _odd(value):
    value = str(value).strip() if value is not None else ""
    return value if value and value not in {"0", "0.0"} else "—"


def _rank(value):
    return (value or "").strip("[]")


def _market_odds(raw, mapping):
    return [{"label": label, "value": _odd(raw.get(key))} for key, label in mapping]


def _available(items):
    return any(item["value"] != "—" for item in items)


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
        hafu = item.get("hafu") or {}
        ttg = item.get("ttg") or {}
        crs = item.get("crs") or {}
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
        hafu_odds = _market_odds(hafu, HAFU_MARKETS)
        ttg_odds = _market_odds(ttg, TTG_MARKETS)
        crs_odds = {
            "win": _market_odds(crs, CRS_WIN),
            "draw": _market_odds(crs, CRS_DRAW),
            "loss": _market_odds(crs, CRS_LOSS),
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
                "hafu": hafu_odds,
                "ttg": ttg_odds,
                "crs": crs_odds,
                "had_available": any(value != "—" for value in had_odds.values()),
                "hhad_available": any(value != "—" for value in hhad_odds.values()),
                "hafu_available": _available(hafu_odds),
                "ttg_available": _available(ttg_odds),
                "crs_available": any(
                    _available(crs_odds[key]) for key in ("win", "draw", "loss")
                ),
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
        "version": 2,
        "groups": groups,
        "total": len(all_matches),
        "selling": len(selling),
        "leagues": len({match["league"] for match in all_matches}),
        "days": len(groups),
        "earliest": earliest,
        "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "stale": False,
    }


def _filter_today(view):
    today = datetime.now().strftime("%Y-%m-%d")
    groups = [group for group in view.get("groups") or [] if group.get("date") == today]
    all_matches = [match for group in groups for match in group["matches"]]
    selling = [match for match in all_matches if match["selling"]]
    kickoffs = sorted(
        f"{match['date']} {match['time']}" for match in selling if match["date"]
    )
    earliest = "—"
    if kickoffs:
        date_part, time_part = kickoffs[0].split(" ")
        earliest = f"{date_part[5:]} {time_part}"

    filtered = dict(view)
    filtered.update({
        "groups": groups,
        "total": len(all_matches),
        "selling": len(selling),
        "leagues": len({match["league"] for match in all_matches}),
        "days": len(groups),
        "earliest": earliest,
        "today": today,
    })
    return filtered


def _save_cache(view):
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = CACHE_FILE.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(view, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp_path.replace(CACHE_FILE)


def _load_cache():
    if not CACHE_FILE.exists():
        return None
    try:
        view = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        # 旧版本缓存缺少全部玩法字段，不能用于新页面
        return view if view.get("version") == 2 else None
    except Exception:
        return None


def get_current_matches(force=False):
    now = time.time()
    if not force and _MEMORY["data"] and now - _MEMORY["ts"] < CACHE_TTL:
        return _filter_today(_MEMORY["data"])

    try:
        view = _build_view(_fetch_groups())
        _MEMORY["data"] = view
        _MEMORY["ts"] = now
        try:
            _save_cache(view)
        except OSError:
            pass
        return _filter_today(view)
    except Exception as exc:
        cached = _MEMORY["data"] or _load_cache()
        if cached:
            stale = dict(cached)
            stale["stale"] = True
            stale["error"] = str(exc)
            return _filter_today(stale)
        raise
