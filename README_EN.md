# Portable Hospital Accreditation Self-Assessment Station

**portable-review-station** — Pre-loads hospital accreditation indicator system into SQLite database. Medical affairs/IT departments insert a USB drive for offline self-assessment, export department-level self-assessment reports and remediation priority lists.

## Core Features

- **Offline Self-Assessment Engine**: SQLite-based, no network dependency, usable by inserting a USB drive
- **Multi-Dimensional Indicator System**: Covers Level 2/Level3 general hospital accreditation indicators (qualification management, medical quality, patient safety, nursing management, infection control, logistics management, etc.)
- **Interactive Department Self-Assessment**: Step-by-step guided input of self-assessment scores and supporting materials by dimension
- **Rich CLI Color Reports**: Terminal visualization of total scores, dimension scores, largest gaps, and remediation priorities
- **HTML Visualization Dashboard**: Radar charts, bar charts, remediation list tables, openable directly in browser
- **Multi-Department Management**: Supports independent self-assessment and aggregation across all hospital departments
- **Historical Trend Comparison**: Cross-time comparison of department/dimension score changes
- **Remediation List Generation**: Automatically generates remediation suggestions based on indicator standards (non-LLM, rule-driven)
- **Data Import/Export**: JSON/CSV format, supports data backup and migration

## Tech Stack

- Python 3.10+
- Click (CLI framework)
- Rich (terminal color output)
- SQLite3 (standard library, no additional database required)

## Quick Start

### Install Dependencies

```bash
pip install -r requirements.txt
```

### Initialize Database

```bash
review-station init
```

### Load Accreditation Indicators

```bash
review-station load
# Or use sample data for quick experience
review-station load --sample-data
```

### Conduct Department Self-Assessment

```bash
review-station assess
# Specify department
review-station assess --department 内科
```

### Generate Self-Assessment Report

```bash
# CLI color report
review-station report --department 内科

# HTML visualization dashboard
review-station report --department 内科 --format html

# Hospital-wide summary report
review-station report --hospital-summary

# View historical trends
review-station report --department 内科 --trend
```

### Other Common Commands

```bash
# View hospital-wide status overview
review-station status

# Export department data
review-station export --department 内科 --format json

# Backup database
review-station export --backup

# Indicator library management (admin)
review-station admin list-indicators
review-station admin add-indicator ...
```

## Project Structure

```
portable-review-station/
├── data/                  # Indicator data and database
│   ├── indicators.json    # Accreditation indicator system
│   └── config.yml         # Configuration file
├── templates/             # HTML report templates
├── src/                   # Source code
│   ├── cli.py             # CLI entry point
│   ├── database.py        # Database module
│   ├── assess.py          # Self-assessment form
│   ├── scoring_engine.py  # Scoring engine
│   ├── rich_reporter.py   # CLI color report
│   ├── html_reporter.py   # HTML visualization
│   └── ...
├── tests/                 # Unit tests
├── README.md
├── requirements.txt
└── buymeacoffee.png
```

## Applicable Scenarios

- Hospital accreditation self-assessment (Level 2/Level 3 general hospitals)
- Daily indicator monitoring for medical affairs/quality control offices
- IT department offline accreditation environment setup
- Department self-assessment and remediation tracking

## CLI Command Reference

### Core Commands

| Command | Description |
|---------|-------------|
| `review-station init` | Initialize database (add --with-config to create default configuration) |
| `review-station load` | Import accreditation indicators (default data/indicators.json) |
| `review-station load --reload` | Reload and replace existing data |
| `review-station assess --department <科室>` | Conduct department self-assessment |
| `review-station assess --list` | List all available departments |
| `review-station assess --list-dimensions` | List all accreditation dimensions |
| `review-station assess --department <科室> --summary` | Show department self-assessment summary |
| `review-station assess --department <科室> --show-remediation` | Show remediation list |
| `review-station report --department <科室>` | Generate CLI color report |
| `review-station report --department <科室> --format html` | Generate HTML visualization dashboard |
| `review-station report --department <科室> --format text` | Generate plain text report |
| `review-station report --department <科室> --format csv` | Generate CSV report |
| `review-station report --department <科室> --trend` | Show score history trends |
| `review-station report --department <科室> --pass-rate` | Show pass rate dashboard |
| `review-station report --hospital-summary` | Generate hospital-wide summary report |
| `review-station status` | View hospital-wide self-assessment status overview |
| `review-station status --department <科室>` | View specified department status |
| `review-station status --department <科室> --set-cycle <月数>` | Set department self-assessment cycle |
| `review-station status --overdue-only` | Show only overdue departments |
| `review-station export --department <科室> --format json --output <文件>` | Export department data |
| `review-station export --format json --output <文件>` | Export hospital-wide data |
| `review-station backup` | Backup database |
| `review-station import --json-path <文件> --mode append` | Import self-assessment data |

### Department Management

| Command | Description |
|---------|-------------|
| `review-station departments list` | List all departments |
| `review-station departments add <科室名>` | Add new department |
| `review-station departments delete <ID> --confirm` | Delete department |

### Indicator Library Management (Admin)

| Command | Description |
|---------|-------------|
| `review-station admin list-indicators` | List all indicators |
| `review-station admin list-indicators --dimension <ID>` | Filter indicators by dimension |
| `review-station admin list-indicators --show-inactive` | Show deactivated indicators |
| `review-station admin list-dimensions` | List all dimensions |
| `review-station admin show-indicator <ID>` | Show specified indicator details |
| `review-station admin add-indicator -c <代码> -n <名称> -d <维度ID> -s <标准> -m <满分>` | Add new indicator |
| `review-station admin update-indicator <ID> -n <名称> -s <标准> -m <满分>` | Update indicator |
| `review-station admin deactivate-indicator <ID>` | Deactivate indicator |
| `review-station admin reactivate-indicator <ID>` | Reactivate indicator |
| `review-station admin import-json --json-path <文件> --mode append` | Batch import indicators |

## FAQ

### Q: Error "table already exists" when initializing database?
**A:** Database is already initialized and ready to use. To reinitialize, first delete the `data/review.db` file.

### Q: Prompt "file does not exist" when importing indicator data?
**A:** Ensure `data/indicators.json` file exists, or use `--json-path` to specify another path.

### Q: How to view all available departments?
**A:** Run `review-station assess --list` or `review-station departments list`.

### Q: How to set department self-assessment cycle?
**A:** Run `review-station status --department <科室> --set-cycle <月数>`, for example `--set-cycle 3` means quarterly self-assessment.

### Q: How to export data to other systems?
**A:** Use `review-station export --department <科室> --format json --output data.json` to export in JSON format.

### Q: HTML report won't open?
**A:** Ensure using a modern browser (Chrome/Firefox/Edge). The report is pure static HTML with no external dependencies.

### Q: Forgot department self-assessment cycle?
**A:** Run `review-station status --department <科室>` to view the department's cycle settings and next due date.

### Q: How to batch import indicators?
**A:** Prepare a JSON file in the correct format, use `review-station admin import-json --json-path <文件>` to import.

## License

MIT License