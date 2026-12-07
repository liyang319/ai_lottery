"""号码预测策略：基于历史统计生成候选号码，仅供娱乐参考。"""

import json
import os
import random
import tempfile
from collections import Counter
from pathlib import Path
from statistics import mean

RED_UNIVERSE = list(range(1, 34))
BLUE_UNIVERSE = list(range(1, 17))
PRIMES = {2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31}
HOT_WINDOW = 100
COMBINED_GROUPS = 5
STATE_FILE = Path(__file__).resolve().parent.parent / "data" / "tracking_state.json"


def _omissions(draws, numbers, key):
    """每个号码距今未出现的期数（0 表示最近一期刚开出）。"""
    last_seen = {}
    for index, draw in enumerate(draws):
        nums = draw["red"] if key == "red" else [draw["blue"]]
        for num in nums:
            last_seen.setdefault(num, index)
    return {num: last_seen.get(num, len(draws)) for num in numbers}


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


def _zones(red):
    counts = [0, 0, 0]
    for num in red:
        counts[0 if num <= 11 else 1 if num <= 22 else 2] += 1
    return counts


def _consecutive_pairs(red):
    present = set(red)
    return sum(1 for num in red if num + 1 in present)


def _ac_value(red):
    diffs = {b - a for i, a in enumerate(red) for b in red[i + 1:]}
    return len(diffs) - (len(red) - 1)


def _hits(actual, red, blue):
    return len(set(red) & set(actual["red"])), int(blue == actual["blue"])


def _prize_amount(actual, red, blue):
    """按双色球奖级规则计算单注奖金（元）。"""
    red_hits, blue_hit = _hits(actual, red, blue)
    if red_hits == 6:
        key = "first_prize_amount" if blue_hit else "second_prize_amount"
        return actual.get(key, 0)
    if red_hits == 5 and blue_hit:
        return 3000
    if red_hits == 5 or (red_hits == 4 and blue_hit):
        return 200
    if red_hits == 4 or (red_hits == 3 and blue_hit):
        return 10
    if blue_hit:
        return 5
    return 0


def _metrics(red):
    odd = sum(1 for num in red if num % 2 == 1)
    small = sum(1 for num in red if num <= 16)
    return {
        "sum": sum(red),
        "odd": odd,
        "small": small,
        "zones": _zones(red),
        "span": red[-1] - red[0],
        "ac": _ac_value(red),
    }


def build_predictions(draws):
    latest_issue = draws[0]["issue"]
    latest_red = set(draws[0]["red"])
    recent = draws[:HOT_WINDOW]

    red_freq = Counter(num for draw in recent for num in draw["red"])
    blue_freq = Counter(draw["blue"] for draw in recent)
    red_omit = _omissions(draws, RED_UNIVERSE, "red")
    blue_omit = _omissions(draws, BLUE_UNIVERSE, "blue")
    avg_sum = round(mean(sum(draw["red"]) for draw in draws))

    hot_weights = [1 + 2.0 * red_freq.get(num, 0) for num in RED_UNIVERSE]
    cold_weights = [1 + 1.5 * red_omit[num] for num in RED_UNIVERSE]
    blue_weights = [1 + 2.0 * blue_freq.get(num, 0) for num in BLUE_UNIVERSE]

    def blue_weighted(rng):
        return _weighted_sample(rng, BLUE_UNIVERSE, blue_weights, 1)[0]

    def hot_blue():
        return max(BLUE_UNIVERSE, key=lambda num: (blue_freq.get(num, 0), -num))

    def cold_blue():
        return max(BLUE_UNIVERSE, key=lambda num: (blue_omit[num], -num))

    def uniform_red(rng):
        return sorted(rng.sample(RED_UNIVERSE, 6))

    def hot_red(rng):
        return _weighted_sample(rng, RED_UNIVERSE, hot_weights, 6)

    def cold_red(rng):
        return _weighted_sample(rng, RED_UNIVERSE, cold_weights, 6)

    specs = [
        (
            "hot",
            "热号加权",
            "统计型",
            "近 100 期出现频率越高，被选中概率越大",
            lambda rng: hot_red(rng),
            None,
            "hot",
        ),
        (
            "cold",
            "冷号回补",
            "统计型",
            "按遗漏期数加权，久未开出的号码权重更高",
            lambda rng: cold_red(rng),
            None,
            "cold",
        ),
        (
            "tail",
            "尾数分散",
            "统计型",
            "6 个红球尾数互不相同，降低同尾聚集",
            uniform_red,
            lambda red: len({num % 10 for num in red}) == 6,
            None,
        ),
        (
            "road",
            "012 路均衡",
            "统计型",
            "按除以 3 的余数分组，0/1/2 路各 2 个",
            uniform_red,
            lambda red: all(sum(1 for num in red if num % 3 == rest) == 2 for rest in (0, 1, 2)),
            None,
        ),
        (
            "prime",
            "质合均衡",
            "统计型",
            "质数号 3 个，其余 3 个",
            uniform_red,
            lambda red: sum(1 for num in red if num in PRIMES) == 3,
            None,
        ),
        (
            "parity",
            "奇偶均衡",
            "结构型",
            "奇数与偶数比例固定 3:3",
            uniform_red,
            lambda red: sum(1 for num in red if num % 2 == 1) == 3,
            None,
        ),
        (
            "size",
            "大小均衡",
            "结构型",
            "小号 01-16 与大号 17-33 各 3 个",
            uniform_red,
            lambda red: sum(1 for num in red if num <= 16) == 3,
            None,
        ),
        (
            "zone",
            "三区均衡",
            "结构型",
            "01-11 / 12-22 / 23-33 每个区间各 2 个",
            uniform_red,
            lambda red: _zones(red) == [2, 2, 2],
            None,
        ),
        (
            "sum",
            "和值居中",
            "结构型",
            f"红球和值控制在历史平均值 {avg_sum} 附近（±15）",
            uniform_red,
            lambda red: abs(sum(red) - avg_sum) <= 15,
            None,
        ),
        (
            "span",
            "跨度适中",
            "结构型",
            "最大号与最小号的跨度控制在 20-30",
            uniform_red,
            lambda red: 20 <= red[-1] - red[0] <= 30,
            None,
        ),
        (
            "consecutive",
            "连号控制",
            "结构型",
            "最多保留 1 组连号",
            uniform_red,
            lambda red: _consecutive_pairs(red) <= 1,
            None,
        ),
        (
            "repeat",
            "重号控制",
            "结构型",
            "与上期开奖号码最多重复 1 个",
            uniform_red,
            lambda red: len(set(red) & latest_red) <= 1,
            None,
        ),
        (
            "ac",
            "AC 值过滤",
            "结构型",
            "AC 值 ≥ 7，号码离散度更高",
            uniform_red,
            lambda red: _ac_value(red) >= 7,
            None,
        ),
        (
            "unpopular",
            "避开大众组合",
            "选号型",
            "生日号 01-12 最多 1 个、无连号、且包含 32/33",
            uniform_red,
            lambda red: sum(1 for num in red if num <= 12) <= 1
            and _consecutive_pairs(red) == 0
            and any(num >= 32 for num in red),
            None,
        ),
    ]

    strategies = []
    for key, name, category, description, sampler, predicate, blue_mode in specs:
        rng = random.Random(f"{latest_issue}:{key}")
        red = sampler(rng) if predicate is None else _search(rng, lambda: sampler(rng), predicate)
        if blue_mode == "hot":
            blue = hot_blue()
        elif blue_mode == "cold":
            blue = cold_blue()
        else:
            blue = blue_weighted(rng)
        strategies.append(
            {
                "name": name,
                "category": category,
                "tag_class": {"统计型": "stat", "结构型": "struct", "选号型": "pick"}[category],
                "description": description,
                "red": red,
                "blue": blue,
                **_metrics(red),
            }
        )

    max_freq = max(red_freq.values()) or 1
    max_omit = max(red_omit.values()) or 1
    combined_weights = [
        1 + 0.6 * red_freq.get(num, 0) / max_freq + 0.4 * red_omit[num] / max_omit
        for num in RED_UNIVERSE
    ]
    max_blue_freq = max(blue_freq.values()) or 1
    max_blue_omit = max(blue_omit.values()) or 1
    combined_blue_weights = [
        1 + 0.6 * blue_freq.get(num, 0) / max_blue_freq + 0.4 * blue_omit[num] / max_blue_omit
        for num in BLUE_UNIVERSE
    ]

    rng = random.Random(f"{latest_issue}:combined")
    combined = []
    seen = set()
    for _ in range(20000):
        if len(combined) >= COMBINED_GROUPS:
            break
        red = _weighted_sample(rng, RED_UNIVERSE, combined_weights, 6)
        if tuple(red) in seen:
            continue
        odd = sum(1 for num in red if num % 2 == 1)
        small = sum(1 for num in red if num <= 16)
        zones = _zones(red)
        if not (avg_sum - 35 <= sum(red) <= avg_sum + 35):
            continue
        if not 2 <= odd <= 4 or not 2 <= small <= 4 or min(zones) == 0:
            continue
        if red[-1] - red[0] < 18:
            continue
        if _consecutive_pairs(red) > 1 or len(set(red) & latest_red) > 2:
            continue
        seen.add(tuple(red))
        blue = _weighted_sample(rng, BLUE_UNIVERSE, combined_blue_weights, 1)[0]
        combined.append({"red": red, "blue": blue, **_metrics(red)})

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
        with STATE_FILE.open(encoding="utf-8") as f:
            state = json.load(f)
        if isinstance(state, dict) and state.get("start_issue"):
            state.setdefault("last_evaluated_issue", None)
            state.setdefault("periods", 0)
            state.setdefault("totals", {})
            return state
    except Exception as exc:
        print(f"[prediction] 读取累计状态失败，将重新开始：{exc}")
    return None


def _save_tracking(state):
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=STATE_FILE.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, STATE_FILE)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def _period_prizes(draws, index):
    predicted = build_predictions(draws[index + 1:])
    actual = draws[index]
    prizes = {
        strategy["name"]: _prize_amount(actual, strategy["red"], strategy["blue"])
        for strategy in predicted["strategies"]
    }
    prizes["综合推荐"] = sum(
        _prize_amount(actual, group["red"], group["blue"])
        for group in predicted["combined"]
    )
    return prizes


def _update_tracking(draws):
    """首次运行起逐期结算，只累加程序追踪开始后产生的上期奖金。"""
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
    pending.sort(reverse=True)  # 从旧到新依次结算

    if pending:
        for index in pending:
            for name, amount in _period_prizes(draws, index).items():
                state["totals"][name] = state["totals"].get(name, 0) + amount
            state["periods"] += 1
            state["last_evaluated_issue"] = draws[index]["issue"]
        _save_tracking(state)

    return state


def build_prediction_view(draws):
    """组装上期/本期预测号码及对应奖金。"""
    current = build_predictions(draws)
    previous = build_predictions(draws[1:])
    tracking = _update_tracking(draws)
    actual = draws[0]

    previous_by_name = {item["name"]: item for item in previous["strategies"]}
    strategies = []
    for strategy in current["strategies"]:
        prev = previous_by_name[strategy["name"]]
        red_hits, blue_hit = _hits(actual, prev["red"], prev["blue"])
        strategies.append(
            {
                **strategy,
                "previous_red": prev["red"],
                "previous_blue": prev["blue"],
                "current_prize": _prize_amount(actual, prev["red"], prev["blue"]),
                "current_red_hits": red_hits,
                "current_blue_hit": blue_hit,
                "cumulative_prize": tracking["totals"].get(strategy["name"], 0),
            }
        )

    combined = []
    for current_group, previous_group in zip(current["combined"], previous["combined"]):
        red_hits, blue_hit = _hits(actual, previous_group["red"], previous_group["blue"])
        combined.append(
            {
                **current_group,
                "previous_red": previous_group["red"],
                "previous_blue": previous_group["blue"],
                "current_prize": _prize_amount(
                    actual, previous_group["red"], previous_group["blue"]
                ),
                "previous_red_hits": red_hits,
                "previous_blue_hit": blue_hit,
            }
        )

    return {
        "latest_issue": actual["issue"],
        "strategies": strategies,
        "combined": combined,
        "combined_current_prize": sum(group["current_prize"] for group in combined),
        "combined_cumulative_prize": tracking["totals"].get("综合推荐", 0),
        "tracked_periods": tracking["periods"],
        "avg_sum": current["avg_sum"],
    }
