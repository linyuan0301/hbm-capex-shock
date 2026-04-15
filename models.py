from dataclasses import dataclass

# Baseline parameters (2024 industry reference values)
BASELINE = {
    'hbm_price_per_gb': 12.0,          # USD/GB, HBM3e baseline price
    'hbm_capacity_per_gpu': 80,         # GB per H100
    'gpu_tdp_w': 700,                   # H100 TDP in watts
    'gpu_base_price': 30000,            # USD per H100 (including NVLink board)
    'hbm_cost_fraction_of_gpu': 0.35,  # HBM as ~35% of GPU BOM cost
    'pue': 1.3,                         # Data center PUE
    'power_cost_per_kwh': 0.06,         # USD per kWh
    'networking_fraction': 0.15,        # Networking as fraction of total CapEx
    'cooling_infra_fraction': 0.10,     # Cooling infrastructure fraction
    'opex_annual_fraction': 0.12,       # Annual OpEx / CapEx
    'depreciation_years': 4,            # GPU depreciation years
}

# Cloud provider presets: (pue, power_cost_per_kwh)
CLOUD_PROVIDER_PRESETS = {
    'AWS':    {'pue': 1.20, 'power_cost_per_kwh': 0.055},
    'Azure':  {'pue': 1.18, 'power_cost_per_kwh': 0.050},
    'GCP':    {'pue': 1.10, 'power_cost_per_kwh': 0.045},
    'Custom': {'pue': 1.30, 'power_cost_per_kwh': 0.060},
}

# Assumed GPU rental price per H100 per hour (for ROI calculation)
GPU_RENTAL_PRICE_PER_HOUR = 3.00  # USD/hr/H100 (market reference ~$2.5–3.5)
HOURS_PER_YEAR = 8760
UTILIZATION_RATE = 0.80  # 80% utilization assumed


@dataclass
class ClusterAnalysis:
    scenario_name: str
    hbm_shock_pct: float           # e.g. 30 means +30%
    gpu_count: int
    gpu_unit_price: float          # USD
    cluster_capex: float           # USD
    gpu_capex: float               # USD (GPU hardware only)
    networking_capex: float        # USD
    cooling_capex: float           # USD
    other_capex: float             # USD
    annual_depreciation: float     # USD/year
    annual_opex: float             # USD/year
    annual_power_cost: float       # USD/year
    annual_total_cost: float       # USD/year
    annual_revenue: float          # USD/year
    profit_margin_pct: float       # %
    status: str                    # healthy / warning / loss


def compute_gpu_unit_price(hbm_shock_pct: float) -> float:
    """
    Estimate new GPU price after HBM price shock.
    HBM cost is ~35% of GPU BOM. A +X% HBM shock increases GPU price by 0.35 * X%.
    """
    hbm_multiplier = 1 + (hbm_shock_pct / 100)
    non_hbm_fraction = 1 - BASELINE['hbm_cost_fraction_of_gpu']
    hbm_fraction = BASELINE['hbm_cost_fraction_of_gpu']
    new_price = BASELINE['gpu_base_price'] * (non_hbm_fraction + hbm_fraction * hbm_multiplier)
    return new_price


def compute_cluster_analysis(
    scenario_name: str,
    hbm_shock_pct: float,
    gpu_count: int,
    margin_threshold_pct: float = 20.0,
    cloud_provider: str = 'Custom',
) -> ClusterAnalysis:
    """
    Full cluster cost analysis for a given HBM shock scenario.
    """
    if hbm_shock_pct < -100:
        raise ValueError("HBM shock cannot be less than -100%")
    if gpu_count <= 0:
        raise ValueError("GPU count must be positive")

    provider = CLOUD_PROVIDER_PRESETS.get(cloud_provider, CLOUD_PROVIDER_PRESETS['Custom'])
    pue = provider['pue']
    power_cost = provider['power_cost_per_kwh']

    # GPU unit price after shock
    gpu_unit_price = compute_gpu_unit_price(hbm_shock_pct)

    # GPU hardware CapEx
    gpu_capex = gpu_unit_price * gpu_count

    # Total CapEx: GPU hardware is what's left after networking and cooling fractions
    # networking_fraction and cooling_infra_fraction are fractions of TOTAL CapEx
    # So: gpu_capex = total_capex * (1 - networking_fraction - cooling_infra_fraction - other_fraction)
    # Assume "other" = 5%
    other_fraction = 0.05
    gpu_fraction = 1.0 - BASELINE['networking_fraction'] - BASELINE['cooling_infra_fraction'] - other_fraction
    cluster_capex = gpu_capex / gpu_fraction

    networking_capex = cluster_capex * BASELINE['networking_fraction']
    cooling_capex = cluster_capex * BASELINE['cooling_infra_fraction']
    other_capex = cluster_capex * other_fraction

    # Annual depreciation (straight-line)
    annual_depreciation = cluster_capex / BASELINE['depreciation_years']

    # Annual OpEx
    annual_opex = cluster_capex * BASELINE['opex_annual_fraction']

    # Annual power cost
    gpu_power_kw = BASELINE['gpu_tdp_w'] / 1000.0
    annual_power_kwh = gpu_count * gpu_power_kw * HOURS_PER_YEAR * pue
    annual_power_cost = annual_power_kwh * power_cost

    # Annual total cost
    annual_total_cost = annual_depreciation + annual_opex + annual_power_cost

    # Annual revenue (rental)
    annual_revenue = gpu_count * GPU_RENTAL_PRICE_PER_HOUR * HOURS_PER_YEAR * UTILIZATION_RATE

    # Profit margin
    annual_profit = annual_revenue - annual_total_cost
    profit_margin_pct = (annual_profit / annual_revenue) * 100 if annual_revenue > 0 else -999

    # Status
    if profit_margin_pct >= margin_threshold_pct:
        status = 'healthy'
    elif profit_margin_pct >= 0:
        status = 'warning'
    else:
        status = 'loss'

    return ClusterAnalysis(
        scenario_name=scenario_name,
        hbm_shock_pct=hbm_shock_pct,
        gpu_count=gpu_count,
        gpu_unit_price=gpu_unit_price,
        cluster_capex=cluster_capex,
        gpu_capex=gpu_capex,
        networking_capex=networking_capex,
        cooling_capex=cooling_capex,
        other_capex=other_capex,
        annual_depreciation=annual_depreciation,
        annual_opex=annual_opex,
        annual_power_cost=annual_power_cost,
        annual_total_cost=annual_total_cost,
        annual_revenue=annual_revenue,
        profit_margin_pct=profit_margin_pct,
        status=status,
    )


def find_breakeven_shock(
    gpu_count: int,
    margin_threshold_pct: float = 20.0,
    cloud_provider: str = 'Custom',
) -> float:
    """
    Binary search for the HBM shock % at which profit margin crosses the threshold.
    Returns the breakeven shock percentage.
    """
    lo, hi = -90.0, 500.0

    def margin_at(shock: float) -> float:
        result = compute_cluster_analysis(
            'breakeven', shock, gpu_count, margin_threshold_pct, cloud_provider
        )
        return result.profit_margin_pct

    # Check if already below threshold at lo
    if margin_at(lo) <= margin_threshold_pct:
        return lo

    for _ in range(60):
        mid = (lo + hi) / 2
        if margin_at(mid) > margin_threshold_pct:
            lo = mid
        else:
            hi = mid
        if hi - lo < 0.01:
            break

    return (lo + hi) / 2


def format_usd(value: float) -> str:
    """Format USD value as $XM or $X.XXB."""
    abs_val = abs(value)
    sign = '-' if value < 0 else ''
    if abs_val >= 1e9:
        return f"{sign}${abs_val / 1e9:.2f}B"
    elif abs_val >= 1e6:
        return f"{sign}${abs_val / 1e6:.1f}M"
    else:
        return f"{sign}${abs_val:,.0f}"


def format_pct(value: float, decimals: int = 1) -> str:
    return f"{value:.{decimals}f}%"
