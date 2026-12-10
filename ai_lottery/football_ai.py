"""DeepSeek 竞彩足球预测：保存密钥、构造提示词、解析概率结果。"""

import hashlib
import json
import os
import re
import ssl
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import certifi

BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "data" / "ai_config.json"
CACHE_FILE = BASE_DIR / "data" / "ai_cache.json"
API_URL = "https://api.deepseek.com/chat/completions"
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
CACHE_TTL = 6 * 3600
_CACHE = {}
_DISK_LOADED = False
_HAD_KEYS = {
    "胜": "胜", "主胜": "胜", "h": "胜", "3": "胜",
    "平": "平", "平局": "平", "d": "平", "1": "平",
    "负": "负", "客胜": "负", "a": "负", "0": "负",
}


def load_key():
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key:
        return key
    if CONFIG_FILE.exists():
        try:
            with CONFIG_FILE.open(encoding="utf-8") as f:
                return (json.load(f).get("deepseek_api_key") or "").strip()
        except Exception:
            return ""
    return ""


def save_key(key):
    key = (key or "").strip()
    if key and not 10 <= len(key) <= 200:
        raise ValueError("API Key 长度不正确")
    if not key:
        if CONFIG_FILE.exists():
            CONFIG_FILE.unlink()
        return
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(dir=CONFIG_FILE.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"deepseek_api_key": key}, f)
        os.replace(tmp_path, CONFIG_FILE)
        os.chmod(CONFIG_FILE, 0o600)
    except BaseException:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)
        raise


def key_status():
    key = load_key()
    if not key:
        return {"configured": False, "masked": ""}
    masked = f"{key[:4]}****{key[-4:]}" if len(key) > 12 else "****"
    return {"configured": True, "masked": masked}


def _implied(market):
    labels = {"h": "胜", "d": "平", "a": "负"}
    vals = []
    for key, label in labels.items():
        try:
            odd = float(market.get(key))
        except (TypeError, ValueError):
            continue
        if odd > 1:
            vals.append((label, 1 / odd))
    if not vals:
        return "未开售"
    total = sum(value for _, value in vals)
    return " / ".join(f"{label} {100 * value / total:.1f}%" for label, value in vals)


def _form_text(team):
    if not team or not team.get("form"):
        return f"{team['name'] if team else '未知'}：暂无近期战绩"
    rows = [
        f"{item['date']} {item.get('competition', '')} {item['venue']} {item['opponent']} {item['score']} {item['result']}"
        for item in team["form"]
    ]
    return (
        f"{team['name']}（{team.get('rank_label') or '联赛排名未知'}，"
        f"{team['summary']}，进{team['goals_for']}失{team['goals_against']}）："
        + "；".join(rows)
    )


def _h2h_text(h2h):
    if not h2h:
        return "暂无近几个赛季的欧冠交锋记录"
    return "；".join(
        f"{item['date']} {item['competition']} {item['home']} {item['score']} {item['away']}"
        for item in h2h
    )


def _labels(match):
    hafu = "、".join(item["label"] for item in match["hafu"])
    ttg = "、".join(item["label"] for item in match["ttg"])
    crs = "、".join(item["label"] for group in ("win", "draw", "loss") for item in match["crs"][group])
    return hafu, ttg, crs


def _prompt(match, history):
    hafu_labels, ttg_labels, crs_labels = _labels(match)
    hafu_odds = "、".join(f"{item['label']}={item['value']}" for item in match["hafu"])
    ttg_odds = "、".join(f"{item['label']}={item['value']}" for item in match["ttg"])
    crs_odds = "、".join(
        f"{item['label']}={item['value']}"
        for group in ("win", "draw", "loss")
        for item in match["crs"][group]
    )
    had_text = (
        f"胜 {match['had']['h']} / 平 {match['had']['d']} / 负 {match['had']['a']}"
        f"（隐含概率：{_implied(match['had'])}）"
        if match["had_available"] else "未开售"
    )
    hhad_text = (
        f"让球{match['hhad']['line']}：胜 {match['hhad']['h']} / 平 {match['hhad']['d']} / 负 {match['hhad']['a']}"
        f"（隐含概率：{_implied(match['hhad'])}）"
        if match["hhad_available"] else "未开售"
    )
    home_rank = " · ".join(x for x in (match.get("home_rank"), match.get("home_domestic_rank")) if x)
    away_rank = " · ".join(x for x in (match.get("away_rank"), match.get("away_domestic_rank")) if x)
    return f"""比赛：{match['num']} {match['league']}，{match['home']} vs {match['away']}，开赛 {match['date']} {match['time']}
排名：主队 {home_rank or '未知'}；客队 {away_rank or '未知'}
赔率：
- 胜平负：{had_text}
- 让球胜平负：{hhad_text}
- 半全场：{hafu_odds}
- 总进球：{ttg_odds}
- 比分：{crs_odds}
近期战绩（国内联赛及本赛季欧冠，最近 10 场）：
- {_form_text(history.get('home'))}
- {_form_text(history.get('away'))}
历史交锋：{_h2h_text(history.get('h2h'))}

请作为足球数据分析助手，独立估计各玩法概率。赔率隐含概率只作参考，不要照搬。只输出 json，不要输出 markdown、解释或多余文字。
要求：
1. 胜平负、让球胜平负各给出“胜/平/负”三个概率（0-100 的整数，三项之和为 100）；未开售则三项都填 0。
2. 半全场给出最可能的 3 个结果，标签只能用：{hafu_labels}
3. 总进球给出最可能的 3 个结果，标签只能用：{ttg_labels}
4. 比分给出最可能的 3 个结果，标签只能用：{crs_labels}
5. 其他玩法概率是绝对概率（不要求和为 100），按从高到低排列。
6. summary 用不超过 80 字的中文说明判断依据。
7. upset 给出一个可能的冷门结果：市场只能是“胜平负”或“让球胜平负”，label 必须是非首选的“胜/平/负”；没有合理冷门时 upset 返回 {{}}。

严格按以下 JSON 结构输出：
{{
  "had": {{"胜": 0, "平": 0, "负": 0}},
  "hhad": {{"胜": 0, "平": 0, "负": 0}},
  "hafu": [{{"label": "胜胜", "prob": 0}}, {{"label": "胜平", "prob": 0}}, {{"label": "平胜", "prob": 0}}],
  "ttg": [{{"label": "2", "prob": 0}}, {{"label": "3", "prob": 0}}, {{"label": "1", "prob": 0}}],
  "crs": [{{"label": "2:1", "prob": 0}}, {{"label": "1:0", "prob": 0}}, {{"label": "1:1", "prob": 0}}],
  "upset": {{"market": "胜平负", "label": "平", "prob": 0, "reason": "简短说明"}},
  "summary": "简短说明"
}}"""


def _call_deepseek(api_key, messages):
    body = {
        "model": MODEL,
        "messages": messages,
        "temperature": 0,
        "max_tokens": 800,
        "response_format": {"type": "json_object"},
    }
    context = ssl.create_default_context(cafile=certifi.where())
    last_error = None
    for attempt in range(2):
        request = urllib.request.Request(
            API_URL,
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=60, context=context) as response:
                payload = json.loads(response.read().decode("utf-8"))
            return payload["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = json.loads(exc.read().decode("utf-8")).get("error", {}).get("message", "")
            except Exception:
                pass
            if exc.code == 401:
                raise RuntimeError("API Key 无效或已失效") from exc
            if exc.code == 402:
                raise RuntimeError("DeepSeek 账户余额不足") from exc
            if exc.code in (429, 500, 502, 503) and attempt == 0:
                time.sleep(2)
                last_error = exc
                continue
            suffix = f"：{detail}" if detail else ""
            raise RuntimeError(f"DeepSeek 请求失败（HTTP {exc.code}）{suffix}") from exc
        except Exception as exc:
            last_error = exc
            if attempt == 0:
                time.sleep(1)
                continue
            raise RuntimeError(f"DeepSeek 请求失败：{exc}") from exc
    raise RuntimeError(f"DeepSeek 请求失败：{last_error}")


def _norm_label(label):
    text = str(label).strip().replace("：", ":").replace(" ", "")
    if re.fullmatch(r"\d+[-:]\d+", text):
        return text.replace("-", ":")
    return text.replace("/", "").replace("／", "").replace("-", "").replace("球", "")


def _prob(value):
    if isinstance(value, str):
        value = value.strip().replace("%", "")
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0
    return max(0, min(100, int(round(number))))


def _scale(values):
    numbers = [v for v in values if isinstance(v, (int, float))]
    if numbers and max(numbers) <= 1 and max(numbers) > 0:
        return [int(round(v * 100)) if isinstance(v, (int, float)) else v for v in values]
    return values


def _had_result(raw, available):
    if not available or not isinstance(raw, dict):
        return {}
    mapped = {}
    for key, value in raw.items():
        side = _HAD_KEYS.get(str(key).strip().lower())
        if side:
            mapped[side] = value
    values = _scale(list(mapped.values()))
    mapped = dict(zip(mapped.keys(), values))
    return {label: _prob(mapped.get(label, 0)) for label in ("胜", "平", "负")}


def _top(raw, allowed, limit=3):
    if isinstance(raw, dict):
        raw = [{"label": key, "prob": value} for key, value in raw.items()]
    if not isinstance(raw, list):
        return []
    best = {}
    probs = []
    items = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        label = _norm_label(item.get("label", ""))
        if label in allowed:
            items.append((label, item.get("prob")))
    scaled = _scale([value for _, value in items])
    for (label, _), value in zip(items, scaled):
        best[label] = max(best.get(label, 0), _prob(value))
    return [
        {"label": label, "prob": prob}
        for label, prob in sorted(best.items(), key=lambda item: -item[1])[:limit]
    ]


_UPSET_MARKETS = {
    "胜平负": "胜平负",
    "had": "胜平负",
    "让球胜平负": "让球胜平负",
    "让球": "让球胜平负",
    "hhad": "让球胜平负",
}
_UPSET_LABELS = {
    "胜": "胜", "主胜": "胜",
    "平": "平", "平局": "平",
    "负": "负", "客胜": "负",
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


def _build_upset(raw, had, hhad):
    markets = [("胜平负", had), ("让球胜平负", hhad)]

    def favorite(probs):
        return max(probs, key=probs.get) if probs else None

    reason = ""
    if isinstance(raw, dict):
        market_raw = str(raw.get("market") or "").strip()
        market = _UPSET_MARKETS.get(market_raw) or _UPSET_MARKETS.get(market_raw.lower())
        label = _UPSET_LABELS.get(str(raw.get("label") or "").strip())
        reason = str(raw.get("reason") or "")[:120]
        probs = dict(markets).get(market) or {}
        if (
            market
            and label
            and probs
            and label in probs
            and label != favorite(probs)
            and sum(probs.values()) > 0
        ):
            return {
                "market": market,
                "label": label,
                "prob": probs[label],
                "stars": _upset_stars(probs[label]),
                "reason": reason or "模型给出的冷门候选",
            }

    best = None
    for market, probs in markets:
        if not probs or sum(probs.values()) <= 0:
            continue
        top = favorite(probs)
        for label, prob in probs.items():
            if label == top:
                continue
            if best is None or prob > best[2]:
                best = (market, label, prob)
    if best and best[2] >= 15:
        return {
            "market": best[0],
            "label": best[1],
            "prob": best[2],
            "stars": _upset_stars(best[2]),
            "reason": "非首选结果中概率相对较高，需防范",
        }
    return None


def _parse(content, match):
    text = content.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.MULTILINE).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        found = re.search(r"\{.*\}", text, re.S)
        if not found:
            raise RuntimeError("模型返回内容不是有效 JSON")
        data = json.loads(found.group(0))

    hafu_allowed = {item["label"] for item in match["hafu"]}
    ttg_allowed = {item["label"] for item in match["ttg"]}
    crs_allowed = {item["label"] for group in ("win", "draw", "loss") for item in match["crs"][group]}
    had = _had_result(data.get("had"), match["had_available"])
    hhad = _had_result(data.get("hhad"), match["hhad_available"])
    return {
        "had": had,
        "hhad": hhad,
        "hafu": _top(data.get("hafu"), hafu_allowed),
        "ttg": _top(data.get("ttg"), ttg_allowed),
        "crs": _top(data.get("crs"), crs_allowed),
        "upset": _build_upset(data.get("upset"), had, hhad),
        "summary": str(data.get("summary") or "")[:200],
    }


def _cache_key(match):
    raw = "|".join(
        [
            MODEL,
            str(match.get("num") or ""),
            str(match.get("date") or ""),
            str(match.get("home") or ""),
            str(match.get("away") or ""),
        ]
    )
    return hashlib.md5(raw.encode("utf-8")).hexdigest()


def _load_disk_cache():
    global _DISK_LOADED
    if _DISK_LOADED:
        return
    _DISK_LOADED = True
    if not CACHE_FILE.exists():
        return
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        now = time.time()
        for key, entry in (payload.get("entries") or {}).items():
            if not isinstance(entry, dict):
                continue
            ts = entry.get("ts")
            result = entry.get("result")
            if isinstance(ts, (int, float)) and isinstance(result, dict) and now - ts < CACHE_TTL:
                _CACHE[key] = (ts, result)
    except Exception:
        pass


def _save_disk_cache():
    try:
        now = time.time()
        entries = {
            key: {"ts": ts, "result": result}
            for key, (ts, result) in _CACHE.items()
            if now - ts < CACHE_TTL
        }
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        tmp = CACHE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps({"entries": entries}, ensure_ascii=False), encoding="utf-8")
        tmp.replace(CACHE_FILE)
    except OSError:
        pass


def predict_match(match, history, api_key, force=False):
    _load_disk_cache()
    cache_key = _cache_key(match)
    cached = _CACHE.get(cache_key)
    if not force and cached and time.time() - cached[0] < CACHE_TTL:
        result = dict(cached[1])
        if "upset" not in result:
            result["upset"] = _build_upset(None, result.get("had") or {}, result.get("hhad") or {})
        elif isinstance(result.get("upset"), dict) and "stars" not in result["upset"]:
            result["upset"]["stars"] = _upset_stars(result["upset"].get("prob") or 0)
        return {**result, "cached": True}

    prompt = _prompt(match, history)
    content = _call_deepseek(
        api_key,
        [
            {"role": "system", "content": "你是专业的足球数据分析助手，只输出符合要求的 JSON。"},
            {"role": "user", "content": prompt},
        ],
    )
    result = _parse(content, match)
    result.update({"match_num": match["num"], "model": MODEL, "cached": False})
    _CACHE[cache_key] = (time.time(), result)
    _save_disk_cache()
    return result
