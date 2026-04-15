import sys
from typing import Optional
import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Prompt, FloatPrompt, IntPrompt
from rich.text import Text
from rich import box

from models import (
    ClusterAnalysis,
    CLOUD_PROVIDER_PRESETS,
    find_breakeven_shock,
    compute_gpu_unit_price,
    format_usd,
    format_pct,
)
from scenarios import run_scenarios, sensitivity_sweep

app = typer.Typer(add_completion=False, help="HBM CapEx Shock Analyzer — model GPU cluster economics under HBM price shocks")
console = Console()

BAR_WIDTH = 30  # total chars for bar chart


# ─────────────────────────────────────────────
# Rendering helpers
# ─────────────────────────────────────────────

def status_text(status: str) -> Text:
    if status == 'healthy':
        return Text('● Healthy', style='bold green')
    elif status == 'warning':
        return Text('⚠ Warning', style='bold yellow')
    else:
        return Text('✗ Loss', style='bold red')


def margin_style(margin: float, threshold: float) -> str:
    if margin >= threshold:
        return 'green'
    elif margin >= 0:
        return 'yellow'
    else:
        return 'red'


def render_bar(fraction: float, label: str, pct: float) -> str:
    """Render a single ASCII horizontal bar row."""
    filled = round(fraction * BAR_WIDTH)
    empty = BAR_WIDTH - filled
    bar = '█' * filled + '░' * empty
    return f"{label:<14} {bar}  {pct:5.1f}%"


def render_input_panel(
    hbm_shock_pct: float,
    gpu_count: int,
    margin_threshold_pct: float,
    cloud_provider: str,
) -> None:
    provider_cfg = CLOUD_PROVIDER_PRESETS.get(cloud_provider, CLOUD_PROVIDER_PRESETS['Custom'])
    content = (
        f"[bold]HBM Price Shock:[/bold]       [cyan]{format_pct(hbm_shock_pct)}[/cyan]\n"
        f"[bold]GPU Count:[/bold]             [cyan]{gpu_count:,}[/cyan]\n"
        f"[bold]Margin Threshold:[/bold]      [cyan]{format_pct(margin_threshold_pct)}[/cyan]\n"
        f"[bold]Cloud Provider:[/bold]        [cyan]{cloud_provider}[/cyan]\n"
        f"[bold]PUE:[/bold]                   [cyan]{provider_cfg['pue']}[/cyan]\n"
        f"[bold]Power Cost:[/bold]            [cyan]${provider_cfg['power_cost_per_kwh']:.3f}/kWh[/cyan]\n"
        f"[bold]GPU Rental Price:[/bold]      [cyan]$3.00/hr/GPU @ 80% utilization[/cyan]"
    )
    console.print(Panel(content, title="[bold white]Input Parameters", border_style="blue", padding=(1, 2)))


def render_scenario_table(results: list[ClusterAnalysis], margin_threshold_pct: float) -> None:
    table = Table(
        title="Scenario Comparison",
        box=box.ROUNDED,
        show_lines=True,
        header_style="bold white on dark_blue",
    )
    table.add_column("Scenario", style="bold", min_width=16)
    table.add_column("HBM Shock", justify="right", min_width=10)
    table.add_column("GPU Unit Price", justify="right", min_width=14)
    table.add_column("Cluster CapEx", justify="right", min_width=14)
    table.add_column("Annual Total Cost", justify="right", min_width=17)
    table.add_column("Profit Margin", justify="right", min_width=13)
    table.add_column("Status", justify="center", min_width=12)

    for r in results:
        m_style = margin_style(r.profit_margin_pct, margin_threshold_pct)
        shock_str = f"+{format_pct(r.hbm_shock_pct)}" if r.hbm_shock_pct >= 0 else format_pct(r.hbm_shock_pct)
        row_style = "bold" if r.scenario_name == "Custom" else ""
        table.add_row(
            Text(r.scenario_name, style=row_style),
            shock_str,
            f"${r.gpu_unit_price:,.0f}",
            format_usd(r.cluster_capex),
            format_usd(r.annual_total_cost),
            Text(format_pct(r.profit_margin_pct), style=m_style),
            status_text(r.status),
        )

    console.print()
    console.print(table)


def render_cost_breakdown(custom: ClusterAnalysis) -> None:
    """ASCII horizontal bar chart for cost breakdown of the Custom scenario."""
    total = custom.annual_total_cost

    # Annualize capex components over depreciation years for a fair comparison
    from models import BASELINE
    dep_years = BASELINE['depreciation_years']

    ann_gpu = custom.gpu_capex / dep_years
    ann_net = custom.networking_capex / dep_years
    ann_cool = custom.cooling_capex / dep_years
    ann_other = custom.other_capex / dep_years
    ann_opex = custom.annual_opex
    ann_power = custom.annual_power_cost

    ann_total = ann_gpu + ann_net + ann_cool + ann_other + ann_opex + ann_power

    rows = [
        ("GPU Hardware", ann_gpu),
        ("Networking",   ann_net),
        ("Cooling Infra", ann_cool),
        ("Other CapEx",  ann_other),
        ("OpEx (Annual)", ann_opex),
        ("Power (Annual)", ann_power),
    ]

    lines = []
    for label, val in rows:
        pct = (val / ann_total * 100) if ann_total > 0 else 0
        lines.append(render_bar(pct / 100, label, pct))

    breakdown_text = "\n".join(lines)
    console.print()
    console.print(Panel(
        breakdown_text,
        title="[bold white]Cost Structure Breakdown (Custom Scenario — Annualized)",
        border_style="cyan",
        padding=(1, 2),
    ))


def render_breakeven_panel(
    hbm_shock_pct: float,
    gpu_count: int,
    margin_threshold_pct: float,
    cloud_provider: str,
    custom: ClusterAnalysis,
) -> None:
    breakeven = find_breakeven_shock(gpu_count, margin_threshold_pct, cloud_provider)
    breakeven_gpu_price = compute_gpu_unit_price(breakeven)
    delta = hbm_shock_pct - breakeven

    if delta > 0:
        distance_str = f"[red]已超出临界点 +{delta:.1f}pp[/red]"
        conclusion = (
            f"当前 +{hbm_shock_pct:.0f}% shock 已超出临界点 +{delta:.1f}pp，"
            f"云厂商年化利润率将压缩至 {custom.profit_margin_pct:.1f}%，"
            f"预计触发 CapEx 缩减窗口"
        )
        conclusion_style = "bold red"
    else:
        distance_str = f"[green]距临界点还有 {abs(delta):.1f}pp 空间[/green]"
        conclusion = (
            f"当前 +{hbm_shock_pct:.0f}% shock 距临界点仍有 {abs(delta):.1f}pp 缓冲，"
            f"利润率 {custom.profit_margin_pct:.1f}% 高于阈值 {margin_threshold_pct:.0f}%，"
            f"CapEx 暂无压力"
        )
        conclusion_style = "bold green"

    content = (
        f"[bold]临界 HBM 涨价幅度:[/bold]   [yellow]+{breakeven:.1f}%[/yellow]\n"
        f"[bold]临界 GPU 单价:[/bold]       [yellow]${breakeven_gpu_price:,.0f}[/yellow]\n"
        f"[bold]当前输入距离:[/bold]        {distance_str}\n\n"
        f"[{conclusion_style}]{conclusion}[/{conclusion_style}]"
    )
    console.print()
    console.print(Panel(
        content,
        title="[bold white]踩刹车临界点分析",
        border_style="red",
        padding=(1, 2),
    ))


def render_sensitivity_table(
    gpu_count: int,
    margin_threshold_pct: float,
    cloud_provider: str,
) -> None:
    sweep = sensitivity_sweep(gpu_count, margin_threshold_pct, cloud_provider)

    table = Table(
        title="Sensitivity Quick-View (HBM Shock vs Profit Margin)",
        box=box.SIMPLE_HEAD,
        header_style="bold white",
    )
    table.add_column("HBM Shock", justify="center", min_width=10)
    table.add_column("GPU Price", justify="right", min_width=10)
    table.add_column("Annual Cost", justify="right", min_width=12)
    table.add_column("Profit Margin", justify="right", min_width=13)
    table.add_column("Status", justify="center", min_width=10)

    for r in sweep:
        m_style = margin_style(r.profit_margin_pct, margin_threshold_pct)
        table.add_row(
            r.scenario_name,
            f"${r.gpu_unit_price:,.0f}",
            format_usd(r.annual_total_cost),
            Text(format_pct(r.profit_margin_pct), style=m_style),
            status_text(r.status),
        )

    console.print()
    console.print(table)


# ─────────────────────────────────────────────
# Core run logic
# ─────────────────────────────────────────────

def parse_gpu_count(raw: str) -> int:
    """Parse GPU count, supporting 'k' suffix (e.g. '10k' → 10000)."""
    raw = raw.strip().lower()
    if raw.endswith('k'):
        return int(float(raw[:-1]) * 1000)
    return int(raw)


def run_analysis(
    hbm_shock_pct: float,
    gpu_count: int,
    margin_threshold_pct: float,
    cloud_provider: str,
) -> None:
    if hbm_shock_pct < -99:
        console.print("[red]Error: HBM shock cannot be less than -99%[/red]")
        raise typer.Exit(1)
    if gpu_count <= 0:
        console.print("[red]Error: GPU count must be a positive integer[/red]")
        raise typer.Exit(1)
    if margin_threshold_pct < 0 or margin_threshold_pct > 100:
        console.print("[red]Error: Margin threshold must be between 0% and 100%[/red]")
        raise typer.Exit(1)

    cloud_provider = cloud_provider.upper()
    if cloud_provider not in CLOUD_PROVIDER_PRESETS:
        console.print(f"[yellow]Unknown provider '{cloud_provider}', falling back to Custom.[/yellow]")
        cloud_provider = 'Custom'

    console.print()
    console.rule("[bold blue]HBM CapEx Shock Analyzer")

    # Block 1: Input parameters
    render_input_panel(hbm_shock_pct, gpu_count, margin_threshold_pct, cloud_provider)

    # Block 2: Scenario comparison
    results = run_scenarios(hbm_shock_pct, gpu_count, margin_threshold_pct, cloud_provider)
    render_scenario_table(results, margin_threshold_pct)

    # Custom scenario is last
    custom = results[-1]

    # Block 3: Cost breakdown
    render_cost_breakdown(custom)

    # Block 4: Breakeven analysis
    render_breakeven_panel(hbm_shock_pct, gpu_count, margin_threshold_pct, cloud_provider, custom)

    # Block 5: Sensitivity sweep
    render_sensitivity_table(gpu_count, margin_threshold_pct, cloud_provider)

    console.print()
    console.rule("[dim]End of Report[/dim]")
    console.print()


# ─────────────────────────────────────────────
# CLI entry points
# ─────────────────────────────────────────────

@app.command()
def analyze(
    hbm_shock: Optional[float] = typer.Option(None, "--hbm-shock", help="HBM price shock in % (e.g. 50 = +50%)"),
    gpu_count: Optional[str]  = typer.Option(None, "--gpu-count", help="Number of GPUs to purchase (supports 'k', e.g. 10k)"),
    margin: float             = typer.Option(20.0, "--margin", help="Target profit margin threshold in %"),
    provider: str             = typer.Option("Custom", "--provider", help="Cloud provider: AWS / Azure / GCP / Custom"),
) -> None:
    """
    Analyze GPU cluster economics under HBM price shock scenarios.

    Run without arguments for interactive mode.
    """
    interactive = hbm_shock is None and gpu_count is None

    if interactive:
        console.print()
        console.rule("[bold blue]HBM CapEx Shock Analyzer — Interactive Mode")
        console.print()

        # HBM shock
        while True:
            raw = Prompt.ask("[cyan]HBM price shock (%)[/cyan]", default="50")
            try:
                hbm_shock_val = float(raw)
                if hbm_shock_val < -99:
                    console.print("[red]Must be ≥ -99%[/red]")
                    continue
                break
            except ValueError:
                console.print("[red]Please enter a number (e.g. 50 for +50%)[/red]")

        # GPU count
        while True:
            raw_count = Prompt.ask("[cyan]GPU count[/cyan] (supports k suffix, e.g. 10k)", default="10000")
            try:
                gpu_count_val = parse_gpu_count(raw_count)
                if gpu_count_val <= 0:
                    console.print("[red]Must be a positive number[/red]")
                    continue
                break
            except ValueError:
                console.print("[red]Please enter a valid number (e.g. 10000 or 10k)[/red]")

        # Margin threshold
        while True:
            raw_margin = Prompt.ask("[cyan]Target profit margin threshold (%)[/cyan]", default="20")
            try:
                margin_val = float(raw_margin)
                if margin_val < 0 or margin_val > 100:
                    console.print("[red]Must be between 0 and 100[/red]")
                    continue
                break
            except ValueError:
                console.print("[red]Please enter a number[/red]")

        # Cloud provider
        provider_val = Prompt.ask(
            "[cyan]Cloud provider[/cyan]",
            choices=["AWS", "Azure", "GCP", "Custom"],
            default="Custom",
        )

        run_analysis(hbm_shock_val, gpu_count_val, margin_val, provider_val)

    else:
        # Non-interactive mode — validate required args
        if hbm_shock is None:
            console.print("[red]Error: --hbm-shock is required in non-interactive mode[/red]")
            raise typer.Exit(1)
        if gpu_count is None:
            console.print("[red]Error: --gpu-count is required in non-interactive mode[/red]")
            raise typer.Exit(1)

        try:
            gpu_count_val = parse_gpu_count(gpu_count)
        except ValueError:
            console.print(f"[red]Error: invalid --gpu-count value '{gpu_count}'[/red]")
            raise typer.Exit(1)

        run_analysis(hbm_shock, gpu_count_val, margin, provider)


if __name__ == "__main__":
    app()
