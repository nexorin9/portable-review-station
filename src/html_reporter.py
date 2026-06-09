"""
HTML 可视化看板生成器
生成科室级HTML可视化看板，含雷达图（各维度得分）、条形图（指标差距）、整改清单表格
支持浏览器直接打开
"""
import json
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List

from .database import get_db_path, get_connection
from .scoring_engine import (
    get_department_summary,
    get_top_gaps,
    calculate_priority,
    DepartmentSummary,
    DimensionScore,
    IndicatorScore,
)


def _get_db_path_safe() -> str:
    """获取数据库路径，带安全检查"""
    try:
        return get_db_path()
    except Exception:
        return "data/review.db"


def _get_score_class(total_score: float, total_max_score: float) -> str:
    """根据总分返回颜色类名"""
    if total_max_score <= 0:
        return ""
    ratio = total_score / total_max_score
    if ratio >= 0.8:
        return "green"
    elif ratio >= 0.6:
        return "yellow"
    else:
        return "red"


def _get_pass_rate_class(pass_rate: float) -> str:
    """根据达标率返回颜色类名"""
    if pass_rate >= 80:
        return "green"
    elif pass_rate >= 60:
        return "yellow"
    else:
        return "red"


def _get_gap_color(gap: float, max_gap: float) -> str:
    """根据差距分返回Chart.js颜色"""
    if max_gap <= 0:
        return "rgba(72, 187, 120, 0.8)"
    ratio = gap / max_gap
    if ratio < 0.3:
        return "rgba(72, 187, 120, 0.8)"  # green
    elif ratio < 0.6:
        return "rgba(236, 201, 75, 0.8)"   # yellow
    else:
        return "rgba(252, 129, 129, 0.8)" # red


def generate_radar_data(department: str, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    生成雷达图数据（各维度得分）

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        包含 labels 和 scores 的字典
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    summary = get_department_summary(department, db_path)
    if not summary:
        return {"labels": [], "scores": [], "maxScores": []}

    labels = []
    scores = []
    max_scores = []

    for dim in summary.dimensions:
        labels.append(dim.dimension_name)
        if dim.total_max_score > 0:
            score_rate = (dim.self_score / dim.total_max_score) * 100
        else:
            score_rate = 0
        scores.append(round(score_rate, 1))
        max_scores.append(100)  # 满分线始终是100%

    return {
        "labels": labels,
        "scores": scores,
        "maxScores": max_scores
    }


def generate_gap_bars_data(department: str, top_n: int = 15, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    生成指标差距条形图数据

    Args:
        department: 科室名称
        top_n: 显示前N项差距指标
        db_path: 数据库路径

    Returns:
        包含 labels, gaps, colors 的字典
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    gaps = get_top_gaps(department, top_n, db_path)
    if not gaps:
        return {"labels": [], "gaps": [], "colors": []}

    # 计算最大差距用于颜色映射
    max_gap = max(g.gap for g in gaps) if gaps else 1

    labels = []
    gaps_list = []
    colors = []

    for g in gaps:
        # 截断长名称
        name = g.name if len(g.name) <= 20 else g.name[:18] + "..."
        labels.append(f"{g.code}: {name}")
        gaps_list.append(round(g.gap, 1))
        colors.append(_get_gap_color(g.gap, max_gap))

    return {
        "labels": labels,
        "gaps": gaps_list,
        "colors": colors
    }


def generate_priority_table(department: str, top_n: int = 20, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    生成整改优先级表格数据

    Args:
        department: 科室名称
        top_n: 显示前N项
        db_path: 数据库路径

    Returns:
        优先级条目列表
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    priorities = calculate_priority(department, db_path)
    if not priorities:
        return []

    rows = []
    for idx, item in enumerate(priorities[:top_n], 1):
        # 确定优先级等级
        if idx <= 3:
            priority_class = "priority-1"
            priority_label = "高"
        elif idx <= 7:
            priority_class = "priority-2"
            priority_label = "中"
        else:
            priority_class = "priority-3"
            priority_label = "低"

        rows.append({
            "rank": idx,
            "priority_class": priority_class,
            "priority_label": priority_label,
            "code": item.code,
            "name": item.name,
            "dimension_name": item.dimension_name,
            "gap": round(item.gap, 1),
            "priority_score": round(item.priority, 4)
        })

    return rows


def generate_dimension_table(department: str, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    生成维度得分表格数据

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        维度条目列表
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    summary = get_department_summary(department, db_path)
    if not summary:
        return []

    rows = []
    for dim in summary.dimensions:
        #达标率颜色
        if dim.pass_rate >= 80:
            pass_class = "gap-low"
            pass_label = f"{dim.pass_rate:.1f}%"
        elif dim.pass_rate >= 60:
            pass_class = "gap-medium"
            pass_label = f"{dim.pass_rate:.1f}%"
        else:
            pass_class = "gap-high"
            pass_label = f"{dim.pass_rate:.1f}%"

        rows.append({
            "dimension_name": dim.dimension_name,
            "weight": dim.weight,
            "self_score": round(dim.self_score, 1),
            "total_max_score": round(dim.total_max_score, 1),
            "pass_class": pass_class,
            "pass_label": pass_label
        })

    return rows


def _render_html_from_template(
    department: str,
    template_path: str,
    output_path: str,
    db_path: Optional[str] = None
) -> None:
    """使用模板渲染HTML报告"""

    if db_path is None:
        db_path = _get_db_path_safe()

    summary = get_department_summary(department, db_path)
    if not summary:
        raise ValueError(f"科室 '{department}' 不存在或暂无自评数据")

    # 收集数据
    radar_data = generate_radar_data(department, db_path)
    gap_bar_data = generate_gap_bars_data(department, 15, db_path)
    priority_rows = generate_priority_table(department, 20, db_path)
    dimension_rows = generate_dimension_table(department, db_path)

    #读取模板
    with open(template_path, "r", encoding="utf-8") as f:
        template = f.read()

    # 构建优先级表格行
    priority_html = ""
    for row in priority_rows:
        priority_html += f"""
        <tr>
            <td><span class="priority-badge {row['priority_class']}">{row['priority_label']}</span></td>
            <td>{row['code']}</td>
            <td>{row['name']}</td>
            <td>{row['dimension_name']}</td>
            <td>{row['gap']}</td>
            <td>{row['priority_score']}</td>
        </tr>
        """

    # 构建维度表格行
    dimension_html = ""
    for row in dimension_rows:
        dimension_html += f"""
        <tr>
            <td>{row['dimension_name']}</td>
            <td>{row['weight']}</td>
            <td>{row['self_score']}</td>
            <td>{row['total_max_score']}</td>
            <td><span class="gap-indicator {row['pass_class']}">{row['pass_label']}</span></td>
        </tr>
        """

    # 替换占位符
    html_content = template.replace("{{title}}", department)
    html_content = html_content.replace("{{generated_at}}", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    html_content = html_content.replace("{{total_score}}", f"{summary.total_score:.1f} / {summary.total_max_score:.1f}")
    html_content = html_content.replace("{{total_score_class}}", _get_score_class(summary.total_score, summary.total_max_score))
    html_content = html_content.replace("{{pass_rate}}", f"{summary.pass_rate:.1f}")
    html_content = html_content.replace("{{pass_rate_class}}", _get_pass_rate_class(summary.pass_rate))
    html_content = html_content.replace("{{overall_gap}}", f"{summary.overall_gap:.1f}")
    html_content = html_content.replace("{{dimension_count}}", str(len(summary.dimensions)))
    html_content = html_content.replace("{{radar_chart_data}}", json.dumps(radar_data))
    html_content = html_content.replace("{{gap_bar_chart_data}}", json.dumps(gap_bar_data))
    html_content = html_content.replace("{{priority_rows}}", priority_html)
    html_content = html_content.replace("{{dimension_rows}}", dimension_html)

    # 写入文件
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)


def render_html_report(department: str, output_path: str, db_path: Optional[str] = None) -> None:
    """
   渲染HTML报告并保存

    Args:
        department: 科室名称
        output_path: 输出HTML文件路径
        db_path: 数据库路径
    """
    # 获取项目根目录
    project_root = Path(__file__).parent.parent
    template_path = project_root / "templates" / "report_template.html"

    if not template_path.exists():
        raise FileNotFoundError(f"模板文件不存在: {template_path}")

    _render_html_from_template(department, str(template_path), output_path, db_path)


def open_in_browser(html_path: str) -> None:
    """
    用默认浏览器打开HTML文件

    Args:
        html_path: HTML文件路径
    """
    html_path = Path(html_path).resolve()
    if not html_path.exists():
        raise FileNotFoundError(f"文件不存在: {html_path}")

    url = f"file://{html_path}"
    webbrowser.open(url)


def generate_html_report(department: str, output_path: Optional[str] = None, open_browser: bool = False, db_path: Optional[str] = None) -> str:
    """
    生成HTML报告的主函数

    Args:
        department: 科室名称
        output_path: 输出路径（默认为 data/{department}_report.html）
        open_browser: 是否自动打开浏览器
        db_path: 数据库路径

    Returns:
        生成的HTML文件路径
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    if output_path is None:
        project_root = Path(__file__).parent.parent
        data_dir = project_root / "data"
        data_dir.mkdir(exist_ok=True)
        safe_name = department.replace(" ", "_").replace("/", "_")
        output_path = str(data_dir / f"{safe_name}_report.html")

    render_html_report(department, output_path, db_path)

    if open_browser:
        open_in_browser(output_path)

    return output_path


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        dept = sys.argv[1]
        output = sys.argv[2] if len(sys.argv) > 2 else None
        path = generate_html_report(dept, output, open_browser=True)
        print(f"HTML报告已生成: {path}")
    else:
        print("用法: python html_reporter.py <科室名称> [输出路径]")