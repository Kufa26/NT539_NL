"""V4 answer presentation with metric and query provenance."""
from nl2promql.answer import render


def render_natural(data, unit, eval_time, warnings=(), *, metrics=(), window_seconds=0, query=""):
    """Render an evidence-bound Vietnamese summary and include an auditable trace."""
    result = render(data, unit, eval_time, warnings)
    context = ["thời điểm %s" % eval_time]
    if metrics:
        context.append("metric %s" % ", ".join(metrics))
    if window_seconds:
        context.append("cửa sổ %s giây" % window_seconds)
    result["message"] = "Kết quả tại %s. %s" % (", ".join(context), result["message"])
    result["trace"] = {"promql": query, "metrics": list(metrics), "window_seconds": window_seconds}
    return result
