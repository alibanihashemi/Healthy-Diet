#!/usr/bin/env python3
"""
Run diet optimization with WATER TOGGLE
Compare paid water vs free water scenarios
"""

import sys
import numpy as np
import pandas as pd
from pathlib import Path

from scripts import pal16_utils as pal

def run_optimization_scenario(free_water=False, framework='exploratory', ghg_cap=None):
    """Run optimization with water toggle"""

    # Load data with water mode
    data = pal.load_data(free_water_mode=free_water)

    # Choose framework settings
    if framework == 'hdb':
        enforce_groups = True
        min_per_group = 2
    else:  # exploratory
        enforce_groups = False
        min_per_group = 0

    # Run optimization
    result = pal.solve_diet(
        data,
        objective='price',
        enforce_hdb_groups=enforce_groups,
        default_group_min=min_per_group,
        ghg_cap=ghg_cap
    )

    return result

def compare_water_scenarios(framework='exploratory'):
    """Compare paid vs free water"""

    print("="*80)
    print(f"WATER TOGGLE COMPARISON - {framework.upper()} Framework")
    print("="*80)

    # Run with PAID water
    print("\n1. Running optimization WITH paid water...")
    paid_result = run_optimization_scenario(free_water=False, framework=framework)

    # Run with FREE water
    print("2. Running optimization WITH free water...")
    free_result = run_optimization_scenario(free_water=True, framework=framework)

    # Compare results
    print("\n" + "="*80)
    print("BASELINE COMPARISON (No GHG constraints)")
    print("="*80)

    print(f"\nWITH PAID WATER:")
    print(f"  Cost:   {paid_result['cost']:.3f} GHS/day")
    print(f"  GHG:    {paid_result['ghg']:.3f} kg CO₂eq/day")
    print(f"  Energy: {paid_result['energy']:.2f} kcal/day")
    print(f"  Foods:  {paid_result['y_count']}")

    print(f"\nWITH FREE WATER:")
    print(f"  Cost:   {free_result['cost']:.3f} GHS/day")
    print(f"  GHG:    {free_result['ghg']:.3f} kg CO₂eq/day")
    print(f"  Energy: {free_result['energy']:.2f} kcal/day")
    print(f"  Foods:  {free_result['y_count']}")

    # Calculate differences
    cost_savings = paid_result['cost'] - free_result['cost']
    cost_savings_pct = (cost_savings / paid_result['cost']) * 100
    ghg_diff = free_result['ghg'] - paid_result['ghg']
    ghg_diff_pct = (ghg_diff / paid_result['ghg']) * 100

    print(f"\n{'='*80}")
    print("IMPACT OF FREE WATER:")
    print("="*80)
    print(f"  Cost savings:  {cost_savings:.3f} GHS/day ({cost_savings_pct:.1f}%)")
    print(f"  GHG change:    {ghg_diff:+.3f} kg CO₂eq/day ({ghg_diff_pct:+.1f}%)")
    print(f"  Food change:   {free_result['y_count'] - paid_result['y_count']:+d} items")

    return paid_result, free_result

def run_ghg_sweep_with_water(free_water=False, framework='exploratory'):
    """Run GHG sweep with specified water mode"""

    water_mode_text = "FREE water" if free_water else "PAID water"
    print(f"\n{'='*80}")
    print(f"GHG REDUCTION SCENARIOS - {framework.upper()} with {water_mode_text}")
    print("="*80)

    # Load data
    data = pal.load_data(free_water_mode=free_water)

    # Choose framework settings
    if framework == 'hdb':
        enforce_groups = True
        min_per_group = 2
    else:
        enforce_groups = False
        min_per_group = 0

    # Get baseline
    baseline = pal.solve_diet(data, objective='price',
                             enforce_hdb_groups=enforce_groups,
                             default_group_min=min_per_group)

    baseline_ghg = baseline['ghg']

    # Test scenarios
    cap_factors = np.linspace(1.00, 0.70, num=10)

    results = []
    for factor in cap_factors:
        cap = None if factor == 1.0 else baseline_ghg * factor

        try:
            result = pal.solve_diet(data, objective='price',
                                  enforce_hdb_groups=enforce_groups,
                                  default_group_min=min_per_group,
                                  ghg_cap=cap)

            results.append({
                'Water_Mode': water_mode_text,
                'Cap_factor': factor,
                'GHG_cap': cap,
                'Status': result['status'],
                'Cost (GHS/day)': result['cost'],
                'GHG (kg CO₂eq/day)': result['ghg'],
                'Foods selected': result['y_count'],
            })

            status = "" if result['status'] == 'Optimal' else ""
            print(f"  {status} {factor:.0%}: Cost={result['cost']:.2f}, GHG={result['ghg']:.2f}, Foods={result['y_count']}")

        except Exception as e:
            print(f"   {factor:.0%}: Failed")
            results.append({
                'Water_Mode': water_mode_text,
                'Cap_factor': factor,
                'GHG_cap': cap,
                'Status': 'Failed',
                'Cost (GHS/day)': np.nan,
                'GHG (kg CO₂eq/day)': np.nan,
                'Foods selected': 0,
            })

    return pd.DataFrame(results)

def main():
    print("="*80)
    print("GHANA DIET OPTIMIZATION - WATER TOGGLE ANALYSIS")
    print("="*80)

    # Select framework
    framework = 'exploratory'  # Change to 'hdb' if needed

    print(f"\nFramework: {framework.upper()}")
    print(f"  - Exploratory: No food group constraints")
    print(f"  - HDB: Requires ≥2 items per food group")

    # Compare water scenarios at baseline
    print("\n" + "="*80)
    print("STEP 1: BASELINE COMPARISON")
    print("="*80)
    paid_baseline, free_baseline = compare_water_scenarios(framework)

    # Run GHG sweeps for both water modes
    print("\n" + "="*80)
    print("STEP 2: GHG REDUCTION SCENARIOS")
    print("="*80)

    print("\nRunning with PAID water...")
    paid_sweep = run_ghg_sweep_with_water(free_water=False, framework=framework)

    print("\nRunning with FREE water...")
    free_sweep = run_ghg_sweep_with_water(free_water=True, framework=framework)

    # Combine and save results
    all_results = pd.concat([paid_sweep, free_sweep], ignore_index=True)
    filename = f'optimization_results_{framework}_water_comparison.csv'
    all_results.to_csv(filename, index=False)
    print(f"\n Results saved to: {filename}")

    # Summary comparison
    print("\n" + "="*80)
    print("SUMMARY: PAID vs FREE WATER")
    print("="*80)

    paid_optimal = paid_sweep[paid_sweep['Status'] == 'Optimal']
    free_optimal = free_sweep[free_sweep['Status'] == 'Optimal']

    if len(paid_optimal) > 0 and len(free_optimal) > 0:
        print(f"\nBASELINE (100%):")
        print(f"  Paid water: {paid_optimal.iloc[0]['Cost (GHS/day)']:.2f} GHS/day")
        print(f"  Free water: {free_optimal.iloc[0]['Cost (GHS/day)']:.2f} GHS/day")
        print(f"  Savings:    {paid_optimal.iloc[0]['Cost (GHS/day)'] - free_optimal.iloc[0]['Cost (GHS/day)']:.2f} GHS/day")

        print(f"\nMAXIMUM GHG REDUCTION:")
        paid_max = paid_optimal.iloc[-1]
        free_max = free_optimal.iloc[-1]
        print(f"  Paid water: {paid_max['Cap_factor']:.0%} reduction, {paid_max['Cost (GHS/day)']:.2f} GHS/day")
        print(f"  Free water: {free_max['Cap_factor']:.0%} reduction, {free_max['Cost (GHS/day)']:.2f} GHS/day")
        print(f"  Savings:    {paid_max['Cost (GHS/day)'] - free_max['Cost (GHS/day)']:.2f} GHS/day")

    print("\n" + "="*80)
    print("COMPLETE!")
    print("="*80)
    print("\nTo toggle water mode in your analysis:")
    print("  • PAID water (current): free_water_mode=False")
    print("  • FREE water:           free_water_mode=True")
    print(f"\nResults file: {filename}")

    return 0

if __name__ == '__main__':
    sys.exit(main())
