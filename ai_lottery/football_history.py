"""竞彩足球历史数据：国内联赛排名、近期战绩与欧冠历史交锋。"""

import csv
import io
import re
import ssl
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import certifi

BASE_DIR = Path(__file__).resolve().parent
CSV_DIR = BASE_DIR / "data" / "football_csv"
CL_DIR = BASE_DIR / "data" / "football_cl"
CSV_URL = "https://www.football-data.co.uk/mmz4281/{season}/{league}.csv"
CL_URL = "https://raw.githubusercontent.com/openfootball/champions-league/master/{season}/cl.txt"
CSV_TTL = 12 * 3600
CL_TTL = 24 * 3600
HISTORY_TTL = 600

LEAGUE_LABELS = {
    "E0": "英超", "SP1": "西甲", "I1": "意甲", "D1": "德甲", "F1": "法甲",
    "N1": "荷甲", "P1": "葡超", "B1": "比甲", "T1": "土超", "G1": "希腊超",
    "SC0": "苏超", "AUT": "奥甲", "NOR": "挪超", "CZ1": "捷甲",
}
EXTRA_FD_CODES = {"AUT": "奥甲", "NOR": "挪超"}
CZ_URL = "https://raw.githubusercontent.com/openfootball/europe/master/czech-republic/2026-27_cz1.txt"

# 队名映射：中文 -> 联赛代码、CSV 中的英文名、欧冠数据中的英文关键字
TEAMS = {
    # 英超
    "曼城": {"league": "E0", "csv": ["Man City"], "cl": ["Manchester City"]},
    "曼联": {"league": "E0", "csv": ["Man United"], "cl": ["Manchester United"]},
    "维拉": {"league": "E0", "csv": ["Aston Villa"], "cl": ["Aston Villa"]},
    "阿森纳": {"league": "E0", "csv": ["Arsenal"], "cl": ["Arsenal"]},
    "利物浦": {"league": "E0", "csv": ["Liverpool"], "cl": ["Liverpool"]},
    "热刺": {"league": "E0", "csv": ["Tottenham"], "cl": ["Tottenham"]},
    "切尔西": {"league": "E0", "csv": ["Chelsea"], "cl": ["Chelsea"]},
    "纽卡斯尔": {"league": "E0", "csv": ["Newcastle"], "cl": ["Newcastle"]},
    # 西甲
    "巴萨": {"league": "SP1", "csv": ["Barcelona"], "cl": ["FC Barcelona", "Barcelona"]},
    "皇马": {"league": "SP1", "csv": ["Real Madrid"], "cl": ["Real Madrid"]},
    "马竞": {"league": "SP1", "csv": ["Ath Madrid"], "cl": ["Atlético de Madrid", "Atletico Madrid"]},
    "比利亚雷": {"league": "SP1", "csv": ["Villarreal"], "cl": ["Villarreal"]},
    "塞维利亚": {"league": "SP1", "csv": ["Sevilla"], "cl": ["Sevilla"]},
    "皇家社会": {"league": "SP1", "csv": ["Sociedad"], "cl": ["Real Sociedad"]},
    "贝蒂斯": {"league": "SP1", "csv": ["Betis"], "cl": ["Real Betis", "Betis"]},
    # 意甲
    "罗马": {"league": "I1", "csv": ["Roma"], "cl": ["Roma"]},
    "那不勒斯": {"league": "I1", "csv": ["Napoli"], "cl": ["Napoli"]},
    "国际米兰": {"league": "I1", "csv": ["Inter"], "cl": ["Internazionale", "Inter"]},
    "AC米兰": {"league": "I1", "csv": ["Milan"], "cl": ["AC Milan"]},
    "尤文": {"league": "I1", "csv": ["Juventus"], "cl": ["Juventus"]},
    "亚特兰大": {"league": "I1", "csv": ["Atalanta"], "cl": ["Atalanta"]},
    "拉齐奥": {"league": "I1", "csv": ["Lazio"], "cl": ["Lazio"]},
    "科莫": {"league": "I1", "csv": ["Como"], "cl": ["Como"]},
    # 德甲
    "拜仁": {"league": "D1", "csv": ["Bayern Munich"], "cl": ["Bayern"]},
    "莱红牛": {"league": "D1", "csv": ["RB Leipzig"], "cl": ["Leipzig"]},
    "多特": {"league": "D1", "csv": ["Dortmund"], "cl": ["Dortmund"]},
    "多特蒙德": {"league": "D1", "csv": ["Dortmund"], "cl": ["Dortmund"]},
    "勒沃库森": {"league": "D1", "csv": ["Leverkusen"], "cl": ["Leverkusen"]},
    "法兰克福": {"league": "D1", "csv": ["Ein Frankfurt"], "cl": ["Eintracht Frankfurt"]},
    "斯图加特": {"league": "D1", "csv": ["Stuttgart"], "cl": ["Stuttgart"]},
    # 法甲
    "巴黎圣曼": {"league": "F1", "csv": ["Paris SG"], "cl": ["Paris Saint-Germain"]},
    "马赛": {"league": "F1", "csv": ["Marseille"], "cl": ["Marseille"]},
    "摩纳哥": {"league": "F1", "csv": ["Monaco"], "cl": ["Monaco"]},
    "里昂": {"league": "F1", "csv": ["Lyon"], "cl": ["Lyon"]},
    "里尔": {"league": "F1", "csv": ["Lille"], "cl": ["Lille"]},
    "朗斯": {"league": "F1", "csv": ["Lens"], "cl": ["Lens"]},
    # 荷甲
    "费耶诺德": {"league": "N1", "csv": ["Feyenoord"], "cl": ["Feyenoord"]},
    "阿贾克斯": {"league": "N1", "csv": ["Ajax"], "cl": ["Ajax"]},
    "埃因霍温": {"league": "N1", "csv": ["PSV Eindhoven"], "cl": ["PSV"]},
    # 葡超
    "里斯本": {"league": "P1", "csv": ["Sp Lisbon"], "cl": ["Sporting"]},
    "本菲卡": {"league": "P1", "csv": ["Benfica"], "cl": ["Benfica"]},
    "波尔图": {"league": "P1", "csv": ["Porto"], "cl": ["FC Porto"]},
    "布拉加": {"league": "P1", "csv": ["Sp Braga"], "cl": ["Braga"]},
    # 比甲
    "布鲁日": {"league": "B1", "csv": ["Club Brugge"], "cl": ["Club Brugge"]},
    "安德莱赫特": {"league": "B1", "csv": ["Anderlecht"], "cl": ["Anderlecht"]},
    # 土超
    "加拉塔萨": {"league": "T1", "csv": ["Galatasaray"], "cl": ["Galatasaray"]},
    "费内巴切": {"league": "T1", "csv": ["Fenerbahce"], "cl": ["Fenerbahçe", "Fenerbahce"]},
    "贝西克塔斯": {"league": "T1", "csv": ["Besiktas"], "cl": ["Beşiktaş", "Besiktas"]},
    # 希腊超
    "雅典AEK": {"league": "G1", "csv": ["AEK"], "cl": ["AEK"]},
    "奥林匹亚科斯": {"league": "G1", "csv": ["Olympiakos"], "cl": ["Olympiakos", "Olympiacos"]},
    "帕纳辛奈科斯": {"league": "G1", "csv": ["Panathinaikos"], "cl": ["Panathinaikos"]},
    # 苏超
    "凯尔特人": {"league": "SC0", "csv": ["Celtic"], "cl": ["Celtic"]},
    "流浪者": {"league": "SC0", "csv": ["Rangers"], "cl": ["Rangers"]},
    # 其他可获取联赛
    "维京": {"league": "NOR", "csv": ["Viking"], "cl": ["Viking"]},
    "博德闪耀": {"league": "NOR", "csv": ["Bodo/Glimt"], "cl": ["Bodø", "Bodo"]},
    "LASK林茨": {"league": "AUT", "csv": ["LASK"], "cl": ["LASK"]},
    "斯拉维亚": {"league": "CZ1", "csv": ["Slavia Praha"], "cl": ["Slavia"]},
    # 数据源未覆盖联赛（仅保留欧冠交锋关键字）
    "萨巴赫": {"league": None, "csv": [], "cl": ["Sabah"]},
}

CL_SEASON_COUNT = 5
CSV_NAME_TO_CN = {name: cn for cn, spec in TEAMS.items() for name in spec["csv"]}
_STANDINGS_CACHE = {}
_HISTORY_CACHE = {}
_CL_MEMORY = {}
_DOWNLOAD_LOCK = threading.Lock()


def current_season():
    today = datetime.now()
    start = today.year if today.month >= 7 else today.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def _ssl_context():
    return ssl.create_default_context(cafile=certifi.where())


def _download(url, path, ttl):
    path.parent.mkdir(parents=True, exist_ok=True)
    with _DOWNLOAD_LOCK:
        if path.exists() and time.time() - path.stat().st_mtime < ttl:
            return path.read_text(encoding="utf-8-sig", errors="replace")
        headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=20, context=_ssl_context()) as response:
                text = response.read().decode("utf-8-sig", errors="replace")
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
            return text
        except Exception:
            if path.exists():
                return path.read_text(encoding="utf-8-sig", errors="replace")
            raise


def _league_rows(league, season=None):
    if league in EXTRA_FD_CODES:
        return _extra_fd_rows(league)
    if league == "CZ1":
        return _cz_rows()
    season = season or current_season()
    url = CSV_URL.format(season=season, league=league)
    text = _download(url, CSV_DIR / season / f"{league}.csv", CSV_TTL)
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        if row.get("HomeTeam") and row.get("AwayTeam") and row.get("FTHG") and row.get("FTAG"):
            try:
                row["_date"] = datetime.strptime(row["Date"], "%d/%m/%Y").date()
            except ValueError:
                continue
            rows.append(row)
    return rows


def _extra_season(code):
    today = datetime.now()
    if code in {"NOR", "SWE", "FIN"}:
        return str(today.year)
    start = today.year if today.month >= 7 else today.year - 1
    return f"{start}/{start + 1}"


def _extra_fd_rows(code):
    url = f"https://www.football-data.co.uk/new/{code}.csv"
    text = _download(url, CSV_DIR / "extra" / f"{code}.csv", CSV_TTL)
    target = _extra_season(code)
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        if row.get("Season") != target or not row.get("HG") or not row.get("AG"):
            continue
        try:
            match_date = datetime.strptime(row["Date"], "%d/%m/%Y").date()
        except (ValueError, KeyError):
            continue
        rows.append({
            "HomeTeam": row["Home"],
            "AwayTeam": row["Away"],
            "FTHG": row["HG"],
            "FTAG": row["AG"],
            "_date": match_date,
        })
    return rows


_DATE_ANY = re.compile(r"^\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+([A-Z][a-z]{2})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$")
_CZ_MATCH_LINE = re.compile(
    r"^\s+\d{1,2}:\d{2}\s+(.+?)\s+(\d+)-(\d+)\s+(?:\([^)]*\)\s+)?(.+?)\s*$"
)


def _cz_rows():
    text = _download(CZ_URL, CSV_DIR / "extra" / "CZ1.txt", CL_TTL)
    rows = []
    current_date = None
    year = datetime.now().year
    last_month = None
    for line in text.splitlines():
        date_match = _DATE_ANY.match(line)
        if date_match:
            month, day, date_year = date_match.groups()
            if date_year:
                year = int(date_year)
            elif year and last_month and _month_number(month) + 6 < last_month:
                year += 1
            last_month = _month_number(month)
            current_date = f"{year}-{last_month:02d}-{int(day):02d}"
            continue
        match = _CZ_MATCH_LINE.match(line)
        if not match or not current_date:
            continue
        home, hg, ag, away = match.groups()
        rows.append({
            "HomeTeam": home.strip(),
            "AwayTeam": away.strip(),
            "FTHG": hg,
            "FTAG": ag,
            "_date": datetime.strptime(current_date, "%Y-%m-%d").date(),
        })
    return rows


def _standings(league):
    cached = _STANDINGS_CACHE.get(league)
    if cached and time.time() - cached[0] < CSV_TTL:
        return cached[1]
    rows = _league_rows(league)
    table = {}
    for row in rows:
        home, away = row["HomeTeam"], row["AwayTeam"]
        hg, ag = int(row["FTHG"]), int(row["FTAG"])
        for team, gf, ga in ((home, hg, ag), (away, ag, hg)):
            item = table.setdefault(team, {"team": team, "p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0})
            item["p"] += 1
            item["gf"] += gf
            item["ga"] += ga
            if gf > ga:
                item["w"] += 1
                item["pts"] += 3
            elif gf == ga:
                item["d"] += 1
                item["pts"] += 1
            else:
                item["l"] += 1
    ordered = sorted(table.values(), key=lambda x: (-x["pts"], -(x["gf"] - x["ga"]), -x["gf"], x["team"]))
    for index, item in enumerate(ordered, 1):
        item["rank"] = index
    _STANDINGS_CACHE[league] = (time.time(), ordered)
    return ordered


def team_info(name):
    spec = TEAMS.get(name)
    if not spec or not spec.get("league"):
        return None
    try:
        for item in _standings(spec["league"]):
            if item["team"] in spec["csv"]:
                label = f"{LEAGUE_LABELS.get(spec['league'], spec['league'])}第{item['rank']}"
                return {"name": name, "league": LEAGUE_LABELS.get(spec["league"], spec["league"]), "rank": item["rank"], "rank_label": label}
    except Exception:
        return None
    return None


def enrich_domestic_ranks(groups):
    """为欧冠比赛补充主客队的本国联赛排名。"""
    leagues = set()
    for group in groups:
        for match in group["matches"]:
            if match.get("league") != "欧冠":
                continue
            for side in ("home", "away"):
                spec = TEAMS.get(match[side])
                if spec and spec.get("league"):
                    leagues.add(spec["league"])
    if leagues:
        # 预取 standings，避免逐队重复请求
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(lambda lg: _safe_standings(lg), leagues))
    for group in groups:
        for match in group["matches"]:
            if match.get("league") != "欧冠":
                continue
            home = team_info(match["home"])
            away = team_info(match["away"])
            match["home_domestic_rank"] = home["rank_label"] if home else ""
            match["away_domestic_rank"] = away["rank_label"] if away else ""


def _safe_standings(league):
    try:
        _standings(league)
    except Exception:
        pass


def _form_for_team(name, limit=5):
    spec = TEAMS.get(name)
    if not spec or not spec.get("league"):
        return None
    try:
        rows = _league_rows(spec["league"])
    except Exception:
        return None
    played = []
    for row in rows:
        home, away = row["HomeTeam"], row["AwayTeam"]
        if home in spec["csv"]:
            venue, opponent, gf, ga = "主", away, int(row["FTHG"]), int(row["FTAG"])
        elif away in spec["csv"]:
            venue, opponent, gf, ga = "客", home, int(row["FTAG"]), int(row["FTHG"])
        else:
            continue
        opponent = CSV_NAME_TO_CN.get(opponent, opponent)
        result = "胜" if gf > ga else "平" if gf == ga else "负"
        played.append({
            "date": row["_date"].isoformat(),
            "opponent": opponent,
            "venue": venue,
            "score": f"{gf}-{ga}",
            "result": result,
            "gf": gf,
            "ga": ga,
        })
    played.sort(key=lambda item: item["date"], reverse=True)
    played = played[:limit]
    info = team_info(name) or {}
    wins = sum(1 for item in played if item["result"] == "胜")
    draws = sum(1 for item in played if item["result"] == "平")
    losses = sum(1 for item in played if item["result"] == "负")
    return {
        "name": name,
        "league": info.get("league"),
        "rank_label": info.get("rank_label"),
        "form": played,
        "goals_for": sum(item["gf"] for item in played),
        "goals_against": sum(item["ga"] for item in played),
        "summary": f"近{len(played)}场 {wins}胜{draws}平{losses}负" if played else "暂无近期战绩",
    }


def _cl_seasons():
    today = datetime.now()
    start = today.year if today.month >= 7 else today.year - 1
    seasons = []
    for offset in range(CL_SEASON_COUNT + 1):
        y = start - offset
        seasons.append(f"{y - 1}-{str(y)[2:]}")
    return seasons


_DATE_LINE = re.compile(r"^\s*(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+([A-Z][a-z]{2})\s+(\d{1,2})(?:\s+(\d{4}))?\s*$")
_MATCH_LINE = re.compile(
    r"^\s+(?:\d{1,2}:\d{2}\s+)?(.+?)\s+v\s+(.+?)\s+(\d+)-(\d+)(?:\s+\([^)]*\))?\s*$"
)
_COUNTRY_SUFFIX = re.compile(r"\s*\([A-Z]{3}\)\s*$")


def _parse_cl_season(season):
    cached = _CL_MEMORY.get(season)
    if cached is not None:
        return cached
    text = _download(CL_URL.format(season=season), CL_DIR / f"{season}.txt", CL_TTL)
    matches = []
    current_date = None
    last_year = None
    last_month = None
    for line in text.splitlines():
        date_match = _DATE_LINE.match(line)
        if date_match:
            month, day, year = date_match.groups()
            if year:
                last_year = int(year)
            elif last_year:
                if last_month and _month_number(month) + 6 < last_month:
                    last_year += 1
            last_month = _month_number(month)
            current_date = f"{last_year}-{last_month:02d}-{int(day):02d}"
            continue
        match = _MATCH_LINE.match(line)
        if not match or not current_date:
            continue
        home, away, hg, ag = match.groups()
        matches.append({
            "date": current_date,
            "home": _COUNTRY_SUFFIX.sub("", home).strip(),
            "away": _COUNTRY_SUFFIX.sub("", away).strip(),
            "home_score": int(hg),
            "away_score": int(ag),
            "season": season,
        })
    _CL_MEMORY[season] = matches
    return matches


def _month_number(name):
    return {
        "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
        "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
    }.get(name, 1)


def _cn_for_cl_name(name):
    for cn, spec in TEAMS.items():
        if any(keyword.lower() in name.lower() for keyword in spec["cl"]):
            return cn
    return name


def _cl_h2h(home_name, away_name):
    home_spec = TEAMS.get(home_name)
    away_spec = TEAMS.get(away_name)
    if not home_spec or not away_spec:
        return []
    home_keywords = [word.lower() for word in home_spec["cl"]]
    away_keywords = [word.lower() for word in away_spec["cl"]]

    def matches(team, keywords):
        return any(word in team.lower() for word in keywords)

    found = []
    for season in _cl_seasons():
        try:
            matches_list = _parse_cl_season(season)
        except Exception:
            continue
        for match in matches_list:
            direct = matches(match["home"], home_keywords) and matches(match["away"], away_keywords)
            reverse = matches(match["home"], away_keywords) and matches(match["away"], home_keywords)
            if direct or reverse:
                found.append({
                    "date": match["date"],
                    "competition": f"欧冠 {season}",
                    "home": _cn_for_cl_name(match["home"]),
                    "away": _cn_for_cl_name(match["away"]),
                    "score": f"{match['home_score']}-{match['away_score']}",
                })
    found.sort(key=lambda item: item["date"], reverse=True)
    return found[:5]


def build_history(home_name, away_name):
    key = (home_name, away_name)
    cached = _HISTORY_CACHE.get(key)
    if cached and time.time() - cached[0] < HISTORY_TTL:
        return cached[1]

    notes = []
    home_form = _form_for_team(home_name)
    away_form = _form_for_team(away_name)
    if home_form is None:
        notes.append(f"{home_name} 暂无联赛数据（数据源未覆盖该球队或联赛）")
        home_form = {"name": home_name, "league": None, "rank_label": None, "form": [], "goals_for": 0, "goals_against": 0, "summary": "暂无数据"}
    if away_form is None:
        notes.append(f"{away_name} 暂无联赛数据（数据源未覆盖该球队或联赛）")
        away_form = {"name": away_name, "league": None, "rank_label": None, "form": [], "goals_for": 0, "goals_against": 0, "summary": "暂无数据"}

    h2h = _cl_h2h(home_name, away_name)
    notes.append("交锋数据来自欧冠近几个赛季；近期战绩来自各自国内联赛当前赛季。")
    if not h2h:
        notes.append("两队近几个赛季暂无欧冠交锋记录。")

    result = {"home": home_form, "away": away_form, "h2h": h2h, "notes": notes}
    _HISTORY_CACHE[key] = (time.time(), result)
    return result
