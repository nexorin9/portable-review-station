"""
整改清单生成器 - 便携式等级评审自查站

根据差距分生成科室级整改清单，含整改建议、整改责任人建议、预计完成时间估算

使用规则引擎（非LLM）基于指标standard文本生成整改建议
"""
from dataclasses import dataclass
from typing import Optional, List
from enum import Enum

from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.text import Text
from rich.box import ROUNDED

import sys
from pathlib import Path

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import get_connection, get_db_path
from src.scoring_engine import calculate_gap, get_top_gaps, IndicatorScore


console = Console()


class EffortLevel(Enum):
    """整改难度枚举"""
    SIMPLE = "简单"
    MEDIUM = "中等"
    COMPLEX = "复杂"


@dataclass
class RemediationItem:
    """整改条目数据结构"""
    indicator_id: int
    code: str
    name: str
    dimension_name: str
    gap: float
    effort: EffortLevel
    actions: List[str]
    suggested_owner: str
    estimated_days: int
    priority: float


# 关键词映射规则（用于从 standard 文本提取整改方向）
# 格式: {关键词: [整改动作列表]}
REMEDIATION_KEYWORDS = {
    # 管理类
    "制度": ["完善管理制度", "修订制度流程", "建立制度体系"],
    "流程": ["优化工作流程", "梳理流程节点", "简化操作步骤"],
    "培训": ["组织专项培训", "开展技能培训", "加强人员培训"],
    "记录": ["完善记录表单", "规范记录格式", "建立台账管理"],
    "监管": ["加强日常监管", "完善监督机制", "建立检查制度"],
    "档案": ["规范档案管理", "完善档案归档", "建立档案制度"],
    "预案": ["完善应急预案", "修订处置预案", "建立演练机制"],

    # 质量类
    "质量": ["加强质量控制", "完善质量考核", "建立质量体系"],
    "安全": ["强化安全管理", "完善安全措施", "建立安全制度"],
    "规范": ["规范操作标准", "制定操作规程", "统一执行规范"],
    "监测": ["完善监测体系", "建立预警机制", "加强数据分析"],
    "评估": ["定期开展评估", "完善评估机制", "建立反馈体系"],

    # 资源配置类
    "设备": ["更新维护设备", "完善设备管理", "加强设备保养"],
    "人员": ["合理配置人员", "加强岗位培训", "优化人员结构"],
    "物资": ["保障物资供应", "完善物资管理", "建立储备制度"],

    # 信息类
    "信息化": ["推进信息化建设", "完善信息系统", "加强数据管理"],
    "数据": ["规范数据采集", "完善数据分析", "建立数据质控"],
    "系统": ["完善系统功能", "优化系统操作", "加强系统维护"],
}

# 责任人建议映射（基于维度）
OWNER_SUGGESTIONS = {
    "医疗质量": "医务科",
    "患者安全": "医务科/护理部",
    "护理管理": "护理部",
    "院感控制": "院感科",
    "后勤保障": "后勤保障部",
    "信息化": "信息科",
    "人力资源": "人事科",
    "财务与成本": "财务科",
    "设施设备": "设备科",
    "其他": "医务科",
}

# 默认预计完成天数（按难度）
EFFORT_DAYS = {
    EffortLevel.SIMPLE: 7,
    EffortLevel.MEDIUM: 30,
    EffortLevel.COMPLEX: 90,
}


def _get_db_path_safe() -> str:
    """获取数据库路径，带安全检查"""
    try:
        return get_db_path()
    except Exception:
        return "data/review.db"


def estimate_effort(gap: float, max_score: float) -> EffortLevel:
    """
    根据差距估算整改难度

    Args:
        gap: 差距分
        max_score: 指标满分

    Returns:
        整改难度级别
    """
    if max_score <= 0:
        return EffortLevel.MEDIUM

    gap_ratio = gap / max_score

    if gap_ratio < 0.3:
        return EffortLevel.SIMPLE
    elif gap_ratio < 0.6:
        return EffortLevel.MEDIUM
    else:
        return EffortLevel.COMPLEX


def suggest_remediation_actions(standard: str, dimension_name: str) -> List[str]:
    """
    基于standard文本生成整改建议（关键字匹配规则，非LLM）

    Args:
        standard: 指标标准描述
        dimension_name: 维度名称

    Returns:
        整改建议列表
    """
    if not standard:
        return ["查阅指标标准，制定整改计划"]

    actions = []
    standard_lower = standard.lower()

    # 遍历关键词，找匹配项
    for keyword, keyword_actions in REMEDIATION_KEYWORDS.items():
        if keyword in standard_lower:
            # 找到匹配关键词，添加对应的整改动作
            for action in keyword_actions[:2]:  # 最多取2个动作
                if action not in actions:
                    actions.append(action)

    # 如果没有匹配到关键词，添加通用建议
    if not actions:
        # 根据维度添加默认动作
        if dimension_name in OWNER_SUGGESTIONS:
            owner = OWNER_SUGGESTIONS[dimension_name]
            actions.append(f"由 {owner} 牵头制定整改方案")
        else:
            actions.append("查阅指标标准，制定整改计划")

    return actions[:3]  # 最多返回3个动作


def get_suggested_owner(dimension_name: str, code: str) -> str:
    """
    根据维度名称和指标编码建议责任人

    Args:
        dimension_name: 维度名称
        code: 指标编码

    Returns:
        建议的责任科室/角色
    """
    # 先按维度匹配
    if dimension_name in OWNER_SUGGESTIONS:
        return OWNER_SUGGESTIONS[dimension_name]

    # 按编码前缀匹配（部分指标有编码规则）
    if code.startswith("M"):
        return "医务科"
    elif code.startswith("N"):
        return "护理部"
    elif code.startswith("I"):
        return "院感科"
    elif code.startswith("L"):
        return "后勤保障部"
    elif code.startswith("IT") or code.startswith("INF"):
        return "信息科"

    return OWNER_SUGGESTIONS.get("其他", "医务科")


def generate_remediation_list(department: str, db_path: Optional[str] = None) -> List[RemediationItem]:
    """
    遍历所有差距项，生成整改条目

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        整改条目列表
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    gaps = calculate_gap(department, db_path)

    remediation_items = []

    for gap_item in gaps:
        # 只处理有差距的指标（gap > 0）
        if gap_item.gap <= 0:
            continue

        effort = estimate_effort(gap_item.gap, gap_item.max_score)
        actions = suggest_remediation_actions(gap_item.name, gap_item.dimension_name)
        owner = get_suggested_owner(gap_item.dimension_name, gap_item.code)
        estimated_days = EFFORT_DAYS[effort]

        item = RemediationItem(
            indicator_id=gap_item.indicator_id,
            code=gap_item.code,
            name=gap_item.name,
            dimension_name=gap_item.dimension_name,
            gap=gap_item.gap,
            effort=effort,
            actions=actions,
            suggested_owner=owner,
            estimated_days=estimated_days,
            priority=gap_item.priority
        )
        remediation_items.append(item)

    # 按优先级排序
    remediation_items.sort(key=lambda x: x.priority, reverse=True)

    return remediation_items


def render_remediation_summary(department: str, db_path: Optional[str] = None) -> None:
    """
    输出整改清单摘要到控制台

    Args:
        department: 科室名称
        db_path: 数据库路径
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    items = generate_remediation_list(department, db_path)

    if not items:
        console.print(Panel(
            "[green]✓ 该科室暂无需要整改的差距项[/green]",
            title=f"{department} - 整改清单",
            border_style="green",
            box=ROUNDED
        ))
        return

    # 统计各难度级别数量
    effort_counts = {
        EffortLevel.SIMPLE: 0,
        EffortLevel.MEDIUM: 0,
        EffortLevel.COMPLEX: 0,
    }
    total_gap = sum(item.gap for item in items)

    for item in items:
        effort_counts[item.effort] += 1

    # 输出标题面板
    console.print(Panel(
        f"[bold cyan]🏥 {department} - 整改清单[/bold cyan]\n"
        f"[yellow]共 {len(items)} 项待整改，差距总分: {total_gap:.1f}[/yellow]",
        border_style="cyan",
        box=ROUNDED
    ))
    console.print()

    # 输出统计信息
    stats_table = Table(box=ROUNDED, show_header=False)
    stats_table.add_column("难度", style="white")
    stats_table.add_column("数量", justify="right")
    stats_table.add_column("说明", style="dim")

    stats_table.add_row(
        "[green]简单[/green]",
        str(effort_counts[EffortLevel.SIMPLE]),
        "预计完成时间 ≤ 7 天"
    )
    stats_table.add_row(
        "[yellow]中等[/yellow]",
        str(effort_counts[EffortLevel.MEDIUM]),
        "预计完成时间 8-30 天"
    )
    stats_table.add_row(
        "[red]复杂[/red]",
        str(effort_counts[EffortLevel.COMPLEX]),
        "预计完成时间 > 30 天"
    )

    console.print(stats_table)
    console.print()

    # 输出整改清单表格
    table = Table(
        title="整改明细",
        box=ROUNDED,
        show_header=True,
        header_style="bold magenta"
    )
    table.add_column("优先级", justify="center", style="bold", width=6)
    table.add_column("编码", style="cyan", width=8)
    table.add_column("指标名称", style="white", min_width=18)
    table.add_column("维度", style="dim", min_width=10)
    table.add_column("差距", justify="right", style="red", width=6)
    table.add_column("难度", width=8)
    table.add_column("建议责任人", style="yellow", width=10)
    table.add_column("预计天数", justify="right", width=8)

    for idx, item in enumerate(items, 1):
        # 优先级颜色
        if idx <= 3:
            priority_style = "bold bright_green"
        elif idx <= 7:
            priority_style = "bold bright_yellow"
        else:
            priority_style = "bold bright_red"

        # 难度颜色
        effort_color = {
            EffortLevel.SIMPLE: "green",
            EffortLevel.MEDIUM: "yellow",
            EffortLevel.COMPLEX: "red"
        }.get(item.effort, "white")

        # 整改动作简述
        actions_summary = "; ".join(item.actions[:2])

        table.add_row(
            f"[{priority_style}]{idx}[/]",
            item.code,
            item.name[:18] + "..." if len(item.name) > 18 else item.name,
            f"[dim]{item.dimension_name}[/dim]",
            f"[red]{item.gap:.1f}[/red]",
            f"[{effort_color}]{item.effort.value}[/{effort_color}]",
            f"[yellow]{item.suggested_owner}[/yellow]",
            str(item.estimated_days)
        )

    console.print(table)
    console.print()

    # 输出整改建议详情
    detail_table = Table(
        title="整改建议详情",
        box=ROUNDED,
        show_header=True,
        header_style="bold cyan"
    )
    detail_table.add_column("编码", style="cyan", width=8)
    detail_table.add_column("指标名称", style="white", min_width=20)
    detail_table.add_column("整改建议", style="white", min_width=40)

    for idx, item in enumerate(items[:5], 1):  # 最多显示前5项详细建议
        actions_text = "\n".join(f"  {i+1}. {action}" for i, action in enumerate(item.actions))
        detail_table.add_row(
            item.code,
            item.name[:20] + "..." if len(item.name) > 20 else item.name,
            actions_text
        )

    console.print(detail_table)

    # 提示信息
    console.print()
    console.print(Panel(
        "[dim]提示：完整的整改建议可通过 review-station assess --show-remediation 查看[/dim]",
        border_style="dim",
        box=ROUNDED
    ))


def get_remediation_summary_text(department: str, db_path: Optional[str] = None) -> str:
    """
    获取整改清单摘要的纯文本形式（用于导出）

    Args:
        department: 科室名称
        db_path: 数据库路径

    Returns:
        纯文本格式的整改清单
    """
    if db_path is None:
        db_path = _get_db_path_safe()

    items = generate_remediation_list(department, db_path)

    if not items:
        return f"{department} 暂无需要整改的差距项"

    lines = [
        f"{'='*60}",
        f"{department} - 整改清单",
        f"{'='*60}",
        f"",
        f"共 {len(items)} 项待整改",
        f"",
    ]

    for idx, item in enumerate(items, 1):
        lines.append(f"{idx}. {item.code} {item.name}")
        lines.append(f"   维度: {item.dimension_name}")
        lines.append(f"   差距: {item.gap:.1f} | 难度: {item.effort.value} | 责任人: {item.suggested_owner} | 预计: {item.estimated_days}天")
        lines.append(f"   整改建议:")
        for action in item.actions:
            lines.append(f"   - {action}")
        lines.append("")

    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        dept = sys.argv[1]
        render_remediation_summary(dept)
    else:
        print("用法: python remediation_generator.py <科室名称>")