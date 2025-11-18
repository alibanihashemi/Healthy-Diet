from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import pulp

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT


def _normalize_label(label: str) -> str:
    return ''.join(ch for ch in str(label).lower() if ch.isalnum())


@dataclass
class DietData:
    foods: pd.DataFrame
    properties: pd.DataFrame
    hdb_groups: pd.DataFrame
    nutrient_matrix: pd.DataFrame
    property_bounds: pd.DataFrame
    energy_per_gram: pd.Series
    ghg_per_gram: pd.Series
    price_per_gram: pd.Series
    baseline_grams: pd.Series
    energy_target: Optional[float]
    group_lookup: Dict[str, Dict[str, object]]
    water_codes: List[str]
    price_mode: str


def load_data(free_water_mode: bool = False) -> DietData:
    # ============================================================================
    # ONLY USE 2 FILES: 1_properties.csv and 2_food_items.csv
    # ============================================================================
    foods = pd.read_csv(DATA_DIR / '2_food_items.csv')
    foods['Code'] = foods['Code'].astype(str)

    properties = pd.read_csv(DATA_DIR / '1_properties.csv')

    # Create empty hdb_groups DataFrame (not needed - we get categories from food_items)
    hdb_groups = pd.DataFrame()

    ghg_column = next(col for col in foods.columns if 'Global warming' in col)
    water_mask = foods['Food item'].str.contains('water', case=False, na=False)
    water_codes = foods.loc[water_mask, 'Code'].tolist()

    price_per_gram = pd.Series(
        pd.to_numeric(foods['Price (GHS)'], errors='coerce').fillna(0).values / 100.0,
        index=foods['Code'],
    )
    if free_water_mode and water_codes:
        price_per_gram.loc[water_codes] = 0.0
    price_mode = 'Free water' if free_water_mode else 'Baseline prices'

    energy_per_gram = pd.Series(
        pd.to_numeric(foods['Energy (kcal)'], errors='coerce').fillna(0).values / 100.0,
        index=foods['Code'],
    )
    ghg_per_gram = pd.Series(
        pd.to_numeric(foods[ghg_column], errors='coerce').fillna(0).values / 100.0,
        index=foods['Code'],
    )
    # Tap water has zero emissions (no bottling, packaging, transportation)
    if free_water_mode and water_codes:
        ghg_per_gram.loc[water_codes] = 0.0
    baseline_grams = pd.Series(
        pd.to_numeric(foods['Baseline diet (g/d)'], errors='coerce').fillna(0).values,
        index=foods['Code'],
    )

    amount_props = properties.loc[properties['Property type'].str.lower() == 'amount'].copy()

    def guess_food_column(prop: str, unit: Optional[str] = None) -> Optional[str]:
        target = _normalize_label(prop)
        for column in foods.columns:
            if target and target in _normalize_label(column):
                return column
        if unit:
            target_unit = target + _normalize_label(unit)
            for column in foods.columns:
                if target_unit and target_unit in _normalize_label(column):
                    return column
        return None

    amount_props['food_column'] = amount_props.apply(
        lambda row: guess_food_column(row['Property name'], row['Property unit']), axis=1
    )
    matched_props = amount_props.dropna(subset=['food_column']).copy()

    nutrient_matrix = pd.DataFrame(
        {
            row['Property name']: pd.to_numeric(foods[row['food_column']], errors='coerce').fillna(0) / 100.0
            for _, row in matched_props.iterrows()
        }
    ).T
    nutrient_matrix.columns = foods['Code']

    property_bounds = matched_props.set_index('Property name')[
        ['Minimum (per day) RDA or AMDR', 'Maximum (per day) UL or AMDR']
    ].rename(columns={'Minimum (per day) RDA or AMDR': 'lower', 'Maximum (per day) UL or AMDR': 'upper'})

    # Get energy target from properties file (use 2330 kcal/day as target for HDB)
    # This is within the energy bounds defined in properties (2116.4 - 2365.2 kcal/day)
    energy_target = 2330.0

    # Build group_lookup from food categories in 2_food_items.csv
    # No need for 3_food_groups.csv - all info is in food_items!
    group_lookup: Dict[str, Dict[str, object]] = {}

    if 'HDB category' in foods.columns:
        for code, raw in zip(foods['Code'], foods['HDB category']):
            if pd.isna(raw):
                continue
            label = str(raw).strip()
            if not label or label.upper().startswith('NA'):
                continue
            norm = _normalize_label(label)
            # Set enforce=True for HDB categories (they should be enforced)
            entry = group_lookup.setdefault(norm, {'name': label, 'members': [], 'enforce': True})
            entry['members'].append(code)

    return DietData(
        foods=foods,
        properties=properties,
        hdb_groups=hdb_groups,
        nutrient_matrix=nutrient_matrix,
        property_bounds=property_bounds,
        energy_per_gram=energy_per_gram,
        ghg_per_gram=ghg_per_gram,
        price_per_gram=price_per_gram,
        baseline_grams=baseline_grams,
        energy_target=energy_target,
        group_lookup=group_lookup,
        water_codes=water_codes,
        price_mode=price_mode,
    )


def solve_diet(
    data: DietData,
    objective: str = 'price',
    enforce_hdb_groups: bool = True,
    default_group_min: int = 2,
    custom_group_min: Optional[Dict[str, int]] = None,
    total_energy_target: Optional[float] = None,
    ghg_cap: Optional[float] = None,
    baseline_distance_weight: Optional[float] = None,
) -> Dict[str, object]:
    if objective not in {'price', 'ghg', 'baseline_distance'}:
        raise ValueError("Objective must be 'price', 'ghg', or 'baseline_distance'")

    total_energy_target = data.energy_target if total_energy_target is None else total_energy_target
    custom_group_min = custom_group_min or {}

    problem = pulp.LpProblem('pal16', pulp.LpMinimize)
    x_vars: Dict[str, pulp.LpVariable] = {}
    y_vars: Dict[str, pulp.LpVariable] = {}

    for idx, code in enumerate(data.foods['Code']):
        max_bound = pd.to_numeric(data.foods.iloc[idx]['Maximum (g/d)'], errors='coerce')
        min_bound = pd.to_numeric(data.foods.iloc[idx]['Minimum (g/d)'], errors='coerce')
        max_cap = float(max_bound) if pd.notna(max_bound) and max_bound > 0 else 500.0
        min_cap = float(min_bound) if pd.notna(min_bound) and min_bound > 0 else 1.0

        x = pulp.LpVariable(f'grams_{code}', lowBound=0, upBound=float(max_bound) if pd.notna(max_bound) else None)
        y = pulp.LpVariable(f'select_{code}', lowBound=0, upBound=1, cat='Binary')
        problem += x <= max_cap * y
        problem += x >= min_cap * y
        x_vars[code] = x
        y_vars[code] = y

    # Set up objective function based on mode
    if objective == 'baseline_distance':
        # Minimize sum of absolute deviations from baseline diet
        # We need auxiliary variables for absolute values: |x - baseline|
        # Since we can't directly minimize absolute values in LP, we use:
        # deviation[code] >= x[code] - baseline[code]
        # deviation[code] >= baseline[code] - x[code]
        # Then minimize sum of deviations

        deviation_vars: Dict[str, pulp.LpVariable] = {}
        for code in data.foods['Code']:
            baseline_val = float(data.baseline_grams.loc[code]) if code in data.baseline_grams.index else 0.0
            dev = pulp.LpVariable(f'deviation_{code}', lowBound=0)
            deviation_vars[code] = dev

            # Absolute value constraints
            problem += dev >= x_vars[code] - baseline_val
            problem += dev >= baseline_val - x_vars[code]

        # Objective: minimize weighted sum of deviations
        if baseline_distance_weight is not None:
            # Weighted: minimize distance + weight * cost
            problem += (pulp.lpSum(deviation_vars[code] for code in data.foods['Code']) +
                       baseline_distance_weight * pulp.lpSum(float(data.price_per_gram.loc[code]) * x_vars[code] for code in data.foods['Code']))
        else:
            # Pure distance minimization
            problem += pulp.lpSum(deviation_vars[code] for code in data.foods['Code'])
    else:
        coeffs = data.price_per_gram if objective == 'price' else data.ghg_per_gram
        problem += pulp.lpSum(float(coeffs.loc[code]) * x_vars[code] for code in data.foods['Code'])

    for prop_name in data.nutrient_matrix.index:
        row = data.nutrient_matrix.loc[prop_name]
        expr = pulp.lpSum(float(row.loc[code]) * x_vars[code] for code in data.foods['Code'])
        bounds = data.property_bounds.loc[prop_name]
        if pd.notna(bounds['lower']):
            problem += expr >= float(bounds['lower'])
        if pd.notna(bounds['upper']):
            problem += expr <= float(bounds['upper'])

    if total_energy_target is not None:
        problem += pulp.lpSum(float(data.energy_per_gram.loc[code]) * x_vars[code] for code in data.foods['Code']) == float(total_energy_target)

    if ghg_cap is not None:
        problem += pulp.lpSum(float(data.ghg_per_gram.loc[code]) * x_vars[code] for code in data.foods['Code']) <= float(ghg_cap)

    if enforce_hdb_groups:
        for norm, info in data.group_lookup.items():
            if not info.get('enforce', False):
                continue
            members = info['members']
            if not members:
                continue
            required = custom_group_min.get(info['name'], custom_group_min.get(norm))
            if required is None:
                required = info.get('min_required')
            if required is None:
                required = default_group_min
            if required is None or required <= 0:
                continue
            problem += pulp.lpSum(y_vars[c] for c in members) >= min(required, len(members))

    solver = pulp.PULP_CBC_CMD(msg=True)
    status = problem.solve(solver)

    x_solution = pd.Series({code: x_vars[code].value() or 0.0 for code in data.foods['Code']})
    y_solution = pd.Series({code: y_vars[code].value() or 0.0 for code in data.foods['Code']})

    cost_total = float((data.price_per_gram * x_solution).sum())
    ghg_total = float((data.ghg_per_gram * x_solution).sum())
    energy_total = float((data.energy_per_gram * x_solution).sum())

    # Calculate baseline distance
    baseline_distance = float(sum(abs(x_solution.loc[code] - data.baseline_grams.loc[code])
                                  for code in data.foods['Code']
                                  if code in data.baseline_grams.index))

    return {
        'status': pulp.LpStatus[status],
        'objective_value': float(pulp.value(problem.objective)),
        'x': x_solution,
        'y': y_solution,
        'y_count': int((x_solution > 1e-6).sum()),
        'cost': cost_total,
        'ghg': ghg_total,
        'energy': energy_total,
        'baseline_distance': baseline_distance,
        'enforce_hdb': enforce_hdb_groups,
    }


def selection_table(data: DietData, solution: Dict[str, object], min_grams: float = 1.0) -> pd.DataFrame:
    picks = solution['x'][solution['x'] >= min_grams].sort_values(ascending=False)
    if picks.empty:
        return pd.DataFrame(
            columns=['Food item', 'HDB category', 'Grams (g/day)', 'Cost (GHS/day)', 'GHG (kg CO₂eq/day)', 'Share of cost (%)', 'Share of GHG (%)']
        )

    lookup = data.foods.set_index('Code')
    table = pd.DataFrame(
        {
            'Food item': lookup.loc[picks.index, 'Food item'],
            'HDB category': lookup.loc[picks.index, 'HDB category'],
            'Grams (g/day)': picks,
            'Cost (GHS/day)': data.price_per_gram.loc[picks.index] * picks,
            'GHG (kg CO₂eq/day)': data.ghg_per_gram.loc[picks.index] * picks,
        }
    )
    total_cost = solution['cost'] or 0.0
    total_ghg = solution['ghg'] or 0.0
    table['Share of cost (%)'] = np.where(
        total_cost > 0, (table['Cost (GHS/day)'] / total_cost) * 100.0, 0.0
    )
    table['Share of GHG (%)'] = np.where(
        total_ghg > 0, (table['GHG (kg CO₂eq/day)'] / total_ghg) * 100.0, 0.0
    )
    return table.reset_index(drop=True)


def scenario_summary(results: Dict[str, Dict[str, object]], data: DietData) -> pd.DataFrame:
    rows = []
    for name, sol in results.items():
        rows.append(
            {
                'Scenario': name,
                'Status': sol['status'],
                'Cost (GHS/day)': sol['cost'],
                'GHG (kg CO₂eq/day)': sol['ghg'],
                'Energy (kcal/day)': sol['energy'],
                'Selected foods': sol['y_count'],
                'Price mode': data.price_mode,
            }
        )
    return pd.DataFrame(rows)


def ghg_sweep(data: DietData, cap_factors: List[float], enforce_hdb: bool = True) -> pd.DataFrame:
    baseline = solve_diet(data, objective='price', enforce_hdb_groups=enforce_hdb)
    base_ghg = baseline['ghg']

    rows = []
    for factor in cap_factors:
        cap = base_ghg * factor
        result = solve_diet(
            data,
            objective='price',
            enforce_hdb_groups=enforce_hdb,
            ghg_cap=cap,
        )
        rows.append(
            {
                'Cap factor': factor,
                'GHG cap': cap,
                'Status': result['status'],
                'Cost (GHS/day)': result['cost'],
                'GHG (kg CO₂eq/day)': result['ghg'],
                'Foods selected': result['y_count'],
            }
        )
    return pd.DataFrame(rows)
