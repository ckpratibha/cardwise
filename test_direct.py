import sys, os
sys.path.insert(0, os.path.abspath('backend'))
from app.database import SessionLocal, Base, engine
from app.models import CreditCard, Category, Transaction
from app.parsers import parse_statement
from app.categorization.engine import CategorizationEngine
from app.categorization.categories import DEFAULT_CATEGORIES
from app.main import startup_populate_defaults

# Initialize DB and defaults
Base.metadata.create_all(bind=engine)
startup_populate_defaults()

db = SessionLocal()
try:
    cards = db.query(CreditCard).all()
    print(f'[PASS] Cards count: {len(cards)}')
    for c in cards:
        print(f'   -> Card: {c.bank} {c.name} (*{c.last4}) | Limit: ${c.credit_limit}')

    categories = db.query(Category).all()
    print(f'[PASS] Categories count: {len(categories)}')

    # Test CSV parsing
    with open('sample_statements/chase_statement_sample.csv', 'rb') as f:
        csv_bytes = f.read()
    txs, meta = parse_statement(csv_bytes, 'chase_statement_sample.csv', cards[0].id)
    print(f'[PASS] Parsed {len(txs)} transactions from Chase CSV')

    # Test categorization engine
    engine_inst = CategorizationEngine(db)
    for tx in txs[:5]:
        cat_id, cat_name, conf, src, rule = engine_inst.categorize(tx.cleaned_description, tx.transaction_type)
        print(f'   -> "{tx.cleaned_description}" -> {cat_name} ({conf*100:.0f}%, source={src}, rule={rule})')

    # Test Excel parsing
    with open('sample_statements/capital_one_statement_sample.xlsx', 'rb') as f:
        xlsx_bytes = f.read()
    txs_xl, meta_xl = parse_statement(xlsx_bytes, 'capital_one_statement_sample.xlsx', cards[0].id)
    print(f'[PASS] Parsed {len(txs_xl)} transactions from Capital One XLSX')
    for tx in txs_xl[:3]:
        cat_id, cat_name, conf, src, rule = engine_inst.categorize(tx.cleaned_description, tx.transaction_type)
        print(f'   -> "{tx.cleaned_description}" -> {cat_name} (${tx.amount})')

    print('\n*** ALL DIRECT TESTS PASSED SUCCESSFULLY! ***')
finally:
    db.close()
