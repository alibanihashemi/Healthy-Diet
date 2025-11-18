#!/usr/bin/env python3
"""
Alcohol Toggle Optimization Script
Run diet optimization with and without alcoholic beverages to see their impact.
"""

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

import pandas as pd
import numpy as np
from scripts import pal16_utils as pal

# Define alcoholic beverage codes based on data analysis
ALCOHOL_CODES = ['1', '9', '11', '97', '130']  # Spirits, beers, palm wine, red wine

def load_data_with_alcohol_toggle(free_water=False, exclude_alcohol=False):
    """
    Load data with optional alcohol exclusion.

    Args:
        free_water: If True, set water price to 0
        exclude_alcohol: If True, exclude alcoholic beverages from available foods

    Returns:
        DietData object
    """
    # Load base data
    data = pal.load_data(free_water_mode=free_water)

    if exclude_alcohol:
        # Filter out alcoholic beverages
        alcohol_mask = data.foods['Code'].isin(ALCOHOL_CODES)

        # Store info about excluded items
        excluded_foods = data.foods[alcohol_mask][['Code', 'Food item', 'HDB category']].copy()
        print(f"\n{'='*80}")
        print(f"EXCLUDING {len(excluded_foods)} alcoholic beverages:")
        for _, row in excluded_foods.iterrows():
            print(f"  - Code {row['Code']}: {row['Food item']} ({row['HDB category']})")
        print(f"{'='*80}\n")

        # Filter all data structures
        data.foods = data.foods[~alcohol_mask].copy()

        # Remove from nutrient matrix
        valid_codes = data.foods['Code'].tolist()
        data.nutrient_matrix = data.nutrient_matrix[valid_codes]

        # Remove from series
        data.energy_per_gram = data.energy_per_gram[data.energy_per_gram.index.isin(valid_codes)]
        data.ghg_per_gram = data.ghg_per_gram[data.ghg_per_gram.index.isin(valid_codes)]
        data.price_per_gram = data.price_per_gram[data.price_per_gram.index.isin(valid_codes)]
        data.baseline_grams = data.baseline_grams[data.baseline_grams.index.isin(valid_codes)]

        # Update group lookup to remove alcohol codes
        for group_info in data.group_lookup.values():
            group_info['members'] = [c for c in group_info['members'] if c in valid_codes]

        # Update price mode description
        data.price_mode = f"{data.price_mode}, No alcohol"

    return data

def run_optimization_scenario(free_water=False, exclude_alcohol=False, framework='exploratory', ghg_cap=None):
    """Run a single optimization scenario."""
    data = load_data_with_alcohol_toggle(free_water=free_water, exclude_alcohol=exclude_alcohol)

    # Framework settings
    if framework == 'hdb':
        enforce_groups = True
        min_per_group = 2
    else:  # exploratory
        enforce_groups = False
        min_per_group = 0

    result = pal.solve_diet(
        data,
        objective='price',
        enforce_hdb_groups=enforce_groups,
        default_group_min=min_per_group,
        ghg_cap=ghg_cap
    )

    return data, result

def analyze_alcohol_impact():
    """Compare optimization results with and without alcohol."""

    print("\n" + "="*80)
    print("ALCOHOL TOGGLE ANALYSIS - Diet Optimization Comparison")
    print("="*80)
    print("\nRunning optimization in multiple scenarios...")
    print("Framework: Exploratory (no food group constraints)")
    print("Water: Paid (bottled water at market price)")
    print("\n")

    # Scenario 1: With alcohol (baseline)
    print("\n" + "-"*80)
    print("SCENARIO 1: With Alcohol (Baseline)")
    print("-"*80)
    data_with, result_with = run_optimization_scenario(
        free_water=False,
        exclude_alcohol=False,
        framework='exploratory'
    )

    print(f"\nOptimization Status: {result_with['status']}")
    print(f"Total Cost: {result_with['cost']:.2f} GHS/day")
    print(f"Total GHG: {result_with['ghg']:.2f} kg CO₂eq/day")
    print(f"Total Energy: {result_with['energy']:.2f} kcal/day")
    print(f"Number of foods selected: {result_with['y_count']}")

    # Check if alcohol is in the basket
    basket_with = result_with['x'][result_with['x'] > 1e-6]
    alcohol_in_basket = basket_with[basket_with.index.isin(ALCOHOL_CODES)]

    if not alcohol_in_basket.empty:
        print(f"\nAlcoholic beverages in optimal basket:")
        alcohol_cost = 0
        alcohol_ghg = 0
        for code in alcohol_in_basket.index:
            food_name = data_with.foods[data_with.foods['Code'] == code]['Food item'].iloc[0]
            quantity = alcohol_in_basket[code]
            cost = data_with.price_per_gram[code] * quantity
            ghg = data_with.ghg_per_gram[code] * quantity
            alcohol_cost += cost
            alcohol_ghg += ghg
            print(f"  - {food_name}: {quantity:.1f}g/day (Cost: {cost:.4f} GHS, GHG: {ghg:.4f} kg CO₂eq)")

        print(f"\nTotal from alcohol:")
        print(f"  Cost: {alcohol_cost:.4f} GHS/day ({alcohol_cost/result_with['cost']*100:.2f}% of total)")
        print(f"  GHG: {alcohol_ghg:.4f} kg CO₂eq/day ({alcohol_ghg/result_with['ghg']*100:.2f}% of total)")
    else:
        print("\n No alcoholic beverages in optimal basket (cost-optimal diet doesn't include alcohol)")
        alcohol_cost = 0
        alcohol_ghg = 0

    # Scenario 2: Without alcohol
    print("\n" + "-"*80)
    print("SCENARIO 2: Without Alcohol (Excluded)")
    print("-"*80)
    data_without, result_without = run_optimization_scenario(
        free_water=False,
        exclude_alcohol=True,
        framework='exploratory'
    )

    print(f"\nOptimization Status: {result_without['status']}")
    print(f"Total Cost: {result_without['cost']:.2f} GHS/day")
    print(f"Total GHG: {result_without['ghg']:.2f} kg CO₂eq/day")
    print(f"Total Energy: {result_without['energy']:.2f} kcal/day")
    print(f"Number of foods selected: {result_without['y_count']}")

    # Comparison
    print("\n" + "="*80)
    print("COMPARISON: Impact of Excluding Alcohol")
    print("="*80)

    cost_diff = result_without['cost'] - result_with['cost']
    ghg_diff = result_without['ghg'] - result_with['ghg']

    print(f"\nCost Change:")
    print(f"  With alcohol:    {result_with['cost']:.2f} GHS/day")
    print(f"  Without alcohol: {result_without['cost']:.2f} GHS/day")
    print(f"  Difference:      {cost_diff:+.2f} GHS/day ({cost_diff/result_with['cost']*100:+.2f}%)")

    print(f"\nGHG Change:")
    print(f"  With alcohol:    {result_with['ghg']:.2f} kg CO₂eq/day")
    print(f"  Without alcohol: {result_without['ghg']:.2f} kg CO₂eq/day")
    print(f"  Difference:      {ghg_diff:+.2f} kg CO₂eq/day ({ghg_diff/result_with['ghg']*100:+.2f}%)")

    print(f"\nFood Selection:")
    print(f"  With alcohol:    {result_with['y_count']} foods")
    print(f"  Without alcohol: {result_without['y_count']} foods")

    # Check which foods were substituted
    basket_without = result_without['x'][result_without['x'] > 1e-6]

    print("\n" + "="*80)
    print("BASKET COMPARISON")
    print("="*80)

    # Foods in both baskets
    common_foods = set(basket_with.index) & set(basket_without.index)
    only_with = set(basket_with.index) - set(basket_without.index)
    only_without = set(basket_without.index) - set(basket_with.index)

    print(f"\nCommon foods in both baskets: {len(common_foods)}")
    print(f"Only in 'with alcohol' basket: {len(only_with)}")
    print(f"Only in 'without alcohol' basket: {len(only_without)}")

    if only_with:
        print(f"\nFoods REMOVED when alcohol excluded:")
        for code in sorted(only_with):
            if code not in ALCOHOL_CODES:  # Skip the alcohol itself
                food_name = data_with.foods[data_with.foods['Code'] == code]['Food item'].iloc[0]
                quantity = basket_with[code]
                print(f"  - {food_name}: {quantity:.1f}g/day")

    if only_without:
        print(f"\nFoods ADDED when alcohol excluded:")
        for code in sorted(only_without)[:10]:  # Show top 10
            food_name = data_without.foods[data_without.foods['Code'] == code]['Food item'].iloc[0]
            quantity = basket_without[code]
            print(f"  - {food_name}: {quantity:.1f}g/day")

    # Save detailed results
    save_detailed_results(data_with, result_with, data_without, result_without)

    print("\n" + "="*80)
    print("CONCLUSION")
    print("="*80)

    if alcohol_cost == 0:
        print("\n Alcohol has NO IMPACT on optimal diet costs")
        print("  The cost-optimal diet naturally excludes alcoholic beverages.")
        print("  Reason: Alcohol provides energy but at high cost per calorie")
        print("  and contributes minimally to nutritional requirements.")
    else:
        print(f"\n Excluding alcohol {'increases' if cost_diff > 0 else 'decreases'} diet cost by {abs(cost_diff):.2f} GHS/day")
        print(f" Excluding alcohol {'increases' if ghg_diff > 0 else 'decreases'} GHG emissions by {abs(ghg_diff):.2f} kg CO₂eq/day")

    print("\n" + "="*80)

def save_detailed_results(data_with, result_with, data_without, result_without):
    """Save detailed comparison results to CSV files."""

    print("\n" + "-"*80)
    print("Saving detailed results...")
    print("-"*80)

    # Create comparison DataFrame
    basket_with = result_with['x'][result_with['x'] > 1e-6].sort_values(ascending=False)
    basket_without = result_without['x'][result_without['x'] > 1e-6].sort_values(ascending=False)

    # With alcohol basket
    table_with = pal.selection_table(data_with, result_with)
    table_with.to_csv('alcohol_analysis_WITH_alcohol.csv', index=False)
    print(f" Saved: alcohol_analysis_WITH_alcohol.csv ({len(table_with)} foods)")

    # Without alcohol basket
    table_without = pal.selection_table(data_without, result_without)
    table_without.to_csv('alcohol_analysis_WITHOUT_alcohol.csv', index=False)
    print(f" Saved: alcohol_analysis_WITHOUT_alcohol.csv ({len(table_without)} foods)")

    # Summary comparison
    summary = pd.DataFrame({
        'Metric': ['Total Cost (GHS/day)', 'Total GHG (kg CO₂eq/day)', 'Total Energy (kcal/day)', 'Number of Foods'],
        'With Alcohol': [result_with['cost'], result_with['ghg'], result_with['energy'], result_with['y_count']],
        'Without Alcohol': [result_without['cost'], result_without['ghg'], result_without['energy'], result_without['y_count']],
        'Difference': [
            result_without['cost'] - result_with['cost'],
            result_without['ghg'] - result_with['ghg'],
            result_without['energy'] - result_with['energy'],
            result_without['y_count'] - result_with['y_count']
        ],
        'Percent Change': [
            (result_without['cost'] - result_with['cost']) / result_with['cost'] * 100,
            (result_without['ghg'] - result_with['ghg']) / result_with['ghg'] * 100,
            (result_without['energy'] - result_with['energy']) / result_with['energy'] * 100,
            (result_without['y_count'] - result_with['y_count']) / result_with['y_count'] * 100
        ]
    })
    summary.to_csv('alcohol_analysis_SUMMARY.csv', index=False)
    print(f" Saved: alcohol_analysis_SUMMARY.csv")

    print("-"*80 + "\n")

if __name__ == '__main__':
    analyze_alcohol_impact()
