import tempfile, unittest
from decimal import Decimal
from pathlib import Path
from watchtower.exporter import export_excel
from watchtower.models import Listing
from watchtower.parser import parse_price, parse_search
from watchtower.storage import Storage

FIXTURE = Path(__file__).parent / "fixtures" / "search.html"

class ParserTests(unittest.TestCase):
    def test_fixture_dedupes_and_parses(self):
        listings = parse_search(FIXTURE.read_text(encoding="utf-8"), query="iphone")
        self.assertEqual([l.id for l in listings], ["111", "xyz789"])
        self.assertEqual(listings[0].price, Decimal("1299"))
        self.assertEqual(listings[0].location, "Warszawa, Mokotów")
        self.assertEqual(listings[1].price, Decimal("850.50"))
    def test_prices(self):
        self.assertEqual(parse_price("za darmo"), Decimal("0"))
        self.assertIsNone(parse_price("do negocjacji"))

class StorageTests(unittest.TestCase):
    def test_new_then_price_drop_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            db, xlsx = Path(tmp)/"w.db", Path(tmp)/"w.xlsx"
            item = Listing("1", "Telefon", "https://olx.pl/x", Decimal("1000"), "Warszawa", "tel")
            with Storage(db) as storage:
                self.assertEqual([e.kind for e in storage.record([item])], ["new"])
                cheaper = Listing("1", "Telefon", "https://olx.pl/x", Decimal("900"), "Warszawa", "tel")
                events = storage.record([cheaper])
                self.assertEqual(events[0].kind, "price_drop")
                self.assertEqual(events[0].old_price, Decimal("1000"))
                self.assertEqual(storage.record([cheaper]), [])
                self.assertTrue(export_excel(storage, xlsx).exists())
                self.assertEqual(len(storage.history()), 2)

if __name__ == "__main__":
    unittest.main()
