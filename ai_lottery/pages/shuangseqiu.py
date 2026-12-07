"""双色球页面：历史开奖数据、最近 5 期号码与统计分析图表。"""

import json
from collections import Counter
from pathlib import Path
from statistics import mean

import plotly.graph_objects as go
from flask import Blueprint, render_template

from .plotly_utils import apply_theme, fig_to_html

bp = Blueprint("shuangseqiu", __name__)

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "shuangseqiu.json"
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
    colors = ["#3b82f6" if i >= len(sums) - RECENT_COUNT else "#ef4444" for i in range(len(sums))]

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=issues,
            y=sums,
            mode="lines",
            line=dict(color="#ef4444", width=2, shape="spline", smoothing=0.6),
            fill="tozeroy",
            fillcolor="rgba(239,68,68,0.07)",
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
    apply_theme(fig, y_title="红球和值")
    fig.update_xaxes(tickangle=-45, nticks=11)
    fig.update_yaxes(rangemode="tozero")
    return fig_to_html(fig, "sumTrendChart")


def _zone_chart(draws):
    zones = [0, 0, 0]
    for d in draws:
        for n in d["red"]:
            zones[0 if n <= 11 else 1 if n <= 22 else 2] += 1
    fig = go.Figure(
        go.Pie(
            labels=["一区 01-11", "二区 12-22", "三区 23-33"],
            values=zones,
            hole=0.55,
            marker=dict(colors=["#fca5a5", "#ef4444", "#991b1b"]),
            textinfo="percent",
            textfont=dict(size=12, color="#ffffff"),
            hovertemplate="%{label}<br>共出现 %{value} 个红球<extra></extra>",
            sort=False,
        )
    )
    fig.update_layout(
        height=320,
        margin=dict(l=20, r=20, t=18, b=20),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family="PingFang SC, Microsoft YaHei, Noto Sans SC, sans-serif",
            size=12,
            color="#475569",
        ),
        legend=dict(orientation="h", yanchor="bottom", y=-0.12, x=0.5, xanchor="center"),
    )
    return fig_to_html(fig, "zoneChart")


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
    )
