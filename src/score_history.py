"""
评分历史与趋势分析模块

提供历史评分数据的查询和可视化：
- save_assessment_snapshot: 保存当前评分快照
- get_score_trend: 获取某指标历史得分趋势
- get_dimension_trend: 获取维度总分历史趋势
- render_trend_chart: 使用 Rich 渲染趋势图
"""
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any

from rich.console import Console
from rich.table import Table
from rich.bar import Bar
from rich.box import SIMPLE

sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import get_connection, get_db_path


console = Console()


def _get_department_id(department: str) -> Optional[int]:
    """根据科室名称获取科室ID"""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM departments WHERE name = ?", (department,))
    row = cursor.fetchone()
    conn.close()
    return row["id"] if row else None


def save_assessment_snapshot(department: str) -> int:
    """
    保存科室当前评分快照到 score_history

    遍历该科室所有已评指标，将最新自评分记录为历史快照。
    用于在每次正式自评完成后保存一个可追溯的时间节点。

    Args:
        department: 科室名称

    Returns:
        快照中包含的记录数
    """
    dept_id = _get_department_id(department)
    if not dept_id:
        return 0

    conn = get_connection()
    cursor = conn.cursor()

    # 获取该科室所有已有自评记录
    cursor.execute("""
        SELECT id, indicator_id, self_score
        FROM assessment_records
        WHERE department_id = ?
    """, (dept_id,))
    records = cursor.fetchall()

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    count = 0

    for record in records:
        record_id = record["id"]
        score = record["self_score"]
        if score is not None:
            # 为每条记录创建一个历史快照
            cursor.execute("""
                INSERT INTO score_history (record_id, score, changed_at)
                VALUES (?, ?, ?)
            """, (record_id, score, now))
            count += 1

    conn.commit()
    conn.close()

    return count


def get_score_trend(department: str, indicator_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    获取某科室某指标的历史得分趋势

    Args:
        department: 科室名称
        indicator_id: 指标ID（可选，为None则返回所有指标汇总）

    Returns:
        历史得分列表，每项包含 timestamp, score, record_id
    """
    dept_id = _get_department_id(department)
    if not dept_id:
        return []

    conn = get_connection()
    cursor = conn.cursor()

    if indicator_id is not None:
        # 特定指标的历史
        cursor.execute("""
            SELECT
                ar.indicator_id,
                i.code,
                i.name,
                sh.score,
                sh.changed_at as timestamp
            FROM score_history sh
            JOIN assessment_records ar ON sh.record_id = ar.id
            JOIN indicators i ON ar.indicator_id = i.id
            WHERE ar.department_id = ? AND ar.indicator_id = ?
            ORDER BY sh.changed_at ASC
        """, (dept_id, indicator_id))
    else:
        # 该科室所有指标的平均分趋势（按时间聚合）
        cursor.execute("""
            SELECT
                sh.changed_at as timestamp,
                AVG(sh.score) as avg_score,
                COUNT(*) as record_count
            FROM score_history sh
            JOIN assessment_records ar ON sh.record_id = ar.id
            WHERE ar.department_id = ?
            GROUP BY DATE(sh.changed_at)
            ORDER BY timestamp ASC
        """, (dept_id,))

    rows = cursor.fetchall()
    conn.close()

    if indicator_id is not None:
        return [
            {
                "indicator_id": row["indicator_id"],
                "code": row["code"],
                "name": row["name"],
                "score": row["score"],
                "timestamp": row["timestamp"]
            }
            for row in rows
        ]
    else:
        return [
            {
                "timestamp": row["timestamp"],
                "avg_score": row["avg_score"],
                "record_count": row["record_count"]
            }
            for row in rows
        ]


def get_dimension_trend(department: str, dimension_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """
    获取某科室某维度的总分历史趋势

    Args:
        department: 科室名称
        dimension_id: 维度ID（可选，为None则返回所有维度）

    Returns:
        维度得分历史列表
    """
    dept_id = _get_department_id(department)
    if not dept_id:
        return []

    conn = get_connection()
    cursor = conn.cursor()

    if dimension_id is not None:
        # 特定维度的历史
        cursor.execute("""
            SELECT
                d.id as dimension_id,
                d.name as dimension_name,
                sh.changed_at as timestamp,
                SUM(sh.score) as dimension_score
            FROM score_history sh
            JOIN assessment_records ar ON sh.record_id = ar.id
            JOIN indicators i ON ar.indicator_id = i.id
            JOIN dimensions d ON i.dimension_id = d.id
            WHERE ar.department_id = ? AND d.id = ?
            GROUP BY d.id, DATE(sh.changed_at)
            ORDER BY timestamp ASC
        """, (dept_id, dimension_id))
    else:
        # 所有维度的历史（按时间聚合）
        cursor.execute("""
            SELECT
                d.id as dimension_id,
                d.name as dimension_name,
                sh.changed_at as timestamp,
                SUM(sh.score) as dimension_score
            FROM score_history sh
            JOIN assessment_records ar ON sh.record_id = ar.id
            JOIN indicators i ON ar.indicator_id = i.id
            JOIN dimensions d ON i.dimension_id = d.id
            WHERE ar.department_id = ?
            GROUP BY d.id, DATE(sh.changed_at)
            ORDER BY timestamp ASC
        """, (dept_id,))

    rows = cursor.fetchall()
    conn.close()

    return [
        {
            "dimension_id": row["dimension_id"],
            "dimension_name": row["dimension_name"],
            "timestamp": row["timestamp"],
            "dimension_score": row["dimension_score"]
        }
        for row in rows
    ]


def get_assessment_snapshots(department: str) -> List[Dict[str, Any]]:
    """
    获取科室的所有评估时间节点

    Returns:
        快照列表，每项包含 timestamp, total_score, indicators_count
    """
    dept_id = _get_department_id(department)
    if not dept_id:
        return []

    conn = get_connection()
    cursor = conn.cursor()

    # 按日期聚合，获取每个快照时间点的总分和指标数
    cursor.execute("""
        SELECT
            DATE(sh.changed_at) as snapshot_date,
            MAX(sh.changed_at) as timestamp,
            SUM(sh.score) as total_score,
            COUNT(DISTINCT sh.record_id) as indicators_count
        FROM score_history sh
        JOIN assessment_records ar ON sh.record_id = ar.id
        WHERE ar.department_id = ?
        GROUP BY DATE(sh.changed_at)
        ORDER BY timestamp ASC
    """, (dept_id,))

    rows = cursor.fetchall()
    conn.close()

    return [
        {
            "snapshot_date": row["snapshot_date"],
            "timestamp": row["timestamp"],
            "total_score": row["total_score"],
            "indicators_count": row["indicators_count"]
        }
        for row in rows
    ]


def render_trend_chart(department: str, top_n: int = 10) -> None:
    """
    使用 Rich 渲染科室评分趋势图（ASCII 风格条形图）

    Args:
        department: 科室名称
        top_n: 显示前N个差距指标的趋势
    """
    # 获取所有快照
    snapshots = get_assessment_snapshots(department)

    if not snapshots:
        console.print(f"[yellow]科室 '{department}' 暂无历史评分数据[/yellow]")
        console.print("[dim]提示：请先进行至少一次自评，然后可使用 --trend 查看趋势[/dim]")
        return

    console.print(f"\n[bold cyan]📊 科室评分趋势 - {department}[/bold cyan]")
    console.print(f"[dim]共 {len(snapshots)} 个评估时间点[/dim]\n")

    # 显示总分趋势
    console.print("[bold]总分趋势:[/bold]")

    # 计算最大分数用于归一化
    max_score = max(s["total_score"] for s in snapshots)

    table = Table(box=SIMPLE, show_header=True)
    table.add_column("日期", style="cyan")
    table.add_column("总分", justify="right", style="green")
    table.add_column("趋势", style="white")

    for snap in snapshots:
        score = snap["total_score"]
        # 生成ASCII条形图
        bar_len = int((score / max_score) * 30) if max_score > 0 else 0
        bar = "█" * bar_len + "░" * (30 - bar_len)
        table.add_row(
            snap["snapshot_date"],
            f"{score:.1f}",
            bar
        )

    console.print(table)

    # 显示指标数趋势
    console.print("\n[bold]已评指标数趋势:[/bold]")
    max_count = max(s["indicators_count"] for s in snapshots)

    table2 = Table(box=SIMPLE, show_header=True)
    table2.add_column("日期", style="cyan")
    table2.add_column("指标数", justify="right", style="magenta")
    table2.add_column("趋势", style="white")

    for snap in snapshots:
        count = snap["indicators_count"]
        bar_len = int((count / max_count) * 20) if max_count > 0 else 0
        bar = "▓" * bar_len + "░" * (20 - bar_len)
        table2.add_row(
            snap["snapshot_date"],
            str(count),
            bar
        )

    console.print(table2)

    # 获取差距最大的指标的历史
    console.print(f"\n[bold]差距最大的 {top_n} 项指标趋势:[/bold]")

    # 获取当前差距最大的指标
    from src.scoring_engine import get_top_gaps
    gaps = get_top_gaps(department, top_n)

    if not gaps:
        console.print("[dim]暂无差距数据[/dim]")
        return

    # 对每个差距指标显示历史得分
    for gap in gaps:
        indicator_trend = get_score_trend(department, gap.indicator_id)
        if len(indicator_trend) < 2:
            console.print(f"\n[dim]{gap.code} {gap.name}: 暂无足够历史数据[/dim]")
            continue

        console.print(f"\n[yellow]{gap.code} {gap.name}[/yellow] (标准: {gap.max_score})")

        # 找出最高分和最低分
        scores = [t["score"] for t in indicator_trend]
        min_score = min(scores)
        max_score_ind = max(scores)
        current_score = scores[-1] if scores else 0

        # 绘制迷你趋势
        trend_str = " → ".join([f"{s:.0f}" for s in scores])
        console.print(f"  趋势: {trend_str}")
        console.print(f"  当前: {current_score:.0f} | 最高: {max_score_ind:.0f} | 最低: {min_score:.0f} | 差距: {gap.gap:.0f}")


def render_dimension_trend(department: str) -> None:
    """
    渲染各维度的历史趋势

    Args:
        department: 科室名称
    """
    conn = get_connection()
    cursor = conn.cursor()

    # 获取所有维度
    cursor.execute("SELECT id, name FROM dimensions ORDER BY id")
    dimensions = cursor.fetchall()
    conn.close()

    console.print(f"\n[bold cyan]📈 各维度得分趋势 - {department}[/bold cyan]\n")

    for dim in dimensions:
        dim_id = dim["id"]
        dim_name = dim["name"]

        trend = get_dimension_trend(department, dim_id)

        if len(trend) < 2:
            console.print(f"[dim]{dim_name}: 暂无足够历史数据[/dim]")
            continue

        # 计算该维度的最大可能分数
        cursor = get_connection().cursor()
        cursor.execute("""
            SELECT SUM(max_score) FROM indicators WHERE dimension_id = ?
        """, (dim_id,))
        max_dim_score = cursor.fetchone()[0] or 100
        get_connection().close()

        # 显示趋势
        scores = [t["dimension_score"] for t in trend]
        dates = [t["timestamp"][:10] for t in trend]

        console.print(f"[bold]{dim_name}[/bold] (满分: {max_dim_score})")

        # 绘制趋势条形图
        max_score = max(scores) if scores else 1
        for i, (date, score) in enumerate(zip(dates, scores)):
            bar_len = int((score / max_dim_score) * 25) if max_dim_score > 0 else 0
            bar = "█" * bar_len + "░" * (25 - bar_len)
            change = ""
            if i > 0:
                diff = score - scores[i-1]
                if diff > 0:
                    change = f" [green]+{diff:.0f}[/green]"
                elif diff < 0:
                    change = f" [red]{diff:.0f}[/red]"
            console.print(f"  {date} {bar} {score:.0f}{change}")


if __name__ == "__main__":
    # 测试代码
    if len(sys.argv) > 1:
        dept = sys.argv[1]
        render_trend_chart(dept)
    else:
        console.print("用法: python score_history.py <科室名称>")