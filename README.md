# 便携式等级评审自查站

**portable-review-station** — 将医院等级评审指标体系预装入 SQLite 数据库，医务科/信息科插入U盘即可离线自评，导出科室级自查报告与整改优先级清单。

## 核心功能

- **离线自评引擎**：基于 SQLite，无网络依赖，插入U盘即可使用
- **多维度指标体系**：覆盖二级/三级综合医院评审指标（资质管理、医疗质量、患者安全、护理管理、院感控制、后勤管理等维度）
- **交互式科室自评**：按维度逐项引导输入自评分、举证材料
- **Rich CLI 彩色报告**：终端内可视化总分、各维度得分、差距最大项、整改优先级
- **HTML 可视化看板**：雷达图、条形图、整改清单表格，支持浏览器直接打开
- **多科室管理**：支持全院多科室独立自评与汇总
- **历史趋势对比**：跨时间对比各科室/维度得分变化
- **整改清单生成**：基于指标标准文本自动生成整改建议（非LLM，规则驱动）
- **数据导入导出**：JSON/CSV 格式，支持数据备份与迁移

## 技术栈

- Python 3.10+
- Click（CLI框架）
- Rich（终端彩色输出）
- SQLite3（标准库，无需额外数据库）

## 快速开始

### 安装依赖

```bash
pip install -r requirements.txt
```

### 初始化数据库

```bash
review-station init
```

### 导入评审指标

```bash
review-station load
# 或使用示例数据快速体验
review-station load --sample-data
```

### 开展科室自评

```bash
review-station assess
# 指定科室
review-station assess --department 内科
```

### 生成自评报告

```bash
# CLI 彩色报告
review-station report --department 内科

# HTML 可视化看板
review-station report --department 内科 --format html

# 全院汇总报告
review-station report --hospital-summary

# 查看历史趋势
review-station report --department 内科 --trend
```

### 其他常用命令

```bash
# 查看全院状态总览
review-station status

# 导出科室数据
review-station export --department 内科 --format json

# 备份数据库
review-station export --backup

# 指标库管理（管理员）
review-station admin list-indicators
review-station admin add-indicator ...
```

## 项目结构

```
portable-review-station/
├── data/                  # 指标数据与数据库
│   ├── indicators.json    # 评审指标体系
│   └── config.yml         # 配置文件
├── templates/             # HTML 报告模板
├── src/                   # 源代码
│   ├── cli.py             # CLI 入口
│   ├── database.py        # 数据库模块
│   ├── assess.py          # 自评表单
│   ├── scoring_engine.py  # 评分引擎
│   ├── rich_reporter.py   # CLI 彩色报告
│   ├── html_reporter.py   # HTML 可视化
│   └── ...
├── tests/                 # 单元测试
├── README.md
├── requirements.txt
└── buymeacoffee.png
```

## 适用场景

- 医院等级评审自查（二级/三级综合医院）
- 医务科/质控办日常指标监控
- 信息科离线评审环境搭建
- 科室自评与整改跟踪

## CLI 命令参考

### 核心命令

| 命令 | 说明 |
|------|------|
| `review-station init` | 初始化数据库（可加 --with-config 创建默认配置） |
| `review-station load` | 导入评审指标（默认 data/indicators.json） |
| `review-station load --reload` | 覆盖已有数据重新导入 |
| `review-station assess --department <科室>` | 开展科室自评 |
| `review-station assess --list` | 列出所有可用科室 |
| `review-station assess --list-dimensions` | 列出所有评审维度 |
| `review-station assess --department <科室> --summary` | 显示科室自评汇总 |
| `review-station assess --department <科室> --show-remediation` | 显示整改清单 |
| `review-station report --department <科室>` | 生成 CLI 彩色报告 |
| `review-station report --department <科室> --format html` | 生成 HTML 可视化看板 |
| `review-station report --department <科室> --format text` | 生成纯文本报告 |
| `review-station report --department <科室> --format csv` | 生成 CSV 报告 |
| `review-station report --department <科室> --trend` | 显示评分历史趋势 |
| `review-station report --department <科室> --pass-rate` | 显示达标率仪表盘 |
| `review-station report --hospital-summary` | 生成全院汇总报告 |
| `review-station status` | 查看全院自评状态总览 |
| `review-station status --department <科室>` | 查看指定科室状态 |
| `review-station status --department <科室> --set-cycle <月数>` | 设置科室自评周期 |
| `review-station status --overdue-only` | 仅显示已到期科室 |
| `review-station export --department <科室> --format json --output <文件>` | 导出科室数据 |
| `review-station export --format json --output <文件>` | 导出全院数据 |
| `review-station backup` | 备份数据库 |
| `review-station import --json-path <文件> --mode append` | 导入自评数据 |

### 科室管理

| 命令 | 说明 |
|------|------|
| `review-station departments list` | 列出所有科室 |
| `review-station departments add <科室名>` | 新增科室 |
| `review-station departments delete <ID> --confirm` | 删除科室 |

### 指标库管理（管理员）

| 命令 | 说明 |
|------|------|
| `review-station admin list-indicators` | 列出所有指标 |
| `review-station admin list-indicators --dimension <ID>` | 按维度筛选指标 |
| `review-station admin list-indicators --show-inactive` | 显示已停用的指标 |
| `review-station admin list-dimensions` | 列出所有维度 |
| `review-station admin show-indicator <ID>` | 显示指定指标详情 |
| `review-station admin add-indicator -c <代码> -n <名称> -d <维度ID> -s <标准> -m <满分>` | 添加新指标 |
| `review-station admin update-indicator <ID> -n <名称> -s <标准> -m <满分>` | 更新指标 |
| `review-station admin deactivate-indicator <ID>` | 停用指标 |
| `review-station admin reactivate-indicator <ID>` | 重新启用指标 |
| `review-station admin import-json --json-path <文件> --mode append` | 批量导入指标 |

## 常见问题（FAQ）

### Q: 初始化数据库时报错"表已存在"？
**A:** 数据库已初始化，可直接使用。如需重新初始化，先删除 `data/review.db` 文件。

### Q: 导入指标数据时提示"文件不存在"？
**A:** 确保 `data/indicators.json` 文件存在，或使用 `--json-path` 指定其他路径。

### Q: 如何查看所有可用科室？
**A:** 运行 `review-station assess --list` 或 `review-station departments list`。

### Q: 如何设置科室自评周期？
**A:** 运行 `review-station status --department <科室> --set-cycle <月数>`，例如 `--set-cycle 3` 表示季度自评。

### Q: 如何导出数据到其他系统？
**A:** 使用 `review-station export --department <科室> --format json --output data.json` 导出为 JSON 格式。

### Q: HTML 报告无法打开？
**A:** 确保使用现代浏览器（Chrome/Firefox/Edge）打开，报告为纯静态 HTML，无外部依赖。

### Q: 忘记科室自评周期怎么办？
**A:** 运行 `review-station status --department <科室>` 可查看该科室的周期设置和下次到期日。

### Q: 如何批量导入指标？
**A:** 准备符合格式的 JSON 文件，使用 `review-station admin import-json --json-path <文件>` 导入。

## License

MIT License

---

## 支持作者

如果您觉得这个项目对您有帮助，欢迎打赏支持！
Wechat:gdgdmp
![Buy Me a Coffee](buymeacoffee.png)

**Buy me a coffee (crypto)**

| 币种 | 地址 |
|------|------|
| BTC | `bc1qc0f5tv577z7yt59tw8qaq3tey98xehy32frzd` |
| ETH / USDT | `0x3b7b6c47491e4778157f0756102f134d05070704` |
| SOL | `6Xuk373zc6x6XWcAAuqvbWW92zabJdCmN3CSwpsVM6sd` |