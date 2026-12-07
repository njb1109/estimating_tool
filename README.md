# Residential Construction Estimating Tool

## What the app does

The Residential Construction Estimating Tool is a local single-user desktop application for residential construction estimators at contracting companies. It accepts multi-page PDF or PNG/JPEG plan sets, lets estimators choose and explicitly approve pages for GitHub Copilot analysis, and saves AI-generated draft quantities for concrete, wood framing (including board feet), and sheathing/board materials. Estimators review the quantities, units, source pages, assumptions, and waste factors before finalizing and exporting.

The app validates the AI response structure and supported US customary units but does not calculate or adjust material quantities locally. It does not estimate material costs, perform structural design, approve code compliance, or replace professional judgment. Estimates require an authenticated Copilot CLI session and network access.

## How to run it

### Requirements

- Python 3
- Internet access for AI plan estimating
- An authenticated GitHub Copilot CLI session

Install the application packages from the project root:

```powershell
python -m pip install -r requirements.txt
```

The required packages are:

- `PySide6` - desktop user interface
- `microsoft-copilot-sdk` - consent-gated AI material estimating from approved plan pages

Start the application:

```powershell
python main.py
```

Projects, AI-generated draft and finalized estimates, and plan notes are stored locally in SQLite. If Copilot is unavailable, the app reports the failure and preserves project data; it does not fall back to local calculations.

## Team contributions

Team roles below are derived from the repository prompt logs in `prompt-logs/`.

- **Nathan** led the desktop application shell and estimator workflow. Work includes the project and upload views, persistent project selection, table layouts and gridlines, notes, upload isolation, the review and estimate screens, preset and measurement-edit behavior, recalculation controls, and actual PDF/CSV export handling. Nathan also diagnosed Qt callbacks and upload/checklist interactions and added regression coverage for those behaviors.
- **Thane** led plan import and analysis implementation and the core data/workflow areas. Work includes PDF and image handling, prepared-page analysis, manual-entry fallback, Copilot integration decisions and setup, wall and roof sheathing derivation, the local persistence implementation, and dependency/test validation.
- **Ryan** led specification and design review and later implementation validation. Work includes the platform architecture, calculation and rounding requirements, waste factors, external-plan-review workflow, validation-plan sources, calculate/finalize behavior, confirmed-dimension mapping, stale-estimate handling, model selection, and acceptance-focused test updates.

## Outside resources and data sources

- [Desmos validation source: concrete slab](https://www.desmos.com/calculator/9rijy4zzw3)
- [Desmos validation source: wood wall framing](https://www.desmos.com/calculator/328vwugsi8)
- [Desmos validation source: wall sheathing](https://www.desmos.com/calculator/ipbkhloxub)
- [Desmos validation source: pitched roof sheathing](https://www.desmos.com/calculator/fztnytolhw)
- [PySide6 documentation](https://doc.qt.io/qtforpython-6/)
- [Microsoft Copilot SDK for Python](https://pypi.org/project/microsoft-copilot-sdk/)
- [PySide6 package](https://pypi.org/project/PySide6/)

The project's implementation formulas, required inputs, unit rules, waste factors, acceptance cases, and validation workflow are documented in [spec.md](spec.md).
