import pandas as pd
from app.engine import diagnose, transform

def sample(): return pd.DataFrame({'name':[' Ana ','ana','Bob','Bob'], 'age':[20,None,20,20], 'empty':[None]*4})

def test_diagnosis_finds_core_issues():
    types={x['type'] for x in diagnose(sample())['issues']}
    assert {'missing_values','duplicate_rows','empty_column','inconsistent_categories'} <= types

def test_preview_transform_does_not_mutate_source():
    data=sample(); result, impact=transform(data,'remove_duplicates',{})
    assert len(data)==4 and len(result)==3 and impact['rows_affected']==1

def test_fill_missing():
    result,_=transform(sample(),'fill_missing',{'column':'age','strategy':'mean'})
    assert result.age.isna().sum()==0

def test_category_clusters_preserve_display_value_and_select_variants():
    data = pd.DataFrame({'restaurant': ["McDonald's", 'mcdonalds', "McDonald's ", 'Ovenfresh']})
    finding = next(item for item in diagnose(data)['issues'] if item['type'] == 'inconsistent_categories')
    cluster = finding['evidence'][0]
    assert cluster['canonical'] == "McDonald's"
    changed, _ = transform(data, 'normalize_categories', {'column':'restaurant', 'mappings':[{'variant':'mcdonalds','canonical':"McDonald's",'enabled':True}]})
    assert changed.restaurant.tolist()[1] == "McDonald's"
    assert changed.restaurant.tolist()[2] == "McDonald's "
