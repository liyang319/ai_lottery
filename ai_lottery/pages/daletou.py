"""超级大乐透页面：历史开奖、号码统计、预测与奖金追踪。"""

from collections import Counter
from statistics import mean

import plotly.graph_objects as go
from flask import Blueprint, render_template

from dlt_source import load_cached
from draw_schedule import DALETOU, format_next_draw

from .dlt_prediction import build_prediction_view
from .plotly_utils import apply_theme, fig_to_html

bp = Blueprint("daletou", __name__)

RECENT_COUNT = 5
FONT_FAMILY = "PingFang SC, Microsoft YaHei, Noto Sans SC, sans-serif"
RATIO_ORDER = ["0:5", "1:4", "2:3", "3:2", "4:1", "5:0"]
RATIO_COLORS = ["#ef4444", "#f97316", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6"]
SIZE_COLORS = ["#0ea5e9", "#06b6d4", "#14b8a6", "#10b981", "#f59e0b", "#ef4444"]


def _front_frequency_chart(draws):
    counts = Counter(number for draw in draws for number in draw["front"])
    x = list(range(1, 36))
    y = [counts.get(number, 0) for number in x]
    fig = go.Figure(
        go.Bar(
            x=[f"{number:02d}" for number in x],
            y=y,
            marker=dict(color="#ef4444"),
            hovertemplate="前区 %{x}：%{y} 次<extra></extra>",
        )
    )
    apply_theme(fig, y_title="出现次数")
    fig.update_layout(xaxis=dict(dtick=1))
    return fig_to_html(fig, "frontFreqChart")


def _back_frequency_chart(draws):
    counts = Counter(number for draw in draws for number in draw["back"])
    x = list(range(1, 13))
    y = [counts.get(number, 0) for number in x]
    fig = go.Figure(
        go.Bar(
            x=[f"{number:02d}" for number in x],
            y=y,
            marker=dict(color="#3b82f6"),
            hovertemplate="后区 %{x}：%{y} 次<extra></extra>",
        )
    )
    apply_theme(fig, y_title="出现次数")
    fig.update_layout(xaxis=dict(dtick=1))
    return fig_to_html(fig, "backFreqChart")


def _sum_trend_chart(draws):
    ordered = list(reversed(draws))
    issues = [draw["issue"] for draw in ordered]
    sums = [sum(draw["front"]) for draw in ordered]
    avg_sum = mean(sums)
    colors = ["#3b82f6" if index >= len(sums) - RECENT_COUNT else "#ef4444" for index in range(len(sums))]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=issues,
            y=sums,
            mode="lines",
            line=dict(color="#ef4444", width=2.5, shape="spline", smoothing=0.6),
            fill="tozeroy",
            fillcolor="rgba(239,68,68,0.1)",
            hoverinfo="skip",
            showlegend=False,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=issues,
            y=sums,
            mode="markers",
            marker=dict(color=colors, size=7, line=dict(color="#ffffff", width=1)),
            hovertemplate="第 %{x} 期<br>前区和值 %{y}<extra></extra>",
            showlegend=False,
        )
    )
    fig.add_trace(
        go.Scatter(
            x=issues,
            y=[avg_sum] * len(issues),
            mode="lines",
            name=f"平均值 {avg_sum:.1f}",
            line=dict(color="#94a3b8", width=2, dash="dash"),
            hovertemplate="平均值 %{y:.1f}<extra></extra>",
        )
    )
    apply_theme(fig, y_title="前区和值")
    fig.update_layout(
        margin=dict(l=48, r=20, t=38, b=42),
        legend=dict(orientation="h", yanchor="bottom", y=1, x=1, xanchor="right", font=dict(size=11)),
    )
    fig.update_xaxes(tickangle=-45, nticks=11)
    fig.update_yaxes(range=[max(0, min(sums) - 10), max(sums) + 10])
    return fig_to_html(fig, "sumTrendChart")


def _donut_chart(labels, values, colors, div_id, hover_template):
    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.55,
            marker=dict(colors=colors, line=dict(color="#ffffff", width=2)),
            textinfo="percent",
            textfont=dict(size=12, color="#ffffff"),
            hovertemplate=hover_template,
            sort=False,
        )
    )
    fig.update_layout(
        height=340,
        margin=dict(l=20, r=20, t=18, b=84),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FONT_FAMILY, size=12, color="#475569"),
        legend=dict(orientation="h", yanchor="top", y=-0.03, x=0.5, xanchor="center"),
    )
    return fig_to_html(fig, div_id)


def _zone_chart(draws):
    zones = [0, 0, 0]
    for draw in draws:
        for number in draw["front"]:
            zones[0 if number <= 12 else 1 if number <= 24 else 2] += 1
    return _donut_chart(
        ["一区 01-12", "二区 13-24", "三区 25-35"],
        zones,
        ["#fca5a5", "#ef4444", "#991b1b"],
        "zoneChart",
        "%{label}<br>共出现 %{value} 个前区号<extra></extra>",
    )


def _ratio_chart(counter, first_label, second_label, colors, div_id):
    present = [(ratio, counter[ratio], colors[index]) for index, ratio in enumerate(RATIO_ORDER) if counter.get(ratio)]
    labels = [f"{ratio} ({first_label}:{second_label})" for ratio, _, _ in present]
    values = [count for _, count, _ in present]
    return _donut_chart(
        labels,
        values,
        [color for _, _, color in present],
        div_id,
        "%{label}<br>%{value} 期（占比 %{percent}）<extra></extra>",
    )


def _odd_even_chart(draws):
    counter = Counter()
    for draw in draws:
        odd = sum(1 for number in draw["front"] if number % 2 == 1)
        counter[f"{odd}:{5 - odd}"] += 1
    return _ratio_chart(counter, "奇", "偶", RATIO_COLORS, "oddEvenChart")


def _big_small_chart(draws):
    counter = Counter()
    for draw in draws:
        small = sum(1 for number in draw["front"] if number <= 17)
        counter[f"{small}:{5 - small}"] += 1
    return _ratio_chart(counter, "小", "大", SIZE_COLORS, "bigSmallChart")


@bp.route("/daletou")
def page():
    payload = load_cached()
    if not payload:
        return render_template(
            "placeholder.html",
            active="dlt",
            lottery_name="超级大乐透",
            accent="orange",
            description="暂无大乐透历史数据，请重启程序自动获取。",
        )

    draws = payload["draws"]
    latest = draws[0]
    recent = draws[:RECENT_COUNT]
    front_counts = Counter(number for draw in draws for number in draw["front"])
    back_counts = Counter(number for draw in draws for number in draw["back"])
    hottest_front = max(front_counts, key=lambda number: (front_counts[number], -number))
    hottest_back = max(back_counts, key=lambda number: (back_counts[number], -number))
    stats = {
        "total": len(draws),
        "hottest_front": hottest_front,
        "hottest_front_count": front_counts[hottest_front],
        "hottest_back": hottest_back,
        "hottest_back_count": back_counts[hottest_back],
        "avg_sum": round(mean(sum(draw["front"]) for draw in draws), 1),
    }
    table_rows = [{**draw, "sum": sum(draw["front"])} for draw in draws]

    return render_template(
        "daletou.html",
        active="dlt",
        latest=latest,
        recent=recent,
        stats=stats,
        table_rows=table_rows,
        note=payload.get("note", ""),
        prediction=build_prediction_view(draws),
        front_chart=_front_frequency_chart(draws),
        back_chart=_back_frequency_chart(draws),
        sum_chart=_sum_trend_chart(draws),
        zone_chart=_zone_chart(draws),
        odd_even_chart=_odd_even_chart(draws),
        big_small_chart=_big_small_chart(draws),
        next_draw=format_next_draw(DALETOU),
    )
