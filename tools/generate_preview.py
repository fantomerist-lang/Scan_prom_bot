from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scan_prom_bot.pdf_report import render_scan_report
from scan_prom_bot.scraper import ScanResult, SellerProduct


def main() -> None:
    products = [
        SellerProduct(
            name=f"Демонстрационный активный товар {index}: название позиции продавца Prom.ua",
            price=95 + index * 13.45,
            currency="UAH",
            sku=f"SKU-{index:03d}",
            url=f"https://example.prom.ua/ua/p{100000 + index}-demo-product.html",
            seller_name="Демонстрационный продавец",
            availability="http://schema.org/InStock",
        )
        for index in range(1, 34)
    ]
    scan = ScanResult(
        source_url="https://example.prom.ua/ua/",
        catalog_url="https://example.prom.ua/ua/product_list",
        seller_name="Демонстрационный продавец",
        products=products,
        pages_scanned=3,
        stopped_reason="Каталог закончился: следующая страница пуста.",
        scanned_at=datetime.now(ZoneInfo("Europe/Kyiv")),
    )
    render_scan_report(scan, Path("preview-scan-prom-bot.pdf"))


if __name__ == "__main__":
    main()
