"""足彩页面：展示竞彩足球当前可竞猜的比赛场次与赔率。"""

from flask import Blueprint, jsonify, render_template, request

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
