"""超级大乐透预测策略与奖金追踪。"""

import json
import os
import random
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean

FRONT_UNIVERSE = list(range(1, 36))
BACK_UNIVERSE = list(range(1, 13))
PRIMES = {2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31}
HOT_WINDOW = 100
COMBINED_GROUPS = 5
STATE_FILE = Path(__file__).resolve().parent.parent / "data" / "dlt_tracking_state.json"


def _omissions(draws, numbers, key):
    last_seen = {}
    for index, draw in enumerate(draws):
        nums = draw[key]
        for number in nums:
            last_seen.setdefault(number, index)
    return {number: last_seen.get(number, len(draws)) for number in numbers}


def _weighted_sample(rng, population, weights, count):
    pool = list(zip(population, weights))
    chosen = []
    for _ in range(count):
        total = sum(weight for _, weight in pool)
        point = rng.random() * total
        acc = 0.0
        for index, (value, weight) in enumerate(pool):
            acc += weight
            if point <= acc:
                chosen.append(value)
                pool.pop(index)
                break
        else:
            chosen.append(pool[-1][0])
            pool.pop()
    return sorted(chosen)


def _search(rng, sampler, predicate, attempts=4000):
    fallback = None
    for _ in range(attempts):
        nums = sampler()
        fallback = nums
        if predicate(nums):
            return nums
    return fallback


def _zones(front):
    counts = [0, 0, 0]
    for number in front:
        counts[0 if number <= 12 else 1 if number <= 24 else 2] += 1
    return counts


def _consecutive_pairs(front):
    present = set(front)
    return sum(1 for number in front if number + 1 in present)


def _ac_value(front):
    diffs = {b - a for i, a in enumerate(front) for b in front[i + 1:]}
    return len(diffs) - (len(front) - 1)


def _hits(actual, front, back):
    return len(set(front) & set(actual["front"])), len(set(back) & set(actual["back"]))


def _fixed_amounts(actual):
    high_pool = (actual.get("pool") or 0) >= 800_000_000
    return {
        "third": 6666 if high_pool else 5000,
        "fourth": 380 if high_pool else 300,
        "fifth": 200 if high_pool else 150,
        "sixth": 18 if high_pool else 15,
        "seventh": 7 if high_pool else 5,
    }


def _prize_amount(actual, front, back):
    front_hits, back_hits = _hits(actual, front, back)
    if front_hits == 5 and back_hits == 2:
        return actual.get("first_prize_amount", 0)
    if front_hits == 5 and back_hits == 1:
        return actual.get("second_prize_amount", 0)
    fixed = _fixed_amounts(actual)
    if (front_hits == 5 and back_hits == 0) or (front_hits == 4 and back_hits == 2):
        return fixed["third"]
    if front_hits == 4 and back_hits == 1:
        return fixed["fourth"]
    if (front_hits == 4 and back_hits == 0) or (front_hits == 3 and back_hits == 2):
        return fixed["fifth"]
    if (front_hits == 3 and back_hits == 1) or (front_hits == 2 and back_hits == 2):
        return fixed["sixth"]
    if (front_hits == 3 and back_hits == 0) or (front_hits == 2 and back_hits == 1) \
            or (front_hits == 1 and back_hits == 2) or (front_hits == 0 and back_hits == 2):
        return fixed["seventh"]
    return 0


def _metrics(front):
    odd = sum(1 for number in front if number % 2 == 1)
    small = sum(1 for number in front if number <= 17)
    return {
        "sum": sum(front),
        "odd": odd,
        "small": small,
        "zones": _zones(front),
        "span": front[-1] - front[0],
        "ac": _ac_value(front),
    }


def build_predictions(draws):
    latest_issue = draws[0]["issue"]
    latest_front = set(draws[0]["front"])
    recent = draws[:HOT_WINDOW]

    front_freq = Counter(number for draw in recent for number in draw["front"])
    back_freq = Counter(number for draw in recent for number in draw["back"])
    front_omit = _omissions(draws, FRONT_UNIVERSE, "front")
    back_omit = _omissions(draws, BACK_UNIVERSE, "back")
    avg_sum = round(mean(sum(draw["front"]) for draw in draws))

    hot_front_weights = [1 + 2.0 * front_freq.get(number, 0) for number in FRONT_UNIVERSE]
    cold_front_weights = [1 + 1.5 * front_omit[number] for number in FRONT_UNIVERSE]
    front_weights = [1 + 1.2 * front_freq.get(number, 0) for number in FRONT_UNIVERSE]
    hot_back_weights = [1 + 2.0 * back_freq.get(number, 0) for number in BACK_UNIVERSE]
    cold_back_weights = [1 + 1.5 * back_omit[number] for number in BACK_UNIVERSE]

    def uniform_front(rng):
        return sorted(rng.sample(FRONT_UNIVERSE, 5))

    def hot_front(rng):
        return _weighted_sample(rng, FRONT_UNIVERSE, hot_front_weights, 5)

    def cold_front(rng):
        return _weighted_sample(rng, FRONT_UNIVERSE, cold_front_weights, 5)

    def uniform_back(rng):
        return sorted(rng.sample(BACK_UNIVERSE, 2))

    def weighted_back(rng, weights):
        return _weighted_sample(rng, BACK_UNIVERSE, weights, 2)

    specs = [
        ("hot", "热号加权", "统计型", "近 100 期前后区出现频率越高，权重越大", hot_front,
         None, lambda rng: weighted_back(rng, hot_back_weights)),
        ("cold", "冷号回补", "统计型", "按遗漏期数加权，久未开出的号码权重更高", cold_front,
         None, lambda rng: weighted_back(rng, cold_back_weights)),
        ("tail", "尾数分散", "统计型", "前区 5 个号码尾数互不相同", uniform_front,
         lambda front: len({number % 10 for number in front}) == 5, None),
        ("road", "012 路均衡", "统计型", "前区除 3 余数分布为 2:2:1", uniform_front,
         lambda front: max(sum(1 for n in front if n % 3 == r) for r in (0, 1, 2))
         - min(sum(1 for n in front if n % 3 == r) for r in (0, 1, 2)) <= 1, None),
        ("prime", "质合均衡", "统计型", "前区质数号 2-3 个", uniform_front,
         lambda front: 2 <= sum(1 for n in front if n in PRIMES) <= 3, None),
        ("parity", "奇偶均衡", "结构型", "前区奇数 2-3 个", uniform_front,
         lambda front: 2 <= sum(1 for n in front if n % 2 == 1) <= 3, None),
        ("size", "大小均衡", "结构型", "小号 01-17 与大号 18-35 各 2-3 个", uniform_front,
         lambda front: 2 <= sum(1 for n in front if n <= 17) <= 3, None),
        ("zone", "三区均衡", "结构型", "三个区间各至少 1 个，最多 2 个", uniform_front,
         lambda front: min(_zones(front)) >= 1 and max(_zones(front)) <= 2, None),
        ("sum", "和值居中", "结构型", f"前区和值控制在历史平均值 {avg_sum} 附近（±15）", uniform_front,
         lambda front: abs(sum(front) - avg_sum) <= 15, None),
        ("span", "跨度适中", "结构型", "前区跨度控制在 20-30", uniform_front,
         lambda front: 20 <= front[-1] - front[0] <= 30, None),
        ("consecutive", "连号控制", "结构型", "最多保留 1 组连号", uniform_front,
         lambda front: _consecutive_pairs(front) <= 1, None),
        ("repeat", "重号控制", "结构型", "与上期前区最多重复 1 个", uniform_front,
         lambda front: len(set(front) & latest_front) <= 1, None),
        ("ac", "AC 值过滤", "结构型", "AC 值 ≥ 4，号码离散度更高", uniform_front,
         lambda front: _ac_value(front) >= 4, None),
        ("unpopular", "避开大众组合", "选号型", "生日号 01-12 最多 1 个、无连号、且包含 33-35", uniform_front,
         lambda front: sum(1 for n in front if n <= 12) <= 1
         and _consecutive_pairs(front) == 0
         and any(n >= 33 for n in front), None),
    ]

    strategies = []
    for key, name, category, description, sampler, predicate, back_sampler in specs:
        rng = random.Random(f"{latest_issue}:{key}")
        front = sampler(rng) if predicate is None else _search(rng, lambda: sampler(rng), predicate)
        back = back_sampler(rng) if back_sampler else uniform_back(rng)
        strategies.append({
            "name": name,
            "category": category,
            "tag_class": {"统计型": "stat", "结构型": "struct", "选号型": "pick"}[category],
            "description": description,
            "front": front,
            "back": back,
            **_metrics(front),
        })

    max_front_freq = max(front_freq.values()) or 1
    max_front_omit = max(front_omit.values()) or 1
    combined_front_weights = [
        1 + 0.6 * front_freq.get(number, 0) / max_front_freq + 0.4 * front_omit[number] / max_front_omit
        for number in FRONT_UNIVERSE
    ]
    max_back_freq = max(back_freq.values()) or 1
    max_back_omit = max(back_omit.values()) or 1
    combined_back_weights = [
        1 + 0.6 * back_freq.get(number, 0) / max_back_freq + 0.4 * back_omit[number] / max_back_omit
        for number in BACK_UNIVERSE
    ]

    rng = random.Random(f"{latest_issue}:combined")
    combined = []
    seen = set()
    for _ in range(30000):
        if len(combined) >= COMBINED_GROUPS:
            break
        front = _weighted_sample(rng, FRONT_UNIVERSE, combined_front_weights, 5)
        if tuple(front) in seen:
            continue
        odd = sum(1 for number in front if number % 2 == 1)
        small = sum(1 for number in front if number <= 17)
        zones = _zones(front)
        if not (avg_sum - 35 <= sum(front) <= avg_sum + 35):
            continue
        if not 2 <= odd <= 3 or not 2 <= small <= 3 or min(zones) == 0 or max(zones) > 2:
            continue
        if front[-1] - front[0] < 18:
            continue
        if _consecutive_pairs(front) > 1 or len(set(front) & latest_front) > 2:
            continue
        seen.add(tuple(front))
        back = _weighted_sample(rng, BACK_UNIVERSE, combined_back_weights, 2)
        combined.append({"front": front, "back": back, **_metrics(front)})

    return {
        "issue": latest_issue,
        "strategies": strategies,
        "combined": combined,
        "avg_sum": avg_sum,
    }


def _load_tracking():
    if not STATE_FILE.exists():
        return None
    try:
        with STATE_FILE.open(encoding="utf-8") as file:
            state = json.load(file)
        if isinstance(state, dict) and state.get("start_issue"):
            state.setdefault("last_evaluated_issue", None)
            state.setdefault("periods", 0)
            state.setdefault("totals", {})
            return state
    except Exception as exc:
        print(f"[dlt] 读取累计状态失败，将重新开始：{exc}")
    return None


def _save_tracking(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=STATE_FILE.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as file:
            json.dump(state, file, ensure_ascii=False, indent=2)
        os.replace(tmp_path, STATE_FILE)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _period_prizes(draws, index):
    predicted = build_predictions(draws[index + 1:])
    actual = draws[index]
    prizes = {
        strategy["name"]: _prize_amount(actual, strategy["front"], strategy["back"])
        for strategy in predicted["strategies"]
    }
    prizes["综合推荐"] = sum(
        _prize_amount(actual, group["front"], group["back"])
        for group in predicted["combined"]
    )
    return prizes


def _update_tracking(draws):
    latest_issue = draws[0]["issue"]
    state = _load_tracking()
    if state is None:
        state = {
            "start_issue": latest_issue,
            "last_evaluated_issue": None,
            "periods": 0,
            "totals": {},
        }
        last_value = None
    else:
        last = state.get("last_evaluated_issue")
        last_value = int(last) if last else None

    pending = []
    for index, draw in enumerate(draws):
        issue_value = int(draw["issue"])
        if last_value is None:
            if issue_value >= int(state["start_issue"]):
                pending.append(index)
        elif issue_value > last_value:
            pending.append(index)
    pending.sort(reverse=True)

    if pending:
        for index in pending:
            for name, amount in _period_prizes(draws, index).items():
                state["totals"][name] = state["totals"].get(name, 0) + amount
            state["periods"] += 1
            state["last_evaluated_issue"] = draws[index]["issue"]
        _save_tracking(state)
    return state


def build_prediction_view(draws):
    current = build_predictions(draws)
    previous = build_predictions(draws[1:])
    tracking = _update_tracking(draws)
    actual = draws[0]

    previous_by_name = {item["name"]: item for item in previous["strategies"]}
    strategies = []
    for strategy in current["strategies"]:
        prev = previous_by_name[strategy["name"]]
        front_hits, back_hits = _hits(actual, prev["front"], prev["back"])
        strategies.append({
            **strategy,
            "previous_front": prev["front"],
            "previous_back": prev["back"],
            "current_prize": _prize_amount(actual, prev["front"], prev["back"]),
            "current_front_hits": front_hits,
            "current_back_hits": back_hits,
            "cumulative_prize": tracking["totals"].get(strategy["name"], 0),
        })

    combined = []
    for current_group, previous_group in zip(current["combined"], previous["combined"]):
        front_hits, back_hits = _hits(actual, previous_group["front"], previous_group["back"])
        combined.append({
            **current_group,
            "previous_front": previous_group["front"],
            "previous_back": previous_group["back"],
            "current_prize": _prize_amount(actual, previous_group["front"], previous_group["back"]),
            "previous_front_hits": front_hits,
            "previous_back_hits": back_hits,
        })

    return {
        "latest_issue": actual["issue"],
        "strategies": strategies,
        "combined": combined,
        "combined_current_prize": sum(group["current_prize"] for group in combined),
        "combined_cumulative_prize": tracking["totals"].get("综合推荐", 0),
        "tracked_periods": tracking["periods"],
        "avg_sum": current["avg_sum"],
    }
