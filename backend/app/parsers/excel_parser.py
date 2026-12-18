import io
import re
from datetime import datetime, date, timedelta
from typing import List, Dict, Any, Tuple, Optional
import openpyxl
from .base import (
    ParsedTransaction,
    parse_flexible_date,
    compute_transaction_fingerprint,
    filter_offsetting_contra_pairs,
)
from .csv_parser import (
    CSVStatementParser,
    _SUMMARY_ROW_RE,
    _clean_header,
    _parse_amount_with_direction,
)

_SUMMARY_SHEET_TITLES = {
    "statement summary",
    "category summary",
    "monthly summary",
    "bank charges",
    "review required",
    "summary",
    "annual summary",
    "savings goals",
    "what-if scenarios",
    "monthly budget",
    "expense breakdown",
    "overview",
    "dashboard",
    "charts",
    "notes",
    "readme",
}

_PREFERRED_TX_SHEET_KEYWORDS = (
    "transaction",
    "statement",
    "ledger",
    "activity",
    "entries",
    "movements",
)

_EXCEL_EPOCH = date(1899, 12, 30)


def _cell_to_date(cell_val: Any) -> Tuple[Optional[date], str]:
    """Convert native Excel date/datetime, serial date number, or formatted string into (date, raw_str)."""
    if cell_val is None or isinstance(cell_val, bool):
        return None, ""
    if isinstance(cell_val, datetime):
        d = cell_val.date()
        return d, d.isoformat()
    if isinstance(cell_val, date):
        return cell_val, cell_val.isoformat()
    if isinstance(cell_val, (int, float)):
        # Excel serial date numbers between 1982 (30000) and 2077 (65000)
        if 30000 <= cell_val <= 65000:
            try:
                d = _EXCEL_EPOCH + timedelta(days=int(cell_val))
                return d, d.isoformat()
            except Exception:
                return None, str(cell_val)
        return None, str(cell_val)
    raw = str(cell_val).lstrip("\ufeff").strip()
    if not raw:
        return None, ""
    return parse_flexible_date(raw), raw


def open_excel_workbook_safely(file_bytes: bytes) -> openpyxl.Workbook:
    """
    Open an .xlsx workbook resiliently:
      1. Standard `data_only=True` (reads cached formula values & avoids read_only dimension XML crashes)
      2. Fallback `data_only=False` if needed
      3. Fallback `read_only=True, data_only=True`
    """
    last_exc: Optional[Exception] = None
    for kwargs in (
        {"data_only": True, "read_only": False},
        {"data_only": False, "read_only": False},
        {"data_only": True, "read_only": True},
    ):
        try:
            wb = openpyxl.load_workbook(filename=io.BytesIO(file_bytes), **kwargs)
            if wb.worksheets:
                return wb
            wb.close()
        except Exception as exc:
            last_exc = exc
            continue
    raise ValueError(f"Could not open Excel workbook: {last_exc}")


def extract_summary_sheet_metadata(wb: openpyxl.Workbook) -> Dict[str, Any]:
    """
    If a CardWise Detailed Excel workbook contains a `Statement Summary` worksheet,
    read ONLY its metadata fields (Bank Name, Statement Type, Currency, Opening/Closing Balance)
    without ever parsing summary rows as transactions.
    """
    meta: Dict[str, Any] = {}
    for ws in wb.worksheets:
        if _clean_header(ws.title) != "statement summary":
            continue
        for row in ws.iter_rows(max_row=60, values_only=True):
            if not row or len(row) < 2 or row[0] is None:
                continue
            k = _clean_header(row[0])
            v = row[1]
            if v is None or str(v).strip() == "":
                continue
            if k == "bank name":
                meta["bank_name"] = str(v).strip()
            elif k == "statement type":
                vl = str(v).strip().lower()
                if "bank account" in vl or "current" in vl or "savings" in vl:
                    meta["statement_type"] = "bank_account"
                elif "credit card" in vl or "covered card" in vl:
                    meta["statement_type"] = "credit_card"
            elif k == "currency":
                meta["currency"] = str(v).strip().upper()[:6]
            elif k == "masked account / card":
                mv = str(v).strip()
                if mv.lower() != "not shown":
                    meta["masked_identifier"] = mv
            elif k in ("opening balance", "previous statement balance"):
                val, _ = _parse_amount_with_direction(v)
                meta["opening_balance"] = round(val, 2)
            elif k in ("closing balance", "closing statement balance"):
                val, _ = _parse_amount_with_direction(v)
                meta["closing_balance"] = round(val, 2)
    return meta


class ExcelStatementParser:
    def __init__(self, card_id: int):
        self.card_id = card_id

    def _score_worksheet(self, ws, csv_helper: CSVStatementParser) -> Tuple[int, int, List[str], Dict[str, Optional[int]], List[Tuple[Any, ...]]]:
        """Score a worksheet to automatically select the Transactions sheet and ignore Summary sheets."""
        title_clean = _clean_header(ws.title)
        rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
        non_empty = [r for r in rows if r and any(c is not None and str(c).strip() != "" for c in r)]
        if not non_empty:
            return -1000, 0, [], {}, []

        score = 0
        if title_clean in _SUMMARY_SHEET_TITLES:
            score -= 200
        if title_clean == "transactions":
            score += 150
        elif any(k in title_clean for k in _PREFERRED_TX_SHEET_KEYWORDS) and "summary" not in title_clean:
            score += 60

        header_idx = csv_helper._locate_header_row(rows[:20])
        detected_headers = [str(c or "").lstrip("\ufeff").strip() for c in rows[header_idx]]
        col_map = csv_helper.identify_columns(detected_headers)
        data_rows = rows[header_idx + 1 :]
        inferred = csv_helper.infer_columns_from_rows(data_rows[:40], col_map)

        if col_map.get("date") is not None:
            score += 40
        if col_map.get("description") is not None:
            score += 30
        if col_map.get("debit") is not None and col_map.get("credit") is not None:
            score += 40
        elif col_map.get("amount") is not None:
            score += 25
        if col_map.get("balance") is not None:
            score += 10

        # Verify actual date-bearing data rows exist
        date_col = inferred.get("date")
        valid_date_rows = 0
        if date_col is not None:
            for r in data_rows[:40]:
                if r and date_col < len(r):
                    d, _ = _cell_to_date(r[date_col])
                    if d is not None:
                        valid_date_rows += 1
        score += min(valid_date_rows * 5, 100)
        if valid_date_rows == 0:
            score -= 80

        return score, header_idx, detected_headers, inferred, rows

    def inspect_workbook(
        self,
        file_bytes: bytes,
        sheet_name: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Inspect an Excel workbook: select best Transactions sheet, headers, sample rows & metadata."""
        wb = open_excel_workbook_safely(file_bytes)
        try:
            csv_helper = CSVStatementParser(self.card_id)
            summary_meta = extract_summary_sheet_metadata(wb)
            sheet_names = [ws.title for ws in wb.worksheets]

            chosen_ws = None
            chosen_tuple = None
            if sheet_name:
                for ws in wb.worksheets:
                    if ws.title == sheet_name:
                        chosen_ws = ws
                        chosen_tuple = self._score_worksheet(ws, csv_helper)
                        break

            if chosen_ws is None:
                best_score = -10**9
                for ws in wb.worksheets:
                    tup = self._score_worksheet(ws, csv_helper)
                    if tup[0] > best_score:
                        best_score = tup[0]
                        chosen_ws = ws
                        chosen_tuple = tup

            if chosen_ws is None or chosen_tuple is None:
                return {
                    "sheet_names": sheet_names,
                    "selected_sheet": "",
                    "headers": [],
                    "rows": [],
                    "header_index": 0,
                    "mapping": {},
                    "summary_sheet_metadata": summary_meta,
                }

            score, header_idx, headers, col_map, all_rows = chosen_tuple
            data_rows = all_rows[header_idx + 1 :]
            return {
                "sheet_names": sheet_names,
                "selected_sheet": chosen_ws.title,
                "sheet_score": score,
                "headers": headers,
                "rows": data_rows,
                "header_index": header_idx,
                "mapping_from_headers": csv_helper.identify_columns(headers),
                "mapping": col_map,
                "summary_sheet_metadata": summary_meta,
            }
        finally:
            try:
                wb.close()
            except Exception:
                pass

    def parse(
        self,
        file_bytes: bytes,
        sheet_name: Optional[str] = None,
        column_overrides: Optional[Dict[str, Optional[int]]] = None,
    ) -> Tuple[List[ParsedTransaction], Dict[str, Any]]:
        """
        Parse Excel workbook (.xlsx) by automatically selecting the Transactions worksheet
        (never parsing summary sheets as transactions), supporting native Excel dates,
        numeric financial cells, separate debit/credit, parenthesised negatives, blank cells,
        and Arabic/English descriptions.
        """
        inspected = self.inspect_workbook(file_bytes, sheet_name=sheet_name)
        detected_headers: List[str] = inspected["headers"]
        data_rows = inspected["rows"]
        header_index = inspected["header_index"]
        selected_sheet = inspected["selected_sheet"]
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

        for row in data_rows:
            if not row or all(c is None or str(c).strip() == "" for c in row):
                continue

            raw_date_cell = row[date_col] if (date_col is not None and date_col < len(row)) else None
            parsed_date, raw_date_str = _cell_to_date(raw_date_cell)
            if not parsed_date:
                continue

            raw_desc_cell = row[desc_col] if (desc_col is not None and desc_col < len(row)) else None
            raw_desc = str(raw_desc_cell or "").lstrip("\ufeff").strip()
            if not raw_desc or raw_desc.lower() in ["none", "null", ""]:
                if clean_merch_col is not None and clean_merch_col < len(row) and row[clean_merch_col] is not None:
                    raw_desc = str(row[clean_merch_col]).strip()
                else:
                    excluded = {date_col, val_date_col, post_date_col, amt_col, debit_col, credit_col, balance_col}
                    candidates = [
                        str(c).strip()
                        for i, c in enumerate(row)
                        if i not in excluded and c is not None and str(c).strip()
                    ]
                    if candidates:
                        candidates.sort(key=lambda s: sum(1 for ch in s if ch.isalpha()), reverse=True)
                        raw_desc = candidates[0]

            clean_desc = re.sub(r"\s+", " ", raw_desc).strip()
            if not clean_desc or _SUMMARY_ROW_RE.match(clean_desc):
                continue

            raw_type_str = str(row[type_col] or "").strip() if (type_col is not None and type_col < len(row)) else ""
            raw_type_low = raw_type_str.lower()

            amount = 0.0
            tx_type = "debit"

            if debit_col is not None or credit_col is not None:
                raw_debit = row[debit_col] if (debit_col is not None and debit_col < len(row)) else None
                raw_credit = row[credit_col] if (credit_col is not None and credit_col < len(row)) else None
                debit_val, _ = _parse_amount_with_direction(raw_debit)
                credit_val, _ = _parse_amount_with_direction(raw_credit)

                if abs(credit_val) > 0 and abs(debit_val) == 0:
                    amount = abs(credit_val)
                    tx_type = "credit"
                elif abs(debit_val) > 0 and abs(credit_val) == 0:
                    amount = abs(debit_val)
                    tx_type = "debit"
                elif abs(credit_val) > 0 and abs(debit_val) > 0:
                    if any(w in raw_type_low for w in ("credit", "cr", "refund", "payment", "deposit")):
                        amount = abs(credit_val)
                        tx_type = "credit"
                    else:
                        amount = abs(debit_val)
                        tx_type = "debit"
                elif amt_col is not None and amt_col < len(row):
                    val, hint = _parse_amount_with_direction(row[amt_col])
                    amount = abs(val)
                    tx_type = "credit" if (hint == "credit" or (val < 0 and "credit" in raw_type_low)) else "debit"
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
                detected_headers[i]: (
                    row[i].date().isoformat()
                    if isinstance(row[i], datetime)
                    else (row[i].isoformat() if isinstance(row[i], date) else str(row[i] if row[i] is not None else ""))
                )
                for i in range(min(len(detected_headers), len(row)))
            }
            if balance_col is not None and balance_col < len(row) and row[balance_col] is not None:
                bal_str = str(row[balance_col]).strip()
                if bal_str and bal_str not in ("-", "--", "—"):
                    bal_val, _ = _parse_amount_with_direction(row[balance_col])
                    orig_row["__cw_balance"] = round(bal_val, 2)
            if currency_col is not None and currency_col < len(row) and row[currency_col]:
                orig_row["__cw_currency"] = str(row[currency_col]).strip().upper()[:6]
            if raw_type_str:
                orig_row["__cw_tx_type"] = raw_type_str
            if cat_col is not None and cat_col < len(row) and row[cat_col]:
                orig_row["__cw_category"] = str(row[cat_col]).strip()
            if clean_merch_col is not None and clean_merch_col < len(row) and row[clean_merch_col]:
                orig_row["__cw_clean_merchant"] = str(row[clean_merch_col]).strip()
            if bank_col is not None and bank_col < len(row) and row[bank_col]:
                orig_row["__cw_bank"] = str(row[bank_col]).strip()
            if val_date_col is not None and val_date_col < len(row):
                vd, _ = _cell_to_date(row[val_date_col])
                if vd:
                    orig_row["__cw_value_date"] = vd.isoformat()
            if post_date_col is not None and post_date_col < len(row):
                pd, _ = _cell_to_date(row[post_date_col])
                if pd:
                    orig_row["__cw_posting_date"] = pd.isoformat()

            fingerprint = compute_transaction_fingerprint(self.card_id, parsed_date, amount, clean_desc)
            results.append(
                ParsedTransaction(
                    raw_date=raw_date_str,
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
            "format": "xlsx",
            "sheet_name": selected_sheet,
            "sheet_names": inspected["sheet_names"],
            "header_index": header_index,
            "headers": detected_headers,
            "column_mapping": col_map,
            "summary_sheet_metadata": inspected["summary_sheet_metadata"],
            "total_rows_parsed": len(results),
            "offsetting_pairs_excluded": offsetting_pairs_excluded,
        }

        return results, meta
