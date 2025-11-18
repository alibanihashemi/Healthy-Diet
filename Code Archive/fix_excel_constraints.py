#!/usr/bin/env python3
"""
Fix Excel files to properly show constraint compliance with tolerance
"""

import pandas as pd
import numpy as np
from scripts import pal16_utils as pal

# Tolerance for floating point comparisons (0.1% or 0.001 absolute)
EPSILON_REL = 0.001  # 0.1% relative tolerance
EPSILON_ABS = 0.001  # Absolute tolerance for small values

def check_constraint(actual, min_val, max_val):
    """Check if actual value meets constraints with tolerance"""
    status = " OK"
    note = ""

    # Check minimum
    if pd.notna(min_val) and min_val != 'None':
        try:
            min_float = float(min_val)
            # Use relative or absolute tolerance
            tolerance = max(EPSILON_ABS, min_float * EPSILON_REL)
            if actual < (min_float - tolerance):
                status = " BELOW"
                note = f"({actual:.4f} < {min_float:.4f})"
            elif actual < min_float:
                status = " OK (at limit)"
                note = f"({actual:.4f} ≈ {min_float:.4f})"
        except:
            pass

    # Check maximum
    if pd.notna(max_val) and max_val != 'None':
        try:
            max_float = float(max_val)
            tolerance = max(EPSILON_ABS, max_float * EPSILON_REL)
            if actual > (max_float + tolerance):
                status = " ABOVE"
                note = f"({actual:.4f} > {max_float:.4f})"
            elif actual > max_float and status == " OK":
                status = " OK (at limit)"
                note = f"({actual:.4f} ≈ {max_float:.4f})"
        except:
            pass

    return status, note

def create_corrected_excel(data, solutions, filename):
    """Create Excel file with corrected constraint checking"""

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

        # Detailed sheets for each scenario
        for name, sol in solutions.items():
            if sol['status'] != 'Optimal':
                continue

            x = sol['x']
            selected = x[x >= 1.0].sort_values(ascending=False)

            if selected.empty:
                continue

            foods_df = data.foods.set_index('Code')

            # Build food details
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

            basket_df = pd.DataFrame(details)

            # Add totals row
            totals = {'Food Code': 'TOTAL', 'Food Item': '', 'Category': ''}
            for col in basket_df.columns:
                if col not in ['Food Code', 'Food Item', 'Category']:
                    totals[col] = basket_df[col].sum()

            basket_df = pd.concat([basket_df, pd.DataFrame([totals])], ignore_index=True)

            # Add blank rows
            basket_df = pd.concat([basket_df, pd.DataFrame([{col: '' for col in basket_df.columns}])], ignore_index=True)
            basket_df = pd.concat([basket_df, pd.DataFrame([{col: '' for col in basket_df.columns}])], ignore_index=True)

            # Add constraint header
            constraint_header = {
                'Food Code': 'CONSTRAINTS',
                'Food Item': 'Minimum',
                'Category': 'Maximum',
                'Quantity (g/day)': 'Compliance Status'
            }
            basket_df = pd.concat([basket_df, pd.DataFrame([constraint_header])], ignore_index=True)

            # Add energy constraint
            energy_row = {
                'Food Code': 'Energy (kcal/day)',
                'Food Item': data.energy_target,
                'Category': data.energy_target
            }
            energy_actual = totals['Energy (kcal/day)']
            status, note = check_constraint(energy_actual, data.energy_target, data.energy_target)
            energy_row['Quantity (g/day)'] = f"{status} {note}"
            basket_df = pd.concat([basket_df, pd.DataFrame([energy_row])], ignore_index=True)

            # Add nutrient constraints with status
            for nutrient in data.property_bounds.index:
                if nutrient in basket_df.columns:
                    lower = data.property_bounds.loc[nutrient, 'lower']
                    upper = data.property_bounds.loc[nutrient, 'upper']
                    actual = totals.get(nutrient, 0)

                    status, note = check_constraint(actual, lower, upper)

                    constraint_row = {
                        'Food Code': nutrient,
                        'Food Item': lower if pd.notna(lower) else 'None',
                        'Category': upper if pd.notna(upper) else 'None',
                        'Quantity (g/day)': f"{status} {note}"
                    }
                    basket_df = pd.concat([basket_df, pd.DataFrame([constraint_row])], ignore_index=True)

            # Write to Excel
            sheet_name = name.replace('/', '-').replace(' ', '_')[:31]
            basket_df.to_excel(writer, sheet_name=sheet_name, index=False)

        # Create compliance summary sheet
        compliance_data = []
        for name, sol in solutions.items():
            if sol['status'] != 'Optimal':
                continue

            x = sol['x']

            # Check energy
            energy_actual = sol['energy']
            status, _ = check_constraint(energy_actual, data.energy_target, data.energy_target)
            compliance_data.append({
                'Scenario': name,
                'Nutrient': 'Energy',
                'Actual': energy_actual,
                'Minimum': data.energy_target,
                'Maximum': data.energy_target,
                'Status': status
            })

            # Check all nutrients
            for nutrient in data.property_bounds.index:
                if nutrient in data.nutrient_matrix.index:
                    total = (data.nutrient_matrix.loc[nutrient] * x).sum()
                    lower = data.property_bounds.loc[nutrient, 'lower']
                    upper = data.property_bounds.loc[nutrient, 'upper']

                    status, _ = check_constraint(total, lower, upper)

                    compliance_data.append({
                        'Scenario': name,
                        'Nutrient': nutrient,
                        'Actual': total,
                        'Minimum': lower if pd.notna(lower) else 'None',
                        'Maximum': upper if pd.notna(upper) else 'None',
                        'Status': status
                    })

        if compliance_data:
            comp_df = pd.DataFrame(compliance_data)
            comp_df.to_excel(writer, sheet_name='Compliance_Check', index=False)

    print(f" Fixed Excel file saved: {filename}")

    # Count violations
    if compliance_data:
        comp_df = pd.DataFrame(compliance_data)
        violations = comp_df[comp_df['Status'].str.contains('', na=False)]
        if len(violations) > 0:
            print(f"\n WARNING: {len(violations)} TRUE violations found:")
            print(violations[['Scenario', 'Nutrient', 'Status']].to_string(index=False))
        else:
            print(f"\n All constraints satisfied (with proper tolerance)")

def main():
    print("="*80)
    print("FIXING EXCEL FILES WITH PROPER CONSTRAINT CHECKING")
    print("="*80)

    # Load data
    data = pal.load_data(free_water_mode=False)

    # Fix EXPLORATORY framework
    print("\n1. Fixing EXPLORATORY framework...")
    results_exp = pd.read_csv('optimization_results_exploratory.csv')
    solutions_exp = {}

    for _, row in results_exp.iterrows():
        factor = row['Cap_factor']
        cap = row['GHG_cap'] if pd.notna(row['GHG_cap']) else None
        scenario_name = f'Exploratory {factor:.0%}'

        try:
            sol = pal.solve_diet(data, objective='price', enforce_hdb_groups=False,
                                default_group_min=0, ghg_cap=cap)
            if sol['status'] == 'Optimal':
                solutions_exp[scenario_name] = sol
        except:
            pass

    create_corrected_excel(data, solutions_exp, 'optimized_baskets_EXPLORATORY_FIXED.xlsx')

    # Fix HDB framework
    print("\n2. Fixing HDB framework...")
    results_hdb = pd.read_csv('optimization_results.csv')
    solutions_hdb = {}

    for _, row in results_hdb.iterrows():
        factor = row['Cap_factor']
        cap = row['GHG_cap'] if pd.notna(row['GHG_cap']) else None
        scenario_name = f'Scenario {factor:.0%}'

        try:
            sol = pal.solve_diet(data, objective='price', enforce_hdb_groups=True,
                                default_group_min=2, ghg_cap=cap)
            if sol['status'] == 'Optimal':
                solutions_hdb[scenario_name] = sol
        except:
            pass

    create_corrected_excel(data, solutions_hdb, 'optimized_baskets_HDB_FIXED.xlsx')

    print("\n" + "="*80)
    print("COMPLETE!")
    print("="*80)
    print("\nGenerated fixed files:")
    print("  • optimized_baskets_EXPLORATORY_FIXED.xlsx")
    print("  • optimized_baskets_HDB_FIXED.xlsx")
    print("\nThese files include:")
    print("   Proper constraint checking with 0.1% tolerance")
    print("   Clear status indicators ( OK,  OK (at limit),  BELOW/ABOVE)")
    print("   Compliance_Check sheet with all constraint verifications")

if __name__ == '__main__':
    main()
