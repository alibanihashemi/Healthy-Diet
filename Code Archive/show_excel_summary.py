#!/usr/bin/env python3
"""
Display summary of Excel report contents
"""

import pandas as pd
import openpyxl

filename = 'optimized_baskets_HDB_FIXED.xlsx'

print("="*80)
print(f"EXCEL FILE CONTENTS: {filename}")
print("="*80)

# Read all sheets
excel_file = pd.ExcelFile(filename)
print(f"\nWorksheets in file: {len(excel_file.sheet_names)}")
for i, sheet in enumerate(excel_file.sheet_names, 1):
    print(f"  {i}. {sheet}")

print("\n" + "="*80)
print("SUMMARY SHEET")
print("="*80)
summary = pd.read_excel(filename, sheet_name='Summary')
print(summary.to_string(index=False))

print("\n" + "="*80)
print("BASELINE BASKET (Scenario 100%) - SAMPLE")
print("="*80)
baseline = pd.read_excel(filename, sheet_name='Scenario_100%', nrows=30)
print("\nFirst 20 foods:")
print(baseline.head(20)[['Food Item', 'Category', 'Quantity (g/day)',
                          'Cost (GHS/day)', 'GHG (kg CO₂eq/day)',
                          'Energy (kcal/day)']].to_string(index=False))

# Show totals row
totals_idx = baseline[baseline['Food Code'] == 'TOTAL'].index
if len(totals_idx) > 0:
    totals = baseline.iloc[totals_idx[0]]
    print("\n" + "-"*80)
    print("TOTALS:")
    print(f"  Total Quantity: {totals['Quantity (g/day)']:.2f} g/day")
    print(f"  Total Cost: {totals['Cost (GHS/day)']:.3f} GHS/day")
    print(f"  Total GHG: {totals['GHG (kg CO₂eq/day)']:.3f} kg CO₂eq/day")
    print(f"  Total Energy: {totals['Energy (kcal/day)']:.2f} kcal/day")

# Show nutrient totals for key nutrients
nutrients = ['Protein, total', 'Fibre, total dietary', 'Calcium', 'Iron',
             'Vitamin C', 'Folate, total  (vitamin B9)']

print("\n" + "-"*80)
print("KEY NUTRIENT TOTALS:")
for nutrient in nutrients:
    if nutrient in baseline.columns:
        tot_val = totals[nutrient] if nutrient in totals else 0
        print(f"  {nutrient}: {tot_val:.2f}")

print("\n" + "="*80)
print("90% GHG SCENARIO - SAMPLE")
print("="*80)
scenario90 = pd.read_excel(filename, sheet_name='Scenario_90%', nrows=30)
print("\nFirst 15 foods:")
print(scenario90.head(15)[['Food Item', 'Category', 'Quantity (g/day)',
                            'Cost (GHS/day)', 'GHG (kg CO₂eq/day)',
                            'Energy (kcal/day)']].to_string(index=False))

# Show totals
totals_idx = scenario90[scenario90['Food Code'] == 'TOTAL'].index
if len(totals_idx) > 0:
    totals90 = scenario90.iloc[totals_idx[0]]
    print("\n" + "-"*80)
    print("TOTALS:")
    print(f"  Total Cost: {totals90['Cost (GHS/day)']:.3f} GHS/day")
    print(f"  Total GHG: {totals90['GHG (kg CO₂eq/day)']:.3f} kg CO₂eq/day")
    print(f"  Total Energy: {totals90['Energy (kcal/day)']:.2f} kcal/day")

print("\n" + "="*80)
print("NUTRIENT COMPARISON SHEET - SAMPLE")
print("="*80)
nutrient_comp = pd.read_excel(filename, sheet_name='Compliance_Check', nrows=40)
print("\nBaseline scenario nutrients:")
baseline_nutrients = nutrient_comp[nutrient_comp['Scenario'] == 'Scenario 100%']
if len(baseline_nutrients) > 0:
    print(baseline_nutrients.head(15)[['Nutrient', 'Actual', 'Minimum',
                                        'Maximum', 'Status']].to_string(index=False))

print("\n" + "="*80)
print("FILE STRUCTURE SUMMARY")
print("="*80)
print("\nEach scenario sheet contains:")
print("  • Food Code, Food Item, Category")
print("  • Quantity (g/day)")
print("  • Cost (GHS/day)")
print("  • GHG (kg CO₂eq/day)")
print("  • Energy (kcal/day)")
print("  • All 35 nutrients per food item")
print("  • TOTAL row summarizing all nutrients")
print("  • CONSTRAINTS rows showing min/max for each nutrient")
print("\nThe 'Nutrient Comparison' sheet shows:")
print("  • All nutrients for all scenarios")
print("  • Compliance status ( OK,  Below,  Above)")
print("  • Percentage of target achieved")
