"""
Verified UAE Credit Card Reward Rules Seed Catalog.

IMPORTANT:
  - Every activated product here is sourced from published UAE issuer terms
    verified on 2026-12-16 with its official bank URL.
  - Zero cashback percentages or issuer terms are invented.
  - Seed is strictly idempotent by `slug` so admin edits via the UI are never overwritten.
"""

import json
from datetime import date, datetime
from sqlalchemy.orm import Session
from ..models import UAERewardProduct, UAERewardCategoryRule

VERIFIED_DATE = date(2026, 12, 16)

VERIFIED_UAE_REWARD_PRODUCTS = [
    {
        "slug": "adcb-365-cashback",
        "bank": "ADCB",
        "product_name": "ADCB 365 Cashback Credit Card",
        "reward_type": "cashback",
        "base_domestic_rate_pct": 1.0,
        "base_international_rate_pct": 1.0,
        "below_min_spend_rate_pct": 0.0,
        "min_monthly_spend_aed": 5000.0,
        "monthly_cashback_cap_aed": 1000.0,
        "annual_fee_aed": 383.25,
        "annual_fee_waiver_note": "Free for Year 1; AED 383.25 (incl. VAT) from Year 2 onwards.",
        "merchant_exclusions": [
            "Cash Advance",
            "Balance Transfer",
            "Quick Cash",
            "Installment / EMI",
            "Government & Tax (reduced/excluded)",
        ],
        "domestic_conditions": "Minimum AED 5,000 retail spend per calendar month required to unlock cashback. Select categories earn 0.5%.",
        "international_conditions": "Non-EU international retail earns 1%; EU spends earn 0.5%.",
        "official_source_url": "https://www.adcb.com/en/personal/cards/credit-cards/365-cashback-card",
        "last_verified_date": VERIFIED_DATE,
        "verification_status": "verified",
        "is_active": True,
        "notes": "Up to AED 1,000 total cashback per calendar month when AED 5,000 minimum retail spend is met.",
        "category_rules": [
            {
                "category_name": "Food & Dining",
                "rate_pct": 6.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["5812", "5813", "5814"],
                "mcc_notes": "Restaurants, cafes, and online food delivery platforms classified under dining MCCs.",
            },
            {
                "category_name": "Fuel",
                "rate_pct": 5.0,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["5541", "5542", "4784"],
                "mcc_notes": "Fuel stations and Salik toll recharges.",
                "merchant_keywords": ["SALIK", "ENOC", "ADNOC", "EPPCO", "EMARAT"],
            },
            {
                "category_name": "Subscriptions & Tech",
                "rate_pct": 5.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["4899", "5734", "5815", "5818"],
                "mcc_notes": "Eligible home digital entertainment (Netflix, Prime, Disney+) and AI subscriptions (ChatGPT, Gemini, Copilot).",
                "merchant_keywords": ["NETFLIX", "PRIME", "DISNEY", "CHATGPT", "OPENAI", "GEMINI", "COPILOT"],
            },
            {
                "category_name": "Groceries",
                "rate_pct": 3.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["5411", "5422", "5499"],
                "mcc_notes": "Supermarkets and grocery stores.",
            },
            {
                "category_name": "Bills & Utilities",
                "rate_pct": 0.5,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["4900", "4814"],
                "mcc_notes": "Select utility & telecom categories earn reduced 0.5% rate.",
            },
        ],
    },
    {
        "slug": "hsbc-live-plus-uae",
        "bank": "HSBC UAE",
        "product_name": "HSBC Live+ Credit Card",
        "reward_type": "cashback",
        "base_domestic_rate_pct": 0.5,
        "base_international_rate_pct": 0.5,
        "below_min_spend_rate_pct": 0.5,
        "min_monthly_spend_aed": 3000.0,
        "monthly_cashback_cap_aed": None,
        "annual_fee_aed": 313.95,
        "annual_fee_waiver_note": "Free for Year 1; AED 313.95 (incl. VAT) from Year 2 onwards, waived with AED 12,000 annual spend.",
        "merchant_exclusions": [
            "Cash Advance",
            "Balance Transfer",
            "Government Services",
            "Real Estate / Rent",
            "Quasi-Cash / Exchange Houses",
        ],
        "domestic_conditions": "Spend AED 3,000+ per statement cycle to unlock accelerated rates (Dining 6%, Fuel 5%, Groceries 2%, Entertainment 2%). Below AED 3,000 earns 0.5% flat.",
        "international_conditions": "Eligible dining, groceries, and entertainment categories also apply internationally subject to MCC classification and monthly caps.",
        "official_source_url": "https://www.hsbc.ae/credit-cards/products/live-plus/",
        "last_verified_date": VERIFIED_DATE,
        "verification_status": "verified",
        "is_active": True,
        "notes": "Each accelerated category is individually capped at AED 200 per statement cycle.",
        "category_rules": [
            {
                "category_name": "Food & Dining",
                "rate_pct": 6.0,
                "monthly_cap_aed": 200.0,
                "spend_scope": "both",
                "mcc_codes": ["5812", "5813", "5814"],
                "mcc_notes": "Dining & restaurants; capped at AED 200/statement cycle.",
            },
            {
                "category_name": "Fuel",
                "rate_pct": 5.0,
                "monthly_cap_aed": 200.0,
                "spend_scope": "both",
                "mcc_codes": ["5541", "5542"],
                "mcc_notes": "Service stations & automated fuel dispensers; capped at AED 200/statement cycle.",
            },
            {
                "category_name": "Groceries",
                "rate_pct": 2.0,
                "monthly_cap_aed": 200.0,
                "spend_scope": "both",
                "mcc_codes": ["5411"],
                "mcc_notes": "Supermarkets & grocery stores; capped at AED 200/statement cycle.",
            },
            {
                "category_name": "Entertainment & Leisure",
                "rate_pct": 2.0,
                "monthly_cap_aed": 200.0,
                "spend_scope": "both",
                "mcc_codes": ["7832", "7922", "7996", "7999"],
                "mcc_notes": "Cinemas, theme parks & entertainment venues; capped at AED 200/statement cycle.",
            },
        ],
    },
    {
        "slug": "mashreq-cashback-uae",
        "bank": "Mashreq",
        "product_name": "Mashreq Cashback Credit Card",
        "reward_type": "cashback",
        "base_domestic_rate_pct": 0.5,
        "base_international_rate_pct": 4.0,
        "below_min_spend_rate_pct": 0.5,
        "min_monthly_spend_aed": 0.0,
        "monthly_cashback_cap_aed": None,
        "annual_fee_aed": 0.0,
        "annual_fee_waiver_note": "Free for life (AED 0 annual fee).",
        "merchant_exclusions": [
            "Cash Advance",
            "Balance Transfer",
            "Easy Cash",
        ],
        "domestic_conditions": "No minimum monthly spend required for ongoing cashback. Earning capped up to assigned credit limit per billing cycle. Utilities, telecom, government, and education earn 0.15%.",
        "international_conditions": "4% cashback on non-AED international retail spends and flights/hotels; 7% on international dining.",
        "official_source_url": "https://www.mashreq.com/en/uae/neo/cards/credit-cards/24x7-cashback/",
        "last_verified_date": VERIFIED_DATE,
        "verification_status": "verified",
        "is_active": True,
        "notes": "Minimum AED 100 balance required for redemption; cashback valid for 36 months.",
        "category_rules": [
            {
                "category_name": "Food & Dining",
                "rate_pct": 7.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["5812", "5813", "5814"],
                "mcc_notes": "Local and international dining including food delivery.",
            },
            {
                "category_name": "Subscriptions & Tech",
                "rate_pct": 7.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["4899", "5815", "5818"],
                "mcc_notes": "Eligible streaming subscriptions (Netflix, Disney+, etc.).",
                "merchant_keywords": ["NETFLIX", "DISNEY", "SPOTIFY", "OSN", "SHAHID"],
            },
            {
                "category_name": "Travel & Lodging",
                "rate_pct": 4.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["3000-3350", "4511", "7011"],
                "mcc_notes": "Airlines, hotels, and non-AED international travel spends.",
            },
            {
                "category_name": "Groceries",
                "rate_pct": 2.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["5411"],
                "mcc_notes": "Supermarkets & grocery stores.",
            },
            {
                "category_name": "Fuel",
                "rate_pct": 2.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["5541", "5542"],
                "mcc_notes": "Fuel stations.",
            },
            {
                "category_name": "Bills & Utilities",
                "rate_pct": 0.15,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["4900", "4814", "9399"],
                "mcc_notes": "Utilities, telecom & government payments earn reduced 0.15% rate.",
            },
            {
                "category_name": "School Fees",
                "rate_pct": 0.15,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["8211", "8220", "8299"],
                "mcc_notes": "Education payments earn reduced 0.15% rate.",
            },
        ],
    },
    {
        "slug": "emirates-islamic-rta",
        "bank": "Emirates Islamic",
        "product_name": "Emirates Islamic RTA Credit Card",
        "reward_type": "cashback",
        "base_domestic_rate_pct": 1.25,
        "base_international_rate_pct": 2.25,
        "below_min_spend_rate_pct": 0.0,
        "min_monthly_spend_aed": 1000.0,
        "monthly_cashback_cap_aed": None,
        "annual_fee_aed": 0.0,
        "annual_fee_waiver_note": "Free for life (AED 0 annual membership fee).",
        "merchant_exclusions": [
            "Cash Advance",
            "Balance Transfer",
            "Quasi-Cash",
        ],
        "domestic_conditions": "Minimum AED 1,000 retail spend per statement cycle (increasing to AED 2,000 effective 10 Jan 2027 per issuer notice). RTA & Fuel each capped at AED 75/month.",
        "international_conditions": "Up to 2.25% on non-EEA international spends; EEA & UK spends earn 0.56%.",
        "official_source_url": "https://www.emiratesislamic.ae/en/cards/credit-cards/rta-credit-card",
        "last_verified_date": VERIFIED_DATE,
        "verification_status": "verified",
        "is_active": True,
        "notes": "Minimum 300 Cashback Points required for redemption. Issuer notice increases min spend to AED 2,000 from 10 Jan 2027.",
        "category_rules": [
            {
                "category_name": "Fuel",
                "rate_pct": 10.0,
                "monthly_cap_aed": 75.0,
                "spend_scope": "domestic",
                "mcc_codes": ["5541", "5542"],
                "mcc_notes": "Fuel stations; capped at AED 75/month.",
            },
            {
                "category_name": "Transportation & Gas",
                "rate_pct": 10.0,
                "monthly_cap_aed": 75.0,
                "spend_scope": "domestic",
                "mcc_codes": ["4111", "4121", "4784"],
                "mcc_notes": "RTA transport, Nol & Salik payments; capped at AED 75/month.",
                "merchant_keywords": ["RTA", "NOL", "SALIK", "DUBAI TAXI"],
            },
            {
                "category_name": "Groceries",
                "rate_pct": 1.0,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["5411"],
                "mcc_notes": "Groceries & supermarkets earn 1%.",
            },
            {
                "category_name": "School Fees",
                "rate_pct": 0.13,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["8211", "8220"],
                "mcc_notes": "Education, telecom & real estate earn 0.13%.",
            },
        ],
    },
    {
        "slug": "emirates-nbd-duo",
        "bank": "Emirates NBD",
        "product_name": "Emirates NBD Duo Credit Card",
        "reward_type": "points",
        "base_domestic_rate_pct": 0.5,
        "base_international_rate_pct": 0.5,
        "below_min_spend_rate_pct": 1.5,
        "min_monthly_spend_aed": 5000.0,
        "monthly_cashback_cap_aed": 500.0,
        "annual_fee_aed": 0.0,
        "annual_fee_waiver_note": "Free for life (available for Abu Dhabi residents).",
        "merchant_exclusions": [
            "Cash Advance",
            "Balance Transfer",
            "Loan on Card",
            "Government Payments",
        ],
        "domestic_conditions": "Spend AED 5,000+ per statement cycle to earn 5% Plus Points on Groceries, Utilities, Fuel, Education, and Electronics (capped at 500 Plus Points/cycle). Below AED 5,000 earns 1.5% on key categories and 0.5% on others.",
        "international_conditions": "Non-bonus international retail earns 0.5% Plus Points.",
        "official_source_url": "https://www.emiratesnbd.com/en/cards/credit-cards/duo-credit-cards",
        "last_verified_date": VERIFIED_DATE,
        "verification_status": "verified",
        "is_active": True,
        "notes": "Rewards are issued as Plus Points (valued at 1 Plus Point = AED 1 at select partners/redemptions; cashback redemption value may vary by channel).",
        "category_rules": [
            {
                "category_name": "Groceries",
                "rate_pct": 5.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["5411"],
                "mcc_notes": "Supermarkets & groceries (part of 500 Plus Points combined monthly cap).",
            },
            {
                "category_name": "Bills & Utilities",
                "rate_pct": 5.0,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["4900", "4814"],
                "mcc_notes": "Utility & telecom bills (DEWA, ADDC, Etisalat, du).",
            },
            {
                "category_name": "Fuel",
                "rate_pct": 5.0,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["5541", "5542"],
                "mcc_notes": "Fuel stations.",
            },
            {
                "category_name": "School Fees",
                "rate_pct": 5.0,
                "monthly_cap_aed": None,
                "spend_scope": "domestic",
                "mcc_codes": ["8211", "8220", "8299"],
                "mcc_notes": "Education & school tuition payments.",
            },
            {
                "category_name": "Shopping & Retail",
                "rate_pct": 5.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["5732"],
                "mcc_notes": "5% applies specifically to Electronics MCCs (5732); general non-electronics shopping earns 0.5%.",
            },
        ],
    },
    {
        "slug": "fab-cashback-uae",
        "bank": "FAB",
        "product_name": "FAB Cashback Credit Card",
        "reward_type": "cashback",
        "base_domestic_rate_pct": 1.0,
        "base_international_rate_pct": 3.0,
        "below_min_spend_rate_pct": 0.0,
        "min_monthly_spend_aed": 3000.0,
        "monthly_cashback_cap_aed": 1000.0,
        "annual_fee_aed": 315.0,
        "annual_fee_waiver_note": "AED 300 + 5% VAT (AED 315) per year.",
        "merchant_exclusions": [
            "Cash Advance",
            "Balance Transfer",
            "Government Services",
            "Real Estate / Rent",
        ],
        "domestic_conditions": "Requires AED 3,000 minimum retail spend in the prior calendar month to qualify. 5% categories (Groceries, Dining, Fashion) each capped at AED 150/month; total monthly cap AED 1,000.",
        "international_conditions": "3% cashback on non-AED international retail spends.",
        "official_source_url": "https://www.bankfab.com/en-ae/personal/credit-cards/cashback-credit-card",
        "last_verified_date": VERIFIED_DATE,
        "verification_status": "verified",
        "is_active": True,
        "notes": "5% fashion cashback applies specifically to apparel/fashion MCCs, not all general shopping.",
        "category_rules": [
            {
                "category_name": "Groceries",
                "rate_pct": 5.0,
                "monthly_cap_aed": 150.0,
                "spend_scope": "both",
                "mcc_codes": ["5411"],
                "mcc_notes": "Supermarkets & groceries; capped at AED 150/month.",
            },
            {
                "category_name": "Food & Dining",
                "rate_pct": 5.0,
                "monthly_cap_aed": 150.0,
                "spend_scope": "both",
                "mcc_codes": ["5812", "5814"],
                "mcc_notes": "Dining & restaurants; capped at AED 150/month.",
            },
            {
                "category_name": "Shopping & Retail",
                "rate_pct": 5.0,
                "monthly_cap_aed": 150.0,
                "spend_scope": "both",
                "mcc_codes": ["5611", "5621", "5651", "5691"],
                "mcc_notes": "Fashion & apparel MCCs only (capped at AED 150/month); general non-fashion retail earns 1%.",
            },
        ],
    },
    {
        "slug": "sc-simply-cash-uae",
        "bank": "Standard Chartered",
        "product_name": "Simply Cash Credit Card",
        "reward_type": "cashback",
        "base_domestic_rate_pct": 1.0,
        "base_international_rate_pct": 2.0,
        "below_min_spend_rate_pct": 1.0,
        "min_monthly_spend_aed": 0.0,
        "monthly_cashback_cap_aed": None,
        "annual_fee_aed": 525.0,
        "annual_fee_waiver_note": "Free Year 1; AED 525 waived in subsequent years if annual retail spend exceeds AED 9,000.",
        "merchant_exclusions": [
            "Cash Advance",
            "Balance Transfer",
            "Government & Tax",
        ],
        "domestic_conditions": "No minimum monthly spend and no maximum monthly cashback cap (up to credit limit). Flat 1% on domestic AED retail.",
        "international_conditions": "Flat 2% on international non-AED spends and direct airline bookings.",
        "official_source_url": "https://www.sc.com/ae/credit-cards/simply-cash/",
        "last_verified_date": VERIFIED_DATE,
        "verification_status": "verified",
        "is_active": True,
        "notes": "Simple flat-rate uncapped cashback ideal for high-spend categories without category caps.",
        "category_rules": [
            {
                "category_name": "Travel & Lodging",
                "rate_pct": 2.0,
                "monthly_cap_aed": None,
                "spend_scope": "both",
                "mcc_codes": ["3000-3350", "4511"],
                "mcc_notes": "Direct airline bookings earn 2%; domestic hotels earn 1% unless billed internationally.",
            },
        ],
    },
]


# Known broken/superseded seed URLs -> verified live replacement URLs.
# Only replaces exact matches so manual admin URL updates are never overwritten.
SUPERSEDED_SOURCE_URLS = {
    "https://www.adcb.com/en/personal/cards/credit-cards/365-cashback-credit-card": "https://www.adcb.com/en/personal/cards/credit-cards/365-cashback-card",
    "https://www.mashreq.com/en/uae/neo/cards/cashback-credit-card/": "https://www.mashreq.com/en/uae/neo/cards/credit-cards/24x7-cashback/",
    "https://www.emiratesislamic.ae/en/personal-banking/cards/credit-cards/rta-credit-card": "https://www.emiratesislamic.ae/en/cards/credit-cards/rta-credit-card",
    "https://www.emiratesnbd.com/en/cards/credit-cards/duo-credit-card": "https://www.emiratesnbd.com/en/cards/credit-cards/duo-credit-cards",
    "https://www.sc.com/ae/credit-cards/simply-cash-credit-card/": "https://www.sc.com/ae/credit-cards/simply-cash/",
}


def seed_verified_uae_reward_products(db: Session) -> int:
    """Idempotently seed verified UAE reward products if missing by slug,
    and safely migrate any known superseded/broken seed URLs."""
    existing_products = {
        p.slug: p for p in db.query(UAERewardProduct).all()
    }
    added = 0
    migrated = 0
    for item in VERIFIED_UAE_REWARD_PRODUCTS:
        existing = existing_products.get(item["slug"])
        if existing is not None:
            replacement_url = SUPERSEDED_SOURCE_URLS.get(existing.official_source_url or "")
            if replacement_url:
                existing.official_source_url = replacement_url
                existing.updated_at = datetime.utcnow()
                migrated += 1
            continue
        product = UAERewardProduct(
            slug=item["slug"],
            bank=item["bank"],
            product_name=item["product_name"],
            reward_type=item["reward_type"],
            base_domestic_rate_pct=item["base_domestic_rate_pct"],
            base_international_rate_pct=item["base_international_rate_pct"],
            below_min_spend_rate_pct=item["below_min_spend_rate_pct"],
            min_monthly_spend_aed=item["min_monthly_spend_aed"],
            monthly_cashback_cap_aed=item["monthly_cashback_cap_aed"],
            annual_fee_aed=item["annual_fee_aed"],
            annual_fee_waiver_note=item["annual_fee_waiver_note"],
            merchant_exclusions_json=json.dumps(item.get("merchant_exclusions", [])),
            domestic_conditions=item.get("domestic_conditions"),
            international_conditions=item.get("international_conditions"),
            promo_valid_from=item.get("promo_valid_from"),
            promo_valid_until=item.get("promo_valid_until"),
            official_source_url=item["official_source_url"],
            last_verified_date=item["last_verified_date"],
            verification_status=item["verification_status"],
            is_active=item["is_active"],
            is_referral_partner=False,
            referral_url=None,
            referral_disclosure=None,
            notes=item.get("notes"),
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.add(product)
        db.flush()

        for rule in item.get("category_rules", []):
            db.add(
                UAERewardCategoryRule(
                    product_id=product.id,
                    category_name=rule["category_name"],
                    rate_pct=rule["rate_pct"],
                    monthly_cap_aed=rule.get("monthly_cap_aed"),
                    spend_scope=rule.get("spend_scope", "both"),
                    mcc_codes_json=json.dumps(rule.get("mcc_codes", [])),
                    mcc_notes=rule.get("mcc_notes"),
                    merchant_keywords_json=json.dumps(rule.get("merchant_keywords", [])),
                    promo_valid_from=rule.get("promo_valid_from"),
                    promo_valid_until=rule.get("promo_valid_until"),
                )
            )
        added += 1

    if added or migrated:
        db.commit()
    return added
