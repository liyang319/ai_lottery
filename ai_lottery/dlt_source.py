"""超级大乐透数据源：从中国体彩官方接口获取最近 300 期并缓存。"""

import json
import os
import ssl
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path

import certifi

DATA_FILE = Path(__file__).resolve().parent / "data" / "dlt.json"
API_URL = (
    "https://webapi.sporttery.cn/gateway/lottery/getHistoryPageListV1.qry"
    "?gameNo=85&provinceId=0&pageSize=100&isVerify=1&pageNo={page}"
)
DRAW_COUNT = 300
PAGE_SIZE = 100


def _to_int(value):
    if value is None:
        return 0
    text = str(value).replace(",", "").strip()
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        return 0


def _normalize(record):
    numbers = [int(value) for value in record.get("lotteryDrawResult", "").split()]
    prizes = {item.get("prizeLevel"): item for item in record.get("prizeLevelList") or []}
    first = prizes.get("一等奖") or {}
    second = prizes.get("二等奖") or {}
    return {
        "issue": str(record.get("lotteryDrawNum", "")).strip(),
        "date": str(record.get("lotteryDrawTime", "")).strip(),
        "front": sorted(numbers[:5]),
        "back": sorted(numbers[5:7]),
        "sales": _to_int(record.get("totalSaleAmount")),
        "pool": _to_int(record.get("poolBalanceAfterdraw") or record.get("poolBalance")),
        "first_prize_count": _to_int(first.get("stakeCount")),
        "first_prize_amount": _to_int(first.get("stakeAmountFormat") or first.get("stakeAmount")),
        "second_prize_count": _to_int(second.get("stakeCount")),
        "second_prize_amount": _to_int(second.get("stakeAmountFormat") or second.get("stakeAmount")),
    }


def _validate(draws):
    if len(draws) != DRAW_COUNT:
        raise ValueError(f"接口返回 {len(draws)} 期，预期 {DRAW_COUNT} 期")
    if len({item["issue"] for item in draws}) != len(draws):
        raise ValueError("期号存在重复")
    for item in draws:
        if len(item["front"]) != 5 or len(set(item["front"])) != 5:
            raise ValueError(f"期号 {item['issue']} 前区数量异常")
        if len(item["back"]) != 2 or len(set(item["back"])) != 2:
            raise ValueError(f"期号 {item['issue']} 后区数量异常")
        if not all(1 <= number <= 35 for number in item["front"]):
            raise ValueError(f"期号 {item['issue']} 前区号码越界")
        if not all(1 <= number <= 12 for number in item["back"]):
            raise ValueError(f"期号 {item['issue']} 后区号码越界")


def fetch_latest_draws():
    context = ssl.create_default_context(cafile=certifi.where())
    draws = []
    for page in range(1, DRAW_COUNT // PAGE_SIZE + 1):
        request = urllib.request.Request(
            API_URL.format(page=page),
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
                ),
                "Referer": "https://www.sporttery.cn/",
                "Origin": "https://www.sporttery.cn",
            },
        )
        with urllib.request.urlopen(request, timeout=20, context=context) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if not payload.get("success"):
            raise ValueError(payload.get("errorMessage") or "大乐透接口返回异常")
        draws.extend(_normalize(item) for item in (payload.get("value") or {}).get("list") or [])

    unique = {}
    for item in draws:
        unique[item["issue"]] = item
    result = sorted(unique.values(), key=lambda item: item["issue"], reverse=True)[:DRAW_COUNT]
    _validate(result)
    return result


def load_cached():
    if not DATA_FILE.exists():
        return None
    with DATA_FILE.open(encoding="utf-8") as file:
        return json.load(file)


def _write(payload):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=DATA_FILE.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(payload, file, ensure_ascii=False, indent=2)
        os.replace(tmp_path, DATA_FILE)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def refresh_latest():
    """启动时更新最新 300 期；失败时保留本地缓存。"""
    try:
        draws = fetch_latest_draws()
    except Exception as exc:
        print(f"[dlt] 获取最新数据失败，继续使用本地缓存：{exc}")
        return False

    cached = load_cached()
    if (
        cached
        and cached.get("draws")
        and len(cached["draws"]) >= len(draws)
        and cached["draws"][0]["issue"] == draws[0]["issue"]
    ):
        print(f"[dlt] 本地数据已是最新（最新 {draws[0]['issue']} 期）")
        return False

    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    payload = {
        "lottery": "超级大乐透",
        "note": (
            f"数据来源：中国体育彩票官方开奖结果（最近 {len(draws)} 期，"
            f"更新于 {fetched_at}）。"
        ),
        "draws": draws,
    }
    _write(payload)
    print(f"[dlt] 已更新至最新 {len(draws)} 期（最新 {draws[0]['issue']} 期）")
    return True
