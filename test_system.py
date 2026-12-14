import sys, os
sys.path.insert(0, os.path.abspath('backend'))
from starlette.testclient import TestClient
from app.main import app

with TestClient(app) as client:
    # 1. Health check
    res = client.get('/api/health')
    assert res.status_code == 200, f'Health check failed: {res.text}'
    print('[PASS] Health check:', res.json())

    # 2. Get Cards
    res = client.get('/api/cards')
    assert res.status_code == 200
    cards = res.json()
    assert len(cards) >= 3, 'Cards should be >= 3'
    card_names = [c["name"] for c in cards]
    print(f'[PASS] Loaded {len(cards)} cards: {card_names}')
    card_id = cards[0]['id']

    # 3. Get Categories
    res = client.get('/api/categories')
    assert res.status_code == 200
    cats = res.json()
    assert len(cats) >= 10
    print(f'[PASS] Loaded {len(cats)} categories')

    # 4. Test Statement Preview with sample CSV
    with open('sample_statements/chase_statement_sample.csv', 'rb') as f:
        files = {'file': ('chase_statement_sample.csv', f, 'text/csv')}
        res = client.post('/api/statements/preview', data={'card_id': str(card_id)}, files=files)
    assert res.status_code == 200, f'Preview failed: {res.text}'
    preview = res.json()
    print(f'[PASS] Statement Preview: parsed {preview["total_parsed"]} rows, format: {preview["detected_format"]}')
    for r in preview['preview_rows'][:3]:
        print(f'   -> {r["raw_date"]} | {r["cleaned_description"]} | ${r["parsed_amount"]} | Suggested: {r["suggested_category_name"]} ({r["confidence"]*100:.0f}%)')

    # 5. Test Statement Commit
    commit_payload = {
        'card_id': card_id,
        'filename': preview['filename'],
        'file_format': preview['detected_format'],
        'transactions': [
            {
                'date': r['parsed_date'],
                'description': r['cleaned_description'],
                'original_description': r['raw_description'],
                'amount': r['parsed_amount'],
                'transaction_type': r['transaction_type'],
                'category_id': r['suggested_category_id'],
                'category_source': 'rule',
                'hash_fingerprint': r['hash_fingerprint']
            }
            for r in preview['preview_rows']
        ]
    }
    res = client.post('/api/statements/commit', json=commit_payload)
    assert res.status_code == 200, f'Commit failed: {res.text}'
    commit_res = res.json()
    print(f'[PASS] Statement Commit: imported {commit_res["imported_count"]} transactions, skipped {commit_res["skipped_duplicates"]} duplicates')

    # 6. Test Analytics Summary
    res = client.get('/api/analytics/summary')
    assert res.status_code == 200
    sum_data = res.json()
    print(f'[PASS] Analytics Summary: total spent this month: ${sum_data["total_spent_this_month"]}, top category: {sum_data["top_category"]}')

    # 7. Test Frontend dist serving
    res = client.get('/')
    assert res.status_code == 200
    assert '<!doctype html>' in res.text.lower()
    print('[PASS] Frontend index.html served successfully via FastAPI!')
    print('\n*** ALL SYSTEM INTEGRATION TESTS PASSED! ***')
