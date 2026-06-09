"""
打印友好报告生成器 - 便携式等级评审自查站

生成纯文本和CSV格式的报告，适合打印或邮件发送，不依赖富文本渲染
"""
import csv
from typing import Optional, List, Dict, Any
from datetime import datetime

import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import get_connection, get_db_path
from src.scoring_engine import (
    get_department_summary,
    get_top_gaps,
    calculate_priority,
    IndicatorScore,
    DimensionScore
)
from src.remediation_generator import generate_remediation_list, suggest_remediation_actions


def _get_db_path_safe() -> str:
    """获取数据库路径，带安全检查"""
    try:
        return get_db_path()
    except Exception:
        return "data/review.db"


def _get_assessment_info(department: str, db_path: str) -> Dict[str, Any]:
    """获取科室评估信息"""
    conn = get_connection(db_path)
    cursor = conn.cursor()

    cursor.execute("SELECT id FROM departments WHERE name = ?", (department,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        return {}

    dept_id = row["id"]

    cursor.execute("""
        SELECT MAX(assessed_at) as last_assessed,
               COUNT(*) as total_records,
               COUNT(DISTINCT assessor) as assessor_count
        FROM assessment_records
        WHERE department_id = ?
    """, (dept_id,))
    info = cursor.fetchone()
    conn.close()

    return {
        "last_assessed": info["last_assessed"] if info else None,
        "total_records": info["total_records"] if info else 0,
        "assessor_count": info["assessor_count"] if info else 0
    }


def generate_plain_text_report(department: str, db_path: Optional[str] = None) -> str:
    """
    生成纯文本格式报告

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        纯文本格式的报告字符串
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    summary = get_department_summary(department, db_path)
    if not summary:
        return f"科室 '{department}' 不存在或暂无自评数据"

    assessment_info = _get_assessment_info(department, db_path)
    lines = []

    # 标题
    lines.append("=" * 70)
    lines.append("便携式等级评审自查站")
    lines.append(f"{department} - 自评报告".center(60))
    lines.append("=" * 70)
    lines.append("")

    # 报告基本信息
    lines.append("【报告信息】")
    lines.append(f"  科室名称: {department}")
    lines.append(f"  报告生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    if assessment_info.get("last_assessed"):
        lines.append(f"  最近评估时间: {assessment_info['last_assessed']}")
        lines.append(f"  已评估指标数: {assessment_info['total_records']}")
        lines.append(f"  评估人数量: {assessment_info['assessor_count']}")
    lines.append("")

    # 总体得分
    lines.append("【总体得分】")
    lines.append(f"  总分: {summary.total_score:.1f} / {summary.total_max_score:.1f}")
    lines.append(f"  达标率: {summary.pass_rate:.1f}%")
    lines.append(f"  总体差距: {summary.overall_gap:.1f} 分")
    lines.append("")

    # 进度条（ASCII风格）
    progress_ratio = summary.total_score / summary.total_max_score if summary.total_max_score > 0 else 0
    bar_length = 30
    filled = int(progress_ratio * bar_length)
    bar = "█" * filled + "░" * (bar_length - filled)
    lines.append(f"  进度: [{bar}] {progress_ratio * 100:.1f}%")
    lines.append("")

    # 各维度得分
    lines.append("【各维度得分详情】")
    lines.append("-" * 70)
    lines.append(f"{'维度':<20} {'权重':<8} {'得分':<10} {'满分':<10} {'差距':<10} {'达标率':<10}")
    lines.append("-" * 70)

    for dim in summary.dimensions:
        if dim.total_max_score > 0:
            lines.append(
                f"{dim.dimension_name:<20} "
                f"{dim.weight:<8.1f} "
                f"{dim.self_score:<10.1f} "
                f"{dim.total_max_score:<10.1f} "
                f"{dim.gap:<10.1f} "
                f"{dim.pass_rate:<10.1f}%"
            )
        else:
            lines.append(f"{dim.dimension_name:<20} (无数据)")

    lines.append("")

    # 差距最大指标
    gaps = get_top_gaps(department, 10, db_path)
    if gaps:
        lines.append("【差距最大的指标】")
        lines.append("-" * 70)
        lines.append(f"{'序号':<6} {'编码':<10} {'指标名称':<25} {'差距':<10} {'满分':<10}")
        lines.append("-" * 70)

        for idx, gap_item in enumerate(gaps, 1):
            name = gap_item.name[:22] + "..." if len(gap_item.name) > 22 else gap_item.name
            lines.append(
                f"{idx:<6} {gap_item.code:<10} {name:<25} "
                f"{gap_item.gap:<10.1f} {gap_item.max_score:<10.1f}"
            )
        lines.append("")

    # 整改优先级清单
    priorities = calculate_priority(department, db_path)
    if priorities:
        lines.append("【整改优先级清单】")
        lines.append("-" * 70)
        lines.append(f"{'优先级':<8} {'编码':<10} {'指标名称':<25} {'差距分':<10} {'优先级得分':<12}")
        lines.append("-" * 70)

        for idx, item in enumerate(priorities, 1):
            name = item.name[:22] + "..." if len(item.name) > 22 else item.name
            lines.append(
                f"{idx:<8} {item.code:<10} {name:<25} "
                f"{item.gap:<10.1f} {item.priority:<12.4f}"
            )
        lines.append("")

    # 整改建议（基于差距最大的5项）
    if gaps:
        lines.append("【整改建议】")
        lines.append("-" * 70)

        remediation_items = generate_remediation_list(department, db_path)
        for idx, item in enumerate(remediation_items[:10], 1):
            lines.append(f"{idx}. {item.code} {item.name}")
            lines.append(f"   维度: {item.dimension_name} | 差距: {item.gap:.1f} | 难度: {item.effort.value}")
            lines.append(f"   建议责任人: {item.suggested_owner} | 预计完成: {item.estimated_days}天")
            lines.append(f"   整改建议:")
            for action in item.actions:
                lines.append(f"   - {action}")
            lines.append("")

    # 结尾
    lines.append("=" * 70)
    lines.append("报告生成完毕 - 便携式等级评审自查站 v1.0.0")
    lines.append("=" * 70)

    return "\n".join(lines)


def generate_csv_report(department: str, db_path: Optional[str] = None) -> str:
    """
    生成CSV格式报告

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        CSV格式字符串
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    summary = get_department_summary(department, db_path)
    if not summary:
        return f"科室 '{department}' 不存在或暂无自评数据"

    # 获取所有差距数据
    gaps = get_top_gaps(department, 100, db_path)
    remediation_items = {item.code: item for item in generate_remediation_list(department, db_path)}

    # 构建CSV数据
    output_lines = []

    # 标题行
    output_lines.append("科室,编码,指标名称,维度,满分,自评分,差距分,整改建议,建议责任人,预计完成天数,难度,优先级得分")

    for gap_item in gaps:
        # 获取对应的整改条目
        remediation = remediation_items.get(gap_item.code)

        # 构建整改建议文本
        if remediation:
            actions_text = "; ".join(remediation.actions)
            owner = remediation.suggested_owner
            days = remediation.estimated_days
            effort = remediation.effort.value
        else:
            # 如果没有整改数据，基于指标生成建议
            actions = suggest_remediation_actions(gap_item.name, gap_item.dimension_name)
            actions_text = "; ".join(actions)
            owner = "医务科"
            days = 30
            effort = "中等"

        # 转义CSV中的引号和特殊字符
        def escape_csv(s):
            if isinstance(s, str):
                return '"' + s.replace('"', '""') + '"'
            return str(s) if s is not None else ""

        name = gap_item.name
        dim_name = gap_item.dimension_name

        line = f"{escape_csv(department)},{escape_csv(gap_item.code)},{escape_csv(name)},{escape_csv(dim_name)},{gap_item.max_score},{gap_item.self_score if gap_item.self_score is not None else ''},{gap_item.gap},{escape_csv(actions_text)},{escape_csv(owner)},{days},{escape_csv(effort)},{gap_item.priority:.4f}"
        output_lines.append(line)

    return "\n".join(output_lines)


def generate_printable_pdf_style(txt_path: str, output_path: Optional[str] = None) -> str:
    """
    将纯文本报告转换为可打印的格式（含标题、页眉）

    Args:
        txt_path: 输入的纯文本报告文件路径
        output_path: 输出的打印友好文件路径

    Returns:
        输出文件路径
    """
    input_path = Path(txt_path)
    if not input_path.exists():
        raise FileNotFoundError(f"文件不存在: {txt_path}")

    if output_path is None:
        output_path = input_path.stem + "_printable.txt"

    # 读取原始内容
    with open(input_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 构建打印友好格式
    lines = []
    lines.append("=" * 80)
    lines.append("医院等级评审自查报告".center(70))
    lines.append("便携式等级评审自查站".center(70))
    lines.append("=" * 80)
    lines.append("")
    lines.append(f"打印日期: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("-" * 80)
    lines.append("")

    #逐行处理原始内容，加入页边距
    for line in content.split("\n"):
        if line.strip():
            # 添加左边距，使内容居中
            lines.append(" " + line)

    lines.append("")
    lines.append("-" * 80)
    lines.append(f"打印日期: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("便携式等级评审自查站 v1.0.0")
    lines.append("=" * 80)

    # 写入输出文件
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    return output_path


def save_plain_text_report(department: str, output_path: str, db_path: Optional[str] = None) -> str:
    """
    保存纯文本报告到文件

    Args:
        department: 科室名称
        output_path: 输出文件路径
        db_path: 数据库路径

    Returns:
        输出文件路径
    """
    content = generate_plain_text_report(department, db_path)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(content)

    return output_path


def save_csv_report(department: str, output_path: str, db_path: Optional[str] = None) -> str:
    """
    保存CSV报告到文件

    Args:
        department: 科室名称
        output_path: 输出文件路径
        db_path: 数据库路径

    Returns:
        输出文件路径
    """
    content = generate_csv_report(department, db_path)

    with open(output_path, "w", encoding="utf-8", newline="") as f:
        f.write(content)

    return output_path


def generate_printable_from_data(department: str, db_path: Optional[str] = None) -> str:
    """
    直接从数据生成打印友好格式（不依赖中间文件）

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        打印友好格式的文本内容
    """
    content = generate_plain_text_report(department, db_path)

    lines = []
    lines.append("=" * 80)
    lines.append("医院等级评审自查报告".center(70))
    lines.append("便携式等级评审自查站".center(70))
    lines.append("=" * 80)
    lines.append("")
    lines.append(f"打印日期: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("-" * 80)
    lines.append("")

    for line in content.split("\n"):
        if line.strip():
            lines.append("    " + line)

    lines.append("")
    lines.append("-" * 80)
    lines.append(f"打印日期: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("便携式等级评审自查站 v1.0.0")
    lines.append("=" * 80)

    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 2:
        dept = sys.argv[1]
        fmt = sys.argv[2]
        if fmt == "text":
            print(generate_plain_text_report(dept))
        elif fmt == "csv":
            print(generate_csv_report(dept))
        else:
            print(f"未知格式: {fmt}")
            print("用法: python text_reporter.py <科室名称> <text|csv>")
    else:
        print("用法: python text_reporter.py <科室名称> <text|csv>")