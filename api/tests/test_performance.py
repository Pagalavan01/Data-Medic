import time
import pandas as pd
import numpy as np
from app.engine import diagnose

def test_diagnose_100k_rows():
    # Generate 100k rows with various issues
    n = 100_000
    df = pd.DataFrame({
        'id': range(n),
        'category': np.random.choice(['Apples', 'apples', 'BANANAS', 'bananas', 'Oranges '], n),
        'value': np.random.normal(0, 1, n),
        'empty_col': [None] * n,
        'constant_col': ['same'] * n,
        'missing_values_col': [None if i % 10 == 0 else i for i in range(n)]
    })
    
    # Introduce some outliers
    df.loc[0, 'value'] = 1000.0
    df.loc[1, 'value'] = -1000.0
    
    # Introduce duplicates
    df = pd.concat([df, df.head(5)])
    
    start_time = time.time()
    result = diagnose(df)
    elapsed = time.time() - start_time
    
    # Verify diagnosis time is under 10 seconds
    assert elapsed < 10.0, f"Diagnose took too long: {elapsed:.2f} seconds"
    
    # Basic sanity checks on the result
    assert 'issues' in result
    issue_types = {i['type'] for i in result['issues']}
    assert 'inconsistent_categories' in issue_types
    assert 'empty_column' in issue_types
    assert 'constant_column' in issue_types
    assert 'missing_values' in issue_types
    assert 'outliers' in issue_types
    assert 'duplicate_rows' in issue_types
