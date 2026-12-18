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
    "SC0": "苏超", "AUT": "奥甲", "NOR": "挪超", "CZ1": "捷甲", "AZ1": "阿塞拜疆超",
    "E1": "英冠", "BRA": "巴甲", "MEX": "墨超", "POL": "波甲", "JPN": "日职",
}
DOMESTIC_LEAGUE_LABELS = set(LEAGUE_LABELS.values())
EXTRA_FD_CODES = {"AUT": "奥甲", "NOR": "挪超", "BRA": "巴甲", "MEX": "墨超", "POL": "波甲", "JPN": "日职"}
CZ_URL = "https://raw.githubusercontent.com/openfootball/europe/master/czech-republic/2026-27_cz1.txt"
SOCCERWAY_PAGES = {
    "AZ1": ("https://www.soccerway.com/azerbaijan/premier-league/", "阿塞拜疆超"),
    "CL": ("https://www.soccerway.com/europe/champions-league/", "欧冠"),
    "EL": ("https://www.soccerway.com/europe/europa-league/", "欧罗巴"),
    "UECL": ("https://www.soccerway.com/europe/conference-league/", "欧协联"),
    "FIC": ("https://www.soccerway.com/world/fifa-intercontinental-cup/", "洲际杯"),
    "J1": ("https://www.soccerway.com/japan/j1-league/", "日职"),
    "ENGLC": ("https://www.soccerway.com/england/efl-cup/", "英联赛杯"),
    "COPPA": ("https://www.soccerway.com/italy/coppa-italia/", "意大利杯"),
    "KNVB": ("https://www.soccerway.com/netherlands/knvb-beker/", "荷兰杯"),
}
SOCCERWAY_TTL = 6 * 3600
H2H_URL = "https://global.flashscore.ninja/2020/x/feed/df_hh_1_{event_id}"
SUI_URL = "https://global.flashscore.ninja/2020/x/feed/df_sui_1_{event_id}"
H2H_TTL = 6 * 3600
H2H_HEADERS = {
    "x-fsign": "SW9D1eZo",
    "Referer": "https://www.soccerway.com/",
    "Origin": "https://www.soccerway.com",
}
COMPETITION_CN = {
    "Champions League": "欧冠",
    "Europa League": "欧联",
    "Conference League": "欧协联",
    "Club Friendly": "友谊赛",
    "LaLiga": "西甲",
    "Premier League": "英超",
    "Serie A": "意甲",
    "Bundesliga": "德甲",
    "Ligue 1": "法甲",
    "Eredivisie": "荷甲",
    "Primeira Liga": "葡超",
    "Jupiler Pro League": "比甲",
    "Super Lig": "土超",
    "Super League": "希腊超",
    "Superliga": "阿塞拜疆超",
    "Super Cup": "超级杯",
    "Copa del Rey": "国王杯",
    "FA Cup": "足总杯",
    "Coppa Italia": "意大利杯",
    "DFB Pokal": "德国杯",
    "J1 League": "日职",
    "J.League Cup": "日联杯",
    "Emperors Cup": "天皇杯",
    "League Cup": "英联赛杯",
    "EFL Cup": "英联赛杯",
    "Carabao Cup": "英联赛杯",
    "KNVB Beker": "荷兰杯",
    "KNVB Cup": "荷兰杯",
}
AZ_TEAM_CN = {
    "Sabah FC": "萨巴赫",
    "Araz": "阿拉兹",
    "Gabala": "加巴拉",
    "Imisli FK": "伊米斯利",
    "Kapaz": "卡帕兹",
    "Neftci Baku": "内夫特奇",
    "Qarabag": "卡拉巴赫",
    "Safa Baku": "萨法巴库",
    "Shamakhi": "沙马基",
    "Sumqayit": "苏姆盖特",
    "Turan Tovuz": "图兰托武兹",
    "Zira": "兹拉",
}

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
    "马竞": {"league": "SP1", "csv": ["Ath Madrid"], "cl": ["Atlético de Madrid", "Atletico Madrid", "Atl. Madrid"]},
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
    "佛罗伦萨": {"league": "I1", "csv": ["Fiorentina"], "cl": ["Fiorentina"]},
    # 德甲
    "拜仁": {"league": "D1", "csv": ["Bayern Munich"], "cl": ["Bayern"]},
    "莱红牛": {"league": "D1", "csv": ["RB Leipzig"], "cl": ["Leipzig"]},
    "多特": {"league": "D1", "csv": ["Dortmund"], "cl": ["Dortmund"]},
    "多特蒙德": {"league": "D1", "csv": ["Dortmund"], "cl": ["Dortmund"]},
    "勒沃库森": {"league": "D1", "csv": ["Leverkusen"], "cl": ["Leverkusen"]},
    "法兰克福": {"league": "D1", "csv": ["Ein Frankfurt"], "cl": ["Eintracht Frankfurt"]},
    "斯图加特": {"league": "D1", "csv": ["Stuttgart"], "cl": ["Stuttgart"]},
    # 法甲
    "巴黎圣曼": {"league": "F1", "csv": ["Paris SG"], "cl": ["Paris Saint-Germain", "PSG"]},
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
    # 日职
    "大阪钢巴": {"league": "JPN", "csv": ["Gamba Osaka"], "cl": ["Gamba Osaka"]},
    "柏太阳神": {"league": "JPN", "csv": ["Kashiwa Reysol"], "cl": ["Kashiwa Reysol"]},
    "鹿岛鹿角": {"league": "JPN", "csv": ["Kashima Antlers"], "cl": ["Kashima Antlers"]},
    "町田泽维": {"league": "JPN", "csv": ["Machida"], "cl": ["Machida"]},
    "川崎前锋": {"league": "JPN", "csv": ["Kawasaki Frontale"], "cl": ["Kawasaki Frontale"]},
    "横滨水手": {"league": "JPN", "csv": ["Yokohama F. Marinos"], "cl": ["Yokohama F. Marinos"]},
    "浦和红钻": {"league": "JPN", "csv": ["Urawa Reds"], "cl": ["Urawa Reds"]},
    "神户胜利船": {"league": "JPN", "csv": ["Vissel Kobe"], "cl": ["Vissel Kobe"]},
    "名古屋鲸": {"league": "JPN", "csv": ["Nagoya Grampus"], "cl": ["Nagoya Grampus"]},
    "广岛三箭": {"league": "JPN", "csv": ["Sanfrecce Hiroshima"], "cl": ["Sanfrecce Hiroshima"]},
    "东京FC": {"league": "JPN", "csv": ["FC Tokyo"], "cl": ["FC Tokyo"]},
    "大阪樱花": {"league": "JPN", "csv": ["Cerezo Osaka"], "cl": ["Cerezo Osaka"]},
    "清水鼓动": {"league": "JPN", "csv": ["Shimizu S-Pulse"], "cl": ["Shimizu S-Pulse"]},
    "福冈黄蜂": {"league": "JPN", "csv": ["Avispa Fukuoka"], "cl": ["Avispa Fukuoka"]},
    # 英冠
    "林肯城": {"league": "E1", "csv": ["Lincoln"], "cl": ["Lincoln"]},
    "斯托克城": {"league": "E1", "csv": ["Stoke"], "cl": ["Stoke"]},
    "南安普敦": {"league": "E1", "csv": ["Southampton"], "cl": ["Southampton"]},
    "伯恩利": {"league": "E1", "csv": ["Burnley"], "cl": ["Burnley"]},
    # 欧罗巴等其他赛事球队
    "塞尔塔": {"league": "SP1", "csv": ["Celta"], "cl": ["Celta"]},
    "水晶宫": {"league": "E0", "csv": ["Crystal Palace"], "cl": ["Crystal Palace"]},
    "霍芬海姆": {"league": "D1", "csv": ["Hoffenheim"], "cl": ["Hoffenheim"]},
    "安德莱": {"league": "B1", "csv": ["Anderlecht"], "cl": ["Anderlecht"]},
    "阿尔克马": {"league": "N1", "csv": ["AZ Alkmaar"], "cl": ["AZ Alkmaar"]},
    "格风暴": {"league": "AUT", "csv": ["Sturm Graz"], "cl": ["Sturm Graz"]},
    "桑德兰": {"league": "E0", "csv": ["Sunderland"], "cl": ["Sunderland"]},
    "圣吉联合": {"league": "B1", "csv": ["St. Gilloise"], "cl": ["Union Saint-Gilloise", "Saint-Gilloise", "Union SG"]},
    "贝西克塔": {"league": "T1", "csv": ["Besiktas"], "cl": ["Beşiktaş", "Besiktas"]},
    "伯恩茅斯": {"league": "E0", "csv": ["Bournemouth"], "cl": ["Bournemouth"]},
    "比尔森": {"league": "CZ1", "csv": ["Viktoria Plzeň"], "cl": ["Plzeň", "Plzen"]},
    "比亚韦": {"league": "POL", "csv": ["Jagiellonia"], "cl": ["Jagiellonia"]},
    "帕梅拉斯": {"league": "BRA", "csv": ["Palmeiras"], "cl": ["Palmeiras"]},
    "托卢卡": {"league": "MEX", "csv": ["Toluca"], "cl": ["Toluca"]},
    "弗赖堡": {"league": "D1", "csv": ["Freiburg"], "cl": ["Freiburg"]},
    "帕纳辛纳": {"league": "G1", "csv": ["Panathinaikos"], "cl": ["Panathinaikos"]},
    "圣图尔登": {"league": "B1", "csv": ["St Truiden"], "cl": ["Sint-Truiden", "St Truiden", "St. Truiden"]},
    "马姆洛迪": {"league": None, "csv": [], "cl": ["Mamelodi Sundowns", "Mamelodi", "Sundowns"]},
    "维迪斯": {"league": None, "csv": [], "cl": ["Vitesse"]},
    "贝红星": {"league": None, "csv": [], "cl": ["Crvena zvezda", "Crvena Zvezda", "Red Star Belgrade"]},
    "特拉布宗": {"league": "T1", "csv": ["Trabzonspor"], "cl": ["Trabzonspor"]},
    "特温特": {"league": "N1", "csv": ["Twente"], "cl": ["Twente"]},
    "阿拉木图": {"league": None, "csv": [], "cl": ["Kairat Almaty", "Kairat"]},
    "中日德兰": {"league": None, "csv": [], "cl": ["Midtjylland"]},
    "斯海杜克": {"league": None, "csv": [], "cl": ["Hajduk Split"]},
    "米亚尔比": {"league": None, "csv": [], "cl": ["Mjallby", "Mjällby"]},
    "北西兰": {"league": None, "csv": [], "cl": ["Nordsjaelland", "Nordsjælland"]},
    "库奥皮奥": {"league": None, "csv": [], "cl": ["KuPS"]},
    "红色小鬼": {"league": None, "csv": [], "cl": ["Lincoln Red Imps"]},
    "根特": {"league": "B1", "csv": ["Gent"], "cl": ["Gent", "KAA Gent"]},
    "布兰": {"league": "NOR", "csv": ["Brann"], "cl": ["Brann"]},
    "赫塔费": {"league": "SP1", "csv": ["Getafe"], "cl": ["Getafe"]},
    # 数据源未覆盖联赛（仅保留欧冠交锋关键字）
    "萨巴赫": {"league": "AZ1", "csv": ["Sabah FC"], "cl": ["Sabah"]},
}

CL_SEASON_COUNT = 14
EXTRA_NAME_CN = {
    # 英超
    "Brentford": "布伦特福德", "Leeds": "利兹联", "Fulham": "富勒姆",
    "Crystal Palace": "水晶宫", "Everton": "埃弗顿", "Ipswich": "伊普斯维奇",
    "Brighton": "布莱顿", "Bournemouth": "伯恩茅斯", "Sunderland": "桑德兰",
    "Nott'm Forest": "诺丁汉森林", "Hull": "赫尔城", "Coventry": "考文垂",
    # 西甲
    "Celta": "塞尔塔", "Getafe": "赫塔费", "Espanol": "西班牙人", "Valencia": "瓦伦西亚",
    "Elche": "埃尔切", "La Coruna": "拉科鲁尼亚", "Ath Bilbao": "毕尔巴鄂",
    "Alaves": "阿拉维斯", "Levante": "莱万特", "Osasuna": "奥萨苏纳",
    "Vallecano": "巴列卡诺", "Malaga": "马拉加", "Santander": "桑坦德",
    # 意甲
    "Lecce": "莱切", "Cagliari": "卡利亚里", "Genoa": "热那亚", "Frosinone": "弗罗西诺内",
    "Torino": "都灵", "Udinese": "乌迪内斯", "Parma": "帕尔马", "Monza": "蒙扎",
    "Venezia": "威尼斯", "Sassuolo": "萨索洛", "Bologna": "博洛尼亚",
    "Fiorentina": "佛罗伦萨", "Lazio": "拉齐奥", "Juventus": "尤文图斯",
    # 德甲
    "Schalke 04": "沙尔克04", "M'gladbach": "门兴", "Elversberg": "埃尔弗斯贝格",
    "Paderborn": "帕德博恩", "Hamburg": "汉堡", "FC Koln": "科隆", "Freiburg": "弗赖堡",
    "Hoffenheim": "霍芬海姆", "Mainz": "美因茨", "Union Berlin": "柏林联合",
    "Werder Bremen": "云达不莱梅", "Augsburg": "奥格斯堡",
    # 法甲
    "Nice": "尼斯", "Rennes": "雷恩", "Brest": "布雷斯特", "Strasbourg": "斯特拉斯堡",
    "Toulouse": "图卢兹", "Auxerre": "欧塞尔", "Angers": "昂热", "Le Havre": "勒阿弗尔",
    "Le Mans": "勒芒", "Lorient": "洛里昂", "Paris FC": "巴黎FC", "Troyes": "特鲁瓦",
    # 荷甲 / 葡超 / 土超 / 希腊超
    "Willem II": "威廉二世", "Twente": "特温特", "Utrecht": "乌得勒支",
    "AZ Alkmaar": "阿尔克马尔", "Sp Braga": "布拉加", "Guimaraes": "吉马良斯",
    "Fenerbahce": "费内巴切", "Besiktas": "贝西克塔斯", "Trabzonspor": "特拉布宗",
    "Olympiakos": "奥林匹亚科斯", "Panathinaikos": "帕纳辛奈科斯", "PAOK": "塞萨洛尼基",
}
CSV_NAME_TO_CN = {name: cn for cn, spec in TEAMS.items() for name in spec["csv"]}
CSV_NAME_TO_CN = {**EXTRA_NAME_CN, **CSV_NAME_TO_CN}
_STANDINGS_CACHE = {}
_HISTORY_CACHE = {}
_CL_MEMORY = {}
_SW_CACHE = {}
_DOWNLOAD_LOCK = threading.Lock()


def current_season():
    today = datetime.now()
    start = today.year if today.month >= 7 else today.year - 1
    return f"{start % 100:02d}{(start + 1) % 100:02d}"


def _ssl_context():
    return ssl.create_default_context(cafile=certifi.where())


def _download(url, path, ttl, headers=None, force=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    with _DOWNLOAD_LOCK:
        if not force and path.exists() and time.time() - path.stat().st_mtime < ttl:
            return path.read_text(encoding="utf-8-sig", errors="replace")
        request_headers = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36"}
        if headers:
            request_headers.update(headers)
        try:
            request = urllib.request.Request(url, headers=request_headers)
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
    if league == "AZ1":
        return _az1_rows()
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
    if code in {"NOR", "SWE", "FIN", "BRA"}:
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


def _soccerway_records(key, force=False):
    cached = _SW_CACHE.get(key)
    if not force and cached and time.time() - cached[0] < SOCCERWAY_TTL:
        return cached[1]
    url, competition = SOCCERWAY_PAGES[key]
    text = _download(
        url,
        CSV_DIR.parent / "football_soccerway" / f"{key}.html",
        SOCCERWAY_TTL,
        force=force,
    )
    starts = [match.start() for match in re.finditer(r"AA÷", text)]
    records = []
    seen = set()
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(text)
        chunk = text[start:end].split("¬~")[0]
        data = {}
        for part in chunk.split("¬"):
            if "÷" in part:
                field, value = part.split("÷", 1)
                if 1 <= len(field) <= 4:
                    data[field] = value
        match_id = data.get("AA")
        if not match_id or match_id in seen:
            continue
        try:
            match_date = datetime.fromtimestamp(int(data["AD"])).date()
        except (KeyError, ValueError):
            continue
        seen.add(match_id)
        try:
            home_score = int(data["AG"])
            away_score = int(data["AH"])
        except (KeyError, ValueError):
            home_score = None
            away_score = None
        records.append({
            "id": match_id,
            "status": data.get("AB") or "",
            "date": match_date,
            "home": data.get("CX") or "",
            "away": data.get("AF") or "",
            "home_score": home_score,
            "away_score": away_score,
            "round": data.get("ER") or "",
            "competition": competition,
        })
    records.sort(key=lambda item: item["date"], reverse=True)
    _SW_CACHE[key] = (time.time(), records)
    return records


def _soccerway_matches(key):
    return [
        item for item in _soccerway_records(key)
        if item["status"] == "3" and item["home_score"] is not None and item["away_score"] is not None
    ]


def _az1_rows():
    return [
        {
            "HomeTeam": item["home"],
            "AwayTeam": item["away"],
            "FTHG": str(item["home_score"]),
            "FTAG": str(item["away_score"]),
            "_date": item["date"],
        }
        for item in _soccerway_matches("AZ1")
    ]


def _round_label(text):
    return re.sub(r"Round\s*(\d+)", r"第\1轮", text or "").strip()


def _matches_keywords(name, keywords):
    lowered = name.lower()
    return any(keyword.lower() in lowered for keyword in keywords)


def _flashscore_h2h(home_name, away_name, league=None, match_date=None):
    home_spec = TEAMS.get(home_name)
    away_spec = TEAMS.get(away_name)
    if not home_spec or not away_spec:
        return []
    home_kw = [keyword.lower() for keyword in home_spec["cl"]]
    away_kw = [keyword.lower() for keyword in away_spec["cl"]]

    league_sources = {
        "欧冠": ("CL",),
        "欧罗巴": ("EL",),
        "欧协联": ("UECL",),
        "洲际杯": ("FIC",),
        "杯赛": ("FIC", "CL", "EL", "UECL"),
        "英联赛杯": ("ENGLC",),
        "日职": ("J1",),
        "意大利杯": ("COPPA",),
        "荷兰杯": ("KNVB",),
        "阿塞拜疆超": ("AZ1",),
    }
    keys = league_sources.get(league, tuple(SOCCERWAY_PAGES.keys()))

    try:
        candidates = {}
        for key in keys:
            try:
                records = _soccerway_records(key)
            except Exception:
                continue
            for item in records:
                direct = _matches_keywords(item["home"], home_kw) and _matches_keywords(item["away"], away_kw)
                reverse = _matches_keywords(item["home"], away_kw) and _matches_keywords(item["away"], home_kw)
                if direct or reverse:
                    candidates[item["id"]] = item
        if not candidates:
            return []
        try:
            target = datetime.strptime(match_date, "%Y-%m-%d").date() if match_date else datetime.now().date()
        except (TypeError, ValueError):
            target = datetime.now().date()
        ordered = sorted(candidates.values(), key=lambda item: abs((item["date"] - target).days))
        event_id = ordered[0]["id"]
        text = _download(
            H2H_URL.format(event_id=event_id),
            CSV_DIR.parent / "football_h2h" / f"{event_id}.txt",
            H2H_TTL,
            headers=H2H_HEADERS,
        )
    except Exception:
        return []

    found = {}
    for part in text.split("¬~"):
        data = {}
        for token in part.split("¬"):
            if "÷" in token:
                field, value = token.split("÷", 1)
                if 1 <= len(field) <= 3:
                    data[field] = value
        if not data.get("KC") or not data.get("KJ") or not data.get("KK"):
            continue
        home = data["KJ"].lstrip("*").strip()
        away = data["KK"].lstrip("*").strip()
        direct = _matches_keywords(home, home_kw) and _matches_keywords(away, away_kw)
        reverse = _matches_keywords(home, away_kw) and _matches_keywords(away, home_kw)
        if not (direct or reverse):
            continue
        if data.get("KU") in (None, "") or data.get("KT") in (None, ""):
            continue
        try:
            match_date = datetime.fromtimestamp(int(data["KC"])).date().isoformat()
        except (KeyError, ValueError):
            continue
        competition = COMPETITION_CN.get(data.get("KF") or "", data.get("KF") or "")
        score = f"{data['KU']}-{data['KT']}"
        key = data.get("KP") or (match_date, home, away, score)
        found[key] = {
            "date": match_date,
            "competition": competition,
            "home": _cn_for_cl_name(home),
            "away": _cn_for_cl_name(away),
            "score": score,
        }
    result = sorted(found.values(), key=lambda item: item["date"], reverse=True)
    return result


def _flashscore_halftime(event_id):
    try:
        text = _download(
            SUI_URL.format(event_id=event_id),
            CSV_DIR.parent / "football_h2h" / f"sui_{event_id}.txt",
            H2H_TTL,
            headers=H2H_HEADERS,
        )
    except Exception:
        return None
    for part in text.split("¬~"):
        data = {}
        for token in part.split("¬"):
            if "÷" in token:
                field, value = token.split("÷", 1)
                if field in ("AC", "IG", "IH"):
                    data[field] = value
        if data.get("AC") == "1st Half" and "IG" in data and "IH" in data:
            try:
                return int(data["IG"]), int(data["IH"])
            except ValueError:
                return None
    return None


def find_result(home_name, away_name, match_date, league=None):
    """查找已结束比赛的最终比分与半场比分（从预测的主队视角）。"""
    try:
        target = datetime.strptime(match_date, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    if target > datetime.now().date():
        return None
    home_spec = TEAMS.get(home_name)
    away_spec = TEAMS.get(away_name)
    if not home_spec or not away_spec:
        return None
    home_kw = [keyword.lower() for keyword in home_spec["cl"]]
    away_kw = [keyword.lower() for keyword in away_spec["cl"]]

    def close(match_day):
        return abs((match_day - target).days) <= 1

    def from_soccerway(records):
        for item in records:
            if item["status"] != "3" or item["home_score"] is None or item["away_score"] is None:
                continue
            if not close(item["date"]):
                continue
            direct = _matches_keywords(item["home"], home_kw) and _matches_keywords(item["away"], away_kw)
            reverse = _matches_keywords(item["home"], away_kw) and _matches_keywords(item["away"], home_kw)
            if not (direct or reverse):
                continue
            halftime = _flashscore_halftime(item["id"])
            if direct:
                home_score, away_score = item["home_score"], item["away_score"]
                ht_home, ht_away = halftime if halftime else (None, None)
            else:
                home_score, away_score = item["away_score"], item["home_score"]
                ht_home, ht_away = (halftime[1], halftime[0]) if halftime else (None, None)
            return {
                "home_score": home_score,
                "away_score": away_score,
                "ht_home": ht_home,
                "ht_away": ht_away,
                "competition": item["competition"],
            }
        return None

    def search_soccerway(keys, force=False):
        for key in keys:
            try:
                found = from_soccerway(_soccerway_records(key, force=force))
            except Exception:
                continue
            if found:
                return found
        return None

    league_keys = {
        "欧冠": ("CL",),
        "欧罗巴": ("EL",),
        "欧协联": ("UECL",),
        "洲际杯": ("FIC", "CL", "EL"),
        "杯赛": ("FIC", "CL", "EL", "UECL"),
        "英联赛杯": ("ENGLC",),
        "英格兰联赛杯": ("ENGLC",),
        "日职": ("J1",),
        "意大利杯": ("COPPA",),
        "荷兰杯": ("KNVB",),
        "阿塞拜疆超": ("AZ1",),
    }
    keys = league_keys.get(league, ("CL", "EL", "FIC", "AZ1"))
    if league is None or league in league_keys:
        found = search_soccerway(keys)
        if found:
            return found
        found = search_soccerway(keys, force=True)
        if found:
            return found

    leagues = {spec.get("league") for spec in (home_spec, away_spec) if spec.get("league")}
    for league_code in leagues:
        if league_code == "AZ1":
            continue
        try:
            rows = _league_rows(league_code)
        except Exception:
            continue
        for row in rows:
            if not close(row["_date"]):
                continue
            home, away = row["HomeTeam"], row["AwayTeam"]
            direct = home in home_spec["csv"] and away in away_spec["csv"]
            reverse = home in away_spec["csv"] and away in home_spec["csv"]
            if not (direct or reverse):
                continue
            try:
                hg, ag = int(row["FTHG"]), int(row["FTAG"])
                ht_home = int(row["HTHG"]) if row.get("HTHG") not in (None, "") else None
                ht_away = int(row["HTAG"]) if row.get("HTAG") not in (None, "") else None
            except (KeyError, ValueError):
                continue
            if reverse:
                hg, ag = ag, hg
                ht_home, ht_away = ht_away, ht_home
            return {
                "home_score": hg,
                "away_score": ag,
                "ht_home": ht_home,
                "ht_away": ht_away,
                "competition": LEAGUE_LABELS.get(league_code, league_code),
            }

    if league is not None and league not in league_keys:
        found = search_soccerway(("CL", "EL", "FIC", "AZ1"))
        if found:
            return found
    return None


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
            if match.get("league") in DOMESTIC_LEAGUE_LABELS:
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
            if match.get("league") in DOMESTIC_LEAGUE_LABELS:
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


def _form_for_team(name, limit=10):
    spec = TEAMS.get(name)
    if not spec or not spec.get("league"):
        return None

    entries = []

    def add(entry):
        entries.append(entry)

    league = spec["league"]
    try:
        if league == "AZ1":
            for item in _soccerway_matches("AZ1"):
                home, away = item["home"], item["away"]
                if home in spec["csv"]:
                    venue, opponent, gf, ga = "主", away, item["home_score"], item["away_score"]
                elif away in spec["csv"]:
                    venue, opponent, gf, ga = "客", home, item["away_score"], item["home_score"]
                else:
                    continue
                opponent = AZ_TEAM_CN.get(opponent, opponent)
                add({
                    "date": item["date"].isoformat(),
                    "competition": f"{LEAGUE_LABELS.get(league, league)}·{_round_label(item['round'])}",
                    "venue": venue,
                    "opponent": opponent,
                    "score": f"{gf}-{ga}",
                    "result": "胜" if gf > ga else "平" if gf == ga else "负",
                    "gf": gf,
                    "ga": ga,
                })
        else:
            for row in _league_rows(league):
                home, away = row["HomeTeam"], row["AwayTeam"]
                if home in spec["csv"]:
                    venue, opponent, gf, ga = "主", away, int(row["FTHG"]), int(row["FTAG"])
                elif away in spec["csv"]:
                    venue, opponent, gf, ga = "客", home, int(row["FTAG"]), int(row["FTHG"])
                else:
                    continue
                opponent = CSV_NAME_TO_CN.get(opponent, opponent)
                add({
                    "date": row["_date"].isoformat(),
                    "competition": LEAGUE_LABELS.get(league, league),
                    "venue": venue,
                    "opponent": opponent,
                    "score": f"{gf}-{ga}",
                    "result": "胜" if gf > ga else "平" if gf == ga else "负",
                    "gf": gf,
                    "ga": ga,
                })
    except Exception:
        return None

    # 合并本赛季欧冠比赛
    try:
        for item in _soccerway_matches("CL"):
            if _matches_keywords(item["home"], spec["cl"]):
                venue, opponent, gf, ga = "主", item["away"], item["home_score"], item["away_score"]
            elif _matches_keywords(item["away"], spec["cl"]):
                venue, opponent, gf, ga = "客", item["home"], item["away_score"], item["home_score"]
            else:
                continue
            add({
                "date": item["date"].isoformat(),
                "competition": f"欧冠·{_round_label(item['round'])}",
                "venue": venue,
                "opponent": _cn_for_cl_name(opponent),
                "score": f"{gf}-{ga}",
                "result": "胜" if gf > ga else "平" if gf == ga else "负",
                "gf": gf,
                "ga": ga,
            })
    except Exception:
        pass

    unique = {}
    for entry in entries:
        unique[(entry["date"], entry["opponent"], entry["score"], entry["competition"])] = entry
    played = sorted(unique.values(), key=lambda item: item["date"], reverse=True)[:limit]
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


def _cl_h2h(home_name, away_name, league=None, match_date=None):
    home_spec = TEAMS.get(home_name)
    away_spec = TEAMS.get(away_name)
    if not home_spec or not away_spec:
        return []
    flash = _flashscore_h2h(home_name, away_name, league, match_date)
    if flash:
        return flash[:20]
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

    # 补充本赛季欧冠交锋（Soccerway）
    try:
        for item in _soccerway_matches("CL"):
            direct = _matches_keywords(item["home"], home_keywords) and _matches_keywords(item["away"], away_keywords)
            reverse = _matches_keywords(item["home"], away_keywords) and _matches_keywords(item["away"], home_keywords)
            if direct or reverse:
                found.append({
                    "date": item["date"].isoformat(),
                    "competition": f"欧冠·{_round_label(item['round'])}",
                    "home": _cn_for_cl_name(item["home"]),
                    "away": _cn_for_cl_name(item["away"]),
                    "score": f"{item['home_score']}-{item['away_score']}",
                })
    except Exception:
        pass

    unique = {}
    for item in found:
        unique[(item["date"], item["home"], item["away"], item["score"])] = item
    result = sorted(unique.values(), key=lambda item: item["date"], reverse=True)
    return result[:15]


def build_history(home_name, away_name, league=None, match_date=None):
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

    h2h = _cl_h2h(home_name, away_name, league, match_date)
    notes.append("交锋数据来自 Soccerway/Flashscore（含友谊赛等全部赛事）及历史比赛数据；近期战绩来自各队国内联赛及部分杯赛/欧战赛事。")
    if not h2h:
        notes.append("两队暂无历史交锋记录。")

    result = {"home": home_form, "away": away_form, "h2h": h2h, "notes": notes}
    _HISTORY_CACHE[key] = (time.time(), result)
    return result
