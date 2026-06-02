from __future__ import annotations

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from scan_prom_bot.pdf_report import render_scan_report
from scan_prom_bot.scraper import ScanResult, SellerProduct


class PdfReportTests(unittest.TestCase):
    def test_render_scan_report(self) -> None:
        products = [
            SellerProduct(
                name="Активний товар",
                price=125.5,
                currency="UAH",
                sku="SKU-1",
                url="https://seller.prom.ua/ua/p123-active.html",
                seller_name="Тестовий продавець",
                availability="http://schema.org/InStock",
            )
        ]
        scan = ScanResult(
            source_url="https://seller.prom.ua/ua/",
            catalog_url="https://seller.prom.ua/ua/product_list",
            seller_name="Тестовий продавець",
            products=products,
            pages_scanned=1,
            stopped_reason="Каталог закончился.",
            scanned_at=datetime.now(ZoneInfo("Europe/Kyiv")),
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            path = render_scan_report(scan, Path(temp_dir) / "report.pdf")
            data = path.read_bytes()
        self.assertTrue(data.startswith(b"%PDF"))
        self.assertGreater(len(data), 1000)


if __name__ == "__main__":
    unittest.main()

