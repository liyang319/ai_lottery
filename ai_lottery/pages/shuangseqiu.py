"""双色球页面：历史开奖数据、最近 5 期号码与统计分析图表。"""

import json
from collections import Counter
from statistics import mean

import plotly.graph_objects as go
from flask import Blueprint, render_template

from data_source import DATA_FILE
from draw_schedule import SHUANGSEQIU, format_next_draw

from .plotly_utils import apply_theme, fig_to_html
from .prediction import build_prediction_view

bp = Blueprint("shuangseqiu", __name__)

RECENT_COUNT = 5


def load_payload():
    with DATA_FILE.open(encoding="utf-8") as f:
        return json.load(f)


def _red_frequency_chart(draws):
    counts = Counter(n for d in draws for n in d["red"])
    x = list(range(1, 34))
    y = [counts.get(n, 0) for n in x]
    fig = go.Figure(
        go.Bar(
            x=x,
            y=y,
            marker=dict(color="#ef4444", line=dict(width=0)),
            hovertemplate="红球 %{x}：%{y} 次<extra></extra>",
        )
    )
    fig.update_traces(marker_cornerradius=4)
    apply_theme(fig, y_title="出现次数")
    return fig_to_html(fig, "redFreqChart")


def _blue_frequency_chart(draws):
    counts = Counter(d["blue"] for d in draws)
    x = list(range(1, 17))
    y = [counts.get(n, 0) for n in x]
    fig = go.Figure(
        go.Bar(
            x=x,
            y=y,
            marker=dict(color="#3b82f6", line=dict(width=0)),
            hovertemplate="蓝球 %{x}：%{y} 次<extra></extra>",
        )
    )
    fig.update_traces(marker_cornerradius=4)
    apply_theme(fig, y_title="出现次数")
    return fig_to_html(fig, "blueFreqChart")


def _sum_trend_chart(draws):
    ordered = list(reversed(draws))  # 旧 -> 新
    issues = [d["issue"] for d in ordered]
    sums = [sum(d["red"]) for d in ordered]
    avg_sum = mean(sums)
    colors = ["#3b82f6" if i >= len(sums) - RECENT_COUNT else "#ef4444" for i in range(len(sums))]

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
            hovertemplate="第 %{x} 期<br>红球和值 %{y}<extra></extra>",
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
    apply_theme(fig, y_title="红球和值")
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
        font=dict(
            family="PingFang SC, Microsoft YaHei, Noto Sans SC, sans-serif",
            size=12,
            color="#475569",
        ),
        legend=dict(orientation="h", yanchor="top", y=-0.03, x=0.5, xanchor="center"),
    )
    return fig_to_html(fig, div_id)


def _zone_chart(draws):
    zones = [0, 0, 0]
    for d in draws:
        for n in d["red"]:
            zones[0 if n <= 11 else 1 if n <= 22 else 2] += 1
    return _donut_chart(
        ["一区 01-11", "二区 12-22", "三区 23-33"],
        zones,
        ["#fca5a5", "#ef4444", "#991b1b"],
        "zoneChart",
        "%{label}<br>共出现 %{value} 个红球<extra></extra>",
    )


RATIO_ORDER = ["0:6", "1:5", "2:4", "3:3", "4:2", "5:1", "6:0"]
RATIO_COLORS = ["#ef4444", "#f97316", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899"]
SIZE_COLORS = ["#0ea5e9", "#06b6d4", "#14b8a6", "#10b981", "#f59e0b", "#f97316", "#ef4444"]


def _ratio_chart(counter, first_label, second_label, colors, div_id):
    present = [(r, counter[r], colors[i]) for i, r in enumerate(RATIO_ORDER) if counter.get(r)]
    labels = [f"{r} ({first_label}:{second_label})" for r, _, _ in present]
    values = [count for _, count, _ in present]
    return _donut_chart(
        labels,
        values,
        [color for _, _, color in present],
        div_id,
        "%{label}<br>%{value} 期（占比 %{percent}）<extra></extra>",
    )


def _odd_even_chart(draws):
    counter = Counter(sum(1 for n in d["red"] if n % 2 == 1) for d in draws)
    ratios = {f"{odd}:{6 - odd}": count for odd, count in counter.items()}
    return _ratio_chart(ratios, "奇", "偶", RATIO_COLORS, "oddEvenChart")


def _big_small_chart(draws):
    counter = Counter(sum(1 for n in d["red"] if n <= 16) for d in draws)
    ratios = {f"{small}:{6 - small}": count for small, count in counter.items()}
    return _ratio_chart(ratios, "小", "大", SIZE_COLORS, "bigSmallChart")


@bp.route("/shuangseqiu")
def page():
    payload = load_payload()
    draws = payload["draws"]  # 新 -> 旧

    red_counts = Counter(n for d in draws for n in d["red"])
    blue_counts = Counter(d["blue"] for d in draws)
    hottest_red, hottest_red_count = max(red_counts.items(), key=lambda kv: (kv[1], -kv[0]))
    hottest_blue, hottest_blue_count = max(blue_counts.items(), key=lambda kv: (kv[1], -kv[0]))

    stats = {
        "total": len(draws),
        "hottest_red": hottest_red,
        "hottest_red_count": hottest_red_count,
        "hottest_blue": hottest_blue,
        "hottest_blue_count": hottest_blue_count,
        "avg_sum": round(mean(sum(d["red"]) for d in draws), 1),
    }

    table_rows = []
    for d in draws:
        table_rows.append({**d, "sum": sum(d["red"])})

    return render_template(
        "shuangseqiu.html",
        active="ssq",
        note=payload.get("note", ""),
        latest=draws[0],
        recent=draws[:RECENT_COUNT],
        table_rows=table_rows,
        stats=stats,
        red_chart=_red_frequency_chart(draws),
        blue_chart=_blue_frequency_chart(draws),
        sum_chart=_sum_trend_chart(draws),
        zone_chart=_zone_chart(draws),
        odd_even_chart=_odd_even_chart(draws),
        big_small_chart=_big_small_chart(draws),
        prediction=build_prediction_view(draws),
        next_draw=format_next_draw(SHUANGSEQIU),
    )
