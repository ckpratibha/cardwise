import io
import re
from typing import List, Dict, Any, Tuple, Optional
import pdfplumber
import pypdf
from .base import ParsedTransaction, parse_flexible_date, parse_currency_amount, compute_transaction_fingerprint, filter_offsetting_contra_pairs
from .csv_parser import CSVStatementParser

class PasswordRequiredError(Exception):
    """Raised when a PDF requires a password to open."""
    pass

class InvalidPasswordError(Exception):
    """Raised when an incorrect password was provided for an encrypted PDF."""
    pass


def decode_cid_text(text: Optional[str]) -> str:
    """Decode pdfminer (cid:N) font glyphs (e.g. HSBC UAE statements) into Unicode text."""
    if not text or "(cid:" not in text:
        return text or ""

    def _repl(match: re.Match) -> str:
        code = int(match.group(1))
        return chr(code) if 0 < code < 0x110000 else ""

    return re.sub(r'\(cid:(\d+)\)', _repl, text)


UAE_BANK_SIGNATURES = [
    ("Emirates Islamic", ["EMIRATES ISLAMIC", "EMIRATESISLAMIC.AE", "EI RTA"]),
    ("Emirates NBD", ["EMIRATES NBD", "EMIRATESNBD", "ENBD", "LIV. CREDIT"]),
    ("Dubai Islamic Bank", ["DUBAI ISLAMIC BANK", "DIB.AE", "AL ISLAMI CREDIT", "SALAM FINANCE"]),
    ("Commercial Bank of Dubai", ["COMMERCIAL BANK OF DUBAI", "CBD.AE", "CBDSTATEMENT", "CBD SUPERSAVER", "CBD SMILES"]),
    ("RAKBANK", ["RAKBANK", "NATIONAL BANK OF RAS AL KHAIMAH", "RAK BANK"]),
    ("ADCB", ["ABU DHABI COMMERCIAL BANK", "ADCB.COM", "TOUCHPOINTS", "ADCB ESSENTIAL", "ADCB CREDIT CARD"]),
    ("HSBC UAE", ["HSBC BANK MIDDLE EAST", "HSBC LIVE+", "HSBC.AE"]),
    ("FAB", ["FIRST ABU DHABI BANK", "BANKFAB.COM", "FAB CREDIT CARD", "FAB CASHBACK"]),
    ("Standard Chartered", ["STANDARD CHARTERED", "WWW.SC.COM", "SIMPLY CASH", "SIMPLYCASH"]),
    ("Mashreq", ["MASHREQBANK", "MASHREQ BANK", "MASHREQ.COM", "MASHREQ NEO", "MASHREQ CASHBACK"]),
    ("Ajman Bank", ["AJMAN BANK", "AJMANBANK", "ULTRACASH"]),
    ("Wio Bank", ["WIO BANK", "WIO.IO", "WIO PERSONAL", "WIO BUSINESS"]),
    ("ADIB", ["ABU DHABI ISLAMIC BANK", "ADIB.AE", "ADIB COVERED CARD", "ADIB CASHBACK"]),
]


def detect_uae_bank(text: str) -> Optional[str]:
    """Identify the issuing UAE bank from decoded statement text."""
    if not text:
        return None
    up = text.upper()
    for bank_name, markers in UAE_BANK_SIGNATURES:
        if any(m in up for m in markers):
            return bank_name
    return None

class PDFStatementParser:
    def __init__(self, card_id: int, password: Optional[str] = None):
        self.card_id = card_id
        self.password = password

    def parse(self, file_bytes: bytes) -> Tuple[List[ParsedTransaction], Dict[str, Any]]:
        """
        Universal multi-bank PDF statement parser.
        Detects and scores all candidate tables across pages, automatically isolating
        the real transaction ledger from account summary tables, handling multi-line
        bilingual headers, Dr/Cr indicators, and multi-page tables.
        Also supports password-protected PDF files.
        """
        # Pre-check encryption using pypdf
        was_encrypted = False
        try:
            reader = pypdf.PdfReader(io.BytesIO(file_bytes))
            if reader.is_encrypted:
                was_encrypted = True
                if not self.password:
                    raise PasswordRequiredError("This PDF statement is password-protected. Please enter the password to open it.")
                # Verify password
                decrypt_res = reader.decrypt(self.password)
                if decrypt_res == 0:
                    raise InvalidPasswordError("The password provided is incorrect. Please try again.")
        except (PasswordRequiredError, InvalidPasswordError):
            raise
        except Exception:
            pass

        results: List[ParsedTransaction] = []
        method_used = "table"
        csv_helper = CSVStatementParser(self.card_id)

        detected_headers: List[str] = []
        best_col_map: Dict[str, Optional[int]] = {}
        combined_data_rows: List[List[str]] = []

        try:
            pdf_ctx = pdfplumber.open(io.BytesIO(file_bytes), password=self.password or None)
        except Exception as e:
            err_msg = str(e).lower()
            if "password" in err_msg or "encrypt" in err_msg or "pdfminer" in err_msg:
                if not self.password:
                    raise PasswordRequiredError("This PDF statement is password-protected. Please enter the password to open it.")
                else:
                    raise InvalidPasswordError("The password provided is incorrect. Please try again.")
            raise

        with pdf_ctx as pdf:
            total_pages = len(pdf.pages)

            # Strategy 1: Smart Text-Line Extraction
            # This is the most reliable method for unbordered/zebra-striped bank tables.
            # Handles multi-line descriptions and both single-token (DD/MM/YYYY) and two-token (DD MON, e.g. "31 OCT") dates.
            MONTHS_LIST = {"JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"}
            SUMMARY_HEADER_MARKERS = [
                "MINIMUM PAYMENT DUE",
                "TOTAL OUTSTANDING DUE",
                "TOTAL OUTSTANDING BALANCE",
                "PAYMENT DUE DATE",
                "STATEMENT DATE",
                "AVAILABLE PURCHASE LIMIT",
                "AVAILABLE CASH WITHDRAWAL",
                "AVAILABLE CREDIT LIMIT",
                "TOTAL LIMIT",
                "ACCOUNT SUMMARY",
                "STATEMENT SUMMARY",
            ]
            SUMMARY_DESC_EXACT = {
                "total", "subtotal", "sub-total", "previous balance", "closing balance",
                "opening balance", "new balance", "current balance",
                "new balance outstanding", "previous balance outstanding",
                "statement period", "card number",
                "minimum payment due", "total outstanding", "total outstanding due",
                "total outstanding balance", "total limit", "credit limit",
            }

            def is_summary_header_line(text_line: str) -> bool:
                upper = text_line.upper()
                return any(m in upper for m in SUMMARY_HEADER_MARKERS)

            TABLE_OR_PAGE_HEADER_MARKERS = [
                "TRANSACTION DATE", "TRANS DATE", "POSTING DATE", "POSTED DATE",
                "REFERENCE", "DESCRIPTION", "PARTICULARS", "CARD NO", "CARD NUMBER",
                "PRIMARY CARD", "STATEMENT PERIOD", "FOR ENQUIRIES", "PAGE ",
                "ALL CHEQUES ARE ACCEPTED", "THE BANK RESERVES THE RIGHT",
                "IN RECEIVING ITEMS FOR DEPOSIT", "ALL ITEMS FOR DEPOSIT",
                "IMPORTANT NOTICE", "TERMS AND CONDITIONS", "CONDITIONS OF USE",
                "CLOSING BALANCE", "PREVIOUS BALANCE", "OPENING BALANCE",
                "DEAL SUMMARY", "SUB-TOTAL", "BOOKING DATE", "EXPIRY DATE",
                "INSTALMENT AMOUNT", "INSTALLMENT AMOUNT",
                "TOWARDS PRINCIPLE", "TOWARDS PRINCIPAL",
                "PAYMENT OF AED", "PAYMENT OF USD",
                "INTEREST:AED", "INTEREST: AED", "CHARGES:AED", "CHARGES: AED",
                "EXCH RATE:", "EXCHANGE RATE:", "MARK UP %:", "AED MARK UP AMOUNT:",
                "AED AMOUNT :", "ORIGINAL CURRENCY AMOUNT",
            ]

            PAYMENT_MEMO_NOISE_MARKERS = [
                "TOWARDS PRINCIPLE",
                "TOWARDS PRINCIPAL",
                "PAYMENT OF AED",
                "PAYMENT OF USD",
                "INTEREST:AED",
                "INTEREST: AED",
                "CHARGES:AED",
                "CHARGES: AED",
                "EXCH RATE:",
                "EXCHANGE RATE:",
                "MARK UP %:",
                "AED MARK UP AMOUNT:",
            ]

            def is_non_merchant_header_or_footer(text_line: str) -> bool:
                upper = text_line.upper()
                if is_summary_header_line(text_line):
                    return True
                return any(m in upper for m in TABLE_OR_PAGE_HEADER_MARKERS)

            def is_valid_merchant_desc(desc: str) -> bool:
                if not desc:
                    return False
                # Reject purely numeric / currency / date strings (e.g. "278.93", "4,666.45", "10/10/2026"),
                # while allowing alphanumeric payment reference codes like "T747783583"
                alpha_count = len(re.findall(r'[A-Za-z]', desc))
                if alpha_count < 2 and not re.match(r'^[A-Za-z]\d{5,}$', desc.strip()):
                    return False
                low = desc.lower().strip()
                if low in SUMMARY_DESC_EXACT:
                    return False
                upper = desc.upper()
                if any(m in upper for m in SUMMARY_HEADER_MARKERS):
                    return False
                if any(m in upper for m in PAYMENT_MEMO_NOISE_MARKERS):
                    return False
                # Reject illustrative interest/formula disclosure lines (e.g. "Interest = AED 10,000")
                if " = " in desc or re.search(r'\bINTEREST\s*=', upper):
                    return False
                return True

            text_line_results: List[ParsedTransaction] = []
            epp_raw_deals: List[Dict[str, Any]] = []
            adcb_installments: List[Dict[str, Any]] = []
            statement_billing_date = None
            summary_fees_and_finance: Optional[float] = None
            detected_bank: Optional[str] = None
            statement_summary: Dict[str, Any] = {
                "payment_due_date": None,
                "total_due": None,
                "min_due": None,
                "current_balance": None,
            }
            FINANCE_ITEM_RE = re.compile(
                r'\b(interest|finance\s+charge|profit\s+charge|murabaha\s+(?:finance|profit)|takaful|credit\s+shield|annual\s+(?:membership\s+)?fee|monthly\s+service\s+fee|late\s+(?:payment\s+)?fee|over\s*limit\s+fee|processing\s+fee|cash\s+advance\s+fee|foreign\s+transaction\s+fee|overdraft\s+fee|bank\s+fee|service\s+charge|installment\s+fee|penalty|vat\s+on)\b',
                re.IGNORECASE,
            )

            DATE_TOKEN_RE = re.compile(
                r'\b(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{1,2}\s+(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\s+\d{2,4}|(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*\s+\d{1,2},?\s+\d{4})\b',
                re.IGNORECASE,
            )
            AMT_TOKEN_RE = re.compile(r'(?:AED|USD|\$|Đ)?\s*(-?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})')

            TOTAL_DUE_LABELS = [
                "TOTAL PAYMENT DUE",
                "TOTAL OUTSTANDING DUE",
                "TOTAL AMOUNT PAYABLE FOR THIS STATEMENT",
                "PAYABLE FOR THIS STATEMENT",
                "BALANCE LESS LOAN OUTSTANDING",
                "TOTAL AMOUNT DUE",
                "TOTAL DUE AMOUNT",
                "TOTAL BALANCE DUE",
                "STATEMENT BALANCE",
                "CLOSING BALANCE",
                "NEW BALANCE",
                "CURRENT BALANCE DUE",
                "TOTAL DUE",
            ]
            CURRENT_BAL_LABELS = [
                "CURRENT BALANCE",
                "CURRENT OUTSTANDING",
                "TOTAL OUTSTANDING ON STATEMENT DATE",
                "TOTAL OUTSTANDING BALANCE",
                "OUTSTANDING BALANCE",
            ]
            MIN_DUE_LABELS = [
                "MINIMUM PAYMENT DUE",
                "MINIMUM AMOUNT DUE",
                "MINIMUM PAYMENT",
                "MIN PAYMENT DUE",
                "MINIMUM DUE",
            ]
            DUE_DATE_LABELS = [
                "PAYMENT DUE DATE",
                "DUE DATE",
                "PAY BY DATE",
            ]

            def extract_summary_from_tables(page_obj):
                """
                Extract exact Payment Due Date, Total Payment Due, and Minimum Payment Due
                directly from bordered summary tables (FAB, Ajman, Emirates Islamic, HSBC, etc.)
                so column alignment is 100% exact.
                """
                try:
                    tables = page_obj.extract_tables() or []
                except Exception:
                    return
                for tbl in tables:
                    for r_idx, row in enumerate(tbl):
                        if not row:
                            continue
                        for c_idx, cell in enumerate(row):
                            if not cell:
                                continue
                            cell_decoded = decode_cid_text(str(cell))
                            cell_norm = " ".join(cell_decoded.split()).upper()

                            def get_neighbor_value(is_date=False):
                                candidates = []
                                # Prefer the cell directly below (standard vertical header -> value box)
                                if r_idx + 1 < len(tbl) and c_idx < len(tbl[r_idx + 1]) and tbl[r_idx + 1][c_idx]:
                                    candidates.append(decode_cid_text(str(tbl[r_idx + 1][c_idx])))
                                # Also check cell directly to the right (horizontal label -> value)
                                if c_idx + 1 < len(row) and row[c_idx + 1]:
                                    candidates.append(decode_cid_text(str(row[c_idx + 1])))
                                # Also check inside same cell after label
                                candidates.append(cell_decoded)
                                for cand in candidates:
                                    if is_date:
                                        m = DATE_TOKEN_RE.search(cand)
                                        if m:
                                            dt = parse_flexible_date(m.group(1), dayfirst=True)
                                            if dt:
                                                return dt
                                    else:
                                        m_all = AMT_TOKEN_RE.findall(cand)
                                        if m_all:
                                            return abs(parse_currency_amount(m_all[-1]))
                                return None

                            if statement_summary["payment_due_date"] is None and any(lbl in cell_norm for lbl in DUE_DATE_LABELS):
                                dt = get_neighbor_value(is_date=True)
                                if dt:
                                    statement_summary["payment_due_date"] = dt

                            if statement_summary["total_due"] is None and any(lbl in cell_norm for lbl in TOTAL_DUE_LABELS):
                                val = get_neighbor_value(is_date=False)
                                if val is not None and val > 0:
                                    statement_summary["total_due"] = round(val, 2)

                            if statement_summary["min_due"] is None and any(lbl in cell_norm for lbl in MIN_DUE_LABELS):
                                val = get_neighbor_value(is_date=False)
                                if val is not None and val >= 0:
                                    statement_summary["min_due"] = round(val, 2)

                            if statement_summary["current_balance"] is None and any(lbl in cell_norm for lbl in CURRENT_BAL_LABELS):
                                val = get_neighbor_value(is_date=False)
                                if val is not None and val >= 0:
                                    statement_summary["current_balance"] = round(val, 2)

            def extract_summary_from_lines(page_lines: List[str]):
                """Fallback text-line extraction for Payment Due Date, Total Payment Due, and Minimum Payment Due."""
                # Handle multi-line wrapped summary boxes (e.g. HSBC Page 1)
                for i, ln in enumerate(page_lines):
                    win2 = " ".join(page_lines[i:i + 2]).upper()
                    win3 = " ".join(page_lines[i:i + 3]).upper()
                    win4 = " ".join(page_lines[i:i + 4])
                    win4_up = win4.upper()

                    if statement_summary["current_balance"] is None and "TOTAL OUTSTANDING" in ln.upper() and "STATEMENT DATE" in win3:
                        amts_w = AMT_TOKEN_RE.findall(win4)
                        if amts_w:
                            val = abs(parse_currency_amount(amts_w[0]))
                            if val >= 0:
                                statement_summary["current_balance"] = round(val, 2)

                    if statement_summary["total_due"] is None and (
                        ("TOTAL AMOUNT" in ln.upper() and "PAYABLE FOR" in win2 and "THIS STATEMENT" in win3)
                        or "BALANCE LESS LOAN OUTSTANDING" in ln.upper()
                    ):
                        amts_w = AMT_TOKEN_RE.findall(" ".join(page_lines[i:i + 5]))
                        if amts_w:
                            val = abs(parse_currency_amount(amts_w[0]))
                            if val > 0:
                                statement_summary["total_due"] = round(val, 2)

                    if statement_summary["min_due"] is None and "MINIMUM PAYMENT" in ln.upper() and "DUE" in win2 and "PAYMENT DUE DATE" not in win2:
                        amts_w = AMT_TOKEN_RE.findall(win4)
                        if amts_w:
                            val = abs(parse_currency_amount(amts_w[0]))
                            if val >= 0:
                                statement_summary["min_due"] = round(val, 2)

                for i, ln in enumerate(page_lines):
                    up = ln.upper()
                    next_ln = page_lines[i + 1] if i + 1 < len(page_lines) else ""

                    # Pattern 1: Tabular summary block
                    if "PAYMENT DUE DATE" in up and ("MINIMUM PAYMENT" in up or "TOTAL OUTSTANDING" in up or "TOTAL AMOUNT DUE" in up or "TOTAL PAYMENT DUE" in up):
                        dates_in_next = DATE_TOKEN_RE.findall(next_ln)
                        amts_in_next = AMT_TOKEN_RE.findall(next_ln)
                        if len(dates_in_next) >= 2 and statement_summary["payment_due_date"] is None:
                            dt = parse_flexible_date(dates_in_next[1], dayfirst=True)
                            if dt:
                                statement_summary["payment_due_date"] = dt
                        elif len(dates_in_next) == 1 and statement_summary["payment_due_date"] is None:
                            dt = parse_flexible_date(dates_in_next[0], dayfirst=True)
                            if dt:
                                statement_summary["payment_due_date"] = dt
                        if len(amts_in_next) >= 2:
                            min_v = abs(parse_currency_amount(amts_in_next[-2]))
                            tot_v = abs(parse_currency_amount(amts_in_next[-1]))
                            if statement_summary["min_due"] is None and min_v >= 0:
                                statement_summary["min_due"] = round(min_v, 2)
                            if statement_summary["total_due"] is None and tot_v > 0:
                                statement_summary["total_due"] = round(tot_v, 2)
                        elif len(amts_in_next) == 1 and statement_summary["total_due"] is None:
                            tot_v = abs(parse_currency_amount(amts_in_next[0]))
                            if tot_v > 0:
                                statement_summary["total_due"] = round(tot_v, 2)
                        continue

                    # Pattern 2: Inline / adjacent Payment Due Date
                    if statement_summary["payment_due_date"] is None and any(lbl in up for lbl in DUE_DATE_LABELS):
                        m_same = DATE_TOKEN_RE.search(ln)
                        cand = m_same.group(1) if m_same else None
                        if not cand and next_ln:
                            m_next = DATE_TOKEN_RE.search(next_ln)
                            cand = m_next.group(1) if m_next else None
                        if cand:
                            dt = parse_flexible_date(cand, dayfirst=True)
                            if dt:
                                statement_summary["payment_due_date"] = dt

                    # Pattern 3: Inline / adjacent Total Payment Due
                    if statement_summary["total_due"] is None:
                        matched_lbl = next((lbl for lbl in TOTAL_DUE_LABELS if lbl in up), None)
                        if matched_lbl:
                            amts_same = AMT_TOKEN_RE.findall(ln)
                            if amts_same:
                                val = abs(parse_currency_amount(amts_same[-1]))
                                if val > 0:
                                    statement_summary["total_due"] = round(val, 2)
                            elif next_ln:
                                amts_next = AMT_TOKEN_RE.findall(next_ln)
                                if amts_next:
                                    # Pick rightmost amount when label appears on right side of a multi-column header
                                    idx_pos = up.find(matched_lbl)
                                    chosen = amts_next[-1] if idx_pos >= len(up) // 2 else amts_next[0]
                                    val = abs(parse_currency_amount(chosen))
                                    if val > 0:
                                        statement_summary["total_due"] = round(val, 2)

                    # Pattern 4: Inline / adjacent Minimum Payment Due
                    if statement_summary["min_due"] is None and any(lbl in up for lbl in MIN_DUE_LABELS):
                        amts_same = AMT_TOKEN_RE.findall(ln)
                        if amts_same:
                            val = abs(parse_currency_amount(amts_same[-1]))
                            if val >= 0:
                                statement_summary["min_due"] = round(val, 2)
                        elif next_ln:
                            amts_next = AMT_TOKEN_RE.findall(next_ln)
                            if amts_next:
                                val = abs(parse_currency_amount(amts_next[0]))
                                if val >= 0:
                                    statement_summary["min_due"] = round(val, 2)

                    # Pattern 5: Inline / adjacent Current Balance / Total Outstanding Balance
                    if statement_summary["current_balance"] is None and any(lbl in up for lbl in CURRENT_BAL_LABELS):
                        amts_same = AMT_TOKEN_RE.findall(ln)
                        if amts_same:
                            val = abs(parse_currency_amount(amts_same[0]))
                            if val >= 0:
                                statement_summary["current_balance"] = round(val, 2)
                        elif next_ln:
                            amts_next = AMT_TOKEN_RE.findall(next_ln)
                            if amts_next:
                                val = abs(parse_currency_amount(amts_next[0]))
                                if val >= 0:
                                    statement_summary["current_balance"] = round(val, 2)

            ADCB_INST_LINE_RE = re.compile(
                r'^((?:CREDIT\s+CARD\s+LOAN|PERSONAL\s+PAYMENT\s+PLAN|EASY\s+PAYMENT\s+PLAN|BALANCE\s+TRANSFER|FLEXIPAY|SMART\s+PAY)\b.*?)\s*\((\d{1,2})\s*/\s*(\d{1,2})\)\s+((?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})$',
                re.IGNORECASE,
            )

            def try_parse_adcb_installment_line(text_line: str, next_line: str = "") -> Optional[Dict[str, Any]]:
                """
                Parse ADCB undated installment schedule rows inside Transaction Description:
                  CREDIT CARD LOAN (08/12) 552.27
                  PENDING INSTALLMENTS - 04
                  PERSONAL PAYMENT PLAN TEJASVI STAR BUSINESS(05/06) 1131.27
                """
                m = ADCB_INST_LINE_RE.match(text_line.strip())
                if not m:
                    return None
                title = re.sub(r'\s+', ' ', m.group(1)).strip()
                cur_n = int(m.group(2))
                tot_n = int(m.group(3))
                amt = abs(parse_currency_amount(m.group(4)))
                if amt <= 0.0 or tot_n < 2 or cur_n < 1 or cur_n > tot_n:
                    return None
                pending_suffix = ""
                if next_line:
                    pm = re.match(r'^PENDING\s+INSTALLMENTS?\s*[-:]\s*(\d+)', next_line.strip(), re.IGNORECASE)
                    if pm:
                        pending_suffix = f" ({int(pm.group(1))} pending)"
                desc = f"{title} ({cur_n:02d}/{tot_n:02d}){pending_suffix}"
                return {
                    "description": desc,
                    "amount": round(amt, 2),
                    "raw_line": text_line.strip(),
                }

            def try_parse_epp_deal_line(text_line: str) -> Optional[Dict[str, Any]]:
                """
                Parse Mashreq / UAE credit card 'Deal Summary' rows for EPP (Easy Payment Plan).
                Example:
                  EPP 23/09/26 18,255.00 0.00 -12,169.96 4 6 -3,042.49 23/02/27
                  EPP 28/10/26 0.00% 16,878.00 0.00 -14,065.07 5 6 -2,813.01 28/03/27
                """
                tks = text_line.strip().split()
                if len(tks) < 6:
                    return None
                deal_type = tks[0].upper()
                if deal_type not in {"EPP", "EASY"}:
                    return None

                booking_raw = tks[1]
                expiry_raw = tks[-1]
                booking_dt = parse_flexible_date(booking_raw, dayfirst=True)
                expiry_dt = parse_flexible_date(expiry_raw, dayfirst=True)
                if not booking_dt or not expiry_dt:
                    return None

                # Instalment amount sits right before Expiry date (may have leading or trailing '-')
                if tks[-2] == "-" and len(tks) >= 7:
                    inst_amt_raw = tks[-3]
                    middle_tks = tks[2:-3]
                else:
                    inst_amt_raw = tks[-2]
                    middle_tks = tks[2:-2]

                inst_amount = abs(parse_currency_amount(inst_amt_raw))
                if inst_amount <= 0.0:
                    return None

                # Extract Outstanding Instalment and Tenure from the end of middle_tks (e.g. "4" "6" or "7" "12")
                progress_label = ""
                if len(middle_tks) >= 2 and middle_tks[-1].isdigit() and middle_tks[-2].isdigit():
                    tenure = int(middle_tks[-1])
                    outstanding_inst = int(middle_tks[-2])
                    if 1 <= tenure <= 60 and 0 <= outstanding_inst <= tenure:
                        current_inst = max(1, tenure - outstanding_inst)
                        progress_label = f" ({current_inst}/{tenure})"

                desc = f"EPP Easy Payment Plan{progress_label} - Booked {booking_raw} (Exp {expiry_raw})"
                return {
                    "raw_date": booking_raw,
                    "booking_date": booking_dt,
                    "expiry_raw": expiry_raw,
                    "description": desc,
                    "amount": round(inst_amount, 2),
                    "raw_line": text_line.strip(),
                }

            reached_end_of_statement = False
            for page in pdf.pages:
                if reached_end_of_statement:
                    break
                page_text = decode_cid_text(page.extract_text())
                if not page_text:
                    continue
                if detected_bank is None:
                    detected_bank = detect_uae_bank(page_text)

                raw_lines = [
                    l.strip() for l in page_text.splitlines()
                    if l.strip() and l.strip() not in {"-", "—", "–"}
                ]
                if any("END OF STATEMENT" in rl.upper() for rl in raw_lines):
                    reached_end_of_statement = True
                    # Trim everything after the End of Statement marker on this page
                    cut_idx = next(i for i, rl in enumerate(raw_lines) if "END OF STATEMENT" in rl.upper())
                    raw_lines = raw_lines[:cut_idx]

                # Detect ADCB vector-labeled Page 1 summary stack BEFORE generic line summary extraction:
                # 5-number reconciliation block right above "PREVIOUS BALANCE OUTSTANDING":
                #   [prev_balance, payments_credits, purchases_debits, fees_and_finance_charges, new_balance]
                # And top-of-page stack right above `new_balance`:
                #   [Statement Date, Payment Due Date] and [Minimum Payment Due, Total Amount Due, Total Outstanding]
                if summary_fees_and_finance is None:
                    for rl_i, rl in enumerate(raw_lines):
                        if "PREVIOUS BALANCE OUTSTANDING" in rl.upper() and rl_i >= 5:
                            block_nums = []
                            for prev_ln in raw_lines[rl_i - 5:rl_i]:
                                m_num = re.match(r'^((?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})$', prev_ln.strip())
                                if m_num:
                                    block_nums.append(parse_currency_amount(m_num.group(1)))
                            if len(block_nums) == 5:
                                prev_b, pay_c, purch_d, fees_f, new_b = block_nums
                                if abs((prev_b - pay_c + purch_d + fees_f) - new_b) <= 0.05:
                                    if fees_f > 0:
                                        summary_fees_and_finance = round(fees_f, 2)
                                    if statement_summary["current_balance"] is None and new_b >= 0:
                                        statement_summary["current_balance"] = round(new_b, 2)
                                    # Parse ADCB top header block (dates + Min Due / Total Amount Due / Total Outstanding)
                                    top_lines = raw_lines[:rl_i - 5]
                                    top_dates = []
                                    top_amts = []
                                    for tl in top_lines:
                                        for dm in DATE_TOKEN_RE.findall(tl):
                                            dt_val = parse_flexible_date(dm, dayfirst=True)
                                            if dt_val:
                                                top_dates.append(dt_val)
                                        for am in AMT_TOKEN_RE.findall(tl):
                                            top_amts.append(abs(parse_currency_amount(am)))
                                    if len(top_dates) >= 2 and statement_summary["payment_due_date"] is None:
                                        statement_summary["payment_due_date"] = top_dates[1]
                                    nb_idx = next((k for k, v in enumerate(top_amts) if abs(v - new_b) <= 0.02), None)
                                    if nb_idx is not None:
                                        if nb_idx >= 1 and statement_summary["total_due"] is None and top_amts[nb_idx - 1] >= 0:
                                            statement_summary["total_due"] = round(top_amts[nb_idx - 1], 2)
                                        if nb_idx >= 2 and statement_summary["min_due"] is None and top_amts[nb_idx - 2] >= 0:
                                            statement_summary["min_due"] = round(top_amts[nb_idx - 2], 2)
                            break

                # Extract statement summary (Payment Due Date, Total Payment Due, Min Due)
                # Try bordered summary tables first for exact column alignment (FAB, Ajman, EI, HSBC), then text lines
                extract_summary_from_tables(page)
                extract_summary_from_lines(raw_lines)

                # Collect any Mashreq / UAE Deal Summary EPP installment rows and ADCB undated installment plans
                for rl_i, rl in enumerate(raw_lines):
                    deal_info = try_parse_epp_deal_line(rl)
                    if deal_info:
                        epp_raw_deals.append(deal_info)
                    nxt_rl = raw_lines[rl_i + 1] if rl_i + 1 < len(raw_lines) else ""
                    adcb_inst = try_parse_adcb_installment_line(rl, nxt_rl)
                    if adcb_inst:
                        adcb_installments.append(adcb_inst)
                    # Capture ADCB statement billing date from "05/11/2026 NEW BALANCE OUTSTANDING 9273.88"
                    if statement_billing_date is None and "NEW BALANCE OUTSTANDING" in rl.upper():
                        nb_tks = rl.split()
                        if nb_tks:
                            nb_dt = parse_flexible_date(nb_tks[0], dayfirst=True)
                            if nb_dt:
                                statement_billing_date = nb_dt

                merged_lines: List[str] = []
                pending_prefix_lines: List[str] = []
                pending_amt_prefix_line: Optional[str] = None
                seen_tx_section = False
                idx = 0

                def is_date_start(tokens_list: List[str]) -> bool:
                    if not tokens_list:
                        return False
                    # Format 1: "31" "OCT"
                    if tokens_list[0].isdigit() and len(tokens_list) > 1 and tokens_list[1].upper() in MONTHS_LIST:
                        return True
                    # Format 2: "31/10/2026" or "31-OCT-2026"
                    if parse_flexible_date(tokens_list[0]):
                        return True
                    return False

                def get_date_line_parts(tokens_list: List[str]):
                    """Split a date-start line into (prefix_tokens, desc_tokens, amt_tokens)."""
                    s_idx = 0
                    if tokens_list[0].isdigit() and len(tokens_list) > 1 and tokens_list[1].upper() in MONTHS_LIST:
                        s_idx = 2
                        if len(tokens_list) > 2 and re.match(r'^(19|20)\d{2}$', tokens_list[2]):
                            s_idx = 3
                        if len(tokens_list) > s_idx + 1 and tokens_list[s_idx].isdigit() and tokens_list[s_idx + 1].upper() in MONTHS_LIST:
                            s_idx += 2
                            if len(tokens_list) > s_idx and re.match(r'^(19|20)\d{2}$', tokens_list[s_idx]):
                                s_idx += 1
                    elif parse_flexible_date(tokens_list[0]):
                        s_idx = 1
                        if len(tokens_list) >= 2 and parse_flexible_date(tokens_list[1]):
                            s_idx = 2

                    e_idx = len(tokens_list)
                    lt = tokens_list[-1].upper()
                    if lt in ["DR", "CR", "DR.", "CR.", "-"] and len(tokens_list) >= 2:
                        e_idx = len(tokens_list) - 2
                    elif parse_currency_amount(tokens_list[-1]) != 0 and ("." in tokens_list[-1] or "," in tokens_list[-1]):
                        e_idx = len(tokens_list) - 1

                    # Include reference/auth token inside prefix so prepended text lands in description
                    if s_idx < e_idx:
                        t_digits = re.sub(r'\D', '', tokens_list[s_idx])
                        if len(t_digits) >= 6 or tokens_list[s_idx].startswith("00"):
                            s_idx += 1

                    return tokens_list[:s_idx], tokens_list[s_idx:e_idx], tokens_list[e_idx:]

                def is_tiny_or_location_only(desc_tokens: List[str]) -> bool:
                    if not desc_tokens:
                        return True
                    joined = " ".join(desc_tokens).upper()
                    if joined in {"ARE", "UAE", "USA", "GBR", "DUBAI ARE", "ABUDHABI ARE", "ABU DHABI ARE", "SHARJAH ARE", "AJMAN ARE"}:
                        return True
                    return len(desc_tokens) <= 1 and len(joined) <= 4

                def looks_like_wrapped_merchant_line(text_line: str) -> bool:
                    if not text_line or len(text_line) > 85:
                        return False
                    if is_non_merchant_header_or_footer(text_line):
                        return False
                    if len(re.findall(r'[A-Za-z]', text_line)) < 3:
                        return False
                    tks = text_line.split()
                    # Avoid capturing lines that end with a currency amount
                    lt = tks[-1].upper()
                    if lt in ["DR", "CR", "DR.", "CR."] or (parse_currency_amount(tks[-1]) > 0 and "." in tks[-1]):
                        return False
                    return True

                while idx < len(raw_lines):
                    line = raw_lines[idx]

                    # Skip statement summary header boxes and their immediate value row(s)
                    if is_summary_header_line(line):
                        pending_prefix_lines = []
                        idx += 1
                        if idx < len(raw_lines):
                            next_line = raw_lines[idx]
                            if len(re.findall(r'[A-Za-z]', next_line)) < 3:
                                idx += 1
                        continue

                    tokens = line.split()
                    if not tokens or not is_date_start(tokens):
                        # Track wrapped merchant lines that appear ABOVE vertically-centered date rows
                        # e.g. "CHEMIST WAREHOUSE BURJ DUBAI UAE" right above "25/09/2026 ... ARE 123.34 Dr"
                        # Also track HSBC CIP rows where description + amount sit on the line ABOVE "14-Nov-26 14-Nov-26"
                        upper_line = line.upper()
                        if any(h in upper_line for h in ["TRANSACTION DATE", "POSTING DATE", "TRANSACTION DETAILS", "PARTICULARS", "DETAILS OF YOUR TRANSACTIONS"]):
                            seen_tx_section = True
                            pending_prefix_lines = []
                            pending_amt_prefix_line = None
                        elif is_non_merchant_header_or_footer(line):
                            pending_prefix_lines = []
                            pending_amt_prefix_line = None
                        elif seen_tx_section and looks_like_wrapped_merchant_line(line):
                            pending_prefix_lines.append(line)
                            pending_amt_prefix_line = None
                            if len(pending_prefix_lines) > 2:
                                pending_prefix_lines = pending_prefix_lines[-2:]
                        elif (
                            seen_tx_section
                            and len(tokens) >= 2
                            and len(re.findall(r'[A-Za-z]', line)) >= 3
                            and (parse_currency_amount(tokens[-1]) != 0 and "." in tokens[-1])
                            and idx + 1 < len(raw_lines)
                            and is_date_start(raw_lines[idx + 1].split())
                        ):
                            pending_amt_prefix_line = line
                            pending_prefix_lines = []
                        else:
                            pending_prefix_lines = []
                            pending_amt_prefix_line = None
                        idx += 1
                        continue

                    seen_tx_section = True

                    # Handle HSBC-style split CIP installment rows where desc+amount sits above a date-only line
                    # e.g. "CIP 451000025748 932.69 932.69" / "14-Nov-26 14-Nov-26" / "23RD OF 48 INSTALLMENT"
                    if pending_amt_prefix_line:
                        p_tks, d_tks, a_tks = get_date_line_parts(tokens)
                        if not d_tks and not a_tks:
                            prev_tks = pending_amt_prefix_line.split()
                            prev_amt = prev_tks[-1]
                            prev_desc = re.sub(
                                r'(?:\s+\d{1,3}(?:,\d{3})*\.\d{2}(?:\s*(?:CR|DR))?)+$',
                                '',
                                " ".join(prev_tks[:-1]),
                                flags=re.IGNORECASE,
                            ).strip()
                            extra_desc = ""
                            if idx + 1 < len(raw_lines):
                                nxt = raw_lines[idx + 1]
                                nxt_tks = nxt.split()
                                if (
                                    not is_date_start(nxt_tks)
                                    and not is_non_merchant_header_or_footer(nxt)
                                    and len(re.findall(r'[A-Za-z]', nxt)) >= 3
                                    and not (nxt_tks and "." in nxt_tks[-1] and parse_currency_amount(nxt_tks[-1]) != 0)
                                ):
                                    extra_desc = nxt
                                    idx += 1
                            line = " ".join(x for x in [" ".join(p_tks), prev_desc, extra_desc, prev_amt] if x)
                            tokens = line.split()
                        pending_amt_prefix_line = None

                    # Prepend any wrapped merchant text that appeared directly above this vertically-centered row
                    if pending_prefix_lines:
                        p_tks, d_tks, a_tks = get_date_line_parts(tokens)
                        # Only attach preceding text when this row's own description looks truncated/tiny/empty
                        # (e.g. "ARE", "DUBAI ARE", or missing) — prevents accidental gluing onto complete rows
                        if is_tiny_or_location_only(d_tks) or len(d_tks) <= 2:
                            line = " ".join(p_tks + pending_prefix_lines + d_tks + a_tks)
                            tokens = line.split()
                        pending_prefix_lines = []

                    last_token = tokens[-1].upper()
                    has_amt = (
                        last_token in ["DR", "CR", "DR.", "CR.", "-"]
                        or (parse_currency_amount(tokens[-1]) != 0 and ("." in tokens[-1] or "," in tokens[-1]))
                    )

                    # Case A: Description wrapped onto next line, and amount is at the end of next line!
                    if not has_amt and idx + 1 < len(raw_lines):
                        next_line = raw_lines[idx + 1]
                        next_tokens = next_line.split()
                        if not is_date_start(next_tokens) and not is_summary_header_line(next_line):
                            line = f"{line} {next_line}"
                            idx += 1
                    # Case A2: HSBC international DCC fee continuation line ("STND PROC. FEE FOR DCC TRNX 1.09 0.05 97.14")
                    elif has_amt and idx + 1 < len(raw_lines) and any(
                        raw_lines[idx + 1].upper().startswith(p)
                        for p in ("STND PROC. FEE", "STANDARD PROC", "PROC. FEE FOR DCC")
                    ):
                        fee_tokens = raw_lines[idx + 1].split()
                        if fee_tokens and "." in fee_tokens[-1] and parse_currency_amount(fee_tokens[-1]) != 0:
                            prefix_without_orig = " ".join(tokens[:-1])
                            line = f"{prefix_without_orig} {fee_tokens[-1]}"
                            tokens = line.split()
                            idx += 1
                    # Case B: Amount was on this line, but wrapped word(s) like "BONUS" is on next line
                    elif has_amt and idx + 1 < len(raw_lines):
                        next_line = raw_lines[idx + 1]
                        next_tokens = next_line.split()
                        _, cur_desc_tokens, _ = get_date_line_parts(tokens)
                        cur_ends_with_country = bool(cur_desc_tokens and cur_desc_tokens[-1].upper() in {"ARE", "UAE", "USA", "GBR"})

                        # Check if next_line actually belongs to the FOLLOWING row (idx + 2) instead of this row!
                        next_belongs_to_following_row = False
                        if idx + 2 < len(raw_lines):
                            following_tokens = raw_lines[idx + 2].split()
                            if is_date_start(following_tokens):
                                _, fol_desc_tokens, _ = get_date_line_parts(following_tokens)
                                if is_tiny_or_location_only(fol_desc_tokens):
                                    next_belongs_to_following_row = True

                        if (
                            not next_belongs_to_following_row
                            and not cur_ends_with_country
                            and not is_date_start(next_tokens)
                            and not is_non_merchant_header_or_footer(next_line)
                            and len(next_tokens) <= 3
                            and not any(parse_currency_amount(w) > 0 for w in next_tokens)
                        ):
                            if last_token in ["DR", "CR", "DR.", "CR."]:
                                prefix = " ".join(tokens[:-2])
                                amt_part = " ".join(tokens[-2:])
                                line = f"{prefix} {next_line} {amt_part}"
                            else:
                                prefix = " ".join(tokens[:-1])
                                amt_part = tokens[-1]
                                line = f"{prefix} {next_line} {amt_part}"
                            idx += 1

                    merged_lines.append(line)
                    idx += 1

                for line in merged_lines:
                    tokens = line.strip().split()
                    if len(tokens) < 3:
                        continue

                    # 1. Date check
                    raw_date = ""
                    parsed_date = None
                    start_idx = 0

                    # Check two/three-token date format: "31" "OCT" or "31" "OCT" "2026"
                    if tokens[0].isdigit() and len(tokens) > 1 and tokens[1].upper() in MONTHS_LIST:
                        if len(tokens) > 2 and re.match(r'^(19|20)\d{2}$', tokens[2]):
                            raw_date = f"{tokens[0]} {tokens[1]} {tokens[2]}"
                            start_idx = 3
                        else:
                            raw_date = f"{tokens[0]} {tokens[1]}"
                            start_idx = 2
                        parsed_date = parse_flexible_date(raw_date)
                        # Check if next tokens are a second date (e.g. posting date: "29" "OCT" ["2026"])
                        if len(tokens) > start_idx + 1 and tokens[start_idx].isdigit() and tokens[start_idx + 1].upper() in MONTHS_LIST:
                            start_idx += 2
                            if len(tokens) > start_idx and re.match(r'^(19|20)\d{2}$', tokens[start_idx]):
                                start_idx += 1
                    # Check single-token date format: "31/10/2026"
                    elif parse_flexible_date(tokens[0]):
                        raw_date = tokens[0]
                        parsed_date = parse_flexible_date(raw_date)
                        start_idx = 1
                        if len(tokens) > 2 and parse_flexible_date(tokens[1]):
                            start_idx = 2

                    if not parsed_date:
                        continue

                    # 2. Amount and Debit/Credit at end of line
                    amt_str = ""
                    tx_type = "debit"
                    idx_end = len(tokens)

                    last_token = tokens[-1].upper()
                    if last_token in ["DR", "CR", "DR.", "CR."]:
                        amt_str = tokens[-2]
                        tx_type = "credit" if "CR" in last_token else "debit"
                        idx_end = len(tokens) - 2
                    elif last_token == "-" and len(tokens) >= 3:
                        # Mashreq / UAE statements print credit amounts with a trailing minus token: "6,030.00 -"
                        amt_str = tokens[-2]
                        tx_type = "credit"
                        idx_end = len(tokens) - 2
                    else:
                        amt_str = tokens[-1]
                        idx_end = len(tokens) - 1
                        if amt_str.startswith("-") or amt_str.endswith("-") or amt_str.startswith("(") or "CR" in amt_str.upper():
                            tx_type = "credit"

                    # Validate amount (must be positive currency amount, not an account number)
                    clean_digits = re.sub(r'\D', '', amt_str)
                    if len(clean_digits) >= 7 and '.' not in amt_str and ',' not in amt_str:
                        continue

                    amount = abs(parse_currency_amount(amt_str))
                    if amount == 0.0:
                        continue

                    # 3. Middle tokens: skip ref / auth numbers at start OR end of description
                    # Only skip leading ref/auth token if another real description word remains (not just an amount/CR)
                    if start_idx + 1 < idx_end:
                        remaining_after = " ".join(tokens[start_idx + 1:idx_end])
                        remaining_no_amts = re.sub(
                            r'\b\d{1,3}(?:,\d{3})*\.\d{2}\b|\b(?:CR|DR)\b',
                            '',
                            remaining_after,
                            flags=re.IGNORECASE,
                        ).strip()
                        t_digits = re.sub(r'\D', '', tokens[start_idx])
                        if len(re.findall(r'[A-Za-z]', remaining_no_amts)) >= 2 and (
                            len(t_digits) >= 6 or tokens[start_idx].startswith("00")
                        ):
                            start_idx += 1
                    if start_idx < idx_end:
                        # Mashreq places a numeric transaction reference right before the amount (e.g. "1728909385")
                        end_tok = tokens[idx_end - 1]
                        if end_tok.isdigit() and len(end_tok) >= 8:
                            idx_end -= 1

                    if start_idx >= idx_end:
                        continue

                    raw_desc = " ".join(tokens[start_idx:idx_end]).strip()
                    clean_desc = re.sub(r'\s+', ' ', raw_desc).strip()
                    # Strip trailing original-currency amount column if statement prints both orig & billing amounts
                    # e.g. "PAYMENT RECEIVED - THANK YOU AED 1,400.00" -> "PAYMENT RECEIVED - THANK YOU"
                    clean_desc = re.sub(
                        r'\s+(?:AED|USD|EUR|GBP|SAR|QAR|OMR|BHD|KWD|INR)\s+[\d,]+\.\d{2}$',
                        '',
                        clean_desc,
                        flags=re.IGNORECASE
                    ).strip()
                    # Strip trailing HSBC-style Original Amount / VAT numeric columns (e.g. "CASHBACK 36.90 CR", "CAREEM 34.39", "DCC 0.95 0.05")
                    clean_desc = re.sub(
                        r'(?:\s+\d{1,3}(?:,\d{3})*\.\d{2}(?:\s*(?:CR|DR))?)+$',
                        '',
                        clean_desc,
                        flags=re.IGNORECASE
                    ).strip()
                    desc_upper = clean_desc.upper()

                    # Stop parsing transactions when reaching footer sections, installments summary table, or terms & conditions
                    if any(stop_phrase in desc_upper for stop_phrase in [
                        "ALL CHEQUES ARE ACCEPTED",
                        "THE BANK RESERVES THE RIGHT",
                        "IN RECEIVING ITEMS FOR DEPOSIT",
                        "ALL ITEMS FOR DEPOSIT ARE RECEIVED",
                        "IMPORTANT NOTICE",
                        "TERMS AND CONDITIONS",
                        "CONDITIONS OF USE",
                    ]):
                        break

                    # Filter out headers, summary boxes, and non-merchant numeric rows (e.g. "278.93")
                    if not is_valid_merchant_desc(clean_desc):
                        continue

                    # If this is an INSTALLMENT PLAN row or header, keep it if it's the charge, but do not parse sub-tables/terms below
                    if any(p in clean_desc.upper() for p in [
                        "PAYMENT RECEIVED", "AUTOPAY PAYMENT", "THANK YOU",
                        "PROFIT AND BONUS", "ACCOUNT PROFIT", "DEPOSIT ACCOUNT PROFIT"
                    ]):
                        tx_type = "credit"

                    fingerprint = compute_transaction_fingerprint(self.card_id, parsed_date, amount, clean_desc)

                    text_line_results.append(ParsedTransaction(
                        raw_date=raw_date,
                        parsed_date=parsed_date,
                        raw_description=raw_desc,
                        cleaned_description=clean_desc,
                        amount=round(amount, 2),
                        transaction_type=tx_type,
                        hash_fingerprint=fingerprint,
                        original_row={"text_line": line.strip()}
                    ))

            # Append any Mashreq / UAE Deal Summary EPP installment rows found across pages
            if epp_raw_deals:
                # Use the statement's latest regular transaction date as the monthly billing date
                # so each statement's EPP installment lands in the current billing period
                billing_date = max((tx.parsed_date for tx in text_line_results), default=None)
                seen_epp_fps = set()
                for deal in epp_raw_deals:
                    tx_date = billing_date or deal["booking_date"]
                    fp = compute_transaction_fingerprint(
                        self.card_id, tx_date, deal["amount"], deal["description"]
                    )
                    if fp in seen_epp_fps:
                        continue
                    seen_epp_fps.add(fp)
                    text_line_results.append(ParsedTransaction(
                        raw_date=tx_date.strftime("%d/%m/%Y"),
                        parsed_date=tx_date,
                        raw_description=deal["description"],
                        cleaned_description=deal["description"],
                        amount=deal["amount"],
                        transaction_type="debit",
                        hash_fingerprint=fp,
                        original_row={"deal_summary_line": deal["raw_line"]},
                    ))

            # Append any ADCB undated installment schedule rows (CREDIT CARD LOAN / PERSONAL PAYMENT PLAN)
            if adcb_installments:
                billing_date = statement_billing_date or max((tx.parsed_date for tx in text_line_results), default=None)
                if billing_date is None:
                    from datetime import date as _date
                    billing_date = _date.today()
                seen_adcb_fps = set()
                for inst in adcb_installments:
                    fp = compute_transaction_fingerprint(
                        self.card_id, billing_date, inst["amount"], inst["description"]
                    )
                    if fp in seen_adcb_fps:
                        continue
                    seen_adcb_fps.add(fp)
                    text_line_results.append(ParsedTransaction(
                        raw_date=billing_date.strftime("%d/%m/%Y"),
                        parsed_date=billing_date,
                        raw_description=inst["raw_line"],
                        cleaned_description=inst["description"],
                        amount=inst["amount"],
                        transaction_type="debit",
                        hash_fingerprint=fp,
                        original_row={"adcb_installment_line": inst["raw_line"]},
                    ))

            # Reconcile unitemized statement-level Fees & Finance Charges (e.g. ADCB prints total "Fees and Finance Charges (+)"
            # in the Page 1 summary box even when installment interest is not printed as its own ledger row)
            if summary_fees_and_finance is not None and summary_fees_and_finance > 0:
                itemized_fees = sum(
                    tx.amount for tx in text_line_results
                    if tx.transaction_type == "debit" and FINANCE_ITEM_RE.search(tx.cleaned_description or "")
                )
                unitemized_gap = round(summary_fees_and_finance - itemized_fees, 2)
                if unitemized_gap >= 0.05:
                    fee_date = statement_billing_date or max((tx.parsed_date for tx in text_line_results), default=None)
                    if fee_date is None:
                        from datetime import date as _date
                        fee_date = _date.today()
                    fee_desc = "Finance Charges / Interest (Statement Summary)"
                    fee_fp = compute_transaction_fingerprint(self.card_id, fee_date, unitemized_gap, fee_desc)
                    text_line_results.append(ParsedTransaction(
                        raw_date=fee_date.strftime("%d/%m/%Y"),
                        parsed_date=fee_date,
                        raw_description=fee_desc,
                        cleaned_description=fee_desc,
                        amount=unitemized_gap,
                        transaction_type="debit",
                        hash_fingerprint=fee_fp,
                        original_row={"summary_reconciliation": f"Fees & Finance Summary {summary_fees_and_finance:.2f} - Itemized {itemized_fees:.2f}"},
                    ))

            # If Smart Text-Line Extraction found transactions (or EPP/ADCB installment deals), it captures ALL rows cleanly!
            if len(text_line_results) >= 2 or (len(text_line_results) >= 1 and (len(epp_raw_deals) > 0 or len(adcb_installments) > 0)):
                results = text_line_results
                method_used = "text_stream"
                detected_headers = ["Transaction Date", "Posting Date / Ref", "Description", "Amount (Dr/Cr)"]
                best_col_map = {"date": 0, "description": 2, "amount": 3}
            else:
                # Strategy 2: Explicit Table Detection for grid-based PDF statements
                candidate_tables: List[List[List[str]]] = []
                for page in pdf.pages:
                    for table in (page.extract_tables() or []):
                        cleaned_t: List[List[str]] = []
                        for row in table:
                            if row and any(cell for cell in row):
                                cleaned_t.append([decode_cid_text(str(c or "")).strip() for c in row])
                        if len(cleaned_t) >= 2:
                            candidate_tables.append(cleaned_t)

                scored_tables = []
                for t_idx, table in enumerate(candidate_tables):
                    best_h_idx = 0
                    best_h_score = -1
                    best_cmap: Dict[str, Optional[int]] = {}

                    for idx in range(min(5, len(table))):
                        row = table[idx]
                        normalized_row = [" ".join(str(c or "").replace("\n", " ").split()) for c in row]
                        cmap = csv_helper.identify_columns(normalized_row)
                        score = 0
                        if cmap["date"] is not None:
                            score += 5
                        if cmap["description"] is not None:
                            score += 10
                        if cmap["amount"] is not None or (cmap["debit"] is not None and cmap["credit"] is not None):
                            score += 5

                        if score > best_h_score:
                            best_h_score = score
                            best_h_idx = idx
                            best_cmap = cmap

                    data_rows = table[best_h_idx + 1:]
                    best_cmap = csv_helper.infer_columns_from_rows(data_rows, best_cmap)
                    d_col = best_cmap.get("date")
                    amt_col = best_cmap.get("amount")
                    desc_col = best_cmap.get("description")

                    valid_tx_count = 0
                    for r in data_rows:
                        if d_col is not None and d_col < len(r) and parse_flexible_date(r[d_col]):
                            if amt_col is not None and amt_col < len(r):
                                val = parse_currency_amount(r[amt_col])
                                if val > 0:
                                    valid_tx_count += 1

                    multiplier = 3.0 if (desc_col is not None) else 1.0
                    table_score = valid_tx_count * multiplier

                    scored_tables.append({
                        "table_index": t_idx,
                        "score": table_score,
                        "valid_tx_count": valid_tx_count,
                        "header_idx": best_h_idx,
                        "headers": [" ".join(str(c or "").replace("\n", " ").split()) for c in table[best_h_idx]],
                        "col_map": best_cmap,
                        "data_rows": data_rows,
                    })

                scored_tables.sort(key=lambda x: x["score"], reverse=True)

                if scored_tables and scored_tables[0]["score"] > 2.0:
                    top_table = scored_tables[0]
                    detected_headers = top_table["headers"]
                    best_col_map = top_table["col_map"]
                    target_col_count = len(top_table["headers"])

                    for item in scored_tables:
                        if item["score"] > 0 and len(item["headers"]) == target_col_count:
                            combined_data_rows.extend(item["data_rows"])

                    date_col = best_col_map.get("date")
                    desc_col = best_col_map.get("description")
                    amt_col = best_col_map.get("amount")

                    for row in combined_data_rows:
                        if not row:
                            continue

                        raw_date = row[date_col].strip() if date_col is not None and date_col < len(row) else ""
                        parsed_date = parse_flexible_date(raw_date)
                        if not parsed_date:
                            continue

                        raw_desc = str(row[desc_col] or "").strip() if desc_col is not None and desc_col < len(row) else ""
                        clean_desc = re.sub(r'\s+', ' ', raw_desc).strip()
                        desc_upper = clean_desc.upper()

                        if any(stop_phrase in desc_upper for stop_phrase in [
                            "ALL CHEQUES ARE ACCEPTED",
                            "THE BANK RESERVES THE RIGHT",
                            "IN RECEIVING ITEMS FOR DEPOSIT",
                            "ALL ITEMS FOR DEPOSIT ARE RECEIVED",
                            "IMPORTANT NOTICE",
                            "TERMS AND CONDITIONS",
                            "CONDITIONS OF USE",
                        ]):
                            break

                        if not is_valid_merchant_desc(clean_desc):
                            continue

                        raw_amt = row[amt_col] if amt_col is not None and amt_col < len(row) else "0.0"
                        amount = abs(parse_currency_amount(raw_amt))
                        if amount == 0.0:
                            continue

                        raw_amt_upper = str(raw_amt).upper().strip()
                        desc_upper = clean_desc.upper()

                        if raw_amt_upper.endswith("DR") or " DR" in raw_amt_upper:
                            tx_type = "debit"
                        elif raw_amt_upper.endswith("CR") or " CR" in raw_amt_upper or "-" in raw_amt_upper or any(p in desc_upper for p in ["PAYMENT", "AUTOPAY", "REFUND", "RETURN"]):
                            tx_type = "credit"
                        else:
                            tx_type = "debit"

                        fingerprint = compute_transaction_fingerprint(self.card_id, parsed_date, amount, clean_desc)

                        results.append(ParsedTransaction(
                            raw_date=raw_date,
                            parsed_date=parsed_date,
                            raw_description=raw_desc,
                            cleaned_description=clean_desc,
                            amount=round(amount, 2),
                            transaction_type=tx_type,
                            hash_fingerprint=fingerprint,
                            original_row={"table_row": " | ".join(row)}
                        ))

                # Deduplicate transactions if same table was extracted by multiple strategies
                seen_fingerprints = set()
                unique_results: List[ParsedTransaction] = []
                for tx in results:
                    if tx.hash_fingerprint not in seen_fingerprints:
                        seen_fingerprints.add(tx.hash_fingerprint)
                        unique_results.append(tx)
                results = unique_results

            # Strategy B: Fallback to line text regex if no structured table could be parsed or too few found
            if len(results) < 2:
                method_used = "regex_lines"
                results = []

                # Matches:
                # 1. Date (e.g. 09/10/2026 or 11-Oct-2026)
                # 2. Optional posting date (e.g. 11/10/2026)
                # 3. Optional reference number (e.g. 00000000000121940537673)
                # 4. Merchant description (e.g. EXPRESS AL MADINA HMKT DUBAI ARE)
                # 5. Amount (e.g. 100.44 Dr or 300.00 or -4,700.00 Cr)
                line_regex = re.compile(
                    r'^(\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|[A-Za-z]{3}\s+\d{1,2}(?:,?\s+\d{4})?)\s+'
                    r'(?:\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\s+)?'
                    r'(?:\d{8,35}\s+)?'
                    r'(.+?)\s+'
                    r'([-(]?\$?\d{1,3}(?:,\d{3})*\.\d{2}[)]?\s*(?:CR|DR|Cr|Dr)?)$'
                )

                for page in pdf.pages:
                    text = page.extract_text()
                    if not text:
                        continue

                    for line in text.splitlines():
                        line_clean = line.strip()
                        if not line_clean:
                            continue

                        match = line_regex.match(line_clean)
                        if match:
                            raw_date = match.group(1).strip()
                            raw_desc = match.group(2).strip()
                            raw_amt = match.group(3).strip()

                            parsed_date = parse_flexible_date(raw_date)
                            if not parsed_date:
                                continue

                            amount = abs(parse_currency_amount(raw_amt))
                            if amount == 0.0:
                                continue

                            clean_desc = re.sub(r'\s+', ' ', raw_desc).strip()
                            desc_upper = clean_desc.upper()

                            if not is_valid_merchant_desc(clean_desc):
                                continue

                            if any(stop_phrase in desc_upper for stop_phrase in [
                                "ALL CHEQUES ARE ACCEPTED",
                                "THE BANK RESERVES THE RIGHT",
                                "IN RECEIVING ITEMS FOR DEPOSIT",
                                "ALL ITEMS FOR DEPOSIT ARE RECEIVED",
                                "IMPORTANT NOTICE",
                                "TERMS AND CONDITIONS",
                                "CONDITIONS OF USE",
                            ]):
                                break

                            raw_amt_upper = raw_amt.upper()
                            tx_type = "debit"

                            if raw_amt_upper.endswith("CR") or "CR" in raw_amt_upper or "-" in raw_amt or any(p in desc_upper for p in ["PAYMENT", "AUTOPAY", "REFUND"]):
                                tx_type = "credit"

                            fingerprint = compute_transaction_fingerprint(self.card_id, parsed_date, amount, clean_desc)

                            results.append(ParsedTransaction(
                                raw_date=raw_date,
                                parsed_date=parsed_date,
                                raw_description=raw_desc,
                                cleaned_description=clean_desc,
                                amount=round(amount, 2),
                                transaction_type=tx_type,
                                hash_fingerprint=fingerprint,
                                original_row={"text_line": line_clean}
                            ))

        # Always exclude consecutive equal-amount same-date Credit+Debit contra pairs
        # (e.g., Ajman Bank 'SPECIAL DEPOSIT ACCOUNT PROFIT AND BONUS Cr' + 'MURABAHA FINANCE PAYMENT DUE Dr')
        results, offsetting_pairs_excluded = filter_offsetting_contra_pairs(results)

        meta = {
            "format": "pdf",
            "method": method_used,
            "total_pages": total_pages,
            "total_rows_parsed": len(results),
            "offsetting_pairs_excluded": offsetting_pairs_excluded,
            "column_mapping": best_col_map,
            "headers": detected_headers,
            "raw_rows": combined_data_rows[:250],
            "was_encrypted": was_encrypted,
            "detected_bank": detected_bank,
            "statement_summary": statement_summary,
        }

        return results, meta
