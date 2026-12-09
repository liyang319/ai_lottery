"""开奖日程：计算下一次开奖时间（北京时间）。"""

from datetime import datetime, time, timedelta

WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

SHUANGSEQIU = {"weekdays": {1, 3, 6}, "hour": 21, "minute": 15}  # 周二、四、日
DALETOU = {"weekdays": {0, 2, 5}, "hour": 21, "minute": 25}  # 周一、三、六


def next_draw(weekdays, hour, minute, now=None):
    now = now or datetime.now()
    for offset in range(0, 8):
        day = (now + timedelta(days=offset)).date()
        candidate = datetime.combine(day, time(hour, minute))
        if candidate > now and day.weekday() in weekdays:
            return candidate
    return None


def format_next_draw(schedule, now=None):
    draw = next_draw(schedule["weekdays"], schedule["hour"], schedule["minute"], now)
    if not draw:
        return "待定"
    return f"{draw:%Y-%m-%d} {WEEKDAY_CN[draw.weekday()]} {draw:%H:%M}"
