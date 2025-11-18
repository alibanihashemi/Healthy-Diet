#!/usr/bin/env python3
"""
Run ALL optimization modes and save results in separate folders
"""

import sys
import os
import shutil
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path

from scripts import pal16_utils as pal

# Set style
plt.style.use('seaborn-v0_8-darkgrid')
sns.set_palette("husl")

# Define all modes
MODES = [
    {'name': 'HDB_PaidWater', 'framework': 'hdb', 'free_water': False},
    {'name': 'HDB_FreeWater', 'framework': 'hdb', 'free_water': True},
    {'name': 'Exploratory_PaidWater', 'framework': 'exploratory', 'free_water': False},
    {'name': 'Exploratory_FreeWater', 'framework': 'exploratory', 'free_water': True},
]

def create_mode_folder(mode_name):
    """Create folder for mode results"""
    folder = Path(f"results_{mode_name}")
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    return folder

def run_optimization_mode(mode_config):
    """Run optimization for a specific mode"""

    mode_name = mode_config['name']
    framework = mode_config['framework']
    free_water = mode_config['free_water']

    print("\n" + "="*80)
    print(f"RUNNING MODE: {mode_name}")
    print("="*80)
    print(f"  Framework: {framework.upper()}")
    print(f"  Water: {'FREE' if free_water else 'PAID'}")

    # Create folder
    folder = create_mode_folder(mode_name)

    # Load data
    data = pal.load_data(free_water_mode=free_water)

    # Framework settings
    if framework == 'hdb':
        enforce_groups = True
        min_per_group = 2
    else:  # exploratory
        enforce_groups = False
        min_per_group = 0

    # Run baseline
    print("\n  Running baseline...")
    baseline = pal.solve_diet(data, objective='price',
                             enforce_hdb_groups=enforce_groups,
                             default_group_min=min_per_group)

    if baseline['status'] != 'Optimal':
        print(f"   Baseline failed: {baseline['status']}")
        return None

    print(f"   Baseline: Cost={baseline['cost']:.2f}, GHG={baseline['ghg']:.2f}")

    # Run GHG sweep
    print("\n  Running GHG reduction scenarios...")
    baseline_ghg = baseline['ghg']
    cap_factors = np.linspace(1.00, 0.70, num=10)

    results = []
    solutions = {}

    for factor in cap_factors:
        cap = None if factor == 1.0 else baseline_ghg * factor
        scenario_name = f"{mode_name}_{factor:.0%}"

        try:
            result = pal.solve_diet(data, objective='price',
                                  enforce_hdb_groups=enforce_groups,
                                  default_group_min=min_per_group,
                                  ghg_cap=cap)

            results.append({
                'Mode': mode_name,
                'Framework': framework,
                'Water': 'Free' if free_water else 'Paid',
                'Cap_factor': factor,
                'GHG_cap': cap,
                'Status': result['status'],
                'Cost (GHS/day)': result['cost'],
                'GHG (kg CO₂eq/day)': result['ghg'],
                'Energy (kcal/day)': result['energy'],
                'Foods selected': result['y_count'],
            })

            if result['status'] == 'Optimal':
                solutions[scenario_name] = result
                status = ""
            else:
                status = ""

            print(f"    {status} {factor:.0%}: Cost={result['cost']:.2f}, GHG={result['ghg']:.2f}")

        except Exception as e:
            print(f"     {factor:.0%}: Failed - {e}")
            results.append({
                'Mode': mode_name,
                'Framework': framework,
                'Water': 'Free' if free_water else 'Paid',
                'Cap_factor': factor,
                'GHG_cap': cap,
                'Status': 'Failed',
                'Cost (GHS/day)': np.nan,
                'GHG (kg CO₂eq/day)': np.nan,
                'Energy (kcal/day)': np.nan,
                'Foods selected': 0,
            })

    results_df = pd.DataFrame(results)

    # Save results CSV
    results_df.to_csv(folder / 'optimization_results.csv', index=False)
    print(f"\n   Saved: {folder}/optimization_results.csv")

    # Create Excel with detailed baskets
    print("\n  Creating detailed Excel report...")
    create_excel_report(data, solutions, folder / 'optimized_baskets.xlsx')

    # Create visualizations
    print("\n  Creating visualizations...")
    create_visualizations(data, solutions, results_df, folder, mode_name)

    # Create summary report
    print("\n  Creating summary report...")
    create_summary_report(results_df, folder, mode_name, framework, free_water)

    print(f"\n   Mode {mode_name} complete!")

    return results_df

def create_excel_report(data, solutions, filename):
    """Create detailed Excel report"""

    with pd.ExcelWriter(filename, engine='openpyxl') as writer:

        # Summary sheet
        summary_data = []
        for name, sol in solutions.items():
            summary_data.append({
                'Scenario': name,
                'Status': sol['status'],
                'Cost (GHS/day)': sol['cost'],
                'GHG (kg CO₂eq/day)': sol['ghg'],
                'Energy (kcal/day)': sol['energy'],
                'Foods Selected': sol['y_count']
            })

        if summary_data:
            summary_df = pd.DataFrame(summary_data)
            summary_df.to_excel(writer, sheet_name='Summary', index=False)

        # Detailed sheets for key scenarios (baseline, 90%, max)
        key_scenarios = [s for s in solutions.keys() if any(x in s for x in ['100%', '90%', '87%', '80%'])]

        for scenario_name in key_scenarios[:5]:  # Limit to 5 sheets
            if scenario_name not in solutions:
                continue

            sol = solutions[scenario_name]
            x = sol['x']
            selected = x[x >= 1.0].sort_values(ascending=False)

            if selected.empty:
                continue

            foods_df = data.foods.set_index('Code')

            details = []
            for code in selected.index:
                quantity = selected[code]

                row = {
                    'Food Code': code,
                    'Food Item': foods_df.loc[code, 'Food item'],
                    'Category': foods_df.loc[code, 'HDB category'] if 'HDB category' in foods_df.columns else 'N/A',
                    'Quantity (g/day)': quantity,
                    'Cost (GHS/day)': quantity * data.price_per_gram[code],
                    'GHG (kg CO₂eq/day)': quantity * data.ghg_per_gram[code],
                    'Energy (kcal/day)': quantity * data.energy_per_gram[code],
                }

                details.append(row)

            basket_df = pd.DataFrame(details)

            # Add totals
            totals = {'Food Code': 'TOTAL', 'Food Item': '', 'Category': ''}
            for col in basket_df.columns:
                if col not in ['Food Code', 'Food Item', 'Category']:
                    totals[col] = basket_df[col].sum()

            basket_df = pd.concat([basket_df, pd.DataFrame([totals])], ignore_index=True)

            # Write to sheet
            sheet_name = scenario_name.split('_')[-1][:31]
            basket_df.to_excel(writer, sheet_name=sheet_name, index=False)

    print(f"     Excel: {filename.name}")

def create_visualizations(data, solutions, results_df, folder, mode_name):
    """Create all visualizations"""

    optimal = results_df[results_df['Status'] == 'Optimal']

    if len(optimal) == 0:
        print("     No optimal solutions to visualize")
        return

    # 1. Cost-GHG frontier
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.plot(optimal['GHG (kg CO₂eq/day)'], optimal['Cost (GHS/day)'],
            'o-', linewidth=2, markersize=10, color='#2E86AB')

    baseline = optimal.iloc[0]
    ax.scatter(baseline['GHG (kg CO₂eq/day)'], baseline['Cost (GHS/day)'],
              s=200, color='#A23B72', marker='*', zorder=5)

    ax.set_xlabel('GHG Emissions (kg CO₂eq/day)', fontsize=12, fontweight='bold')
    ax.set_ylabel('Cost (GHS/day)', fontsize=12, fontweight='bold')
    ax.set_title(f'Cost-GHG Frontier: {mode_name}', fontsize=14, fontweight='bold')
    ax.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(folder / 'cost_ghg_frontier.png', dpi=300, bbox_inches='tight')
    plt.close()
    print(f"     Visualization: cost_ghg_frontier.png")

    # 2. Comparison bars
    fig, axes = plt.subplots(2, 2, figsize=(14, 10))

    scenarios = [f"{row['Cap_factor']:.0%}" for _, row in optimal.iterrows()]

    axes[0, 0].bar(scenarios, optimal['Cost (GHS/day)'], color='#2E86AB', alpha=0.8)
    axes[0, 0].set_ylabel('Cost (GHS/day)', fontweight='bold')
    axes[0, 0].set_title('Diet Cost', fontweight='bold')
    axes[0, 0].tick_params(axis='x', rotation=45)

    axes[0, 1].bar(scenarios, optimal['GHG (kg CO₂eq/day)'], color='#F18F01', alpha=0.8)
    axes[0, 1].set_ylabel('GHG (kg CO₂eq/day)', fontweight='bold')
    axes[0, 1].set_title('GHG Emissions', fontweight='bold')
    axes[0, 1].tick_params(axis='x', rotation=45)

    axes[1, 0].bar(scenarios, optimal['Foods selected'], color='#06A77D', alpha=0.8)
    axes[1, 0].set_ylabel('Number of Foods', fontweight='bold')
    axes[1, 0].set_title('Food Diversity', fontweight='bold')
    axes[1, 0].tick_params(axis='x', rotation=45)

    axes[1, 1].bar(scenarios, optimal['Energy (kcal/day)'], color='#C73E1D', alpha=0.8)
    axes[1, 1].set_ylabel('Energy (kcal/day)', fontweight='bold')
    axes[1, 1].set_title('Energy Intake', fontweight='bold')
    axes[1, 1].tick_params(axis='x', rotation=45)
    axes[1, 1].axhline(y=2330, color='red', linestyle='--', alpha=0.5)

    plt.suptitle(f'Scenario Comparison: {mode_name}', fontsize=16, fontweight='bold')
    plt.tight_layout()
    plt.savefig(folder / 'comparison_summary.png', dpi=300, bbox_inches='tight')
    plt.close()
    print(f"     Visualization: comparison_summary.png")

    # 3. Basket composition for baseline
    baseline_name = list(solutions.keys())[0]
    if baseline_name in solutions:
        sol = solutions[baseline_name]
        x = sol['x']
        selected = x[x >= 1.0].sort_values(ascending=False).head(15)

        foods_df = data.foods.set_index('Code')
        names = [foods_df.loc[code, 'Food item'][:30] for code in selected.index]
        quantities = selected.values

        fig, ax = plt.subplots(figsize=(10, 8))
        ax.barh(names, quantities, color='#06A77D')
        ax.set_xlabel('Quantity (g/day)', fontweight='bold')
        ax.set_title(f'Top 15 Foods - Baseline: {mode_name}', fontweight='bold', pad=20)
        ax.invert_yaxis()

        plt.tight_layout()
        plt.savefig(folder / 'basket_composition_baseline.png', dpi=300, bbox_inches='tight')
        plt.close()
        print(f"     Visualization: basket_composition_baseline.png")

def create_summary_report(results_df, folder, mode_name, framework, free_water):
    """Create text summary report"""

    optimal = results_df[results_df['Status'] == 'Optimal']

    with open(folder / 'SUMMARY.txt', 'w') as f:
        f.write("="*80 + "\n")
        f.write(f"OPTIMIZATION RESULTS: {mode_name}\n")
        f.write("="*80 + "\n\n")

        f.write(f"Configuration:\n")
        f.write(f"  Framework: {framework.upper()}\n")
        f.write(f"  Water Mode: {'FREE (no cost)' if free_water else 'PAID (bottled water)'}\n")
        f.write(f"  Food Group Constraints: {'YES (≥2 per group)' if framework == 'hdb' else 'NO'}\n\n")

        if len(optimal) > 0:
            baseline = optimal.iloc[0]

            f.write("BASELINE (No GHG constraints):\n")
            f.write(f"  Cost:   {baseline['Cost (GHS/day)']:.3f} GHS/day\n")
            f.write(f"  GHG:    {baseline['GHG (kg CO₂eq/day)']:.3f} kg CO₂eq/day\n")
            f.write(f"  Energy: {baseline['Energy (kcal/day)']:.2f} kcal/day\n")
            f.write(f"  Foods:  {baseline['Foods selected']}\n\n")

            if len(optimal) > 1:
                max_reduction = optimal.iloc[-1]

                f.write("MAXIMUM GHG REDUCTION:\n")
                f.write(f"  Cap Factor: {max_reduction['Cap_factor']:.0%}\n")
                f.write(f"  Cost:       {max_reduction['Cost (GHS/day)']:.3f} GHS/day\n")
                f.write(f"  GHG:        {max_reduction['GHG (kg CO₂eq/day)']:.3f} kg CO₂eq/day\n")
                f.write(f"  Reduction:  {((baseline['GHG (kg CO₂eq/day)'] - max_reduction['GHG (kg CO₂eq/day)']) / baseline['GHG (kg CO₂eq/day)'] * 100):.1f}%\n")
                f.write(f"  Cost Increase: {((max_reduction['Cost (GHS/day)'] / baseline['Cost (GHS/day)'] - 1) * 100):.1f}%\n")
                f.write(f"  Foods:      {max_reduction['Foods selected']}\n\n")

        f.write("SCENARIO RESULTS:\n")
        f.write(results_df[['Cap_factor', 'Status', 'Cost (GHS/day)', 'GHG (kg CO₂eq/day)', 'Foods selected']].to_string(index=False))
        f.write("\n\n")

        optimal_count = len(optimal)
        total_count = len(results_df)
        f.write(f"Summary: {optimal_count}/{total_count} scenarios optimal\n")

    print(f"     Report: SUMMARY.txt")

def compare_all_modes(all_results):
    """Create comparison across all modes"""

    print("\n" + "="*80)
    print("CREATING CROSS-MODE COMPARISON")
    print("="*80)

    # Combine all results
    combined = pd.concat(all_results, ignore_index=True)
    combined.to_csv('results_all_modes_combined.csv', index=False)
    print("\n Saved: results_all_modes_combined.csv")

    # Create comparison summary
    with open('COMPARISON_ALL_MODES.txt', 'w') as f:
        f.write("="*80 + "\n")
        f.write("COMPARISON ACROSS ALL MODES\n")
        f.write("="*80 + "\n\n")

        baselines = combined[combined['Cap_factor'] == 1.0]

        f.write("BASELINE COMPARISON (100% - No GHG constraints):\n")
        f.write("-"*80 + "\n")
        for _, row in baselines.iterrows():
            f.write(f"\n{row['Mode']}:\n")
            f.write(f"  Cost:   {row['Cost (GHS/day)']:.3f} GHS/day\n")
            f.write(f"  GHG:    {row['GHG (kg CO₂eq/day)']:.3f} kg CO₂eq/day\n")
            f.write(f"  Foods:  {row['Foods selected']}\n")

        f.write("\n" + "="*80 + "\n")
        f.write("KEY INSIGHTS:\n")
        f.write("="*80 + "\n\n")

        # Compare HDB vs Exploratory
        hdb_paid = baselines[(baselines['Framework'] == 'hdb') & (baselines['Water'] == 'Paid')]
        exp_paid = baselines[(baselines['Framework'] == 'exploratory') & (baselines['Water'] == 'Paid')]

        if len(hdb_paid) > 0 and len(exp_paid) > 0:
            hdb_cost = hdb_paid.iloc[0]['Cost (GHS/day)']
            exp_cost = exp_paid.iloc[0]['Cost (GHS/day)']
            f.write(f"1. Framework Impact (with paid water):\n")
            f.write(f"   HDB: {hdb_cost:.2f} GHS/day\n")
            f.write(f"   Exploratory: {exp_cost:.2f} GHS/day\n")
            f.write(f"   Difference: {abs(hdb_cost - exp_cost):.2f} GHS/day ({abs(hdb_cost - exp_cost)/hdb_cost*100:.1f}%)\n\n")

        # Compare Paid vs Free water
        paid_water = baselines[baselines['Water'] == 'Paid']
        free_water = baselines[baselines['Water'] == 'Free']

        if len(paid_water) > 0 and len(free_water) > 0:
            avg_paid = paid_water['Cost (GHS/day)'].mean()
            avg_free = free_water['Cost (GHS/day)'].mean()
            f.write(f"2. Water Impact (average across frameworks):\n")
            f.write(f"   Paid water: {avg_paid:.2f} GHS/day\n")
            f.write(f"   Free water: {avg_free:.2f} GHS/day\n")
            f.write(f"   Savings: {avg_paid - avg_free:.2f} GHS/day ({(avg_paid - avg_free)/avg_paid*100:.1f}%)\n\n")

    print(" Saved: COMPARISON_ALL_MODES.txt")

    # Create comparison visualization
    fig, axes = plt.subplots(1, 2, figsize=(14, 6))

    baseline_optimal = baselines[baselines['Status'] == 'Optimal']

    if len(baseline_optimal) > 0:
        # Cost comparison
        x_pos = np.arange(len(baseline_optimal))
        colors = ['#2E86AB' if w == 'Paid' else '#06A77D' for w in baseline_optimal['Water']]

        axes[0].bar(x_pos, baseline_optimal['Cost (GHS/day)'], color=colors, alpha=0.8)
        axes[0].set_xticks(x_pos)
        axes[0].set_xticklabels(baseline_optimal['Mode'], rotation=45, ha='right')
        axes[0].set_ylabel('Cost (GHS/day)', fontweight='bold')
        axes[0].set_title('Baseline Cost Comparison', fontweight='bold')
        axes[0].grid(True, axis='y', alpha=0.3)

        # GHG comparison
        axes[1].bar(x_pos, baseline_optimal['GHG (kg CO₂eq/day)'], color=colors, alpha=0.8)
        axes[1].set_xticks(x_pos)
        axes[1].set_xticklabels(baseline_optimal['Mode'], rotation=45, ha='right')
        axes[1].set_ylabel('GHG (kg CO₂eq/day)', fontweight='bold')
        axes[1].set_title('Baseline GHG Comparison', fontweight='bold')
        axes[1].grid(True, axis='y', alpha=0.3)

    plt.suptitle('Comparison Across All Modes', fontsize=16, fontweight='bold')
    plt.tight_layout()
    plt.savefig('comparison_all_modes.png', dpi=300, bbox_inches='tight')
    plt.close()
    print(" Saved: comparison_all_modes.png")

def main():
    print("="*80)
    print("RUNNING ALL OPTIMIZATION MODES")
    print("="*80)

    print(f"\nTotal modes to run: {len(MODES)}")
    for mode in MODES:
        print(f"  - {mode['name']}")

    all_results = []

    for i, mode in enumerate(MODES, 1):
        print(f"\n{'='*80}")
        print(f"MODE {i}/{len(MODES)}")
        print("="*80)

        try:
            result = run_optimization_mode(mode)
            if result is not None:
                all_results.append(result)
        except Exception as e:
            print(f"\n ERROR in mode {mode['name']}: {e}")
            import traceback
            traceback.print_exc()
            continue

    # Create cross-mode comparison
    if all_results:
        compare_all_modes(all_results)

    print("\n" + "="*80)
    print("ALL MODES COMPLETE!")
    print("="*80)

    print("\nGenerated folders:")
    for mode in MODES:
        folder = f"results_{mode['name']}"
        if os.path.exists(folder):
            print(f"   {folder}/")
            print(f"      optimization_results.csv")
            print(f"      optimized_baskets.xlsx")
            print(f"      cost_ghg_frontier.png")
            print(f"      comparison_summary.png")
            print(f"      basket_composition_baseline.png")
            print(f"      SUMMARY.txt")

    print("\nComparison files:")
    print("   results_all_modes_combined.csv")
    print("   COMPARISON_ALL_MODES.txt")
    print("   comparison_all_modes.png")

    return 0

if __name__ == '__main__':
    sys.exit(main())
