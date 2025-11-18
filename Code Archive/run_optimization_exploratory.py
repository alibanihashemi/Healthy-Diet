#!/usr/bin/env python3
"""
Run diet optimization with EXPLORATORY framework
NO food group constraints - only nutritional constraints
"""

import sys
import numpy as np
import pandas as pd
from pathlib import Path

from scripts import pal16_utils as pal

def run_baseline_optimization(data):
    """Run baseline optimization without GHG constraints - NO FOOD GROUPS"""
    print("\n" + "="*60)
    print("BASELINE OPTIMIZATION (Exploratory - No Food Groups)")
    print("="*60)

    try:
        result = pal.solve_diet(
            data,
            objective='price',
            enforce_hdb_groups=False,  # ← DISABLED!
            default_group_min=0         # ← NO GROUP CONSTRAINTS!
        )

        print(f"\nStatus: {result['status']}")
        print(f"Cost: {result['cost']:.3f} GHS/day")
        print(f"GHG: {result['ghg']:.3f} kg CO₂eq/day")
        print(f"Energy: {result['energy']:.2f} kcal/day")
        print(f"Foods selected: {result['y_count']}")

        # Show selected foods
        table = pal.selection_table(data, result, min_grams=1.0)
        print("\nSelected foods (top 20):")
        print(table.head(20).to_string(index=False))

        return result

    except Exception as e:
        print(f"\n ERROR in baseline optimization: {e}")
        import traceback
        traceback.print_exc()
        return None

def run_ghg_sweep(data, baseline_ghg):
    """Run optimization with different GHG caps - NO FOOD GROUPS"""
    print("\n" + "="*60)
    print("GHG EMISSION REDUCTION SCENARIOS (Exploratory)")
    print("="*60)

    cap_factors = np.linspace(1.00, 0.70, num=10)  # Test down to 70%

    results = []
    for factor in cap_factors:
        cap = None if factor == 1.0 else baseline_ghg * factor

        try:
            result = pal.solve_diet(
                data,
                objective='price',
                enforce_hdb_groups=False,  # ← DISABLED!
                default_group_min=0,       # ← NO GROUP CONSTRAINTS!
                ghg_cap=cap
            )

            results.append({
                'Cap_factor': factor,
                'GHG_cap': cap,
                'Status': result['status'],
                'Cost (GHS/day)': result['cost'],
                'GHG (kg CO₂eq/day)': result['ghg'],
                'Foods selected': result['y_count'],
            })

            status_icon = "" if result['status'] == 'Optimal' else ""
            print(f"  {status_icon} {factor:.0%}: {result['status']} - "
                  f"Cost={result['cost']:.2f}, GHG={result['ghg']:.2f}, "
                  f"Foods={result['y_count']}")

        except Exception as e:
            print(f"\n Warning: Failed at cap factor {factor:.2%}: {e}")
            results.append({
                'Cap_factor': factor,
                'GHG_cap': cap,
                'Status': 'Failed',
                'Cost (GHS/day)': np.nan,
                'GHG (kg CO₂eq/day)': np.nan,
                'Foods selected': 0,
            })

    df = pd.DataFrame(results)
    print("\n" + "="*60)
    print("RESULTS SUMMARY:")
    print("="*60)
    print(df.to_string(index=False))

    # Save results
    df.to_csv('optimization_results_exploratory.csv', index=False)
    print("\n Results saved to optimization_results_exploratory.csv")

    return df

def compare_frameworks(hdb_baseline, exploratory_baseline):
    """Compare HDB vs Exploratory frameworks"""
    print("\n" + "="*60)
    print("FRAMEWORK COMPARISON: HDB vs EXPLORATORY")
    print("="*60)

    if hdb_baseline and exploratory_baseline:
        print(f"\nHDB Framework (WITH food groups):")
        print(f"  Cost:  {hdb_baseline['cost']:.3f} GHS/day")
        print(f"  GHG:   {hdb_baseline['ghg']:.3f} kg CO₂eq/day")
        print(f"  Foods: {hdb_baseline['y_count']}")

        print(f"\nExploratory Framework (NO food groups):")
        print(f"  Cost:  {exploratory_baseline['cost']:.3f} GHS/day")
        print(f"  GHG:   {exploratory_baseline['ghg']:.3f} kg CO₂eq/day")
        print(f"  Foods: {exploratory_baseline['y_count']}")

        cost_diff = exploratory_baseline['cost'] - hdb_baseline['cost']
        ghg_diff = exploratory_baseline['ghg'] - hdb_baseline['ghg']
        food_diff = exploratory_baseline['y_count'] - hdb_baseline['y_count']

        print(f"\nDifference (Exploratory - HDB):")
        print(f"  Cost:  {cost_diff:+.3f} GHS/day ({cost_diff/hdb_baseline['cost']*100:+.1f}%)")
        print(f"  GHG:   {ghg_diff:+.3f} kg CO₂eq/day ({ghg_diff/hdb_baseline['ghg']*100:+.1f}%)")
        print(f"  Foods: {food_diff:+d} items")

def main():
    print("="*60)
    print("EXPLORATORY DIET OPTIMIZATION")
    print("NO FOOD GROUP CONSTRAINTS")
    print("="*60)

    # Load data
    print("\n1. Loading data...")
    data = pal.load_data(free_water_mode=False)
    print(f" Data loaded successfully")
    print(f" Framework: EXPLORATORY (no food group constraints)")

    # Load HDB results for comparison
    hdb_baseline = None
    try:
        hdb_results = pd.read_csv('optimization_results.csv')
        if len(hdb_results) > 0:
            hdb_row = hdb_results.iloc[0]
            hdb_baseline = {
                'cost': hdb_row['Cost (GHS/day)'],
                'ghg': hdb_row['GHG (kg CO₂eq/day)'],
                'y_count': int(hdb_row['Foods selected'])
            }
            print(f" Loaded HDB baseline for comparison")
    except:
        print(" Could not load HDB results for comparison")

    # Run baseline optimization (Exploratory)
    print("\n2. Running baseline optimization (Exploratory)...")
    baseline = run_baseline_optimization(data)

    if baseline is None or baseline['status'] != 'Optimal':
        print("\n Baseline optimization failed!")
        return 1

    # Compare with HDB if available
    if hdb_baseline:
        compare_frameworks(hdb_baseline, baseline)

    # Run GHG sweep
    print("\n3. Running GHG emission reduction scenarios...")
    sweep_results = run_ghg_sweep(data, baseline['ghg'])

    # Final summary
    print("\n" + "="*60)
    print("OPTIMIZATION COMPLETE")
    print("="*60)

    optimal_count = (sweep_results['Status'] == 'Optimal').sum()
    print(f"\n {optimal_count}/{len(sweep_results)} scenarios solved successfully")

    if optimal_count > 0:
        optimal_df = sweep_results[sweep_results['Status'] == 'Optimal']
        min_ghg_scenario = optimal_df.iloc[-1]
        print(f"\nLowest achievable GHG: {min_ghg_scenario['GHG (kg CO₂eq/day)']:.3f} kg CO₂eq/day")
        print(f"  ({min_ghg_scenario['Cap_factor']:.0%} of baseline)")
        print(f"  Cost: {min_ghg_scenario['Cost (GHS/day)']:.3f} GHS/day")
        print(f"  (+{(min_ghg_scenario['Cost (GHS/day)'] / baseline['cost'] - 1) * 100:.1f}% vs baseline)")
        print(f"  Foods: {int(min_ghg_scenario['Foods selected'])}")

    print("\n" + "="*60)
    print("KEY DIFFERENCES FROM HDB:")
    print("="*60)
    print(" NO food group diversity requirements")
    print(" NO minimum items per group")
    print(" Only nutritional constraints (RDA/UL)")
    print(" Potentially fewer foods, lower cost")
    print(" May have less dietary diversity")

    return 0

if __name__ == '__main__':
    sys.exit(main())
