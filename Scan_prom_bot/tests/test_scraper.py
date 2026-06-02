from __future__ import annotations

import unittest

from scan_prom_bot.scraper import (
    FetchResponse,
    ScanError,
    SellerScanner,
    catalog_page_url,
    catalog_url_for_store,
    parse_storefront_page,
    validate_public_url,
)


HTML = """
<html>
  <footer>Сайт створений на маркетплейсі Prom.ua</footer>
  <script type="application/ld+json">
    {"@context":"http://schema.org","@type":"Organization","name":"Тестовий продавець"}
  </script>
  <script type="application/ld+json">
    {
      "@context":"http://schema.org",
      "@type":"Product",
      "name":"Активний товар",
      "sku":"SKU-1",
      "offers":{
        "@type":"Offer",
        "availability":"http://schema.org/InStock",
        "price":"125.50",
        "priceCurrency":"UAH",
        "url":"/ua/p123-active.html",
        "seller":{"@type":"Organization","name":"Тестовий продавець"}
      }
    }
  </script>
  <script type="application/ld+json">
    {
      "@context":"http://schema.org",
      "@type":"Product",
      "name":"Неактивний товар",
      "offers":{
        "@type":"Offer",
        "availability":"http://schema.org/OutOfStock",
        "price":"99",
        "url":"/ua/p124-disabled.html"
      }
    }
  </script>
</html>
"""


def _active_html(product_id: int, name: str) -> str:
    return f"""
    <html>
      <footer>Сайт створений на маркетплейсі Prom.ua</footer>
      <script type="application/ld+json">
        {{"@context":"http://schema.org","@type":"Organization","name":"Продавець"}}
      </script>
      <script type="application/ld+json">
        {{
          "@context":"http://schema.org",
          "@type":"Product",
          "name":"{name}",
          "offers":{{
            "@type":"Offer",
            "availability":"http://schema.org/InStock",
            "price":"100",
            "url":"/ua/p{product_id}-item.html"
          }}
        }}
      </script>
    </html>
    """


class _FakeFetcher:
    def fetch(self, url: str) -> FetchResponse:
        if url.endswith("/page_2"):
            return FetchResponse(url=url, html=_active_html(2, "Другий товар"))
        if url.endswith("/page_3"):
            return FetchResponse(url=url, html=_active_html(2, "Другий товар"))
        return FetchResponse(url=url, html=_active_html(1, "Перший товар"))


class ScraperTests(unittest.TestCase):
    def test_parse_storefront_page_keeps_only_active_offers(self) -> None:
        seller, products = parse_storefront_page(HTML, "https://seller.prom.ua/ua/product_list")
        self.assertEqual(seller, "Тестовий продавець")
        self.assertEqual(len(products), 1)
        self.assertEqual(products[0].name, "Активний товар")
        self.assertEqual(products[0].price, 125.5)
        self.assertEqual(products[0].sku, "SKU-1")
        self.assertEqual(products[0].url, "https://seller.prom.ua/ua/p123-active.html")

    def test_catalog_urls(self) -> None:
        self.assertEqual(
            catalog_url_for_store("https://seller.prom.ua/ua/"),
            "https://seller.prom.ua/ua/product_list",
        )
        self.assertEqual(
            catalog_page_url("https://seller.prom.ua/ua/product_list/page_9", 3),
            "https://seller.prom.ua/ua/product_list/page_3",
        )

    def test_private_ip_is_rejected(self) -> None:
        with self.assertRaises(ScanError):
            validate_public_url("http://127.0.0.1/private")

    def test_scan_stops_when_next_page_repeats_products(self) -> None:
        scan = SellerScanner(
            fetcher=_FakeFetcher(),
            max_pages=10,
            request_delay_seconds=0,
        ).scan("https://example.com/ua/")
        self.assertEqual(len(scan.products), 2)
        self.assertEqual(scan.pages_scanned, 3)
        self.assertIn("повторяет товары", scan.stopped_reason)


if __name__ == "__main__":
    unittest.main()
