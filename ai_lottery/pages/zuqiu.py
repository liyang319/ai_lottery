"""足彩页面：展示竞彩足球当前可竞猜的比赛场次与赔率。"""

from flask import Blueprint, jsonify, render_template, request

import football_ai
from football_history import build_history, enrich_domestic_ranks
from football_source import get_current_matches

bp = Blueprint("zuqiu", __name__)


@bp.route("/zuqiu")
def page():
    force = request.args.get("refresh") == "1"
    data = None
    error = None
    try:
        data = get_current_matches(force=force)
        enrich_domestic_ranks(data["groups"])
    except Exception as exc:
        error = str(exc)
    return render_template("zuqiu.html", active="zc", data=data, error=error)


@bp.route("/zuqiu/history")
def history():
    home = (request.args.get("home") or "").strip()
    away = (request.args.get("away") or "").strip()
    if not home or not away or len(home) > 40 or len(away) > 40:
        return jsonify({"error": "参数错误"}), 400
    try:
        return jsonify(build_history(home, away))
    except Exception as exc:
        return jsonify({"error": f"获取历史数据失败：{exc}"}), 500


@bp.route("/zuqiu/ai/config")
def ai_config():
    return jsonify(football_ai.key_status())


@bp.route("/zuqiu/ai/key", methods=["POST"])
def ai_save_key():
    payload = request.get_json(silent=True) or {}
    try:
        football_ai.save_key(payload.get("key", ""))
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return jsonify(football_ai.key_status())


@bp.route("/zuqiu/ai/predict", methods=["POST"])
def ai_predict():
    api_key = football_ai.load_key()
    if not api_key:
        return jsonify({"error": "请先保存 DeepSeek API Key"}), 400
    payload = request.get_json(silent=True) or {}
    match_num = str(payload.get("match_num") or "").strip()
    force = bool(payload.get("force"))
    if not match_num:
        return jsonify({"error": "缺少比赛编号"}), 400
    data = get_current_matches()
    match = next(
        (m for group in data["groups"] for m in group["matches"] if m["num"] == match_num),
        None,
    )
    if not match:
        return jsonify({"error": "未找到该场比赛，请刷新页面后重试"}), 404
    history = build_history(match["home"], match["away"])
    try:
        return jsonify(football_ai.predict_match(match, history, api_key, force=force))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502
