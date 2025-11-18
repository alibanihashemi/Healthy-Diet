#!/usr/bin/env python3
"""
Run diet optimization with error checking and validation
"""

import sys
import numpy as np
import pandas as pd
from pathlib import Path

# Import the utilities
from scripts import pal16_utils as pal

def check_data_quality(data):
    """Check data for issues"""
    issues = []

    # Check foods data
    if data.foods.empty:
        issues.append("ERROR: Foods dataframe is empty")
    else:
        print(f" Loaded {len(data.foods)} food items")

    # Check for missing prices
    zero_prices = (data.price_per_gram == 0).sum()
    if zero_prices > 0:
        print(f" Warning: {zero_prices} food items have zero price")

    # Check for missing GHG data
    zero_ghg = (data.ghg_per_gram == 0).sum()
    if zero_ghg > 0:
        print(f" Warning: {zero_ghg} food items have zero GHG emissions")

    # Check for missing energy data
    zero_energy = (data.energy_per_gram == 0).sum()
    if zero_energy > 0:
        print(f" Warning: {zero_energy} food items have zero energy")

    # Check nutrient matrix
    if data.nutrient_matrix.empty:
        issues.append("ERROR: Nutrient matrix is empty")
    else:
        print(f" Nutrient matrix: {len(data.nutrient_matrix)} nutrients  {len(data.nutrient_matrix.columns)} foods")

    # Check property bounds
    if data.property_bounds.empty:
        issues.append("ERROR: Property bounds are empty")
    else:
        print(f" Property bounds: {len(data.property_bounds)} constraints")

        # Show constraints
        print("\nNutritional constraints:")
        for idx, row in data.property_bounds.iterrows():
            lower = f"{row['lower']:.2f}" if pd.notna(row['lower']) else "None"
            upper = f"{row['upper']:.2f}" if pd.notna(row['upper']) else "None"
            print(f"  {idx}: [{lower}, {upper}]")

    # Check energy target
    if data.energy_target is None:
        issues.append("ERROR: Energy target is not set")
    else:
        print(f"\n Energy target: {data.energy_target:.2f} kcal/day")

    # Check food groups
    if not data.group_lookup:
        print("\n Warning: No food groups defined")
    else:
        print(f"\n Food groups: {len(data.group_lookup)} groups")
        for norm, info in data.group_lookup.items():
            print(f"  {info['name']}: {len(info['members'])} items (enforce={info['enforce']})")

    return issues

def run_baseline_optimization(data):
    """Run baseline optimization without GHG constraints"""
    print("\n" + "="*60)
    print("BASELINE OPTIMIZATION (No GHG cap)")
    print("="*60)

    try:
        result = pal.solve_diet(
            data,
            objective='price',
            enforce_hdb_groups=True,
            default_group_min=2
        )

        print(f"\nStatus: {result['status']}")
        print(f"Cost: {result['cost']:.3f} GHS/day")
        print(f"GHG: {result['ghg']:.3f} kg CO₂eq/day")
        print(f"Energy: {result['energy']:.2f} kcal/day")
        print(f"Foods selected: {result['y_count']}")

        # Show selected foods
        table = pal.selection_table(data, result, min_grams=1.0)
        print("\nSelected foods (top 15):")
        print(table.head(15).to_string(index=False))

        return result

    except Exception as e:
        print(f"\n ERROR in baseline optimization: {e}")
        import traceback
        traceback.print_exc()
        return None

def run_ghg_sweep(data, baseline_ghg):
    """Run optimization with different GHG caps"""
    print("\n" + "="*60)
    print("GHG EMISSION REDUCTION SCENARIOS")
    print("="*60)

    cap_factors = np.linspace(1.00, 0.80, num=7)

    results = []
    for factor in cap_factors:
        cap = None if factor == 1.0 else baseline_ghg * factor

        try:
            result = pal.solve_diet(
                data,
                objective='price',
                enforce_hdb_groups=True,
                default_group_min=2,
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
    print("\nCost-GHG Tradeoff Results:")
    print(df.to_string(index=False))

    # Save results
    df.to_csv('optimization_results.csv', index=False)
    print("\n Results saved to optimization_results.csv")

    return df

def main():
    print("="*60)
    print("GHANA DIET OPTIMIZATION - DATA CHECK AND OPTIMIZATION")
    print("="*60)

    # Load data
    print("\n1. Loading data...")
    try:
        FREE_WATER_MODE = False
        data = pal.load_data(free_water_mode=FREE_WATER_MODE)
        print(f" Data loaded successfully (price mode: {data.price_mode})")
    except Exception as e:
        print(f" ERROR loading data: {e}")
        import traceback
        traceback.print_exc()
        return 1

    # Check data quality
    print("\n2. Checking data quality...")
    issues = check_data_quality(data)

    if issues:
        print("\n CRITICAL ISSUES FOUND:")
        for issue in issues:
            print(f"  - {issue}")
        return 1

    print("\n Data quality checks passed!")

    # Run baseline optimization
    print("\n3. Running baseline optimization...")
    baseline = run_baseline_optimization(data)

    if baseline is None or baseline['status'] != 'Optimal':
        print("\n Baseline optimization failed!")
        return 1

    # Run GHG sweep
    print("\n4. Running GHG emission reduction scenarios...")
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

    return 0

if __name__ == '__main__':
    sys.exit(main())
