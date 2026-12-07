"""双色球开奖数据：从中国福利彩票官方接口拉取并缓存到本地。"""

import json
import os
import ssl
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path

import certifi

DATA_FILE = Path(__file__).resolve().parent / "data" / "shuangseqiu.json"
API_URL = (
    "https://www.cwl.gov.cn/cwl_admin/front/cwlkj/search/kjxx/findDrawNotice"
    "?name=ssq&issueCount={count}"
)
DRAW_COUNT = 300


def _to_int(value):
    value = (value or "").strip()
    return int(value) if value else 0


def _normalize(record):
    prize_grades = {p.get("type"): p for p in record.get("prizegrades", [])}
    first_prize = prize_grades.get(1, {})
    second_prize = prize_grades.get(2, {})
    return {
        "issue": record["code"].strip(),
        "date": record["date"].split("(")[0],
        "red": sorted(int(n) for n in record["red"].split(",")),
        "blue": int(record["blue"]),
        "sales": _to_int(record.get("sales")),
        "pool": _to_int(record.get("poolmoney")),
        "first_prize_count": _to_int(first_prize.get("typenum")),
        "first_prize_amount": _to_int(first_prize.get("typemoney")),
        "second_prize_amount": _to_int(second_prize.get("typemoney")),
    }


def _validate(draws):
    if len(draws) != DRAW_COUNT:
        raise ValueError(f"接口返回 {len(draws)} 期，预期 {DRAW_COUNT} 期")
    if len({d["issue"] for d in draws}) != len(draws):
        raise ValueError("期号存在重复")
    for d in draws:
        if len(d["red"]) != 6 or len(set(d["red"])) != 6:
            raise ValueError(f"期号 {d['issue']} 红球数量异常")
        if not all(1 <= n <= 33 for n in d["red"]):
            raise ValueError(f"期号 {d['issue']} 红球号码越界")
        if not 1 <= d["blue"] <= 16:
            raise ValueError(f"期号 {d['issue']} 蓝球号码越界")


def fetch_latest_draws():
    request = urllib.request.Request(
        API_URL.format(count=DRAW_COUNT),
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            ),
            "Referer": "https://www.cwl.gov.cn/",
        },
    )
    context = ssl.create_default_context(cafile=certifi.where())
    with urllib.request.urlopen(request, timeout=10, context=context) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("state") != 0:
        raise ValueError(payload.get("message") or "接口返回异常")
    draws = [_normalize(r) for r in payload.get("result") or []]
    draws.sort(key=lambda d: d["issue"], reverse=True)
    _validate(draws)
    return draws


def load_cached():
    if not DATA_FILE.exists():
        return None
    with DATA_FILE.open(encoding="utf-8") as f:
        return json.load(f)


def _write(payload):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=DATA_FILE.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, DATA_FILE)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def refresh_latest():
    """启动时更新最新 300 期；失败时保留本地缓存并返回 False。"""
    try:
        draws = fetch_latest_draws()
    except Exception as exc:  # 网络/SSL/接口异常都退回缓存
        print(f"[data] 获取最新数据失败，继续使用本地缓存：{exc}")
        return False

    cached = load_cached()
    if (
        cached
        and cached.get("draws")
        and len(cached["draws"]) >= len(draws)
        and cached["draws"][0]["issue"] == draws[0]["issue"]
        and all("second_prize_amount" in d for d in cached["draws"])
    ):
        print(f"[data] 本地数据已是最新（最新 {draws[0]['issue']} 期）")
        return False

    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    payload = {
        "lottery": "双色球",
        "note": (
            f"数据来源：中国福利彩票官方开奖结果（最近 {len(draws)} 期，"
            f"更新于 {fetched_at}）。"
        ),
        "draws": draws,
    }
    _write(payload)
    print(f"[data] 已更新至最新 {len(draws)} 期（最新 {draws[0]['issue']} 期）")
    return True
