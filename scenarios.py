from dataclasses import dataclass
from typing import List
from models import ClusterAnalysis, compute_cluster_analysis


@dataclass
class ScenarioSpec:
    name: str
    hbm_shock_pct: float
    description: str


PREDEFINED_SCENARIOS: List[ScenarioSpec] = [
    ScenarioSpec(
        name='Base',
        hbm_shock_pct=0.0,
        description='No HBM price change — baseline reference',
    ),
    ScenarioSpec(
        name='Moderate Shock',
        hbm_shock_pct=30.0,
        description='HBM +30% — supply tightness or Samsung/SK yield issues',
    ),
    ScenarioSpec(
        name='Severe Shock',
        hbm_shock_pct=80.0,
        description='HBM +80% — major supply disruption or export controls',
    ),
]


def run_scenarios(
    gpu_count: int,
    custom_shock_pct: float,
    margin_threshold_pct: float = 20.0,
    cloud_provider: str = 'Custom',
) -> List[ClusterAnalysis]:
    """
    Run all predefined scenarios plus the user's custom scenario.
    Returns list of ClusterAnalysis results in order:
    [Base, Moderate Shock, Severe Shock, Custom]
    """
    results: List[ClusterAnalysis] = []

    for spec in PREDEFINED_SCENARIOS:
        analysis = compute_cluster_analysis(
            scenario_name=spec.name,
            hbm_shock_pct=spec.hbm_shock_pct,
            gpu_count=gpu_count,
            margin_threshold_pct=margin_threshold_pct,
            cloud_provider=cloud_provider,
        )
        results.append(analysis)

    # Custom scenario
    custom = compute_cluster_analysis(
        scenario_name='Custom',
        hbm_shock_pct=custom_shock_pct,
        gpu_count=gpu_count,
        margin_threshold_pct=margin_threshold_pct,
        cloud_provider=cloud_provider,
    )
    results.append(custom)

    return results


def sensitivity_sweep(
    gpu_count: int,
    margin_threshold_pct: float = 20.0,
    cloud_provider: str = 'Custom',
    shock_points: List[float] = None,
) -> List[ClusterAnalysis]:
    """
    Run sensitivity analysis across a list of HBM shock percentages.
    """
    if shock_points is None:
        shock_points = [0, 20, 40, 60, 80, 100]

    results = []
    for shock in shock_points:
        analysis = compute_cluster_analysis(
            scenario_name=f'+{int(shock)}%',
            hbm_shock_pct=shock,
            gpu_count=gpu_count,
            margin_threshold_pct=margin_threshold_pct,
            cloud_provider=cloud_provider,
        )
        results.append(analysis)

    return results
