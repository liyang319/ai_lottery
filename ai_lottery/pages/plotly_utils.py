"""Plotly 图表工具：本地缓存 JS 资源，离线也能渲染图表。"""

import os

from plotly.offline import get_plotlyjs

VENDOR_FILE = os.path.join("vendor", "plotly.min.js")


def ensure_plotly_js(app):
    """首次运行时把 plotly.min.js 写入 static/vendor，避免依赖外部 CDN。"""
    path = os.path.join(app.static_folder, VENDOR_FILE)
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(get_plotlyjs())
    return VENDOR_FILE


def fig_to_html(fig, div_id):
    return fig.to_html(
        full_html=False,
        include_plotlyjs=False,
        div_id=div_id,
        config={"displayModeBar": False, "responsive": True},
    )


def apply_theme(fig, height=320, y_title=None):
    fig.update_layout(
        height=height,
        margin=dict(l=48, r=20, t=18, b=42),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(
            family="PingFang SC, Microsoft YaHei, Noto Sans SC, sans-serif",
            size=12,
            color="#475569",
        ),
        hoverlabel=dict(bgcolor="#1e293b", font_color="#f8fafc", bordercolor="#1e293b"),
        bargap=0.25,
    )
    fig.update_xaxes(
        showgrid=False,
        linecolor="#e2e8f0",
        tickfont=dict(color="#94a3b8"),
        zeroline=False,
    )
    fig.update_yaxes(
        gridcolor="#eef2f7",
        linecolor="#e2e8f0",
        tickfont=dict(color="#94a3b8"),
        zeroline=False,
        title=dict(text=y_title, font=dict(size=11, color="#94a3b8")) if y_title else None,
    )
    return fig
