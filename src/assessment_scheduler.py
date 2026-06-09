"""
自评提醒与周期管理模块 - 便携式等级评审自查站

根据配置的自评周期（如季度/半年），记录下次自评到期日，提前提醒科室完成自评。
"""
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.tree import Tree
from rich.box import ROUNDED

from .database import get_connection, list_departments, get_db_path
from .config_manager import get_config_value, load_config

# 确保 indicators 表的 is_active 字段存在（迁移）
try:
    from .indicator_manager import migrate_add_is_active
    migrate_add_is_active()
except ImportError:
    pass  # indicator_manager 可能尚未安装


console = Console()


def _get_db_path_safe() -> str:
    """获取数据库路径，带安全检查"""
    try:
        return get_db_path()
    except Exception:
        return "data/review.db"


def set_assessment_cycle(department: str, cycle_months: int, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    设置科室自评周期

    Args:
        department: 科室名称
        cycle_months: 周期月数（如 6 表示每6个月自评一次）
        db_path: 数据库路径

    Returns:
        包含成功状态和消息的字典
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    if cycle_months <= 0:
        return {"success": False, "message": "周期月数必须大于0"}

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 获取科室ID
    cursor.execute("SELECT id FROM departments WHERE name = ?", (department,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return {"success": False, "message": f"科室 '{department}' 不存在"}

    dept_id = row["id"]

    # 计算下次到期日（从当前日期开始计算）
    next_due = datetime.now() + timedelta(days=cycle_months * 30)

    # 检查是否已有周期记录
    cursor.execute("SELECT id FROM assessment_cycles WHERE department_id = ?", (dept_id,))
    existing = cursor.fetchone()

    if existing:
        # 更新已有记录
        cursor.execute("""
            UPDATE assessment_cycles
            SET cycle_months = ?, next_due_date = ?
            WHERE department_id = ?
        """, (cycle_months, next_due, dept_id))
        message = f"科室 '{department}' 自评周期已更新为 {cycle_months} 个月"
    else:
        # 新增记录
        cursor.execute("""
            INSERT INTO assessment_cycles (department_id, cycle_months, next_due_date)
            VALUES (?, ?, ?)
        """, (dept_id, cycle_months, next_due))
        message = f"科室 '{department}' 自评周期已设置为 {cycle_months} 个月"

    conn.commit()
    conn.close()

    return {"success": True, "message": message, "next_due_date": next_due}


def get_assessment_cycle(department: str, db_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """
    获取科室自评周期信息

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        周期信息字典，包含 cycle_months, last_assessment_date, next_due_date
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
        return None

    dept_id = row["id"]

    # 获取周期信息
    cursor.execute("""
        SELECT cycle_months, last_assessment_date, next_due_date
        FROM assessment_cycles
        WHERE department_id = ?
    """, (dept_id,))
    row = cursor.fetchone()
    conn.close()

    if not row:
        # 无周期记录，返回默认配置
        default_months = get_config_value("departments.default_cycle_months", 6)
        return {
            "cycle_months": default_months,
            "last_assessment_date": None,
            "next_due_date": None,
            "is_default": True
        }

    return {
        "cycle_months": row["cycle_months"],
        "last_assessment_date": row["last_assessment_date"],
        "next_due_date": row["next_due_date"],
        "is_default": False
    }


def get_next_due_date(department: str, db_path: Optional[str] = None) -> Optional[datetime]:
    """
    计算科室下次自评到期日

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        下次到期日datetime对象，如果无数据则返回None
    """
    cycle_info = get_assessment_cycle(department, db_path)
    if not cycle_info:
        return None

    # 如果有明确的下次到期日，直接返回
    if cycle_info.get("next_due_date"):
        next_due = cycle_info["next_due_date"]
        if isinstance(next_due, str):
            return datetime.fromisoformat(next_due)
        return next_due

    # 如果没有但有最近评估记录，基于此计算
    if cycle_info.get("last_assessment_date"):
        last_date = cycle_info["last_assessment_date"]
        if isinstance(last_date, str):
            last_date = datetime.fromisoformat(last_date)
        return last_date + timedelta(days=cycle_info["cycle_months"] * 30)

    # 无任何记录，基于当前日期计算
    return datetime.now() + timedelta(days=cycle_info["cycle_months"] * 30)


def update_last_assessment_date(department: str, db_path: Optional[str] = None) -> bool:
    """
    更新科室最近自评日期（每次自评完成时调用）

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        是否更新成功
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
        return False

    dept_id = row["id"]

    now = datetime.now()

    # 检查是否已有周期记录
    cursor.execute("SELECT id, cycle_months FROM assessment_cycles WHERE department_id = ?", (dept_id,))
    existing = cursor.fetchone()

    if existing:
        cycle_months = existing["cycle_months"]
        next_due = now + timedelta(days=cycle_months * 30)
        cursor.execute("""
            UPDATE assessment_cycles
            SET last_assessment_date = ?, next_due_date = ?
            WHERE department_id = ?
        """, (now, next_due, dept_id))
    else:
        # 获取默认周期
        default_months = get_config_value("departments.default_cycle_months", 6)
        next_due = now + timedelta(days=default_months * 30)
        cursor.execute("""
            INSERT INTO assessment_cycles (department_id, cycle_months, last_assessment_date, next_due_date)
            VALUES (?, ?, ?, ?)
        """, (dept_id, default_months, now, next_due))

    conn.commit()
    conn.close()
    return True


def get_overdue_departments(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    列出已到期未自评科室

    Args:
        db_path: 数据库路径

    Returns:
        已到期科室列表，每项包含 department_name, overdue_days, cycle_months, last_assessed
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    conn = get_connection(db_path)
    cursor = conn.cursor()

    now = datetime.now()
    reminder_days = get_config_value("departments.reminder_days_before", 14)

    # 获取所有设置了周期的科室
    cursor.execute("""
        SELECT
            d.name as department_name,
            ac.cycle_months,
            ac.last_assessment_date,
            ac.next_due_date
        FROM assessment_cycles ac
        JOIN departments d ON d.id = ac.department_id
        ORDER BY ac.next_due_date ASC
    """)

    overdue_depts = []
    for row in cursor.fetchall():
        next_due = row["next_due_date"]
        if not next_due:
            continue

        # 处理日期字符串
        if isinstance(next_due, str):
            next_due = datetime.fromisoformat(next_due)

        # 计算逾期天数
        overdue_days = (now - next_due).days

        if overdue_days > 0:
            overdue_depts.append({
                "department_name": row["department_name"],
                "overdue_days": overdue_days,
                "cycle_months": row["cycle_months"],
                "last_assessment_date": row["last_assessment_date"],
                "next_due_date": next_due
            })
        elif overdue_days >= -reminder_days:
            # 即将到期（14天内）
            overdue_depts.append({
                "department_name": row["department_name"],
                "overdue_days": overdue_days,  # 负数表示即将到期
                "cycle_months": row["cycle_months"],
                "last_assessment_date": row["last_assessment_date"],
                "next_due_date": next_due,
                "upcoming": True
            })

    conn.close()
    return overdue_depts


def get_all_department_status(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """
    获取所有科室的自评状态信息

    Args:
        db_path: 数据库路径

    Returns:
        所有科室状态列表，包含总体得分和达标率
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 获取所有科室及其周期信息
    cursor.execute("""
        SELECT
            d.name as department_name,
            ac.cycle_months,
            ac.last_assessment_date,
            ac.next_due_date
        FROM departments d
        LEFT JOIN assessment_cycles ac ON d.id = ac.department_id
        ORDER BY d.name
    """)

    now = datetime.now()
    reminder_days = get_config_value("departments.reminder_days_before", 14)
    default_cycle = get_config_value("departments.default_cycle_months", 6)

    status_list = []
    for row in cursor.fetchall():
        cycle_months = row["cycle_months"] or default_cycle
        last_assessed = row["last_assessment_date"]
        next_due = row["next_due_date"]

        # 计算状态
        status = "normal"
        days_until_due = None

        if next_due:
            if isinstance(next_due, str):
                next_due = datetime.fromisoformat(next_due)
            days_until_due = (next_due - now).days

            if days_until_due < 0:
                status = "overdue"
            elif days_until_due <= reminder_days:
                status = "upcoming"

        # 获取科室最新评分
        cursor.execute("""
            SELECT MAX(assessed_at) as last_date
            FROM assessment_records ar
            JOIN departments d ON d.id = ar.department_id
            WHERE d.name = ?
        """, (row["department_name"],))
        score_row = cursor.fetchone()
        last_score_date = score_row["last_date"] if score_row else None

        # 获取科室总体得分和达标率（从scoring_engine）
        overall_score, pass_rate = _get_department_score_and_pass_rate(
            row["department_name"], db_path
        )

        status_list.append({
            "department_name": row["department_name"],
            "cycle_months": cycle_months,
            "last_assessment_date": last_assessed or last_score_date,
            "next_due_date": next_due,
            "days_until_due": days_until_due,
            "status": status,
            "overall_score": overall_score,
            "pass_rate": pass_rate
        })

    conn.close()
    return status_list


def _get_department_score_and_pass_rate(department: str, db_path: str) -> tuple:
    """
    获取科室的总体得分和达标率

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        (overall_score, pass_rate) 元组
    """
    from src.config_manager import get_config_value

    conn = get_connection(db_path)
    cursor = conn.cursor()

    # 获取科室ID
    cursor.execute("SELECT id FROM departments WHERE name = ?", (department,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return (None, None)

    dept_id = row["id"]

    # 计算总体得分
    cursor.execute("""
        SELECT
            COALESCE(SUM(ar.self_score), 0) as total_score,
            SUM(i.max_score) as total_max_score
        FROM indicators i
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = ?
    """, (dept_id,))
    score_row = cursor.fetchone()
    total_score = score_row["total_score"] if score_row else 0.0
    total_max_score = score_row["total_max_score"] if score_row else 0.0

    # 计算达标率
    pass_threshold_pct = get_config_value("assessment.pass_threshold", 90.0)
    pass_threshold = pass_threshold_pct / 100.0

    cursor.execute("""
        SELECT
            COUNT(i.id) as total,
            SUM(CASE WHEN COALESCE(ar.self_score, 0) >= i.max_score * ? THEN 1 ELSE 0 END) as passed
        FROM indicators i
        LEFT JOIN assessment_records ar ON ar.indicator_id = i.id AND ar.department_id = ?
        WHERE i.is_active = 1
    """, (pass_threshold, dept_id))

    pass_row = cursor.fetchone()
    total_indicators = pass_row["total"] if pass_row else 0
    passed_indicators = pass_row["passed"] if pass_row else 0

    conn.close()

    # 计算总体得分（满分分比，如 "85/100"）
    if total_max_score > 0:
        overall_score = f"{total_score:.0f}/{total_max_score:.0f}"
    else:
        overall_score = None

    # 计算达标率
    if total_indicators > 0:
        pass_rate = (passed_indicators / total_indicators * 100)
    else:
        pass_rate = None

    return (overall_score, pass_rate)


def render_overdue_reminder(db_path: Optional[str] = None) -> None:
    """
    使用 Rich 输出到期提醒

    Args:
        db_path: 数据库路径
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    overdue_depts = get_overdue_departments(db_path)

    # 分开已逾期和即将到期的科室
    overdue = [d for d in overdue_depts if not d.get("upcoming")]
    upcoming = [d for d in overdue_depts if d.get("upcoming")]

    console.print()

    # 已逾期科室
    if overdue:
        console.print(Panel(
            f"[bold red]⚠️  {len(overdue)} 个科室已逾期未自评[/bold red]",
            border_style="red",
            box=ROUNDED
        ))
        console.print()

        table = Table(
            title="已逾期科室",
            box=ROUNDED,
            show_header=True,
            header_style="bold red"
        )
        table.add_column("科室", style="cyan", min_width=12)
        table.add_column("逾期天数", justify="right", style="red", width=10)
        table.add_column("自评周期", justify="right", style="dim", width=10)
        table.add_column("上次自评", style="yellow", width=12)
        table.add_column("下次到期", style="dim", width=12)

        for dept in overdue:
            table.add_row(
                dept["department_name"],
                f"[red]{dept['overdue_days']} 天[/red]",
                f"{dept['cycle_months']} 个月",
                dept["last_assessment_date"][:10] if dept["last_assessment_date"] else "从未",
                dept["next_due_date"].strftime("%Y-%m-%d") if dept["next_due_date"] else "未设置"
            )
        console.print(table)
    else:
        console.print(Panel(
            "[green]✓ 暂无已逾期科室[/green]",
            border_style="green",
            box=ROUNDED
        ))

    # 即将到期科室
    if upcoming:
        console.print()
        console.print(Panel(
            f"[bold yellow]⏰ {len(upcoming)} 个科室即将到期（14天内）[/bold yellow]",
            border_style="yellow",
            box=ROUNDED
        ))
        console.print()

        table = Table(
            title="即将到期科室",
            box=ROUNDED,
            show_header=True,
            header_style="bold yellow"
        )
        table.add_column("科室", style="cyan", min_width=12)
        table.add_column("剩余天数", justify="right", style="yellow", width=10)
        table.add_column("自评周期", justify="right", style="dim", width=10)
        table.add_column("下次到期", style="dim", width=12)

        for dept in upcoming:
            days_left = abs(dept["overdue_days"])
            table.add_row(
                dept["department_name"],
                f"[yellow]{days_left} 天[/yellow]",
                f"{dept['cycle_months']} 个月",
                dept["next_due_date"].strftime("%Y-%m-%d") if dept["next_due_date"] else "未设置"
            )
        console.print(table)

    console.print()


def render_status_tree(db_path: Optional[str] = None) -> Tree:
    """
    使用 Rich Tree 渲染科室状态树状图

    Args:
        db_path: 数据库路径

    Returns:
        Rich Tree 对象
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    status_list = get_all_department_status(db_path)

    tree = Tree("[bold cyan]🏥 全院科室自评状态[/bold cyan]")

    # 按状态分组
    overdue_group = []
    upcoming_group = []
    normal_group = []

    for dept in status_list:
        if dept["status"] == "overdue":
            overdue_group.append(dept)
        elif dept["status"] == "upcoming":
            upcoming_group.append(dept)
        else:
            normal_group.append(dept)

    def _format_score_info(dept: dict) -> str:
        """格式化得分和达标率信息"""
        parts = []
        if dept.get("overall_score"):
            parts.append(f"得分: {dept['overall_score']}")
        if dept.get("pass_rate") is not None:
            parts.append(f"达标率: {dept['pass_rate']:.1f}%")
        return " | ".join(parts) if parts else ""

    # 已逾期组
    if overdue_group:
        overdue_tree = tree.add("[red]⚠️ 已逾期 ({})[/red]".format(len(overdue_group)))
        for dept in overdue_group:
            score_info = _format_score_info(dept)
            if score_info:
                label = f"{dept['department_name']} [red](逾期 {dept['days_until_due']} 天)[/red] [dim]{score_info}[/dim]"
            else:
                label = f"{dept['department_name']} [red](逾期 {dept['days_until_due']} 天)[/red]"
            overdue_tree.add(label)

    # 即将到期组
    if upcoming_group:
        upcoming_tree = tree.add("[yellow]⏰ 即将到期 ({})[/yellow]".format(len(upcoming_group)))
        for dept in upcoming_group:
            score_info = _format_score_info(dept)
            if score_info:
                label = f"{dept['department_name']} [yellow]({dept['days_until_due']} 天后到期)[/yellow] [dim]{score_info}[/dim]"
            else:
                label = f"{dept['department_name']} [yellow]({dept['days_until_due']} 天后到期)[/yellow]"
            upcoming_tree.add(label)

    # 正常组
    if normal_group:
        normal_tree = tree.add("[green]✓ 正常 ({})[/green]".format(len(normal_group)))
        for dept in normal_group:
            score_info = _format_score_info(dept)
            if dept["days_until_due"] is not None:
                if score_info:
                    label = f"{dept['department_name']} [dim]({dept['days_until_due']} 天后到期)[/dim] [dim]{score_info}[/dim]"
                else:
                    label = f"{dept['department_name']} [dim]({dept['days_until_due']} 天后到期)[/dim]"
            else:
                if score_info:
                    label = f"{dept['department_name']} [dim](从未自评)[/dim] [dim]{score_info}[/dim]"
                else:
                    label = f"{dept['department_name']} [dim](从未自评)[/dim]"
            normal_tree.add(label)

    return tree


def render_status_table(db_path: Optional[str] = None) -> Table:
    """
    使用 Rich Table 渲染科室状态表格

    Args:
        db_path: 数据库路径

    Returns:
        Rich Table 对象
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    status_list = get_all_department_status(db_path)

    table = Table(
        title="全院科室自评状态",
        box=ROUNDED,
        show_header=True,
        header_style="bold cyan"
    )
    table.add_column("科室", style="cyan", min_width=12)
    table.add_column("自评周期", justify="center", style="dim", width=8)
    table.add_column("上次自评", style="white", width=10)
    table.add_column("距到期天数", justify="right", width=10)
    table.add_column("总体得分", justify="center", width=10)
    table.add_column("达标率", justify="right", width=8)
    table.add_column("状态", justify="center", width=10)

    for dept in status_list:
        # 状态标签
        if dept["status"] == "overdue":
            status_label = "[bold red]已逾期[/bold red]"
            days_str = f"[red]{dept['days_until_due']} 天[/red]"
        elif dept["status"] == "upcoming":
            status_label = "[bold yellow]即将到期[/bold yellow]"
            days_str = f"[yellow]{dept['days_until_due']} 天[/yellow]"
        else:
            status_label = "[green]正常[/green]"
            if dept["days_until_due"] is not None:
                days_str = f"[dim]{dept['days_until_due']} 天[/dim]"
            else:
                days_str = "[dim]N/A[/dim]"

        # 上次自评日期
        if dept["last_assessment_date"]:
            last_date = str(dept["last_assessment_date"])[:10]
        else:
            last_date = "[dim]从未[/dim]"

        # 总体得分
        if dept.get("overall_score"):
            overall_score_str = f"[dim]{dept['overall_score']}[/dim]"
        else:
            overall_score_str = "[dim]-[/dim]"

        # 达标率
        if dept.get("pass_rate") is not None:
            pass_rate = dept["pass_rate"]
            if pass_rate >= 90:
                pass_rate_str = f"[green]{pass_rate:.1f}%[/green]"
            elif pass_rate >= 70:
                pass_rate_str = f"[yellow]{pass_rate:.1f}%[/yellow]"
            else:
                pass_rate_str = f"[red]{pass_rate:.1f}%[/red]"
        else:
            pass_rate_str = "[dim]-[/dim]"

        table.add_row(
            dept["department_name"],
            f"{dept['cycle_months']} 个月",
            last_date,
            days_str,
            overall_score_str,
            pass_rate_str,
            status_label
        )

    return table


if __name__ == "__main__":
    # 测试自评提醒模块
    print("=== 测试自评提醒与周期管理模块 ===")
    print()

    # 测试设置周期
    result = set_assessment_cycle("内科", 6)
    print(f"设置周期: {result}")

    # 测试获取到期日
    next_due = get_next_due_date("内科")
    print(f"下次到期日: {next_due}")

    # 测试获取已逾期科室
    overdue = get_overdue_departments()
    print(f"已逾期科室: {len(overdue)} 个")

    # 测试渲染提醒
    render_overdue_reminder()