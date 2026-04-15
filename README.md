# HBM CapEx Shock Analyzer

A terminal CLI tool that models GPU cluster economics under HBM (High Bandwidth Memory) price shock scenarios. Built for quick, offline sensitivity analysis — no network required, results in under a second.

## What It Does

Given a HBM price shock percentage and a GPU cluster size, the tool outputs:

1. **Scenario comparison table** — Base / Moderate (+30%) / Severe (+80%) / Custom shocks side-by-side
2. **Cost structure breakdown** — Annualized GPU, networking, cooling, OpEx, and power costs as an ASCII bar chart
3. **Breakeven analysis** — The exact HBM shock % at which cloud provider profit margin falls below your threshold
4. **Sensitivity sweep** — Profit margin at 0% / 20% / 40% / 60% / 80% / 100% HBM shocks

## Installation

```bash
pip install -r requirements.txt
```

## Usage

### Interactive mode (default — no arguments)

```bash
python main.py
```

Prompts you for:
- HBM price shock (%)
- GPU count (supports `k` suffix: `10k` = 10,000)
- Target profit margin threshold (%, default 20)
- Cloud provider: `AWS` / `Azure` / `GCP` / `Custom`

### Command-line argument mode

```bash
python main.py --hbm-shock 50 --gpu-count 10000 --margin 20 --provider AWS
```

```bash
python main.py --hbm-shock 80 --gpu-count 50k --margin 15 --provider GCP
```

All parameters:

| Flag | Description | Default |
|------|-------------|---------|
| `--hbm-shock` | HBM price increase in % (e.g. `50` = +50%) | required |
| `--gpu-count` | Number of H100 GPUs (supports `k`, e.g. `10k`) | required |
| `--margin` | Profit margin threshold (%) | `20` |
| `--provider` | Cloud provider preset | `Custom` |

## Cloud Provider Presets

| Provider | PUE | Power Cost |
|----------|-----|------------|
| AWS      | 1.20 | $0.055/kWh |
| Azure    | 1.18 | $0.050/kWh |
| GCP      | 1.10 | $0.045/kWh |
| Custom   | 1.30 | $0.060/kWh |

## Assumptions & Limitations

This is a **simplified financial model** intended for directional analysis, not precise investment decisions.

- **GPU baseline**: H100 at $30,000/unit with HBM representing 35% of BOM cost
- **HBM shock pass-through**: Assumed 100% — GPU vendors pass HBM cost increases directly to OEM prices
- **Revenue model**: Fixed GPU rental at $3.00/hr/GPU at 80% utilization. Real cloud pricing varies widely by contract, region, and GPU type
- **CapEx fractions**: Networking (15%), cooling (10%), and other (5%) are fixed ratios of total CapEx; in practice these vary by cluster topology and data center design
- **Depreciation**: Straight-line over 4 years; accelerated depreciation schedules are not modeled
- **OpEx**: Modeled as 12% of CapEx annually; excludes labor, SaaS tooling, and bandwidth costs
- **No memory stacking**: Does not model HBM4 / HBM4E transitions or capacity-per-stack improvements
- **Single GPU type**: Only models H100-class GPUs; does not account for AMD MI300X or custom ASICs
- **Static market**: GPU rental prices and competitor supply responses are held constant

Use this tool to understand *relative* sensitivity and breakeven thresholds, not to derive absolute P&L forecasts.
