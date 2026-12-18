import io
import re
from datetime import datetime, date
from typing import List, Dict, Any, Tuple
import openpyxl
from .base import ParsedTransaction, parse_flexible_date, parse_currency_amount, compute_transaction_fingerprint, filter_offsetting_contra_pairs
from .csv_parser import CSVStatementParser

class ExcelStatementParser:
    def __init__(self, card_id: int):
        self.card_id = card_id

    def parse(self, file_bytes: bytes) -> Tuple[List[ParsedTransaction], Dict[str, Any]]:
        """
        Parse Excel workbook (.xlsx) and extract credit card transactions.
        """
        wb = openpyxl.load_workbook(filename=io.BytesIO(file_bytes), data_only=True)
        sheet = wb.active

        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            return [], {}

        # Look for header row within first 15 rows
        header_index = 0
        detected_headers = []
        for idx, row in enumerate(rows[:15]):
            if not row:
                continue
            row_str = " ".join(str(cell or "").lower() for cell in row)
            if any(k in row_str for k in ["date", "description", "amount", "debit", "credit", "merchant"]):
                header_index = idx
                detected_headers = [str(c or "").strip() for c in row]
                break

        if not detected_headers:
            header_index = 0
            detected_headers = [str(c or "").strip() for c in rows[0]]

        # Use helper from CSV parser to identify column indices
        csv_helper = CSVStatementParser(self.card_id)
        col_map = csv_helper.identify_columns(detected_headers)
        data_rows = rows[header_index + 1:]
        col_map = csv_helper.infer_columns_from_rows(data_rows, col_map)

        date_col = col_map["date"]
        desc_col = col_map["description"]
        amt_col = col_map["amount"]
        debit_col = col_map["debit"]
        credit_col = col_map["credit"]
        type_col = col_map["type"]

        results: List[ParsedTransaction] = []

        for row in data_rows:
            if not row or all(c is None for c in row):
                continue

            # Parse date
            raw_date_cell = row[date_col] if date_col is not None and date_col < len(row) else None
            parsed_date = None
            raw_date_str = ""

            if isinstance(raw_date_cell, (datetime, date)):
                parsed_date = raw_date_cell.date() if isinstance(raw_date_cell, datetime) else raw_date_cell
                raw_date_str = parsed_date.isoformat()
            elif raw_date_cell is not None:
                raw_date_str = str(raw_date_cell).strip()
                parsed_date = parse_flexible_date(raw_date_str)

            if not parsed_date:
                continue

            # Parse description
            raw_desc_cell = row[desc_col] if desc_col is not None and desc_col < len(row) else None
            raw_desc = str(raw_desc_cell or "").strip()
            if not raw_desc or raw_desc.lower() in ["none", "null", ""]:
                candidates = [
                    str(c).strip() for i, c in enumerate(row)
                    if i != date_col and i != amt_col and i != debit_col and i != credit_col and c is not None and str(c).strip()
                ]
                if candidates:
                    candidates.sort(key=lambda s: len(re.sub(r'[^a-zA-Z]', '', s)), reverse=True)
                    raw_desc = candidates[0]

            clean_desc = re.sub(r'\s+', ' ', raw_desc).strip()
            if not clean_desc:
                continue

            # Parse amount & type
            amount = 0.0
            tx_type = "debit"

            if debit_col is not None and credit_col is not None:
                raw_debit = row[debit_col] if debit_col < len(row) else 0.0
                raw_credit = row[credit_col] if credit_col < len(row) else 0.0
                debit_val = parse_currency_amount(raw_debit)
                credit_val = parse_currency_amount(raw_credit)

                if credit_val > 0:
                    amount = credit_val
                    tx_type = "credit"
                else:
                    amount = abs(debit_val)
                    tx_type = "debit"
            elif amt_col is not None and amt_col < len(row):
                raw_amt = row[amt_col]
                val = parse_currency_amount(raw_amt)

                desc_upper = clean_desc.upper()
                raw_type = str(row[type_col] or "").lower() if (type_col is not None and type_col < len(row)) else ""

                if "payment" in raw_type or "credit" in raw_type:
                    tx_type = "credit"
                    amount = abs(val)
                elif any(p in desc_upper for p in ["AUTOMATIC PAYMENT", "AUTOPAY", "PAYMENT - THANK YOU", "ONLINE PAYMENT", "PAYMENT RECEIVED"]):
                    tx_type = "credit"
                    amount = abs(val)
                elif val < 0:
                    tx_type = "credit" if any(p in desc_upper for p in ["PAYMENT", "CR", "REFUND", "RETURN"]) else "debit"
                    amount = abs(val)
                else:
                    tx_type = "debit"
                    amount = abs(val)

            fingerprint = compute_transaction_fingerprint(self.card_id, parsed_date, amount, clean_desc)

            results.append(ParsedTransaction(
                raw_date=raw_date_str,
                parsed_date=parsed_date,
                raw_description=raw_desc,
                cleaned_description=clean_desc,
                amount=round(amount, 2),
                transaction_type=tx_type,
                hash_fingerprint=fingerprint,
                original_row={detected_headers[i]: str(row[i] or "") for i in range(min(len(detected_headers), len(row)))}
            ))

        results, offsetting_pairs_excluded = filter_offsetting_contra_pairs(results)

        meta = {
            "format": "xlsx",
            "sheet_name": sheet.title,
            "header_index": header_index,
            "headers": detected_headers,
            "column_mapping": col_map,
            "total_rows_parsed": len(results),
            "offsetting_pairs_excluded": offsetting_pairs_excluded,
        }

        return results, meta
