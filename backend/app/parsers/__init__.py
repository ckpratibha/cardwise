import os
from typing import List, Dict, Any, Tuple, Optional
from .base import ParsedTransaction
from .csv_parser import CSVStatementParser
from .excel_parser import ExcelStatementParser
from .pdf_parser import PDFStatementParser, PasswordRequiredError, InvalidPasswordError

def parse_statement(
    file_bytes: bytes,
    filename: str,
    card_id: int,
    password: Optional[str] = None
) -> Tuple[List[ParsedTransaction], Dict[str, Any]]:
    """
    Unified entry point for parsing credit card statements in CSV, XLSX/XLS, or PDF formats.
    Supports password-protected PDFs.
    """
    ext = os.path.splitext(filename)[1].lower()

    if ext in [".csv", ".txt", ".tsv"]:
        parser = CSVStatementParser(card_id)
        return parser.parse(file_bytes)
    elif ext in [".xlsx", ".xls"]:
        parser = ExcelStatementParser(card_id)
        return parser.parse(file_bytes)
    elif ext == ".pdf":
        parser = PDFStatementParser(card_id, password=password)
        return parser.parse(file_bytes)
    else:
        raise ValueError(f"Unsupported file format: {ext}. Supported formats are .csv, .xlsx, .xls, .pdf")
