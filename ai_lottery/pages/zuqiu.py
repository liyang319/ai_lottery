"""足彩页面：占位，后续实现赛事与数据分析功能。"""

from flask import Blueprint, render_template

bp = Blueprint("zuqiu", __name__)


@bp.route("/zuqiu")
def page():
    return render_template(
        "placeholder.html",
        active="zc",
        lottery_name="足彩",
        accent="green",
        description="足彩赛事、赔率与数据分析功能正在开发中。",
    )
