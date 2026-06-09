"""
CLI入口模块 - 便携式等级评审自查站

使用 Click 实现命令行接口，支持以下命令：
- init：初始化数据库
- load：导入指标数据
- assess：科室自评
- report：生成报告
- export：数据导出
"""
import click
import json
import sys
from pathlib import Path
from datetime import datetime

# 添加项目根目录到路径
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.database import init_db, get_db_path, list_departments, add_department, delete_department
from src.indicator_manager import (
    list_indicators,
    list_dimensions as list_dims_for_admin,
    add_indicator,
    update_indicator,
    deactivate_indicator,
    reactivate_indicator,
    import_indicators_json,
    get_indicator_by_id,
)
from src.assessment_scheduler import (
    set_assessment_cycle,
    get_assessment_cycle,
    get_next_due_date,
    get_overdue_departments,
    render_overdue_reminder,
    render_status_tree,
    render_status_table,
    update_last_assessment_date,
)


@click.group()
@click.version_option(version="1.0.0")
def review_station():
    """便携式等级评审自查站

    将医院等级评审指标体系预装入SQLite数据库，
    医务科/信息科插入U盘即可离线自评，导出科室级自查报告与整改优先级清单。
    """
    pass


@review_station.group()
def departments():
    """科室管理"""
    pass


@departments.command("list")
def departments_list():
    """列出所有科室"""
    try:
        depts = list_departments()
        if not depts:
            click.echo("暂无可用科室")
            return
        click.echo(f"共有 {len(depts)} 个科室：")
        for d in depts:
            click.echo(f"  [{d[0]}] {d[1]}")
    except Exception as e:
        click.echo(f"✗ 查询失败: {e}", err=True)
        sys.exit(1)


@departments.command("add")
@click.argument("name")
def departments_add(name):
    """新增科室"""
    try:
        dept_id = add_department(name)
        click.echo(f"✓ 科室 '{name}' 已添加 (ID: {dept_id})")
    except Exception as e:
        click.echo(f"✗ 添加失败: {e}", err=True)
        sys.exit(1)


@departments.command("delete")
@click.argument("id", type=int)
@click.option("--confirm", is_flag=True, help="确认删除")
def departments_delete(id, confirm):
    """删除科室（指定ID）"""
    if not confirm:
        click.echo("✗ 请使用 --confirm 确认删除")
        sys.exit(1)
    try:
        result = delete_department(id, confirm=True)
        if result:
            click.echo(f"✓ 科室 ID {id} 已删除")
        else:
            click.echo(f"✗ 科室 ID {id} 不存在")
            sys.exit(1)
    except Exception as e:
        click.echo(f"✗ 删除失败: {e}", err=True)
        sys.exit(1)


@review_station.group()
def admin():
    """指标库管理（管理员功能）"""
    pass


@admin.command("list-indicators")
@click.option("--dimension", "-d", type=int, default=None, help="按维度ID筛选")
@click.option("--show-inactive", is_flag=True, help="显示已停用的指标")
def admin_list_indicators(dimension, show_inactive):
    """列出所有指标（支持按维度筛选）"""
    try:
        indicators = list_indicators(dimension_filter=dimension, show_inactive=show_inactive)

        if not indicators:
            click.echo("暂无指标数据")
            return

        click.echo(f"共有 {len(indicators)} 条指标：")
        for ind in indicators:
            status = "" if ind.get('is_active') else " [已停用]"
            objective = "【客观】" if ind.get('is_objective') else "【主观】"
            click.echo(f"  [{ind['id']}] {ind['code']} | {ind['name']} | {ind['dimension_name']} | 满分{ind['max_score']} {objective}{status}")
    except Exception as e:
        click.echo(f"✗ 查询失败: {e}", err=True)
        sys.exit(1)


@admin.command("add-indicator")
@click.option("--code", "-c", required=True, help="指标代码（如 D1-001）")
@click.option("--name", "-n", required=True, help="指标名称")
@click.option("--dimension-id", "-d", type=int, required=True, help="所属维度ID")
@click.option("--standard", "-s", default="", help="评审标准")
@click.option("--max-score", "-m", type=float, default=100.0, help="最高分")
@click.option("--is-objective", "-o", type=click.Choice(["0", "1"]), default="0", help="是否客观指标（0=主观，1=客观）")
@click.option("--data-type", "-t", type=click.Choice(["numeric", "text", "boolean"]), default="numeric", help="数据类型")
def admin_add_indicator(code, name, dimension_id, standard, max_score, is_objective, data_type):
    """添加新指标"""
    try:
        is_objective_int = int(is_objective)
        success, message, indicator_id = add_indicator(
            code=code,
            name=name,
            dimension_id=dimension_id,
            standard=standard,
            max_score=max_score,
            is_objective=is_objective_int,
            data_type=data_type
        )

        if success:
            click.echo(f"✓ {message}")
        else:
            click.echo(f"✗ {message}", err=True)
            sys.exit(1)
    except Exception as e:
        click.echo(f"✗ 添加失败: {e}", err=True)
        sys.exit(1)


@admin.command("update-indicator")
@click.argument("indicator_id", type=int)
@click.option("--name", "-n", default=None, help="指标名称")
@click.option("--standard", "-s", default=None, help="评审标准")
@click.option("--max-score", "-m", type=float, default=None, help="最高分")
@click.option("--is-objective", "-o", type=click.Choice(["0", "1"]), default=None, help="是否客观指标（0=主观，1=客观）")
@click.option("--data-type", "-t", type=click.Choice(["numeric", "text", "boolean"]), default=None, help="数据类型")
def admin_update_indicator(indicator_id, name, standard, max_score, is_objective, data_type):
    """更新指标信息"""
    try:
        # 将字符串转换为整数（如果提供）
        is_objective_val = int(is_objective) if is_objective is not None else None

        success, message = update_indicator(
            indicator_id=indicator_id,
            name=name,
            standard=standard,
            max_score=max_score,
            is_objective=is_objective_val,
            data_type=data_type
        )

        if success:
            click.echo(f"✓ {message}")
        else:
            click.echo(f"✗ {message}", err=True)
            sys.exit(1)
    except Exception as e:
        click.echo(f"✗ 更新失败: {e}", err=True)
        sys.exit(1)


@admin.command("deactivate-indicator")
@click.argument("indicator_id", type=int)
def admin_deactivate_indicator(indicator_id):
    """停用指标（软删除）"""
    try:
        success, message = deactivate_indicator(indicator_id)

        if success:
            click.echo(f"✓ {message}")
        else:
            click.echo(f"✗ {message}", err=True)
            sys.exit(1)
    except Exception as e:
        click.echo(f"✗ 停用失败: {e}", err=True)
        sys.exit(1)


@admin.command("reactivate-indicator")
@click.argument("indicator_id", type=int)
def admin_reactivate_indicator(indicator_id):
    """重新启用已停用的指标"""
    try:
        success, message = reactivate_indicator(indicator_id)

        if success:
            click.echo(f"✓ {message}")
        else:
            click.echo(f"✗ {message}", err=True)
            sys.exit(1)
    except Exception as e:
        click.echo(f"✗ 启用失败: {e}", err=True)
        sys.exit(1)


@admin.command("import-json")
@click.option("--json-path", "-i", required=True, help="指标JSON文件路径")
@click.option("--mode", type=click.Choice(["append", "overwrite"]), default="append", help="导入模式：append追加，overwrite覆盖")
def admin_import_json(json_path, mode):
    """批量导入指标JSON"""
    try:
        json_file = Path(json_path)
        if not json_file.exists():
            click.echo(f"✗ 文件不存在: {json_path}", err=True)
            sys.exit(1)

        click.echo(f"正在导入指标数据（模式: {mode}）...")
        stats = import_indicators_json(json_path, mode)

        if 'error' in stats:
            click.echo(f"✗导入失败: {stats['error']}", err=True)
            sys.exit(1)

        click.echo(f"✓ 导入完成:")
        click.echo(f"  - 新增指标: {stats['added']}")
        click.echo(f"  - 更新指标: {stats['updated']}")
        click.echo(f"  - 跳过: {stats['skipped']}")

        if stats['errors']:
            click.echo(f"  - 错误数: {len(stats['errors'])}")
            for err in stats['errors'][:5]:
                click.echo(f"    ! {err}")
            if len(stats['errors']) > 5:
                click.echo(f"    ... 还有 {len(stats['errors']) - 5} 个错误")

    except Exception as e:
        click.echo(f"✗ 导入失败: {e}", err=True)
        sys.exit(1)


@admin.command("list-dimensions")
def admin_list_dimensions():
    """列出所有维度"""
    try:
        dims = list_dims_for_admin()
        if not dims:
            click.echo("暂无维度数据")
            return

        click.echo(f"共有 {len(dims)} 个维度：")
        for d in dims:
            click.echo(f"  [{d['id']}] {d['name']} | 权重: {d['weight']}")
    except Exception as e:
        click.echo(f"✗ 查询失败: {e}", err=True)
        sys.exit(1)


@admin.command("show-indicator")
@click.argument("indicator_id", type=int)
def admin_show_indicator(indicator_id):
    """显示指定指标的详细信息"""
    try:
        ind = get_indicator_by_id(indicator_id)
        if not ind:
            click.echo(f"✗ 指标ID '{indicator_id}' 不存在", err=True)
            sys.exit(1)

        status = "正常" if ind.get('is_active') else "已停用"
        objective = "客观" if ind.get('is_objective') else "主观"

        click.echo(f"指标详情:")
        click.echo(f"  ID: {ind['id']}")
        click.echo(f"  代码: {ind['code']}")
        click.echo(f"  名称: {ind['name']}")
        click.echo(f"  所属维度: {ind['dimension_name']} (ID: {ind['dimension_id']})")
        click.echo(f"  评审标准: {ind['standard']}")
        click.echo(f"  最高分: {ind['max_score']}")
        click.echo(f"  类型: {objective} | {ind['data_type']}")
        click.echo(f"  状态: {status}")

    except Exception as e:
        click.echo(f"✗ 查询失败: {e}", err=True)
        sys.exit(1)


@review_station.command()
@click.option("--db-path", default=None, help="数据库路径（默认：data/review.db）")
@click.option("--with-config", is_flag=True, help="同时创建默认配置文件")
@click.option("--skip-config", is_flag=True, help="跳过配置文件创建")
def init(db_path, with_config, skip_config):
    """初始化数据库

    创建评审指标体系所需的表结构（维度表、指标表、科室表、自评记录表等）。
    同时可以创建默认配置文件。
    """
    try:
        from src.config_manager import init_config, get_default_config_path

        if db_path is None:
            db_path = get_db_path()

        click.echo("正在初始化数据库...")
        init_db(db_path)
        click.echo(f"✓ 数据库初始化完成: {db_path}")

        # 处理配置文件
        if skip_config:
            click.echo("已跳过配置文件创建")
        elif with_config:
            config = init_config(interactive=False)
            config_path = get_default_config_path()
            click.echo(f"✓ 配置文件已创建: {config_path}")
        else:
            # 询问用户是否创建配置文件
            config_path = get_default_config_path()
            if Path(config_path).exists():
                click.echo(f"配置文件已存在: {config_path}")
            else:
                click.echo("")
                response = click.prompt(
                    f"是否创建默认配置文件？\n  配置文件路径: {config_path}\n  将包含：评审标准版本、科室列表、自评周期、数据库路径等配置\n  输入 'y' 创建，或 'n' 跳过",
                    default='y'
                )
                if response.lower() == 'y':
                    config = init_config(interactive=False)
                    click.echo(f"✓ 配置文件已创建: {config_path}")
                else:
                    click.echo("已跳过配置文件创建")

    except Exception as e:
        click.echo(f"✗ 初始化失败: {e}", err=True)
        sys.exit(1)


@review_station.command()
@click.option("--json-path", default=None, help="指标JSON文件路径")
@click.option("--reload", is_flag=True, help="覆盖已有数据重新导入")
@click.option("--sample-data", is_flag=True, help="生成并导入示例数据（用于快速试用）")
def load(json_path, reload, sample_data):
    """导入评审指标数据

    将指标JSON文件导入SQLite数据库。
    默认读取 data/indicators.json。

    使用 --sample-data 可快速生成模拟数据进行试用。
    """
    try:
        from src.load_indicators import load_json, validate_indicators, clear_indicators_data, load_dimensions, load_indicators, get_connection, init_db

        # 处理示例数据生成
        if sample_data:
            from data.generate_sample_data import generate_full_sample_data, save_sample_data
            from src.data_import import import_data
            import sys

            click.echo("正在生成示例数据...")

            # 加载指标数据
            indicators_path = Path(get_db_path()).parent / "indicators.json"
            indicators_data = None
            if indicators_path.exists():
                with open(indicators_path, "r", encoding="utf-8") as f:
                    indicators_data = json.load(f)

            # 生成5个科室的示例数据
            sample_json_data = generate_full_sample_data(n_departments=5, indicators_data=indicators_data)

            # 保存到临时文件
            import tempfile
            with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as tmp_file:
                json.dump(sample_json_data, tmp_file, ensure_ascii=False, indent=2)
                temp_json_path = tmp_file.name

            click.echo(f"✓ 示例数据已生成（5个科室）")

            # 初始化数据库
            init_db()

            # 导入示例数据
            click.echo("正在导入示例自评数据...")
            stats = import_data(temp_json_path, "overwrite")
            click.echo(f"✓ 导入完成:")
            click.echo(f"  - 处理科室数: {stats['departments_processed']}")
            click.echo(f"  - 新增记录: {stats['records_imported']}")
            click.echo(f"  - 更新记录: {stats['records_updated']}")
            click.echo(f"  - 跳过记录: {stats['records_skipped']}")

            # 清理临时文件
            import os
            try:
                os.unlink(temp_json_path)
            except:
                pass

            # 同时导入指标数据（如果尚未导入）
            conn = get_connection()
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM indicators")
            ind_count = cursor.fetchone()[0]
            conn.close()

            if ind_count == 0 and indicators_path.exists():
                click.echo("指标库为空，正在导入指标数据...")
                data = load_json(indicators_path)
                conn = get_connection()
                dimension_map = load_dimensions(conn, data.get('dimensions', []))
                loaded_count = load_indicators(conn, data.get('indicators', []), dimension_map)
                conn.close()
                click.echo(f"✓ 已导入 {loaded_count} 条指标数据")

            return

        if json_path is None:
            json_path = Path(get_db_path()).parent / "indicators.json"
        else:
            json_path = Path(json_path)

        if not json_path.exists():
            click.echo(f"✗ 文件不存在: {json_path}", err=True)
            sys.exit(1)

        click.echo("正在导入指标数据...")

        # 加载JSON数据
        data = load_json(json_path)

        # 初始化数据库
        init_db()

        # 获取数据库连接
        conn = get_connection()

        # 验证数据
        is_valid, errors = validate_indicators(data)
        if not is_valid:
            click.echo("✗ 数据验证失败:", err=True)
            for err in errors:
                click.echo(f"  - {err}", err=True)
            sys.exit(1)

        # 清空现有数据
        if reload:
            click.echo("清空现有指标数据...")
            clear_indicators_data(conn)

        # 加载维度
        dimension_map = load_dimensions(conn, data.get('dimensions', []))

        # 加载指标
        loaded_count = load_indicators(conn, data.get('indicators', []), dimension_map)

        # 统计
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM dimensions")
        dim_count = cursor.fetchone()[0]
        conn.close()

        click.echo(f"✓ 成功导入 {loaded_count} 条指标数据（{dim_count} 个维度）")
    except Exception as e:
        click.echo(f"✗ 导入失败: {e}", err=True)
        sys.exit(1)


@review_station.command()
@click.option("--department", default=None, help="科室名称")
@click.option("--list", "list_depts", is_flag=True, help="列出所有科室")
@click.option("--list-dimensions", is_flag=True, help="列出所有维度")
@click.option("--summary", is_flag=True, help="显示科室自评汇总")
@click.option("--show-remediation", is_flag=True, help="显示整改清单")
def assess(department, list_depts, list_dimensions, summary, show_remediation):
    """科室自评

    进行科室自评，录入各指标得分和举证材料。
    """
    try:
        from src.assess import (
            list_departments,
            list_dimensions as list_dims_func,
            interactive_assess,
            show_assessment_summary
        )
    except ImportError as e:
        click.echo(f"✗ 科室自评模块导入失败: {e}", err=True)
        sys.exit(1)

    if list_depts:
        depts = list_departments()
        if not depts:
            click.echo("暂无可用科室，请先进行自评")
            return
        click.echo("可用科室列表：")
        for dept in depts:
            click.echo(f"  - {dept}")
        return

    if list_dimensions:
        dims = list_dims_func()
        if not dims:
            click.echo("暂无可用维度，请先导入指标数据")
            return
        click.echo("可用维度列表：")
        for d in dims:
            click.echo(f"  - {d['name']} (权重: {d['weight']})")
        return

    if summary:
        if department is None:
            click.echo("✗ 请指定科室名称：--department <科室名>", err=True)
            sys.exit(1)
        show_assessment_summary(department)
        return

    if show_remediation:
        if department is None:
            click.echo("✗ 请指定科室名称：--department <科室名>", err=True)
            sys.exit(1)
        try:
            from src.remediation_generator import render_remediation_summary
        except ImportError as e:
            click.echo(f"✗ 整改清单模块导入失败: {e}", err=True)
            sys.exit(1)
        render_remediation_summary(department)
        return

    if department is None:
        click.echo("✗ 请指定科室名称：--department <科室名>", err=True)
        sys.exit(1)

    # 执行交互式自评
    success = interactive_assess(department)
    if not success:
        sys.exit(1)


@review_station.command()
@click.option("--department", default=None, help="科室名称")
@click.option("--format", "output_format", type=click.Choice(["cli", "html", "text", "csv"]), default="cli", help="报告格式")
@click.option("--output", "-o", default=None, help="输出文件路径")
@click.option("--open-browser", is_flag=True, help="自动打开浏览器（仅HTML格式）")
@click.option("--hospital-summary", is_flag=True, help="生成全院汇总报告")
@click.option("--trend", is_flag=True, help="显示评分历史趋势")
@click.option("--pass-rate", is_flag=True, help="显示达标率仪表盘")
@click.pass_obj
def report(obj, department, output_format, output, open_browser, hospital_summary, trend, pass_rate):
    """生成自评报告

    根据已录入的自评数据生成科室级或全院汇总报告。
    """
    # 导入reporter模块
    try:
        from src.rich_reporter import generate_cli_report
        from src.html_reporter import generate_html_report
        from src.text_reporter import save_plain_text_report, save_csv_report
    except ImportError as e:
        click.echo(f"✗ 报告生成模块导入失败: {e}", err=True)
        sys.exit(1)

    if trend:
        if department is None:
            click.echo("✗ 请指定科室名称：--department <科室名>", err=True)
            sys.exit(1)
        try:
            from src.score_history import render_trend_chart, render_dimension_trend
            render_trend_chart(department)
            click.echo("")
            render_dimension_trend(department)
        except Exception as e:
            click.echo(f"✗ 趋势分析失败: {e}", err=True)
            sys.exit(1)
        return

    if hospital_summary:
        try:
            from src.hospital_summary_report import render_summary_report
            render_summary_report()
        except Exception as e:
            click.echo(f"✗ 全院汇总报告生成失败: {e}", err=True)
            sys.exit(1)
        return

    if pass_rate:
        try:
            from src.scoring_engine import (
                calculate_pass_rate,
                get_unpassed_indicators,
                hospital_pass_rate_summary
            )
            from rich.console import Console
            from rich.table import Table
            from rich.panel import Panel
            from rich.progress import Progress, SpinnerColumn, TextColumn

            console = Console()

            if department:
                # 单科室达标率
                result = calculate_pass_rate(department)
                if "error" in result:
                    click.echo(f"✗ {result['error']}", err=True)
                    sys.exit(1)

                console.print(Panel(f"[bold]科室: {department}[/bold]  达标阈值: {result.get('pass_threshold_pct', 90):.0f}%", expand=False))

                # 各维度达标率表格
                if "dimensions" in result:
                    table = Table(title="各维度达标率")
                    table.add_column("维度", style="cyan")
                    table.add_column("总指标数", justify="right")
                    table.add_column("达标数", justify="right")
                    table.add_column("达标率", justify="right")

                    for dim in result["dimensions"]:
                        rate = dim["pass_rate"]
                        rate_color = "green" if rate >= 90 else "yellow" if rate >= 70 else "red"
                        table.add_row(
                            dim["dimension_name"],
                            str(dim["total_indicators"]),
                            str(dim["passed_indicators"]),
                            f"[{rate_color}]{rate:.1f}%[/{rate_color}]"
                        )

                    console.print(table)

                    # 未达标指标
                    unpassed = get_unpassed_indicators(department)
                    if unpassed:
                        console.print(f"\n[bold yellow]未达标指标 ({len(unpassed)}项)：[/bold yellow]")
                        for ind in unpassed[:10]:
                            gap = ind["gap_from_pass"]
                            console.print(f"  • {ind['code']} {ind['name']} (差 {gap:.1f} 分)")
                        if len(unpassed) > 10:
                            console.print(f"  ... 还有 {len(unpassed) - 10} 项未达标")
                else:
                    #特定维度
                    rate = result["pass_rate"]
                    rate_color = "green" if rate >= 90 else "yellow" if rate >= 70 else "red"
                    console.print(f"[bold]{result['dimension_name']}[/bold] 达标率: [{rate_color}]{rate:.1f}%[/{rate_color}]")
                    console.print(f"总指标数: {result['total_indicators']}  达标数: {result['passed_indicators']}")

            else:
                # 全院达标率汇总
                summary = hospital_pass_rate_summary()
                console.print(Panel(f"[bold]全院达标率仪表盘[/bold]  达标阈值: {summary.get('pass_threshold_pct', 90):.0f}%", expand=False))

                hospital_rate = summary["hospital_pass_rate"]
                rate_color = "green" if hospital_rate >= 90 else "yellow" if hospital_rate >= 70 else "red"
                console.print(f"\n[bold]全院达标率: [/bold][{rate_color}]{hospital_rate:.1f}%[/{rate_color}]\n")

                # 各科室达标率表格
                table = Table(title="各科室达标率")
                table.add_column("科室", style="cyan")
                table.add_column("达标率", justify="right")
                table.add_column("状态", justify="center")

                for dept in summary["departments"]:
                    rate = dept["overall_pass_rate"]
                    rate_color = "green" if rate >= 90 else "yellow" if rate >= 70 else "red"
                    status = "✓ 达标" if rate >= 90 else "⚠ 预警" if rate >= 70 else "✗ 不达标"
                    table.add_row(
                        dept["department_name"],
                        f"[{rate_color}]{rate:.1f}%[/{rate_color}]",
                        f"[{rate_color}]{status}[/{rate_color}]"
                    )

                console.print(table)

        except Exception as e:
            click.echo(f"✗ 达标率查询失败: {e}", err=True)
            sys.exit(1)
        return

    if department is None:
        click.echo("✗ 请指定科室名称：--department <科室名>", err=True)
        sys.exit(1)

    try:
        if output_format == "html":
            # HTML报告生成
            html_path = generate_html_report(department, output, open_browser=open_browser)
            click.echo(f"✓ HTML报告已生成: {html_path}")
        elif output_format == "text":
            # 纯文本报告
            if not output:
                output = f"{department}_report.txt"
            text_path = save_plain_text_report(department, output)
            click.echo(f"✓ 文本报告已保存: {text_path}")
        elif output_format == "csv":
            # CSV报告
            if not output:
                output = f"{department}_report.csv"
            csv_path = save_csv_report(department, output)
            click.echo(f"✓ CSV报告已保存: {csv_path}")
        elif output:
            generate_cli_report(department, "file", output_path=output)
            click.echo(f"✓ 报告已保存: {output}")
        else:
            generate_cli_report(department, "console")
    except Exception as e:
        click.echo(f"✗ 生成报告失败: {e}", err=True)
        sys.exit(1)


@review_station.command()
@click.option("--department", default=None, help="科室名称（不指定则导出全院）")
@click.option("--format", "output_format", type=click.Choice(["json", "csv"]), default="json", help="导出格式")
@click.option("--output", "-o", required=True, help="输出文件路径")
def export(department, output_format, output):
    """导出数据

    将科室或全院自评数据导出为JSON或CSV格式。
    """
    try:
        from src.data_export import export_department_data, export_all_departments
    except ImportError as e:
        click.echo(f"✗ 数据导出模块导入失败: {e}", err=True)
        sys.exit(1)

    try:
        if department:
            export_department_data(department, output_format, output)
        else:
            export_all_departments(output_format, output)
        click.echo(f"✓ 数据已导出: {output}")
    except Exception as e:
        click.echo(f"✗ 导出失败: {e}", err=True)
        sys.exit(1)


@review_station.command()
@click.option("--json-path", "-i", required=True, help="导入JSON文件路径")
@click.option("--mode", "import_mode", type=click.Choice(["overwrite", "append"]), default="append", help="导入模式：overwrite覆盖已有数据，append追加新数据")
@click.option("--backup", is_flag=True, help="导入前自动备份数据库")
def import_cmd(json_path, import_mode, backup):
    """导入数据

    从JSON文件导入自评记录，支持覆盖或追加模式。
    """
    try:
        from src.data_import import import_data, backup_db
    except ImportError as e:
        click.echo(f"✗ 数据导入模块导入失败: {e}", err=True)
        sys.exit(1)

    try:
        json_file = Path(json_path)
        if not json_file.exists():
            click.echo(f"✗ 文件不存在: {json_path}", err=True)
            sys.exit(1)

        # 导入前备份
        if backup:
            from src.database import get_db_path
            db_path = get_db_path()
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = str(Path(db_path).parent / f"backup_before_import_{timestamp}.db")
            click.echo(f"正在备份数据库到: {backup_path}")
            backup_db(backup_path)
            click.echo("✓ 数据库已备份")

        click.echo(f"正在导入数据（模式: {import_mode}）...")
        stats = import_data(json_path, import_mode)
        click.echo(f"✓ 导入完成:")
        click.echo(f"  - 处理科室数: {stats['departments_processed']}")
        click.echo(f"  - 新增记录: {stats['records_imported']}")
        click.echo(f"  - 更新记录: {stats['records_updated']}")
        click.echo(f"  - 跳过记录: {stats['records_skipped']}")
    except Exception as e:
        click.echo(f"✗ 导入失败: {e}", err=True)
        sys.exit(1)


@review_station.command()
@click.option("--department", default=None, help="科室名称")
@click.option("--set-cycle", type=int, default=None, help="设置自评周期（月数）")
@click.option("--overdue-only", is_flag=True, help="仅显示已到期科室")
def status(department, set_cycle, overdue_only):
    """查看自评状态

    显示全院各科室自评进度，包括上次自评日期、距下次到期天数、总体状态等。
    可使用 --set-cycle 设置科室自评周期。
    """
    try:
        from src.assessment_scheduler import (
            set_assessment_cycle as set_cycle_func,
            get_assessment_cycle,
            get_next_due_date,
            get_overdue_departments,
            render_overdue_reminder as render_reminder,
            render_status_tree,
            render_status_table,
        )
    except ImportError as e:
        click.echo(f"✗ 自评提醒模块导入失败: {e}", err=True)
        sys.exit(1)

    # 设置科室周期
    if set_cycle is not None:
        if department is None:
            click.echo("✗ 设置周期需要指定科室：--department <科室名>", err=True)
            sys.exit(1)
        result = set_cycle_func(department, set_cycle)
        if result["success"]:
            click.echo(f"✓ {result['message']}")
            next_due = result.get("next_due_date")
            if next_due:
                click.echo(f"  下次到期日: {next_due.strftime('%Y-%m-%d')}")
        else:
            click.echo(f"✗ {result['message']}", err=True)
            sys.exit(1)
        return

    # 显示单个科室状态
    if department:
        cycle_info = get_assessment_cycle(department)
        if not cycle_info:
            click.echo(f"✗ 科室 '{department}' 不存在", err=True)
            sys.exit(1)

        click.echo(f"科室: {department}")
        click.echo(f"自评周期: {cycle_info['cycle_months']} 个月")
        if cycle_info.get("last_assessment_date"):
            click.echo(f"上次自评: {cycle_info['last_assessment_date']}")
        else:
            click.echo("上次自评: 从未")

        next_due = get_next_due_date(department)
        if next_due:
            click.echo(f"下次到期日: {next_due.strftime('%Y-%m-%d')}")
        else:
            click.echo("下次到期日: 未设置")
        return

    # 显示全院状态
    if overdue_only:
        # 仅显示到期提醒
        render_reminder()
    else:
        # 显示完整状态表格
        console = __import__("rich.console", fromlist=["Console"]).Console()
        console.print(render_status_tree())
        console.print()
        console.print(render_status_table())


@review_station.command()
@click.option("--backup-path", "-b", default=None, help="备份文件路径（默认自动生成）")
def backup(backup_path):
    """备份数据库

    创建数据库的完整备份。
    """
    try:
        from src.data_import import backup_db
        from src.database import get_db_path
    except ImportError as e:
        click.echo(f"✗ 备份模块导入失败: {e}", err=True)
        sys.exit(1)

    try:
        if backup_path is None:
            db_path = get_db_path()
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            backup_path = str(Path(db_path).parent / f"review_backup_{timestamp}.db")

        backup_db(backup_path)
        click.echo(f"✓ 数据库已备份: {backup_path}")
    except Exception as e:
        click.echo(f"✗ 备份失败: {e}", err=True)
        sys.exit(1)


def main():
    """CLI入口函数"""
    review_station()


if __name__ == "__main__":
    main()