"""Excel export of current listings and full price history."""
from __future__ import annotations
from pathlib import Path
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from .storage import Storage

def _sheet(wb, title, rows, columns):
    ws = wb.create_sheet(title)
    ws.append([label for _, label in columns])
    for cell in ws[1]: cell.font = Font(bold=True)
    for row in rows:
        ws.append([row.get(key) for key, _ in columns])
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for i, (_, label) in enumerate(columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(14, min(60, len(label) + 18))
    return ws

def export_excel(storage: Storage, path: str | Path) -> Path:
    out = Path(path); out.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook(); wb.remove(wb.active)
    _sheet(wb, "Listings", storage.all_listings(), [
        ("id","ID"),("title","Title"),("price","Price (PLN)"),("location","Location"),
        ("query","Query"),("url","URL"),("first_seen","First seen"),("last_seen","Last seen")])
    _sheet(wb, "Price history", storage.history(), [
        ("listing_id","ID"),("title","Title"),("price","Price (PLN)"),("seen_at","Seen at")])
    wb.save(out)
    return out
