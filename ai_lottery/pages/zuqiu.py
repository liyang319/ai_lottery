"""足彩页面：展示竞彩足球当前可竞猜的比赛场次与赔率。"""

from flask import Blueprint, render_template, request

from football_source import get_current_matches

bp = Blueprint("zuqiu", __name__)


@bp.route("/zuqiu")
def page():
    force = request.args.get("refresh") == "1"
    data = None
    error = None
    try:
        data = get_current_matches(force=force)
    except Exception as exc:
        error = str(exc)
    return render_template("zuqiu.html", active="zc", data=data, error=error)
