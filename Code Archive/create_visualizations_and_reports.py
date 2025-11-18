#!/usr/bin/env python3
"""
Create comprehensive visualizations and Excel reports for diet optimization
"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns
from pathlib import Path
import warnings
warnings.filterwarnings('ignore')

from scripts import pal16_utils as pal

# Set style
plt.style.use('seaborn-v0_8-darkgrid')
sns.set_palette("husl")

def create_nutrient_comparison_table(data, solution, scenario_name):
    """Create detailed nutrient comparison table"""
    x = solution['x']

    # Get all nutrients per 100g from foods dataframe
    nutrient_cols = [col for col in data.foods.columns if col not in [
        'Code', 'Food item', 'Minimum (g/d)', 'Maximum (g/d)',
        'Baseline diet (g/d)', 'Food category', 'HDB category', 'PHD category',
        'Price (GHS)', 'Grams (g)'
    ]]

    # Calculate total intake for each nutrient
    results = []

    for nutrient in data.property_bounds.index:
        # Calculate total from selected foods
        if nutrient in data.nutrient_matrix.index:
            total = (data.nutrient_matrix.loc[nutrient] * x).sum()
        else:
            total = 0

        lower = data.property_bounds.loc[nutrient, 'lower']
        upper = data.property_bounds.loc[nutrient, 'upper']

        # Determine status
        if pd.notna(lower) and total < lower:
            status = ' Below'
            pct = f"{(total/lower)*100:.1f}%"
        elif pd.notna(upper) and total > upper:
            status = ' Above'
            pct = f"{(total/upper)*100:.1f}%"
        else:
            status = ' OK'
            if pd.notna(lower):
                pct = f"{(total/lower)*100:.1f}%"
            elif pd.notna(upper):
                pct = f"{(total/upper)*100:.1f}%"
            else:
                pct = "N/A"

        results.append({
            'Nutrient': nutrient,
            'Total Intake': total,
            'Minimum': lower if pd.notna(lower) else 'None',
            'Maximum': upper if pd.notna(upper) else 'None',
            'Status': status,
            '% of Target': pct
        })

    df = pd.DataFrame(results)

    # Add summary stats
    cost = solution['cost']
    ghg = solution['ghg']
    energy = solution['energy']

    summary = pd.DataFrame([
        {'Nutrient': ' SUMMARY ', 'Total Intake': '', 'Minimum': '', 'Maximum': '', 'Status': '', '% of Target': ''},
        {'Nutrient': 'Total Cost (GHS/day)', 'Total Intake': f"{cost:.3f}", 'Minimum': '', 'Maximum': '', 'Status': '', '% of Target': ''},
        {'Nutrient': 'Total GHG (kg CO₂eq/day)', 'Total Intake': f"{ghg:.3f}", 'Minimum': '', 'Maximum': '', 'Status': '', '% of Target': ''},
        {'Nutrient': 'Total Energy (kcal/day)', 'Total Intake': f"{energy:.2f}", 'Minimum': data.energy_target, 'Maximum': data.energy_target, 'Status': ' OK', '% of Target': '100%'},
        {'Nutrient': 'Foods Selected', 'Total Intake': solution['y_count'], 'Minimum': '', 'Maximum': '', 'Status': '', '% of Target': ''},
    ])

    df = pd.concat([df, summary], ignore_index=True)

    return df

def create_detailed_basket_excel(data, solutions, filename='optimized_baskets.xlsx'):
    """Create detailed Excel file with all baskets and nutrient information"""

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

        summary_df = pd.DataFrame(summary_data)
        summary_df.to_excel(writer, sheet_name='Summary', index=False)

        # Create detailed sheet for each scenario
        for name, sol in solutions.items():
            if sol['status'] != 'Optimal':
                continue

            x = sol['x']
            selected = x[x >= 1.0].sort_values(ascending=False)

            if selected.empty:
                continue

            # Build detailed dataframe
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

                # Add all nutrients
                for nutrient in data.nutrient_matrix.index:
                    if code in data.nutrient_matrix.columns:
                        nutrient_per_gram = data.nutrient_matrix.loc[nutrient, code]
                        row[nutrient] = quantity * nutrient_per_gram

                details.append(row)

            # Create dataframe
            basket_df = pd.DataFrame(details)

            # Add totals row
            totals = {'Food Code': 'TOTAL', 'Food Item': '', 'Category': '', 'Quantity (g/day)': basket_df['Quantity (g/day)'].sum()}

            for col in basket_df.columns:
                if col not in ['Food Code', 'Food Item', 'Category']:
                    totals[col] = basket_df[col].sum()

            basket_df = pd.concat([basket_df, pd.DataFrame([totals])], ignore_index=True)

            # Add constraint rows
            constraint_rows = []
            constraint_rows.append({col: '' for col in basket_df.columns})
            constraint_rows.append({'Food Code': 'CONSTRAINTS', 'Food Item': 'Minimum', 'Category': 'Maximum'})

            # Add energy constraint
            energy_row = {'Food Code': 'Energy (kcal/day)', 'Food Item': data.energy_target, 'Category': data.energy_target}
            constraint_rows.append(energy_row)

            # Add nutrient constraints
            for nutrient in data.property_bounds.index:
                if nutrient in basket_df.columns:
                    lower = data.property_bounds.loc[nutrient, 'lower']
                    upper = data.property_bounds.loc[nutrient, 'upper']
                    constraint_rows.append({
                        'Food Code': nutrient,
                        'Food Item': lower if pd.notna(lower) else 'None',
                        'Category': upper if pd.notna(upper) else 'None'
                    })

            constraint_df = pd.DataFrame(constraint_rows)
            basket_df = pd.concat([basket_df, constraint_df], ignore_index=True)

            # Write to Excel
            sheet_name = name.replace('/', '-')[:31]  # Excel sheet name limit
            basket_df.to_excel(writer, sheet_name=sheet_name, index=False)

        # Create comparison sheet
        comparison_data = []
        for name, sol in solutions.items():
            if sol['status'] != 'Optimal':
                continue

            comp = create_nutrient_comparison_table(data, sol, name)
            comp.insert(0, 'Scenario', name)
            comparison_data.append(comp)

        if comparison_data:
            all_comp = pd.concat(comparison_data, ignore_index=True)
            all_comp.to_excel(writer, sheet_name='Nutrient Comparison', index=False)

    print(f" Detailed Excel report saved to: {filename}")

def plot_cost_ghg_frontier(results_df, output_file='cost_ghg_frontier.png'):
    """Plot cost vs GHG frontier"""
    optimal = results_df[results_df['Status'] == 'Optimal'].copy()

    fig, ax = plt.subplots(figsize=(10, 6))

    # Plot frontier
    ax.plot(optimal['GHG (kg CO₂eq/day)'], optimal['Cost (GHS/day)'],
            'o-', linewidth=2, markersize=10, color='#2E86AB', label='Optimal solutions')

    # Mark baseline
    baseline = optimal.iloc[0]
    ax.scatter(baseline['GHG (kg CO₂eq/day)'], baseline['Cost (GHS/day)'],
              s=200, color='#A23B72', marker='*', label='Baseline', zorder=5)

    # Mark infeasible region
    infeasible = results_df[results_df['Status'] == 'Infeasible']
    if not infeasible.empty:
        min_ghg = infeasible['GHG (kg CO₂eq/day)'].max()
        ax.axvspan(infeasible['GHG (kg CO₂eq/day)'].min(), min_ghg,
                   alpha=0.2, color='red', label='Infeasible region')

    ax.set_xlabel('GHG Emissions (kg CO₂eq/day)', fontsize=12, fontweight='bold')
    ax.set_ylabel('Cost (GHS/day)', fontsize=12, fontweight='bold')
    ax.set_title('Cost-GHG Pareto Frontier for Ghana Diet Optimization',
                fontsize=14, fontweight='bold', pad=20)
    ax.legend(fontsize=10)
    ax.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f" Saved: {output_file}")
    plt.close()

def plot_basket_composition(data, solution, name, output_file):
    """Plot composition of optimized basket"""
    x = solution['x']
    selected = x[x >= 1.0].sort_values(ascending=False)

    if selected.empty:
        return

    # Get top 15 foods
    top_foods = selected.head(15)

    foods_df = data.foods.set_index('Code')
    names = [foods_df.loc[code, 'Food item'][:30] for code in top_foods.index]
    quantities = top_foods.values
    costs = [top_foods[code] * data.price_per_gram[code] for code in top_foods.index]
    ghgs = [top_foods[code] * data.ghg_per_gram[code] for code in top_foods.index]

    fig, axes = plt.subplots(1, 3, figsize=(18, 6))

    # Quantity
    axes[0].barh(names, quantities, color='#06A77D')
    axes[0].set_xlabel('Quantity (g/day)', fontweight='bold')
    axes[0].set_title('Food Quantities', fontweight='bold')
    axes[0].invert_yaxis()

    # Cost
    axes[1].barh(names, costs, color='#2E86AB')
    axes[1].set_xlabel('Cost (GHS/day)', fontweight='bold')
    axes[1].set_title('Cost Contribution', fontweight='bold')
    axes[1].invert_yaxis()

    # GHG
    axes[2].barh(names, ghgs, color='#F18F01')
    axes[2].set_xlabel('GHG (kg CO₂eq/day)', fontweight='bold')
    axes[2].set_title('GHG Emissions', fontweight='bold')
    axes[2].invert_yaxis()

    fig.suptitle(f'Top 15 Foods - {name}', fontsize=16, fontweight='bold', y=1.02)
    plt.tight_layout()
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f" Saved: {output_file}")
    plt.close()

def plot_nutrient_compliance(data, solutions, output_file='nutrient_compliance.png'):
    """Plot nutrient compliance across scenarios"""

    # Select key nutrients to visualize
    key_nutrients = ['Energy', 'Protein, total', 'Fibre, total dietary',
                     'Calcium', 'Iron', 'Vitamin A (expressed in retinol equivalents)',
                     'Vitamin C', 'Folate, total  (vitamin B9)']

    compliance_data = []

    for name, sol in solutions.items():
        if sol['status'] != 'Optimal':
            continue

        x = sol['x']

        for nutrient in key_nutrients:
            if nutrient in data.nutrient_matrix.index:
                total = (data.nutrient_matrix.loc[nutrient] * x).sum()
                lower = data.property_bounds.loc[nutrient, 'lower']

                if pd.notna(lower) and lower > 0:
                    pct = (total / lower) * 100
                else:
                    continue

                compliance_data.append({
                    'Scenario': name,
                    'Nutrient': nutrient.replace(' (expressed in retinol equivalents)', '').replace(', total', ''),
                    'Compliance %': pct
                })

    df = pd.DataFrame(compliance_data)

    if df.empty:
        return

    fig, ax = plt.subplots(figsize=(14, 8))

    # Create grouped bar chart
    nutrients = df['Nutrient'].unique()
    scenarios = df['Scenario'].unique()
    x_pos = np.arange(len(nutrients))
    width = 0.8 / len(scenarios)

    for i, scenario in enumerate(scenarios):
        scenario_data = df[df['Scenario'] == scenario]
        values = [scenario_data[scenario_data['Nutrient'] == n]['Compliance %'].values[0]
                 if n in scenario_data['Nutrient'].values else 0
                 for n in nutrients]

        ax.bar(x_pos + i * width, values, width, label=scenario, alpha=0.8)

    ax.axhline(y=100, color='red', linestyle='--', linewidth=2, alpha=0.7, label='100% RDA')
    ax.set_xlabel('Nutrient', fontsize=12, fontweight='bold')
    ax.set_ylabel('% of Recommended Daily Allowance', fontsize=12, fontweight='bold')
    ax.set_title('Nutrient Compliance Across Scenarios', fontsize=14, fontweight='bold', pad=20)
    ax.set_xticks(x_pos + width * (len(scenarios) - 1) / 2)
    ax.set_xticklabels(nutrients, rotation=45, ha='right')
    ax.legend(bbox_to_anchor=(1.05, 1), loc='upper left')
    ax.grid(True, axis='y', alpha=0.3)

    plt.tight_layout()
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f" Saved: {output_file}")
    plt.close()

def plot_cost_breakdown(data, solution, name, output_file):
    """Plot cost breakdown by food category"""
    x = solution['x']
    selected = x[x >= 1.0]

    if selected.empty:
        return

    foods_df = data.foods.set_index('Code')

    # Calculate cost by category
    category_costs = {}
    for code in selected.index:
        category = foods_df.loc[code, 'HDB category'] if 'HDB category' in foods_df.columns else 'Other'
        if pd.isna(category):
            category = 'Other'

        cost = selected[code] * data.price_per_gram[code]
        category_costs[category] = category_costs.get(category, 0) + cost

    # Sort by cost
    categories = list(category_costs.keys())
    costs = list(category_costs.values())
    sorted_pairs = sorted(zip(categories, costs), key=lambda x: x[1], reverse=True)
    categories, costs = zip(*sorted_pairs)

    fig, ax = plt.subplots(figsize=(10, 8))

    colors = plt.cm.Set3(np.linspace(0, 1, len(categories)))
    wedges, texts, autotexts = ax.pie(costs, labels=categories, autopct='%1.1f%%',
                                       colors=colors, startangle=90)

    # Make percentage text bold
    for autotext in autotexts:
        autotext.set_color('white')
        autotext.set_fontweight('bold')
        autotext.set_fontsize(10)

    ax.set_title(f'Cost Distribution by Food Category - {name}\nTotal: {sum(costs):.2f} GHS/day',
                fontsize=14, fontweight='bold', pad=20)

    plt.tight_layout()
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f" Saved: {output_file}")
    plt.close()

def plot_comparison_summary(results_df, output_file='comparison_summary.png'):
    """Create comprehensive comparison plot"""
    optimal = results_df[results_df['Status'] == 'Optimal'].copy()

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))

    scenarios = [f"{row['Cap_factor']:.0%}" for _, row in optimal.iterrows()]

    # Cost comparison
    axes[0, 0].bar(scenarios, optimal['Cost (GHS/day)'], color='#2E86AB', alpha=0.8)
    axes[0, 0].set_ylabel('Cost (GHS/day)', fontweight='bold')
    axes[0, 0].set_title('Diet Cost by Scenario', fontweight='bold')
    axes[0, 0].tick_params(axis='x', rotation=45)
    axes[0, 0].grid(True, axis='y', alpha=0.3)

    # GHG comparison
    axes[0, 1].bar(scenarios, optimal['GHG (kg CO₂eq/day)'], color='#F18F01', alpha=0.8)
    axes[0, 1].set_ylabel('GHG (kg CO₂eq/day)', fontweight='bold')
    axes[0, 1].set_title('GHG Emissions by Scenario', fontweight='bold')
    axes[0, 1].tick_params(axis='x', rotation=45)
    axes[0, 1].grid(True, axis='y', alpha=0.3)

    # Foods selected
    axes[1, 0].bar(scenarios, optimal['Foods selected'], color='#06A77D', alpha=0.8)
    axes[1, 0].set_ylabel('Number of Foods', fontweight='bold')
    axes[1, 0].set_title('Food Diversity by Scenario', fontweight='bold')
    axes[1, 0].tick_params(axis='x', rotation=45)
    axes[1, 0].grid(True, axis='y', alpha=0.3)

    # Cost vs GHG tradeoff
    baseline_cost = optimal.iloc[0]['Cost (GHS/day)']
    baseline_ghg = optimal.iloc[0]['GHG (kg CO₂eq/day)']
    cost_increase = ((optimal['Cost (GHS/day)'] / baseline_cost) - 1) * 100
    ghg_reduction = ((baseline_ghg - optimal['GHG (kg CO₂eq/day)']) / baseline_ghg) * 100

    axes[1, 1].scatter(ghg_reduction, cost_increase, s=100, alpha=0.8, color='#A23B72')
    axes[1, 1].plot(ghg_reduction, cost_increase, '--', alpha=0.5, color='#A23B72')
    axes[1, 1].set_xlabel('GHG Reduction (%)', fontweight='bold')
    axes[1, 1].set_ylabel('Cost Increase (%)', fontweight='bold')
    axes[1, 1].set_title('Cost-GHG Tradeoff', fontweight='bold')
    axes[1, 1].grid(True, alpha=0.3)

    plt.suptitle('Ghana Diet Optimization - Scenario Comparison',
                fontsize=16, fontweight='bold', y=1.00)
    plt.tight_layout()
    plt.savefig(output_file, dpi=300, bbox_inches='tight')
    print(f" Saved: {output_file}")
    plt.close()

def main():
    print("="*60)
    print("CREATING VISUALIZATIONS AND EXCEL REPORTS")
    print("="*60)

    # Load data
    print("\n1. Loading data...")
    data = pal.load_data(free_water_mode=False)
    print(f" Data loaded")

    # Load results
    print("\n2. Loading optimization results...")
    results_df = pd.read_csv('optimization_results.csv')
    print(f" Found {len(results_df)} scenarios")

    # Re-run optimizations to get detailed solutions
    print("\n3. Re-running optimizations to extract detailed solutions...")
    solutions = {}

    for _, row in results_df.iterrows():
        factor = row['Cap_factor']
        cap = row['GHG_cap'] if pd.notna(row['GHG_cap']) else None

        scenario_name = f"Scenario {factor:.0%}"

        try:
            sol = pal.solve_diet(
                data,
                objective='price',
                enforce_hdb_groups=True,
                default_group_min=2,
                ghg_cap=cap
            )
            solutions[scenario_name] = sol
            print(f"   {scenario_name}: {sol['status']}")
        except Exception as e:
            print(f"   {scenario_name}: Failed - {e}")

    # Create Excel reports
    print("\n4. Creating detailed Excel reports...")
    create_detailed_basket_excel(data, solutions, 'optimized_baskets_detailed.xlsx')

    # Create visualizations
    print("\n5. Creating visualizations...")

    # Cost-GHG frontier
    plot_cost_ghg_frontier(results_df)

    # Comparison summary
    plot_comparison_summary(results_df)

    # Nutrient compliance
    plot_nutrient_compliance(data, solutions)

    # Individual basket compositions (for key scenarios)
    key_scenarios = ['Scenario 100%', 'Scenario 90%', 'Scenario 87%']
    for scenario in key_scenarios:
        if scenario in solutions and solutions[scenario]['status'] == 'Optimal':
            safe_name = scenario.replace('%', 'pct').replace(' ', '_')
            plot_basket_composition(data, solutions[scenario], scenario,
                                  f'basket_composition_{safe_name}.png')
            plot_cost_breakdown(data, solutions[scenario], scenario,
                              f'cost_breakdown_{safe_name}.png')

    print("\n" + "="*60)
    print("COMPLETE!")
    print("="*60)
    print("\nGenerated files:")
    print("   optimized_baskets_detailed.xlsx - Detailed nutrient analysis")
    print("   cost_ghg_frontier.png - Pareto frontier visualization")
    print("   comparison_summary.png - Multi-panel comparison")
    print("   nutrient_compliance.png - Nutrient adequacy")
    print("   basket_composition_*.png - Food composition charts")
    print("   cost_breakdown_*.png - Cost distribution by category")

if __name__ == '__main__':
    main()
