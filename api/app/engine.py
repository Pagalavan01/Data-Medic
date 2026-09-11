from __future__ import annotations
from collections import Counter
from typing import Any
import numpy as np
import pandas as pd

def safe(value: Any) -> Any:
    if value is None or (isinstance(value, float) and np.isnan(value)): return None
    if isinstance(value, (np.integer,)): return int(value)
    if isinstance(value, (np.floating,)): return float(value)
    if isinstance(value, (pd.Timestamp,)): return value.isoformat()
    return str(value) if not isinstance(value, (str, int, float, bool)) else value

def infer(series: pd.Series) -> str:
    nonnull = series.dropna()
    if not len(nonnull): return 'unknown'
    if pd.api.types.is_bool_dtype(series): return 'boolean'
    if pd.api.types.is_numeric_dtype(series): return 'numeric'
    text = nonnull.astype(str)
    numeric = pd.to_numeric(text, errors='coerce').notna().mean()
    dates = pd.to_datetime(text, errors='coerce').notna().mean()
    if numeric >= .9: return 'numeric'
    if dates >= .9: return 'date/time'
    return 'categorical' if text.nunique() <= min(50, len(text) * .5) else 'text'

def issue(kind: str, severity: str, columns: list[str], count: int, evidence: list[dict], explanation: str, recommendation: str) -> dict:
    return {'id': f'{kind}:{"|".join(columns)}', 'type': kind, 'severity': severity, 'columns': columns, 'count': int(count), 'evidence': evidence[:10], 'explanation': explanation, 'recommendation': recommendation}

def diagnose(df: pd.DataFrame) -> dict:
    profiles, issues = [], []
    for name in df.columns:
        s, column_type = df[name], infer(df[name])
        blanks = s.isna() | (s.astype(str).str.strip().eq('') if s.dtype == object else False)
        profiles.append({'name': str(name), 'inferred_type': column_type, 'null_count': int(blanks.sum()), 'unique_count': int(s.nunique(dropna=True)), 'statistics': stats(s, column_type)})
        if blanks.any():
            severity = 'critical' if blanks.mean() >= .3 else 'warning'
            issues.append(issue('missing_values', severity, [str(name)], int(blanks.sum()), [{'row': int(i), 'value': safe(s.iloc[i])} for i in np.flatnonzero(blanks)[:5]], f'{blanks.sum()} values are blank or missing ({blanks.mean():.1%}).', 'Choose a fill method or remove affected rows.'))
        if blanks.all(): issues.append(issue('empty_column', 'warning', [str(name)], len(s), [], 'This column has no usable values.', 'Remove this empty column after reviewing it.'))
        if s.nunique(dropna=True) <= 1 and not blanks.all(): issues.append(issue('constant_column', 'suggestion', [str(name)], len(s), [], 'This column has one meaningful value.', 'Consider removing it if it cannot help analysis.'))
        if column_type == 'numeric':
            values = pd.to_numeric(s, errors='coerce').dropna()
            if len(values) >= 4:
                q1, q3 = values.quantile(.25), values.quantile(.75); iqr = q3-q1
                flagged = values[(values < q1-1.5*iqr) | (values > q3+1.5*iqr)]
                if len(flagged): issues.append(issue('outliers', 'warning', [str(name)], len(flagged), [{'row': int(i), 'value': safe(v)} for i,v in flagged.head().items()], 'Values fall outside the 1.5×IQR range.', 'Review or flag these values; outlier removal is intentionally not automated.'))
        if column_type in ('categorical', 'text'):
            normalized: dict[str, set[str]] = {}
            for value in s.dropna().astype(str): normalized.setdefault(value.strip().casefold(), set()).add(value)
            clusters = []
            for key, values in normalized.items():
                if len(values) <= 1: continue
                counts = s.dropna().astype(str).value_counts()
                variants = [{'value': value, 'count': int(counts.get(value, 0)), 'enabled': True} for value in sorted(values)]
                # Preserve a familiar spelling by suggesting the most frequent original display value.
                canonical = max(values, key=lambda value: (counts.get(value, 0), int(value == value.strip()), value))
                clusters.append({'id': f'{name}:{key}', 'column': str(name), 'canonical': canonical, 'variants': variants, 'rows_affected': int(sum(v['count'] for v in variants if v['value'] != canonical))})
            if clusters:
                issues.append(issue('inconsistent_categories', 'warning', [str(name)], sum(c['rows_affected'] for c in clusters), clusters, 'Some labels differ only by casing or surrounding whitespace.', 'Review the suggested mappings, then apply selected category fixes.'))
        if column_type == 'text':
            numeric_share = pd.to_numeric(s.dropna().astype(str), errors='coerce').notna().mean() if s.notna().any() else 0
            if .1 < numeric_share < .9: issues.append(issue('type_mismatch', 'critical', [str(name)], int(s.notna().sum()), [], 'This column contains conflicting value types.', 'Review examples, then convert compatible values deliberately.'))
    dup = df.duplicated(keep='first')
    if dup.any(): issues.append(issue('duplicate_rows', 'warning', list(map(str,df.columns)), int(dup.sum()), [{k:safe(v) for k,v in row.items()} for _,row in df[dup].head().iterrows()], 'Exact duplicate records were found.', 'Remove duplicates while keeping the first occurrence.'))
    counts = Counter(i['severity'] for i in issues); penalties = counts['critical']*12 + counts['warning']*6 + counts['suggestion']*2
    score = max(0, min(100, 100-penalties))
    for item in issues: item['fix_plan'] = fix_plan(item)
    return {'profiles': profiles, 'issues': issues, 'health': {'score': score, 'label': 'Excellent' if score >= 85 else 'Good' if score >= 70 else 'Fair' if score >= 50 else 'Needs attention', 'breakdown': dict(counts), 'method': '100 minus 12 per critical issue, 6 per warning, and 2 per suggestion; minimum 0.'}}

def fix_plan(item: dict) -> dict:
    kind = item['type']
    plans = {
        'duplicate_rows': ('remove_duplicates', True, False, 'Remove exact duplicates and retain the first row.'),
        'empty_column': ('drop_empty_columns', True, False, 'Remove the empty column after preview.'),
        'inconsistent_categories': ('normalize_categories', True, False, 'Apply selected category mappings.'),
        'missing_values': ('fill_missing', False, True, 'Choose how to fill or remove missing values.'),
        'type_mismatch': ('convert_type', False, True, 'Choose the target type and review conversion failures.'),
        'outliers': ('remove_outliers', False, False, 'Remove outlier rows that fall outside the 1.5×IQR range.'),
        'constant_column': ('retain_constant_column', False, False, 'This column is retained; no automatic action is available.'),
    }
    action, auto, required, description = plans.get(kind, ('review', False, False, 'Review this finding.'))
    return {'action': action, 'auto_applicable': auto, 'requires_input': required, 'affected_rows': item['count'], 'description': description}

def stats(s: pd.Series, typ: str) -> dict:
    if typ == 'numeric':
        n = pd.to_numeric(s, errors='coerce'); return {'min': safe(n.min()), 'max': safe(n.max()), 'mean': safe(n.mean())}
    return {'top_values': [{'value': safe(k), 'count': int(v)} for k,v in s.dropna().astype(str).value_counts().head(5).items()]}

def transform(df: pd.DataFrame, operation: str, p: dict) -> tuple[pd.DataFrame, dict]:
    before = df.copy(); result = df.copy(); column = p.get('column')
    if operation == 'remove_duplicates': result = result.drop_duplicates(keep='first')
    elif operation == 'remove_missing_rows': result = result.dropna(subset=[column] if column else None)
    elif operation == 'fill_missing':
        if not column or column not in result: raise ValueError('Choose a valid column.')
        strategy = p.get('strategy', 'mode'); s = result[column]
        if strategy == 'mean': value = pd.to_numeric(s, errors='coerce').mean()
        elif strategy == 'median': value = pd.to_numeric(s, errors='coerce').median()
        elif strategy == 'value': value = p.get('value')
        else:
            values = s.dropna().mode(); value = values.iloc[0] if len(values) else None
        result[column] = s.fillna(value)
    elif operation == 'normalize_categories':
        mappings = p.get('mappings')
        if not mappings: raise ValueError('Select at least one category variant to map.')
        cols_mappings = {}
        for entry in mappings:
            if not entry.get('enabled', True): continue
            c = entry.get('column') or column
            if not c or c not in result: raise ValueError('Choose a valid column.')
            cols_mappings.setdefault(c, {})[entry['variant']] = entry['canonical']
        for c, mapping in cols_mappings.items():
            result[c] = result[c].map(lambda x: mapping.get(x, x))
    elif operation == 'convert_type':
        if not column or column not in result: raise ValueError('Choose a valid column.')
        target = p.get('target', 'numeric')
        if target == 'numeric': result[column] = pd.to_numeric(result[column], errors='coerce')
        elif target == 'date/time': result[column] = pd.to_datetime(result[column], errors='coerce')
        elif target == 'text': result[column] = result[column].astype('string')
        else: raise ValueError('Unsupported conversion target.')
    elif operation == 'drop_empty_columns': result = result.dropna(axis=1, how='all')
    elif operation == 'remove_outliers':
        if not column or column not in result: raise ValueError('Choose a valid column.')
        values = pd.to_numeric(result[column], errors='coerce')
        q1, q3 = values.quantile(.25), values.quantile(.75); iqr = q3 - q1
        mask = (values < q1 - 1.5 * iqr) | (values > q3 + 1.5 * iqr)
        result = result[~mask]
    elif operation == 'dismiss_issue':
        pass
    else: raise ValueError('Unsupported cleaning operation.')
    modified = int((before.shape[0]-result.shape[0]) or (before.shape[1]-result.shape[1]) or 0)
    exact_changes = 0
    common_idx = before.index.intersection(result.index)
    common_cols = before.columns.intersection(result.columns)
    if len(common_idx) > 0 and len(common_cols) > 0:
        b_sub = before.loc[common_idx, common_cols]
        r_sub = result.loc[common_idx, common_cols]
        changed_mask = (b_sub != r_sub) & ~(b_sub.isna() & r_sub.isna())
        exact_changes = int(changed_mask.sum().sum())
    return result, {'rows_before': len(before), 'rows_after': len(result), 'columns_before': len(before.columns), 'columns_after': len(result.columns), 'rows_affected': abs(len(before)-len(result)), 'columns_affected': abs(len(before.columns)-len(result.columns)), 'modified_hint': modified, 'exact_changed_cells': exact_changes}

def changed_cells(before: pd.DataFrame, after: pd.DataFrame, limit: int = 10) -> list[dict]:
    changes = []
    for index in before.index.intersection(after.index):
        for column in before.columns.intersection(after.columns):
            old, new = before.at[index, column], after.at[index, column]
            if (pd.isna(old) and pd.isna(new)) or old == new: continue
            changes.append({'row': int(index) if isinstance(index, (int, np.integer)) else str(index), 'column': str(column), 'before': safe(old), 'after': safe(new)})
            if len(changes) >= limit: return changes
    return changes
