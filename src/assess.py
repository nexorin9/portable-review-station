"""
科室自评表单模块 - 便携式等级评审自查站

提供交互式科室自评功能：
- list_dimensions: 列出所有维度供选择
- interactive_assess: 交互式表单（按维度逐项录入自评分和举证材料）
- auto_save: 每次录入后自动保存到 assessment_records 表
- list_assessments: 列出科室已有自评记录
- update_assessment: 修改已有记录
"""
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional, List, Dict, Any

from rich.console import Console
from rich.table import Table
from rich.progress import Progress, SpinnerColumn, TextColumn
from rich.prompt import Prompt, Confirm
from rich.live import Live
from rich.panel import Panel

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import get_connection, get_db_path
from src.assessment_scheduler import update_last_assessment_date


console = Console()


def get_department_id(department_name: str) -> Optional[int]:
    """根据科室名称获取科室ID，如果不存在则创建"""
    conn = get_connection()
    cursor = conn.cursor()

    # 查找科室
    cursor.execute("SELECT id FROM departments WHERE name = ?", (department_name,))
    row = cursor.fetchone()

    if row:
        dept_id = row[0]
    else:
        # 创建新科室
        cursor.execute("INSERT INTO departments (name) VALUES (?)", (department_name,))
        dept_id = cursor.lastrowid
        conn.commit()
        console.print(f"[green]已创建新科室：{department_name}[/green]")

    conn.close()
    return dept_id


def list_dimensions() -> List[Dict[str, Any]]:
    """列出所有维度"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT id, name, weight, description FROM dimensions ORDER BY id")
    rows = cursor.fetchall()
    conn.close()

    return [{"id": row[0], "name": row[1], "weight": row[2], "description": row[3]} for row in rows]


def list_departments() -> List[str]:
    """列出所有科室名称"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT name FROM departments ORDER BY name")
    rows = cursor.fetchall()
    conn.close()

    return [row[0] for row in rows]


def get_indicators_by_dimension(dimension_id: int) -> List[Dict[str, Any]]:
    """获取指定维度的所有指标"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, code, name, standard, max_score, is_objective
        FROM indicators
        WHERE dimension_id = ?
        ORDER BY code
    """, (dimension_id,))
    rows = cursor.fetchall()
    conn.close()

    return [
        {
            "id": row[0],
            "code": row[1],
            "name": row[2],
            "standard": row[3],
            "max_score": row[4],
            "is_objective": row[5]
        }
        for row in rows
    ]


def get_existing_record(indicator_id: int, department_id: int) -> Optional[Dict[str, Any]]:
    """获取科室某指标的已有自评记录"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, self_score, evidence, assessor, assessed_at, updated_at
        FROM assessment_records
        WHERE indicator_id = ? AND department_id = ?
    """, (indicator_id, department_id))
    row = cursor.fetchone()
    conn.close()

    if row:
        return {
            "id": row[0],
            "self_score": row[1],
            "evidence": row[2],
            "assessor": row[3],
            "assessed_at": row[4],
            "updated_at": row[5]
        }
    return None


def auto_save(
    indicator_id: int,
    department_id: int,
    self_score: float,
    evidence: str,
    assessor: str
) -> int:
    """保存或更新自评记录，返回记录ID"""
    conn = get_connection()
    cursor = conn.cursor()

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 检查是否已有记录
    cursor.execute("""
        SELECT id FROM assessment_records
        WHERE indicator_id = ? AND department_id = ?
    """, (indicator_id, department_id))
    existing = cursor.fetchone()

    if existing:
        # 更新现有记录
        record_id = existing[0]
        cursor.execute("""
            UPDATE assessment_records
            SET self_score = ?, evidence = ?, assessor = ?, updated_at = ?
            WHERE id = ?
        """, (self_score, evidence, assessor, now, record_id))
    else:
        # 插入新记录
        cursor.execute("""
            INSERT INTO assessment_records
            (indicator_id, department_id, self_score, evidence, assessor, assessed_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (indicator_id, department_id, self_score, evidence, assessor, now, now))
        record_id = cursor.lastrowid

    # 保存评分历史
    cursor.execute("""
        INSERT INTO score_history (record_id, score, changed_at)
        VALUES (?, ?, ?)
    """, (record_id, self_score, now))

    conn.commit()
    conn.close()

    return record_id


def list_assessments(department: str) -> List[Dict[str, Any]]:
    """列出科室已有自评记录"""
    dept_id = get_department_id(department)
    if dept_id is None:
        return []

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            r.id,
            i.code,
            i.name,
            d.name as dimension,
            r.self_score,
            i.max_score,
            r.evidence,
            r.assessed_at
        FROM assessment_records r
        JOIN indicators i ON r.indicator_id = i.id
        JOIN dimensions d ON i.dimension_id = d.id
        WHERE r.department_id = ?
        ORDER BY i.code
    """, (dept_id,))
    rows = cursor.fetchall()
    conn.close()

    return [
        {
            "id": row[0],
            "code": row[1],
            "name": row[2],
            "dimension": row[3],
            "self_score": row[4],
            "max_score": row[5],
            "evidence": row[6],
            "assessed_at": row[7]
        }
        for row in rows
    ]


def update_assessment(record_id: int, field: str, value: Any) -> bool:
    """更新自评记录的指定字段"""
    allowed_fields = {"self_score", "evidence", "assessor"}
    if field not in allowed_fields:
        return False

    conn = get_connection()
    cursor = conn.cursor()

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cursor.execute(f"""
        UPDATE assessment_records
        SET {field} = ?, updated_at = ?
        WHERE id = ?
    """, (value, now, record_id))

    # 如果更新的是分数，同时记录历史
    if field == "self_score":
        cursor.execute("""
            INSERT INTO score_history (record_id, score, changed_at)
            VALUES (?, ?, ?)
        """, (record_id, value, now))

    conn.commit()
    conn.close()

    return True


def interactive_assess(department: str) -> bool:
    """
    交互式科室自评表单

    按维度逐项引导用户输入自评分、举证材料、评估人
    """
    dept_id = get_department_id(department)
    if dept_id is None:
        console.print(f"[red]错误：无法找到或创建科室 '{department}'[/red]")
        return False

    # 获取评估人信息
    assessor = Prompt.ask("[bold cyan]请输入评估人姓名[/bold cyan]", default="系统管理员")

    # 获取所有维度
    dimensions = list_dimensions()
    if not dimensions:
        console.print("[yellow]警告：系统中没有维度数据，请先使用 load 命令导入指标数据[/yellow]")
        return False

    console.print(f"\n[bold green]开始科室自评：{department}[/bold green]")
    console.print(f"[dim]评估人：{assessor}[/dim]\n")

    # 按维度逐项自评
    for dim in dimensions:
        dim_id = dim["id"]
        dim_name = dim["name"]
        dim_weight = dim["weight"]

        console.print(f"\n[bold yellow]【{dim_name}】[/bold yellow] (权重: {dim_weight})")

        # 获取该维度下的指标
        indicators = get_indicators_by_dimension(dim_id)
        if not indicators:
            console.print(f"  [dim]该维度下暂无指标[/dim]")
            continue

        # 创建指标输入表格
        table = Table(show_header=True, header_style="bold magenta")
        table.add_column("编码", style="cyan", width=10)
        table.add_column("指标名称", style="white", width=25)
        table.add_column("标准分", justify="right", width=8)
        table.add_column("自评分", justify="right", width=8)
        table.add_column("举证材料", width=30)

        for ind in indicators:
            # 检查是否已有记录
            existing = get_existing_record(ind["id"], dept_id)

            if existing:
                # 已评分，显示当前值
                score_display = f"{existing['self_score']}"
                evidence_display = existing["evidence"] or ""
            else:
                score_display = "-"
                evidence_display = ""

            table.add_row(
                ind["code"],
                ind["name"][:20] + "..." if len(ind["name"]) > 20 else ind["name"],
                str(ind["max_score"]),
                score_display,
                evidence_display[:25] + "..." if evidence_display and len(evidence_display) > 25 else evidence_display or ""
            )

        console.print(table)

        # 让用户选择要评分的指标
        indicator_codes = [ind["code"] for ind in indicators]
        code_input = Prompt.ask(
            f"\n[cyan]请输入要评分的指标编码（多个用逗号分隔，回车跳过本维度）[/cyan]",
            default=""
        )

        if not code_input.strip():
            continue

        # 解析输入的编码
        selected_codes = [c.strip() for c in code_input.split(",")]

        for ind in indicators:
            if ind["code"] not in selected_codes:
                continue

            # 检查是否已有记录
            existing = get_existing_record(ind["id"], dept_id)
            default_score = existing["self_score"] if existing else 0
            default_evidence = existing["evidence"] if existing else ""

            console.print(f"\n[bold]正在评分：{ind['code']} - {ind['name']}[/bold]")
            console.print(f"[dim]评分标准：{ind['standard']}[/dim]")

            # 输入分数
            while True:
                score_str = Prompt.ask(
                    f"[cyan]自评分 (0-{ind['max_score']})[/cyan]",
                    default=str(default_score) if default_score else "0"
                )
                try:
                    score = float(score_str)
                    if 0 <= score <= ind["max_score"]:
                        break
                    else:
                        console.print(f"[red]分数必须在 0-{ind['max_score']} 之间[/red]")
                except ValueError:
                    console.print("[red]请输入有效数字[/red]")

            # 输入举证材料
            evidence = Prompt.ask(
                "[cyan]举证材料（支持多行，单独一行输入 end 结束）[/cyan]",
                default=default_evidence if default_evidence else ""
            )

            # 保存记录
            record_id = auto_save(ind["id"], dept_id, score, evidence, assessor)
            console.print(f"[green]✓ 已保存 (记录ID: {record_id})[/green]")

    console.print("\n[bold green]科室自评完成！[/bold green]")

    # 更新科室自评周期信息
    update_last_assessment_date(department)

    return True


def show_assessment_summary(department: str) -> None:
    """显示科室自评汇总"""
    records = list_assessments(department)

    if not records:
        console.print(f"[yellow]科室 '{department}' 暂无自评记录[/yellow]")
        return

    # 按维度汇总
    dim_scores: Dict[str, Dict] = {}

    for rec in records:
        dim_name = rec["dimension"]
        if dim_name not in dim_scores:
            dim_scores[dim_name] = {"total_score": 0, "max_score": 0, "count": 0}

        dim_scores[dim_name]["total_score"] += rec["self_score"] or 0
        dim_scores[dim_name]["max_score"] += rec["max_score"]
        dim_scores[dim_name]["count"] += 1

    # 显示汇总表
    table = Table(title=f"科室自评汇总 - {department}", show_header=True)
    table.add_column("维度", style="cyan")
    table.add_column("已评项数", justify="right")
    table.add_column("得分", justify="right")
    table.add_column("满分", justify="right")
    table.add_column("得分率", justify="right")

    for dim_name, data in dim_scores.items():
        rate = (data["total_score"] / data["max_score"] * 100) if data["max_score"] > 0 else 0
        table.add_row(
            dim_name,
            str(data["count"]),
            f"{data['total_score']:.1f}",
            str(data["max_score"]),
            f"{rate:.1f}%"
        )

    console.print(table)


if __name__ == "__main__":
    # 测试用
    console.print("[bold]科室自评模块测试[/bold]")
    dims = list_dimensions()
    console.print(f"可用维度：{len(dims)} 个")
    for d in dims:
        console.print(f"  - {d['name']} (权重: {d['weight']})")