"""
全院汇总报告模块
汇总全院所有科室得分，输出总体评级（优秀/良好/合格/不合格）、问题科室清单、高频差距指标清单
"""
from dataclasses import dataclass
from typing import Optional
from .database import get_connection, get_db_path


@dataclass
class HospitalRating:
    """全院评级数据结构"""
    rating: str  # 优秀/良好/合格/不合格
    total_score: float
    total_max_score: float
    pass_rate: float
    department_count: int
    assessed_count: int


@dataclass
class DepartmentRank:
    """科室排名数据结构"""
    rank: int
    department_id: int
    department_name: str
    total_score: float
    total_max_score: float
    pass_rate: float
    gap: float


@dataclass
class CommonGap:
    """高频差距指标数据结构"""
    indicator_id: int
    code: str
    name: str
    dimension_name: str
    affected_departments: int
    total_gap: float
    avg_gap: float


def calculate_hospital_rating() -> HospitalRating:
    """
    根据全院加权总分计算总体评级

    评级标准（达标率 = 实际得分 / 满分 * 100）：
    - 优秀: >= 90%
    - 良好: >= 80%
    - 合格: >= 70%
    - 不合格: < 70%

    Returns:
        全院评级对象
    """
    conn = get_connection()
    cursor = conn.cursor()

    # 全院总分（所有科室所有指标）
    cursor.execute("""
        SELECT
            COALESCE(SUM(ar.self_score), 0) as total_score,
            COALESCE(SUM(i.max_score), 0) as total_max_score
        FROM indicators i
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id
    """)
    total_row = cursor.fetchone()
    total_score = total_row["total_score"] if total_row else 0.0
    total_max_score = total_row["total_max_score"] if total_row else 0.0

    # 已评估科室数
    cursor.execute("SELECT COUNT(DISTINCT department_id) as count FROM assessment_records")
    assessed_row = cursor.fetchone()
    assessed_count = assessed_row["count"] if assessed_row else 0

    # 科室总数
    cursor.execute("SELECT COUNT(*) as count FROM departments")
    dept_row = cursor.fetchone()
    department_count = dept_row["count"] if dept_row else 0

    conn.close()

    pass_rate = (total_score / total_max_score * 100) if total_max_score > 0 else 0.0

    # 评级判定
    if pass_rate >= 90:
        rating = "优秀"
    elif pass_rate >= 80:
        rating = "良好"
    elif pass_rate >= 70:
        rating = "合格"
    else:
        rating = "不合格"

    return HospitalRating(
        rating=rating,
        total_score=total_score,
        total_max_score=total_max_score,
        pass_rate=pass_rate,
        department_count=department_count,
        assessed_count=assessed_count
    )


def rank_departments() -> list:
    """
    各科室总分排名

    Returns:
        按总分降序排列的科室排名列表
    """
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            d.id as department_id,
            d.name as department_name,
            COALESCE(SUM(ar.self_score), 0) as total_score,
            SUM(i.max_score) as total_max_score,
            SUM(i.max_score) - COALESCE(SUM(ar.self_score), 0) as gap
        FROM departments d
        LEFT JOIN assessment_records ar ON ar.department_id = d.id
        LEFT JOIN indicators i ON i.id = ar.indicator_id
        GROUP BY d.id
        ORDER BY total_score DESC
    """)
    rows = cursor.fetchall()
    conn.close()

    ranks = []
    for rank, row in enumerate(rows, 1):
        total_max = row["total_max_score"] if row["total_max_score"] else 0
        total_score = row["total_score"] if row["total_score"] else 0
        pass_rate = (total_score / total_max * 100) if total_max > 0 else 0.0
        ranks.append(DepartmentRank(
            rank=rank,
            department_id=row["department_id"],
            department_name=row["department_name"],
            total_score=total_score,
            total_max_score=total_max,
            pass_rate=pass_rate,
            gap=row["gap"] if row["gap"] else 0
        ))

    return ranks


def get_common_gaps(top_n: int = 10) -> list:
    """
    全院高频差距指标（多科室共同存在的差距项）

    找出在多个科室中都存在较大差距的指标，按影响面和平均差距排序

    Args:
        top_n: 返回前N项

    Returns:
        高频差距指标列表
    """
    conn = get_connection()
    cursor = conn.cursor()

    # 找出每个指标在哪些科室存在差距（self_score < max_score）
    cursor.execute("""
        SELECT
            i.id as indicator_id,
            i.code,
            i.name,
            d.name as dimension_name,
            COUNT(DISTINCT ar.department_id) as affected_departments,
            SUM(i.max_score - COALESCE(ar.self_score, 0)) as total_gap,
            AVG(i.max_score - COALESCE(ar.self_score, 0)) as avg_gap
        FROM indicators i
        JOIN dimensions d ON i.dimension_id = d.id
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id
            AND COALESCE(ar.self_score, 0) < i.max_score
        GROUP BY i.id
        HAVING affected_departments > 0
        ORDER BY affected_departments DESC, avg_gap DESC
    """)
    rows = cursor.fetchall()
    conn.close()

    gaps = []
    for row in rows:
        gaps.append(CommonGap(
            indicator_id=row["indicator_id"],
            code=row["code"],
            name=row["name"],
            dimension_name=row["dimension_name"],
            affected_departments=row["affected_departments"],
            total_gap=row["total_gap"] if row["total_gap"] else 0,
            avg_gap=row["avg_gap"] if row["avg_gap"] else 0
        ))

    return gaps[:top_n]


def get_unassessed_departments() -> list:
    """获取尚未自评的科室列表"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT d.id, d.name
        FROM departments d
        WHERE NOT EXISTS (
            SELECT 1 FROM assessment_records ar WHERE ar.department_id = d.id
        )
        ORDER BY d.name
    """)
    rows = cursor.fetchall()
    conn.close()

    return [(row["id"], row["name"]) for row in rows]


def get_dimension_summary() -> list:
    """获取各维度全院汇总（得分、差距、达标率）"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            d.id as dimension_id,
            d.name as dimension_name,
            d.weight,
            COALESCE(SUM(ar.self_score), 0) as total_score,
            SUM(i.max_score) as total_max_score,
            SUM(i.max_score) - COALESCE(SUM(ar.self_score), 0) as total_gap
        FROM dimensions d
        LEFT JOIN indicators i ON i.dimension_id = d.id
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id
        GROUP BY d.id
        ORDER BY d.id
    """)
    rows = cursor.fetchall()
    conn.close()

    summaries = []
    for row in rows:
        total_max = row["total_max_score"] if row["total_max_score"] else 0
        total_score = row["total_score"] if row["total_score"] else 0
        pass_rate = (total_score / total_max * 100) if total_max > 0 else 0.0
        summaries.append({
            "dimension_id": row["dimension_id"],
            "dimension_name": row["dimension_name"],
            "weight": row["weight"],
            "total_score": total_score,
            "total_max_score": total_max,
            "total_gap": row["total_gap"] if row["total_gap"] else 0,
            "pass_rate": pass_rate
        })

    return summaries


def render_summary_report():
    """
    使用 Rich 输出全院汇总报告
    """
    try:
        from rich.console import Console
        from rich.table import Table
        from rich.panel import Panel
        from rich.text import Text
    except ImportError:
        print("需要 rich 库支持")
        return

    console = Console()

    # 计算全院评级
    rating = calculate_hospital_rating()

    # 科室排名
    ranks = rank_departments()

    # 高频差距指标
    common_gaps = get_common_gaps(10)

    # 未自评科室
    unassessed = get_unassessed_departments()

    # 维度汇总
    dim_summary = get_dimension_summary()

    # ====== 全院总体评级 ======
    rating_color = {
        "优秀": "green",
        "良好": "cyan",
        "合格": "yellow",
        "不合格": "red"
    }.get(rating.rating, "white")

    rating_text = Text(f"【{rating.rating}】", style=rating_color)
    score_text = Text(
        f"全院得分: {rating.total_score:.1f} / {rating.total_max_score:.1f} "
        f"({rating.pass_rate:.1f}%)"
    )

    panel_content = Text.assemble(rating_text, " ", score_text)
    console.print(Panel(
        panel_content,
        title="全院评审总体评级",
        border_style=rating_color,
        expand=False
    ))

    # ====== 基本统计 ======
    stats_table = Table(show_header=False, box=None, padding=(0, 2))
    stats_table.add_column("标签", style="cyan")
    stats_table.add_column("数值", style="white")
    stats_table.add_row("参与科室", f"{rating.assessed_count} / {rating.department_count}")
    stats_table.add_row("未自评科室", str(len(unassessed)))
    stats_table.add_row("高频差距指标", str(len(common_gaps)))
    console.print(stats_table)
    console.print()

    # ====== 科室排名表 ======
    if ranks:
        rank_table = Table(title="科室总分排名", show_lines=True)
        rank_table.add_column("排名", justify="right", style="cyan")
        rank_table.add_column("科室", style="white")
        rank_table.add_column("得分", justify="right", style="green")
        rank_table.add_column("满分", justify="right", style="dim")
        rank_table.add_column("达标率", justify="right", style="yellow")
        rank_table.add_column("差距", justify="right", style="red")

        for r in ranks:
            rate_str = f"{r.pass_rate:.1f}%"
            rate_style = "green" if r.pass_rate >= 80 else "yellow" if r.pass_rate >= 70 else "red"
            rank_table.add_row(
                str(r.rank),
                r.department_name,
                f"{r.total_score:.1f}",
                f"{r.total_max_score:.1f}",
                f"[{rate_style}]{rate_str}[/{rate_style}]",
                f"[red]{r.gap:.1f}[/red]"
            )
        console.print(rank_table)
        console.print()

    # ====== 各维度汇总 ======
    if dim_summary:
        dim_table = Table(title="各维度得分汇总", show_lines=True)
        dim_table.add_column("维度", style="cyan")
        dim_table.add_column("权重", justify="right", style="dim")
        dim_table.add_column("得分", justify="right", style="green")
        dim_table.add_column("满分", justify="right", style="dim")
        dim_table.add_column("达标率", justify="right", style="yellow")
        dim_table.add_column("差距", justify="right", style="red")

        for dim in dim_summary:
            rate_str = f"{dim['pass_rate']:.1f}%"
            rate_style = "green" if dim['pass_rate'] >= 80 else "yellow" if dim['pass_rate'] >= 70 else "red"
            dim_table.add_row(
                dim['dimension_name'],
                f"{dim['weight']:.1f}",
                f"{dim['total_score']:.1f}",
                f"{dim['total_max_score']:.1f}",
                f"[{rate_style}]{rate_str}[/{rate_style}]",
                f"[red]{dim['total_gap']:.1f}[/red]"
            )
        console.print(dim_table)
        console.print()

    # ====== 高频差距指标 ======
    if common_gaps:
        gap_table = Table(title="高频差距指标（影响多科室）", show_lines=True)
        gap_table.add_column("指标编码", style="cyan")
        gap_table.add_column("指标名称", style="white")
        gap_table.add_column("维度", style="dim")
        gap_table.add_column("涉及科室数", justify="right", style="yellow")
        gap_table.add_column("总差距分", justify="right", style="red")
        gap_table.add_column("平均差距", justify="right", style="red")

        for gap in common_gaps:
            gap_table.add_row(
                gap.code,
                gap.name,
                gap.dimension_name,
                str(gap.affected_departments),
                f"{gap.total_gap:.1f}",
                f"{gap.avg_gap:.1f}"
            )
        console.print(gap_table)
        console.print()

    # ====== 未自评科室 ======
    if unassessed:
        unassessed_names = "、".join([d[1] for d in unassessed])
        console.print(Panel(
            f"[yellow]以下科室尚未开展自评：[/yellow]\n{unassessed_names}",
            title="提醒",
            border_style="yellow",
            expand=False
        ))


if __name__ == "__main__":
    render_summary_report()