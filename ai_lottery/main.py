"""彩票分析软件入口：Flask 提供网页界面，左侧导航切换各彩票页面。"""

import threading
import webbrowser

from flask import Flask, redirect, url_for

from data_source import refresh_latest
from pages import daletou, shuangseqiu, zuqiu
from pages.plotly_utils import ensure_plotly_js

app = Flask(__name__)
app.register_blueprint(shuangseqiu.bp)
app.register_blueprint(daletou.bp)
app.register_blueprint(zuqiu.bp)
ensure_plotly_js(app)


@app.route("/")
def index():
    return redirect(url_for("shuangseqiu.page"))


@app.template_filter("yi")
def format_yi(value):
    return f"{value / 100_000_000:.2f} 亿"


@app.template_filter("wan")
def format_wan(value):
    return f"{value / 10_000:,.0f} 万"


@app.template_filter("money")
def format_money(value):
    return f"{value:,}"


if __name__ == "__main__":
    refresh_latest()
    url = "http://127.0.0.1:8000"
    threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    print(f"彩票分析软件已启动：{url}")
    app.run(host="127.0.0.1", port=8000, debug=False)
