import csv
import io
import re
from typing import List, Dict, Any, Tuple, Optional
from datetime import date
from .base import ParsedTransaction, parse_flexible_date, parse_currency_amount, compute_transaction_fingerprint, filter_offsetting_contra_pairs

class CSVStatementParser:
    def __init__(self, card_id: int):
        self.card_id = card_id

    def detect_dialect(self, content_str: str) -> csv.Dialect:
        """Detect delimiter and formatting of CSV."""
        sample = "\n".join(content_str.splitlines()[:15])
        sniffer = csv.Sniffer()
        try:
            return sniffer.sniff(sample, delimiters=[',', ';', '\t', '|'])
        except Exception:
            class DefaultDialect(csv.excel):
                delimiter = ','
            return DefaultDialect()

    def identify_columns(self, headers: List[str]) -> Dict[str, Optional[int]]:
        """
        Smart header mapping for Date, Description, Amount, Debit, Credit, Type.
        """
        mapping: Dict[str, Optional[int]] = {
            "date": None,
            "description": None,
            "amount": None,
            "debit": None,
            "credit": None,
            "type": None,
        }

        normalized = [h.strip().lower() for h in headers]

        # 1. Date column
        for i, h in enumerate(normalized):
            if any(term in h for term in ["transaction date", "trans date", "tx date", "posting date", "posted date", "date", "booking date", "value date"]):
                mapping["date"] = i
                break

        # 2. Description column
        desc_terms = [
            "transaction details", "transaction description", "trans description",
            "description", "merchant", "particulars", "narration", "details",
            "payee", "memo", "vendor", "store", "activity", "item", "concept",
            "remarks", "narrative"
        ]
        for i, h in enumerate(normalized):
            if i == mapping["date"]:
                continue
            if any(term in h for term in desc_terms):
                mapping["description"] = i
                break

        # 3. Debit & Credit separate columns
        for i, h in enumerate(normalized):
            if any(t in h for t in ["debit", "charge", "withdrawal", "spent"]):
                mapping["debit"] = i
            elif any(t in h for t in ["credit", "payment", "deposit", "received"]):
                mapping["credit"] = i

        # 4. Single Amount column
        for i, h in enumerate(normalized):
            if any(term in h for term in ["amount", "total", "net", "sum"]):
                # Make sure it's not "foreign amount" if another amount exists
                if mapping["amount"] is None or "amount" == h:
                    mapping["amount"] = i

        # 5. Type column
        for i, h in enumerate(normalized):
            if h in ["type", "trans type", "transaction type"]:
                mapping["type"] = i
                break

        return mapping

    @staticmethod
    def infer_columns_from_rows(sample_rows: List[List[Any]], current_mapping: Dict[str, Optional[int]]) -> Dict[str, Optional[int]]:
        """
        Content-driven column detection if headers are missing or ambiguous.
        Inspects row values to identify date, amount, and text/merchant columns.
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

        for row in sample_rows[:30]:
            if not row:
                continue
            for c_idx, cell in enumerate(row):
                if cell is None or c_idx >= max_cols:
                    continue
                cell_str = str(cell).strip()
                if not cell_str:
                    continue
                # Date check
                if parse_flexible_date(cell_str) is not None:
                    date_scores[c_idx] += 1
                # Amount check
                # Note: Reference/Card numbers with >= 6 digits without decimal/currency are NOT transaction amounts!
                clean_digits = re.sub(r'\D', '', cell_str)
                is_ref_number = len(clean_digits) >= 6 and '.' not in cell_str and ',' not in cell_str
                val = parse_currency_amount(cell_str)
                if val != 0.0 and re.search(r'\d', cell_str) and not is_ref_number:
                    # Give extra score if it has a decimal point or currency / Dr / Cr indicator
                    has_currency_markers = bool(re.search(r'\.\d{2}', cell_str) or any(t in cell_str.upper() for t in ['DR', 'CR', 'AED', 'USD', '$']))
                    amount_scores[c_idx] += (3 if has_currency_markers else 1)
                # Text content check (alphabetic word length)
                alpha_len = len(re.sub(r'[^a-zA-Z]', '', cell_str))
                text_lengths[c_idx] += alpha_len

        # If date not identified
        if mapping["date"] is None:
            best_date_idx = max(range(max_cols), key=lambda i: date_scores[i])
            if date_scores[best_date_idx] > 0:
                mapping["date"] = best_date_idx

        # If amount not identified and debit/credit not both present
        if mapping["amount"] is None and (mapping["debit"] is None or mapping["credit"] is None):
            best_amt_idx = max(
                range(max_cols),
                key=lambda i: amount_scores[i] if i != mapping["date"] else -1
            )
            if amount_scores[best_amt_idx] > 0:
                mapping["amount"] = best_amt_idx

        # If description not identified
        if mapping["description"] is None:
            excluded = {mapping["date"], mapping["amount"], mapping["debit"], mapping["credit"], mapping["type"]}
            candidates = [i for i in range(max_cols) if i not in excluded]
            if candidates:
                best_text_idx = max(candidates, key=lambda i: text_lengths[i])
                if text_lengths[best_text_idx] > 0:
                    mapping["description"] = best_text_idx
            elif max_cols > 1:
                mapping["description"] = 1 if mapping["date"] != 1 else 0

        return mapping

    def parse(self, file_bytes: bytes) -> Tuple[List[ParsedTransaction], Dict[str, Any]]:
        """
        Parse CSV content and return list of ParsedTransaction and column detection metadata.
        """
        # Decode bytes with fallback encodings
        for encoding in ["utf-8", "utf-8-sig", "latin-1", "cp1252"]:
            try:
                content_str = file_bytes.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            content_str = file_bytes.decode("utf-8", errors="ignore")

        lines = [line for line in content_str.splitlines() if line.strip()]
        if not lines:
            return [], {}

        # Look for header line within first 10 lines
        header_index = 0
        detected_headers = []
        for idx, line in enumerate(lines[:10]):
            lower = line.lower()
            if any(k in lower for k in ["date", "description", "amount", "debit", "credit", "merchant"]):
                header_index = idx
                break

        csv_reader = csv.reader(io.StringIO("\n".join(lines[header_index:])))
        try:
            detected_headers = next(csv_reader)
        except StopIteration:
            return [], {}

        col_map = self.identify_columns(detected_headers)
        date_col = col_map["date"]
        desc_col = col_map["description"]
        amt_col = col_map["amount"]
        debit_col = col_map["debit"]
        credit_col = col_map["credit"]
        type_col = col_map["type"]

        all_rows = list(csv_reader)
        col_map = self.infer_columns_from_rows(all_rows, col_map)
        date_col = col_map["date"]
        desc_col = col_map["description"]
        amt_col = col_map["amount"]
        debit_col = col_map["debit"]
        credit_col = col_map["credit"]
        type_col = col_map["type"]

        results: List[ParsedTransaction] = []

        for row in all_rows:
            if not row:
                continue
            
            # Skip rows where max mapped column is out of range
            required_cols = [c for c in [date_col, desc_col] if c is not None]
            if required_cols and len(row) <= max(required_cols):
                continue

            raw_date = row[date_col].strip() if date_col is not None and date_col < len(row) else ""
            parsed_date = parse_flexible_date(raw_date)
            if not parsed_date:
                continue

            raw_desc = row[desc_col].strip() if desc_col is not None and desc_col < len(row) else ""
            if not raw_desc or raw_desc.lower() in ["none", "null", ""]:
                candidates = [
                    str(c).strip() for i, c in enumerate(row)
                    if i != date_col and i != amt_col and i != debit_col and i != credit_col and str(c).strip()
                ]
                if candidates:
                    candidates.sort(key=lambda s: len(re.sub(r'[^a-zA-Z]', '', s)), reverse=True)
                    raw_desc = candidates[0]

            clean_desc = re.sub(r'\s+', ' ', raw_desc).strip()

            # Determine Amount and Transaction Type
            amount = 0.0
            tx_type = "debit"

            if debit_col is not None and credit_col is not None:
                raw_debit = row[debit_col].strip() if debit_col < len(row) else ""
                raw_credit = row[credit_col].strip() if credit_col < len(row) else ""
                debit_val = parse_currency_amount(raw_debit)
                credit_val = parse_currency_amount(raw_credit)

                if credit_val > 0:
                    amount = credit_val
                    tx_type = "credit"
                else:
                    amount = abs(debit_val)
                    tx_type = "debit"
            elif amt_col is not None and amt_col < len(row):
                raw_amt = row[amt_col].strip()
                val = parse_currency_amount(raw_amt)

                # Check if bank uses negative for payments or positive for payments
                raw_type = row[type_col].lower() if (type_col is not None and type_col < len(row)) else ""
                desc_upper = clean_desc.upper()

                if "payment" in raw_type or "credit" in raw_type or "refund" in raw_type:
                    tx_type = "credit"
                    amount = abs(val)
                elif any(p in desc_upper for p in ["AUTOMATIC PAYMENT", "AUTOPAY", "PAYMENT - THANK YOU", "ONLINE PAYMENT", "PAYMENT RECEIVED"]):
                    tx_type = "credit"
                    amount = abs(val)
                elif val < 0:
                    # Conventional negative on credit cards can mean payment or credit
                    # If description doesn't contradict, check common patterns
                    tx_type = "credit" if any(p in desc_upper for p in ["PAYMENT", "CR", "REFUND", "RETURN"]) else "debit"
                    amount = abs(val)
                else:
                    tx_type = "debit"
                    amount = abs(val)

            if amount == 0.0 and not clean_desc:
                continue

            fingerprint = compute_transaction_fingerprint(self.card_id, parsed_date, amount, clean_desc)

            results.append(ParsedTransaction(
                raw_date=raw_date,
                parsed_date=parsed_date,
                raw_description=raw_desc,
                cleaned_description=clean_desc,
                amount=round(amount, 2),
                transaction_type=tx_type,
                hash_fingerprint=fingerprint,
                original_row={detected_headers[i]: row[i] for i in range(min(len(detected_headers), len(row)))}
            ))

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
