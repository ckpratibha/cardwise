import csv
import io
import re
from typing import List, Dict, Any, Tuple, Optional
from datetime import date
from .base import (
    ParsedTransaction,
    parse_flexible_date,
    parse_currency_amount,
    compute_transaction_fingerprint,
    filter_offsetting_contra_pairs,
)

_SUMMARY_ROW_RE = re.compile(
    r"^\s*(?:total|totals|grand\s+total|sub\s*total|opening\s+balance|closing\s+balance|"
    r"balance\s+brought\s+forward|balance\s+carried\s+forward|previous\s+balance|new\s+balance)\s*$",
    re.IGNORECASE,
)


def _clean_header(raw: Any) -> str:
    return re.sub(r"\s+", " ", str(raw or "").lstrip("\ufeff").strip()).lower()


def _parse_amount_with_direction(raw_val: Any) -> Tuple[float, Optional[str]]:
    """
    Parse a numeric or mixed text/numeric cell (e.g. 'AED 200.00', '(150.00)', '1,200.00 CR', '-50.00')
    into (signed_float, explicit_dir_hint: 'credit'|'debit'|None).
    """
    if isinstance(raw_val, (int, float)) and not isinstance(raw_val, bool):
        return float(raw_val), None
    if raw_val is None:
        return 0.0, None
    s = str(raw_val).lstrip("\ufeff").strip()
    if not s or s in ("-", "--", "—", "N/A", "n/a", "NULL", "null", "None"):
        return 0.0, None

    hint: Optional[str] = None
    up = s.upper()
    if re.search(r"(?:\bCR\b|CR$)", up):
        hint = "credit"
        s = re.sub(r"\s*CR\b", "", s, flags=re.IGNORECASE).strip()
    elif re.search(r"(?:\bDR\b|DR$)", up):
        hint = "debit"
        s = re.sub(r"\s*DR\b", "", s, flags=re.IGNORECASE).strip()

    val = parse_currency_amount(s)
    return val, hint


class CSVStatementParser:
    def __init__(self, card_id: int):
        self.card_id = card_id

    def detect_dialect(self, content_str: str) -> csv.Dialect:
        """Detect delimiter and formatting of CSV cleanly (comma, semicolon, tab, pipe)."""
        sample_lines = [ln for ln in content_str.splitlines() if ln.strip()][:20]
        sample = "\n".join(sample_lines)
        sniffer = csv.Sniffer()
        try:
            return sniffer.sniff(sample, delimiters=[",", ";", "\t", "|"])
        except Exception:
            # Simple delimiter frequency fallback on header-like lines
            counts = {d: sum(ln.count(d) for ln in sample_lines[:5]) for d in [",", ";", "\t", "|"]}
            best = max(counts, key=counts.get)
            delim = best if counts[best] > 0 else ","

            class FallbackDialect(csv.excel):
                delimiter = delim

            return FallbackDialect()

    def identify_columns(self, headers: List[str]) -> Dict[str, Optional[int]]:
        """
        Priority-ordered, unambiguous header mapping supporting CardWise exports and
        standard UAE / international bank CSV & Excel files.
        """
        mapping: Dict[str, Optional[int]] = {
            "date": None,
            "value_date": None,
            "posting_date": None,
            "description": None,
            "clean_merchant": None,
            "amount": None,
            "debit": None,
            "credit": None,
            "balance": None,
            "currency": None,
            "type": None,
            "category": None,
            "bank": None,
        }

        normalized = [_clean_header(h) for h in headers]

        def find_exact_or_contains(exact_terms: List[str], contains_terms: List[str], exclude_terms: List[str] = None, exclude_idx: set = None) -> Optional[int]:
            ex_t = exclude_terms or []
            ex_i = exclude_idx or set()
            for term in exact_terms:
                for i, h in enumerate(normalized):
                    if i in ex_i or not h:
                        continue
                    if h == term:
                        return i
            for term in contains_terms:
                for i, h in enumerate(normalized):
                    if i in ex_i or not h:
                        continue
                    if any(ex in h for ex in ex_t):
                        continue
                    if term in h:
                        return i
            return None

        # 1. Dates (prefer Transaction Date / Date over Value Date / Posting Date)
        mapping["date"] = find_exact_or_contains(
            ["transaction date", "date", "trans date", "tx date", "booking date", "posting date", "posted date", "value date"],
            ["transaction date", "trans date", "tx date", "booking date", "posting date", "posted date", "value date", "date"],
            exclude_terms=["due date", "issue date", "statement date", "birth"],
        )
        mapping["value_date"] = find_exact_or_contains(
            ["value date"],
            ["value date"],
        )
        mapping["posting_date"] = find_exact_or_contains(
            ["posting date", "posted date"],
            ["posting date", "posted date"],
        )

        used_date_cols = {c for c in (mapping["date"], mapping["value_date"], mapping["posting_date"]) if c is not None}

        # 2. Description (prefer Original Description / Description over Clean Merchant Name to preserve raw bank text)
        mapping["description"] = find_exact_or_contains(
            [
                "original description",
                "description",
                "transaction description",
                "transaction details",
                "particulars",
                "narration",
                "details",
                "clean merchant name",
                "merchant",
                "merchant name",
            ],
            [
                "original description",
                "transaction description",
                "transaction details",
                "trans description",
                "description",
                "particulars",
                "narration",
                "narrative",
                "clean merchant",
                "merchant",
                "payee",
                "details",
                "memo",
                "vendor",
                "store",
                "remarks",
                "concept",
                "activity",
            ],
            exclude_terms=["date", "category", "type", "bank", "currency", "balance", "card"],
            exclude_idx=used_date_cols,
        )
        mapping["clean_merchant"] = find_exact_or_contains(
            ["clean merchant name", "merchant name", "merchant"],
            ["clean merchant"],
            exclude_idx=used_date_cols,
        )

        # 3. Separate Debit & Credit columns (strictly exclude 'credit card', 'debit card', 'credit limit')
        mapping["debit"] = find_exact_or_contains(
            ["debit", "debits", "debit (aed)", "debit amount", "withdrawal", "withdrawals", "dr", "paid out", "outflow"],
            ["debit", "withdrawal", "paid out", "outflow", "charge", "spent"],
            exclude_terms=["card", "limit", "type", "balance", "category", "date", "merchant", "description"],
        )
        mapping["credit"] = find_exact_or_contains(
            ["credit", "credits", "credit (aed)", "credit amount", "deposit", "deposits", "cr", "paid in", "inflow"],
            ["credit", "deposit", "paid in", "inflow", "received"],
            exclude_terms=["card", "limit", "type", "balance", "category", "date", "merchant", "description", "foreign"],
            exclude_idx={mapping["debit"]} if mapping["debit"] is not None else set(),
        )

        # 4. Single Amount column (never pick Original Foreign Amount when primary amount or debit/credit exists)
        used_dc = {c for c in (mapping["debit"], mapping["credit"]) if c is not None}
        mapping["amount"] = find_exact_or_contains(
            ["amount", "transaction amount", "billing amount", "amount (aed)", "net amount", "value", "total"],
            ["amount", "net", "total", "sum"],
            exclude_terms=["foreign", "balance", "date", "debit", "credit", "count", "number"],
            exclude_idx=used_date_cols | used_dc,
        )

        # 5. Balance / Running Balance
        mapping["balance"] = find_exact_or_contains(
            ["running balance", "balance", "closing balance", "ledger balance", "available balance"],
            ["running balance", "balance"],
            exclude_terms=["transfer"],
            exclude_idx=used_date_cols | used_dc,
        )

        # 6. Currency (prefer Currency over Original Currency)
        mapping["currency"] = find_exact_or_contains(
            ["currency", "billing currency", "account currency", "ccy"],
            ["currency", "ccy"],
            exclude_terms=["original currency", "foreign currency"],
        )

        # 7. Transaction Type
        mapping["type"] = find_exact_or_contains(
            ["transaction type", "trans type", "type", "dr/cr", "cr/dr", "direction"],
            ["transaction type", "trans type", "dr/cr", "cr/dr"],
            exclude_terms=["card type", "account type"],
        )

        # 8. Suggested Category
        mapping["category"] = find_exact_or_contains(
            ["suggested category", "category", "expense category"],
            ["suggested category", "category"],
        )

        # 9. Bank
        mapping["bank"] = find_exact_or_contains(
            ["bank", "bank name", "issuer", "institution"],
            ["bank name"],
        )

        return mapping

    @staticmethod
    def infer_columns_from_rows(
        sample_rows: List[List[Any]],
        current_mapping: Dict[str, Optional[int]],
    ) -> Dict[str, Optional[int]]:
        """
        Content-driven column detection if headers are missing or ambiguous.
        Inspects row values to identify date, amount, and Unicode text/merchant columns
        (supporting both English and Arabic descriptions).
        """
        mapping = dict(current_mapping)
        if not sample_rows:
            return mapping

        max_cols = max((len(r) for r in sample_rows if r), default=0)
        if max_cols == 0:
            return mapping

        date_scores = [0] * max_cols
        amount_scores = [0] * max_cols
        text_lengths = [0] * max_cols

        for row in sample_rows[:35]:
            if not row:
                continue
            for c_idx, cell in enumerate(row):
                if cell is None or c_idx >= max_cols:
                    continue
                if isinstance(cell, date):
                    date_scores[c_idx] += 2
                    continue
                if isinstance(cell, (int, float)) and not isinstance(cell, bool):
                    if cell != 0:
                        amount_scores[c_idx] += 2
                    continue
                cell_str = str(cell).lstrip("\ufeff").strip()
                if not cell_str:
                    continue
                if parse_flexible_date(cell_str) is not None:
                    date_scores[c_idx] += 1
                    continue
                clean_digits = re.sub(r"\D", "", cell_str)
                is_ref_number = len(clean_digits) >= 6 and "." not in cell_str and "," not in cell_str
                val, hint = _parse_amount_with_direction(cell_str)
                if val != 0.0 and re.search(r"\d", cell_str) and not is_ref_number:
                    has_currency_markers = bool(
                        re.search(r"\.\d{2}", cell_str)
                        or hint is not None
                        or any(t in cell_str.upper() for t in ["DR", "CR", "AED", "USD", "$"])
                    )
                    amount_scores[c_idx] += 3 if has_currency_markers else 1
                # Unicode-aware alpha length (handles Arabic + English merchant names!)
                alpha_len = sum(1 for ch in cell_str if ch.isalpha())
                text_lengths[c_idx] += alpha_len

        if mapping.get("date") is None:
            best_date_idx = max(range(max_cols), key=lambda i: date_scores[i])
            if date_scores[best_date_idx] > 0:
                mapping["date"] = best_date_idx

        if (
            mapping.get("amount") is None
            and mapping.get("debit") is None
            and mapping.get("credit") is None
        ):
            excluded_amt = {
                mapping.get("date"),
                mapping.get("value_date"),
                mapping.get("posting_date"),
                mapping.get("balance"),
            }
            candidates_amt = [i for i in range(max_cols) if i not in excluded_amt]
            if candidates_amt:
                best_amt_idx = max(candidates_amt, key=lambda i: amount_scores[i])
                if amount_scores[best_amt_idx] > 0:
                    mapping["amount"] = best_amt_idx

        if mapping.get("description") is None:
            excluded = {
                mapping.get("date"),
                mapping.get("value_date"),
                mapping.get("posting_date"),
                mapping.get("amount"),
                mapping.get("debit"),
                mapping.get("credit"),
                mapping.get("balance"),
                mapping.get("type"),
                mapping.get("currency"),
            }
            candidates = [i for i in range(max_cols) if i not in excluded]
            if candidates:
                best_text_idx = max(candidates, key=lambda i: text_lengths[i])
                if text_lengths[best_text_idx] > 0:
                    mapping["description"] = best_text_idx
            elif max_cols > 1:
                mapping["description"] = 1 if mapping.get("date") != 1 else 0

        return mapping

    def decode_csv_bytes(self, file_bytes: bytes) -> str:
        """Decode CSV bytes safely, ALWAYS trying utf-8-sig first so BOM never corrupts header 0."""
        for encoding in ["utf-8-sig", "utf-8", "utf-16", "cp1252", "latin-1"]:
            try:
                return file_bytes.decode(encoding).lstrip("\ufeff")
            except UnicodeDecodeError:
                continue
        return file_bytes.decode("utf-8", errors="ignore").lstrip("\ufeff")

    def inspect_raw_table(self, file_bytes: bytes) -> Dict[str, Any]:
        """Return detected headers, sample rows, and suggested mapping for preview or manual mapping."""
        content_str = self.decode_csv_bytes(file_bytes)
        lines = [line for line in content_str.splitlines() if line.strip()]
        if not lines:
            return {"headers": [], "rows": [], "header_index": 0, "mapping": {}}

        dialect = self.detect_dialect(content_str)
        parsed_all = list(csv.reader(io.StringIO("\n".join(lines)), dialect=dialect))
        if not parsed_all:
            return {"headers": [], "rows": [], "header_index": 0, "mapping": {}}

        header_index = self._locate_header_row(parsed_all[:20])
        raw_headers = [str(h or "").lstrip("\ufeff").strip() for h in parsed_all[header_index]]
        data_rows = parsed_all[header_index + 1 :]
        col_map = self.identify_columns(raw_headers)
        col_map_inferred = self.infer_columns_from_rows(data_rows, col_map)
        return {
            "headers": raw_headers,
            "rows": data_rows,
            "header_index": header_index,
            "mapping_from_headers": col_map,
            "mapping": col_map_inferred,
        }

    @staticmethod
    def _locate_header_row(preview_rows: List[List[Any]]) -> int:
        """
        Find the best header row within the first 20 rows by scoring recognized
        financial column header names (avoids picking metadata banner lines).
        """
        header_tokens = {
            "date", "transaction date", "trans date", "tx date", "value date", "posting date",
            "description", "original description", "particulars", "narration", "details", "merchant",
            "clean merchant name", "debit", "credit", "amount", "balance", "running balance",
            "currency", "transaction type", "type", "suggested category", "category", "withdrawal", "deposit",
        }
        best_idx = 0
        best_score = -1
        for idx, row in enumerate(preview_rows):
            if not row:
                continue
            cleaned = [_clean_header(c) for c in row if str(c or "").strip()]
            if len(cleaned) < 2:
                continue
            score = 0
            for cell in cleaned:
                if cell in header_tokens:
                    score += 3
                elif any(tok in cell for tok in ("date", "description", "debit", "credit", "amount", "balance", "merchant", "particulars", "narration")):
                    score += 1
            if score > best_score:
                best_score = score
                best_idx = idx
        return best_idx if best_score >= 2 else 0

    def parse(
        self,
        file_bytes: bytes,
        column_overrides: Optional[Dict[str, Optional[int]]] = None,
    ) -> Tuple[List[ParsedTransaction], Dict[str, Any]]:
        """
        Parse CSV content and return list of ParsedTransaction and column detection metadata.
        Supports UTF-8 with BOM, alternate delimiters, separate debit/credit, parenthesised negatives,
        running balances, Arabic & English descriptions, and optional explicit column overrides.
        """
        inspected = self.inspect_raw_table(file_bytes)
        detected_headers: List[str] = inspected["headers"]
        all_rows: List[List[Any]] = inspected["rows"]
        header_index: int = inspected["header_index"]
        if not detected_headers:
            return [], {}

        col_map = dict(inspected["mapping"])
        if column_overrides:
            for k, v in column_overrides.items():
                if k in col_map:
                    col_map[k] = v

        date_col = col_map.get("date")
        val_date_col = col_map.get("value_date")
        post_date_col = col_map.get("posting_date")
        desc_col = col_map.get("description")
        clean_merch_col = col_map.get("clean_merchant")
        amt_col = col_map.get("amount")
        debit_col = col_map.get("debit")
        credit_col = col_map.get("credit")
        balance_col = col_map.get("balance")
        currency_col = col_map.get("currency")
        type_col = col_map.get("type")
        cat_col = col_map.get("category")
        bank_col = col_map.get("bank")

        results: List[ParsedTransaction] = []

        for row in all_rows:
            if not row or all(not str(c or "").strip() for c in row):
                continue

            raw_date = str(row[date_col]).lstrip("\ufeff").strip() if (date_col is not None and date_col < len(row)) else ""
            parsed_date = parse_flexible_date(raw_date)
            if not parsed_date:
                continue

            raw_desc = str(row[desc_col]).lstrip("\ufeff").strip() if (desc_col is not None and desc_col < len(row)) else ""
            if not raw_desc or raw_desc.lower() in ["none", "null", ""]:
                # Try clean_merchant column first if present
                if clean_merch_col is not None and clean_merch_col < len(row) and str(row[clean_merch_col]).strip():
                    raw_desc = str(row[clean_merch_col]).strip()
                else:
                    excluded_cols = {date_col, val_date_col, post_date_col, amt_col, debit_col, credit_col, balance_col}
                    candidates = [
                        str(c).strip()
                        for i, c in enumerate(row)
                        if i not in excluded_cols and str(c).strip()
                    ]
                    if candidates:
                        candidates.sort(key=lambda s: sum(1 for ch in s if ch.isalpha()), reverse=True)
                        raw_desc = candidates[0]

            clean_desc = re.sub(r"\s+", " ", raw_desc).strip()
            if _SUMMARY_ROW_RE.match(clean_desc):
                continue

            raw_type_str = str(row[type_col]).strip() if (type_col is not None and type_col < len(row)) else ""
            raw_type_low = raw_type_str.lower()

            amount = 0.0
            tx_type = "debit"

            if debit_col is not None or credit_col is not None:
                raw_debit = row[debit_col] if (debit_col is not None and debit_col < len(row)) else ""
                raw_credit = row[credit_col] if (credit_col is not None and credit_col < len(row)) else ""
                debit_val, _ = _parse_amount_with_direction(raw_debit)
                credit_val, _ = _parse_amount_with_direction(raw_credit)

                if abs(credit_val) > 0 and abs(debit_val) == 0:
                    amount = abs(credit_val)
                    tx_type = "credit"
                elif abs(debit_val) > 0 and abs(credit_val) == 0:
                    amount = abs(debit_val)
                    tx_type = "debit"
                elif abs(credit_val) > 0 and abs(debit_val) > 0:
                    # Prefer explicit type column if both columns populated
                    if any(w in raw_type_low for w in ("credit", "cr", "refund", "payment", "deposit")):
                        amount = abs(credit_val)
                        tx_type = "credit"
                    else:
                        amount = abs(debit_val)
                        tx_type = "debit"
                elif amt_col is not None and amt_col < len(row):
                    val, hint = _parse_amount_with_direction(row[amt_col])
                    amount = abs(val)
                    tx_type = "credit" if (hint == "credit" or val < 0 and "credit" in raw_type_low) else "debit"
            elif amt_col is not None and amt_col < len(row):
                val, hint = _parse_amount_with_direction(row[amt_col])
                desc_upper = clean_desc.upper()
                amount = abs(val)

                if hint == "credit" or any(w in raw_type_low for w in ("payment", "credit", "refund", "cashback", "reversal", "cr")):
                    tx_type = "credit"
                elif hint == "debit" or any(w in raw_type_low for w in ("debit", "purchase", "fee", "interest", "dr", "instalment", "installment")):
                    tx_type = "debit"
                elif any(p in desc_upper for p in ["AUTOMATIC PAYMENT", "AUTOPAY", "PAYMENT - THANK YOU", "ONLINE PAYMENT", "PAYMENT RECEIVED", "SALARY", "WPS SALARY"]):
                    tx_type = "credit"
                elif val < 0:
                    tx_type = "credit" if any(p in desc_upper for p in ["PAYMENT", "CR", "REFUND", "RETURN", "CASHBACK"]) else "debit"
                else:
                    tx_type = "debit"

            if amount == 0.0:
                continue

            orig_row: Dict[str, Any] = {
                detected_headers[i]: row[i] for i in range(min(len(detected_headers), len(row)))
            }
            if balance_col is not None and balance_col < len(row):
                bal_raw = str(row[balance_col]).strip()
                if bal_raw and bal_raw not in ("-", "--", "—"):
                    bal_val, _ = _parse_amount_with_direction(bal_raw)
                    orig_row["__cw_balance"] = round(bal_val, 2)
            if currency_col is not None and currency_col < len(row) and str(row[currency_col]).strip():
                orig_row["__cw_currency"] = str(row[currency_col]).strip().upper()[:6]
            if raw_type_str:
                orig_row["__cw_tx_type"] = raw_type_str
            if cat_col is not None and cat_col < len(row) and str(row[cat_col]).strip():
                orig_row["__cw_category"] = str(row[cat_col]).strip()
            if clean_merch_col is not None and clean_merch_col < len(row) and str(row[clean_merch_col]).strip():
                orig_row["__cw_clean_merchant"] = str(row[clean_merch_col]).strip()
            if bank_col is not None and bank_col < len(row) and str(row[bank_col]).strip():
                orig_row["__cw_bank"] = str(row[bank_col]).strip()
            if val_date_col is not None and val_date_col < len(row):
                vd = parse_flexible_date(str(row[val_date_col]).strip())
                if vd:
                    orig_row["__cw_value_date"] = vd.isoformat()
            if post_date_col is not None and post_date_col < len(row):
                pd = parse_flexible_date(str(row[post_date_col]).strip())
                if pd:
                    orig_row["__cw_posting_date"] = pd.isoformat()

            fingerprint = compute_transaction_fingerprint(self.card_id, parsed_date, amount, clean_desc)
            results.append(
                ParsedTransaction(
                    raw_date=raw_date,
                    parsed_date=parsed_date,
                    raw_description=raw_desc,
                    cleaned_description=clean_desc,
                    amount=round(amount, 2),
                    transaction_type=tx_type,
                    hash_fingerprint=fingerprint,
                    original_row=orig_row,
                )
            )

        results, offsetting_pairs_excluded = filter_offsetting_contra_pairs(results)

        meta = {
            "format": "csv",
            "header_index": header_index,
            "headers": detected_headers,
            "column_mapping": col_map,
            "total_rows_parsed": len(results),
            "offsetting_pairs_excluded": offsetting_pairs_excluded,
        }

        return results, meta
