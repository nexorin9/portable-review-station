"""
Rich CLI 彩色报告生成器
使用 Rich 库生成科室级自评彩色报告，含总分、各维度得分条形图、差距最大项、整改优先级清单
"""
from typing import Optional
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.progress import Progress, BarColumn, TextColumn, MofNCompleteColumn, SpinnerColumn
from rich.text import Text
from rich.box import ROUNDED, SIMPLE
from rich.align import Align

from .database import get_db_path, get_connection
from .scoring_engine import (
    get_department_summary,
    get_top_gaps,
    calculate_priority,
    DepartmentSummary,
    IndicatorScore,
    DimensionScore
)


console = Console()


def _get_db_path_safe() -> str:
    """获取数据库路径，带安全检查"""
    try:
        return get_db_path()
    except Exception:
        return "data/review.db"


def _get_console_color(pass_rate: float) -> str:
    """根据达标率返回颜色"""
    if pass_rate >= 80:
        return "green"
    elif pass_rate >= 60:
        return "yellow"
    else:
        return "red"


def _get_gap_color(gap: float, max_gap: float) -> str:
    """根据差距分返回颜色"""
    ratio = gap / max_gap if max_gap > 0 else 0
    if ratio < 0.3:
        return "green"
    elif ratio < 0.6:
        return "yellow"
    else:
        return "red"


def render_summary(department: str, db_path: Optional[str] = None) -> Panel:
    """
    使用 Rich Panel 渲染总分与整体进度

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        Rich Panel 对象
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    summary = get_department_summary(department, db_path)
    if not summary:
        return Panel(
            f"[red]科室 '{department}' 不存在或暂无自评数据[/red]",
            title="科室自评摘要",
            border_style="red"
        )

    pass_rate_color = _get_console_color(summary.pass_rate)

    # 构建摘要内容
    content_lines = [
        f"[bold cyan]总分:[/bold cyan] {summary.total_score:.1f} / {summary.total_max_score:.1f}",
        f"[bold cyan]达标率:[/bold cyan] [{pass_rate_color}]{summary.pass_rate:.1f}%[/{pass_rate_color}]",
        f"[bold cyan]总体差距:[/bold cyan] {summary.overall_gap:.1f} 分",
    ]

    # 添加进度条
    progress_ratio = summary.total_score / summary.total_max_score if summary.total_max_score > 0 else 0
    progress_bar = f"[{'green' if progress_ratio >= 0.8 else 'yellow' if progress_ratio >= 0.6 else 'red'}]{'█' * int(progress_ratio * 20)}{'░' * (20 - int(progress_ratio * 20))}[/]"
    content_lines.append(f"\n{progress_bar} {progress_ratio * 100:.1f}%")

    content = "\n".join(content_lines)

    return Panel(
        content,
        title=f"[bold]{department} - 自评摘要[/bold]",
        subtitle=f"共 {len(summary.dimensions)} 个维度",
        border_style="cyan",
        box=ROUNDED,
        padding=(1, 2)
    )


def render_dimension_scores(department: str, db_path: Optional[str] = None) -> Table:
    """
    使用 Rich Table + ProgressBar 展示各维度得分

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        Rich Table 对象
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    summary = get_department_summary(department, db_path)
    if not summary:
        table = Table(title="维度得分", box=ROUNDED, show_header=True)
        table.add_column("维度", style="cyan")
        table.add_column("得分", justify="right")
        table.add_column("进度", min_width=20)
        table.add_column("达标率", justify="right")
        table.add_row("[red]暂无数据[/red]", "-", "-", "-")
        return table

    table = Table(
        title="各维度得分详情",
        box=ROUNDED,
        show_header=True,
        header_style="bold magenta"
    )
    table.add_column("维度", style="cyan", min_width=15)
    table.add_column("权重", justify="center", style="dim")
    table.add_column("得分", justify="right", style="green")
    table.add_column("满分", justify="right", style="dim")
    table.add_column("进度", min_width=20)
    table.add_column("差距", justify="right", style="yellow")
    table.add_column("达标率", justify="right")

    for dim in summary.dimensions:
        if dim.total_max_score > 0:
            ratio = dim.self_score / dim.total_max_score
            progress = f"[{'green' if ratio >= 0.8 else 'yellow' if ratio >= 0.6 else 'red'}]{'█' * int(ratio * 15)}{'░' * (15 - int(ratio * 15))}[/]"
            pass_rate_str = f"[{_get_console_color(dim.pass_rate)}]{dim.pass_rate:.1f}%[/{_get_console_color(dim.pass_rate)}]"
        else:
            progress = "[dim]░░░░░░░░░░░░░░░[/dim]"
            pass_rate_str = "[dim]N/A[/dim]"

        table.add_row(
            dim.dimension_name,
            f"{dim.weight:.1f}",
            f"[green]{dim.self_score:.1f}[/green]",
            f"[dim]{dim.total_max_score:.1f}[/dim]",
            progress,
            f"[yellow]{dim.gap:.1f}[/yellow]",
            pass_rate_str
        )

    return table


def render_top_gaps(department: str, top_n: int = 10, db_path: Optional[str] = None) -> Table:
    """
    列出差距最大的指标项

    Args:
        department: 科室名称
        top_n: 显示前N项
        db_path: 数据库路径

    Returns:
        Rich Table 对象
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    gaps = get_top_gaps(department, top_n, db_path)

    table = Table(
        title=f"差距最大的 {len(gaps)} 项指标",
        box=ROUNDED,
        show_header=True,
        header_style="bold red"
    )
    table.add_column("序号", justify="center", style="dim", width=4)
    table.add_column("编码", style="cyan", width=8)
    table.add_column("指标名称", style="white", min_width=20)
    table.add_column("维度", style="dim", min_width=10)
    table.add_column("差距", justify="right", style="red", width=8)
    table.add_column("满分", justify="right", style="dim", width=6)
    table.add_column("自评", justify="right", style="yellow", width=6)

    for idx, gap_item in enumerate(gaps, 1):
        table.add_row(
            f"[dim]{idx}[/dim]",
            gap_item.code,
            gap_item.name,
            f"[dim]{gap_item.dimension_name}[/dim]",
            f"[red]{gap_item.gap:.1f}[/red]",
            f"[dim]{gap_item.max_score:.1f}[/dim]",
            f"[yellow]{gap_item.self_score if gap_item.self_score is not None else 'N/A'}[/yellow]"
        )

    if not gaps:
        table.add_row("[dim]1[/dim]", "-", "[dim]暂无差距数据[/dim]", "-", "-", "-", "-")

    return table


def render_priority_list(department: str, db_path: Optional[str] = None) -> Table:
    """
    整改优先级清单（优先级、科室、指标、分差）

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        Rich Table 对象
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    priorities = calculate_priority(department, db_path)

    table = Table(
        title="整改优先级清单",
        box=ROUNDED,
        show_header=True,
        header_style="bold yellow"
    )
    table.add_column("优先级", justify="center", style="bold", width=8)
    table.add_column("编码", style="cyan", width=8)
    table.add_column("指标名称", style="white", min_width=20)
    table.add_column("维度", style="dim", min_width=10)
    table.add_column("差距分", justify="right", style="red", width=8)
    table.add_column("优先级得分", justify="right", style="yellow", width=10)

    for idx, item in enumerate(priorities, 1):
        if idx <= 3:
            priority_label = f"[bold bright_green]{idx}[/]"
        elif idx <= 7:
            priority_label = f"[bold bright_yellow]{idx}[/]"
        else:
            priority_label = f"[bold bright_red]{idx}[/]"
        table.add_row(
            priority_label,
            item.code,
            item.name,
            f"[dim]{item.dimension_name}[/dim]",
            f"[red]{item.gap:.1f}[/red]",
            f"[yellow]{item.priority:.4f}[/yellow]"
        )

    if not priorities:
        table.add_row("[dim]1[/dim]", "-", "[dim]暂无优先级数据[/dim]", "-", "-", "-")

    return table


def render_assessment_info(department: str, db_path: Optional[str] = None) -> Panel:
    """
    渲染评估信息（评估时间、评估人等）

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        Rich Panel 对象
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 获取科室ID
    cursor.execute("SELECT id FROM departments WHERE name = ?", (department,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return Panel("[dim]暂无评估信息[/dim]", title="评估信息", border_style="dim")

    dept_id = row["id"]

    # 获取最新评估时间
    cursor.execute("""
        SELECT MAX(assessed_at) as last_assessed,
               COUNT(*) as total_records,
               COUNT(DISTINCT assessor) as assessor_count
        FROM assessment_records
        WHERE department_id = ?
    """, (dept_id,))
    info = cursor.fetchone()
    conn.close()

    if not info or not info["last_assessed"]:
        return Panel("[dim]暂无评估信息[/dim]", title="评估信息", border_style="dim")

    content = f"""[cyan]最近评估:[/cyan] {info['last_assessed']}
[cyan]已评估指标:[/cyan] {info['total_records']} 项
[cyan]评估人:[/cyan] {info['assessor_count']} 位"""

    return Panel(content, title="评估信息", border_style="green", box=ROUNDED)


def generate_cli_report(department: str, output_type: str = "console", output_path: Optional[str] = None, db_path: Optional[str] = None) -> None:
    """
    生成科室自评报告

    Args:
        department: 科室名称
        output_type: 输出类型 - "console" 或 "file"
        output_path: 文件输出路径（当 output_type 为 "file" 时必需）
        db_path: 数据库路径
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    if output_type == "file" and output_path:
        # 输出到文件
        with open(output_path, "w", encoding="utf-8") as f:
            with Console(file=f, force_terminal=False) as file_console:
                _print_report(file_console, department, db_path)
        return

    # 输出到控制台
    _print_report(console, department, db_path)


def _print_report(console: Console, department: str, db_path: str) -> None:
    """内部方法：打印报告到指定 Console 对象"""
    summary = get_department_summary(department, db_path)

    # 标题
    console.print()
    console.print(Panel(
        f"[bold cyan]🏥 便携式等级评审自查站[/bold cyan] - [bold]{department}[/bold] 自评报告",
        border_style="cyan",
        box=ROUNDED
    ))
    console.print()

    # 摘要面板
    console.print(render_summary(department, db_path))
    console.print()

    # 评估信息
    console.print(render_assessment_info(department, db_path))
    console.print()

    # 维度得分表格
    console.print(render_dimension_scores(department, db_path))
    console.print()

    # 差距最大指标
    console.print(render_top_gaps(department, 10, db_path))
    console.print()

    # 整改优先级清单
    console.print(render_priority_list(department, db_path))
    console.print()

    # 结尾信息
    console.print(Panel(
        "[dim]报告生成完毕 - 便携式等级评审自查站 v1.0.0[/dim]",
        border_style="dim",
        box=ROUNDED
    ))


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        dept = sys.argv[1]
        generate_cli_report(dept, "console")
    else:
        print("用法: python rich_reporter.py <科室名称>")