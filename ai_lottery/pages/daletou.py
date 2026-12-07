"""超级大乐透页面：占位，后续实现数据分析功能。"""

from flask import Blueprint, render_template

bp = Blueprint("daletou", __name__)


@bp.route("/daletou")
def page():
    return render_template(
        "placeholder.html",
        active="dlt",
        lottery_name="超级大乐透",
        accent="orange",
        description="大乐透历史开奖、号码走势与统计分析功能正在开发中。",
    )
