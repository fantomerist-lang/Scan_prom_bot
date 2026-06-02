from __future__ import annotations

import html as html_module
import http.client
import ipaddress
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Iterable
from zoneinfo import ZoneInfo


USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 Chrome/124 Safari/537.36"
)
URL_RE = re.compile(r"https?://[^\s<>]+", re.I)
PRODUCT_PATH_RE = re.compile(r"/(?:ua/)?[pm](?:-\d+)?-(?:[^/]*-)?(\d+)[^/]*\.html", re.I)
SIMPLE_PRODUCT_PATH_RE = re.compile(r"/(?:ua/)?p(\d+)-[^/]+\.html", re.I)
JSON_LD_RE = re.compile(
    r"<script[^>]+type=[\"']application/ld\+json[\"'][^>]*>(.*?)</script>",
    re.I | re.S,
)


class ScanError(RuntimeError):
    """Expected seller scan error suitable for a Telegram reply."""


@dataclass(frozen=True)
class FetchResponse:
    url: str
    html: str


@dataclass(frozen=True)
class SellerProduct:
    name: str
    price: float
    currency: str
    sku: str
    url: str
    seller_name: str
    availability: str


@dataclass(frozen=True)
class ScanResult:
    source_url: str
    catalog_url: str
    seller_name: str
    products: list[SellerProduct]
    pages_scanned: int
    stopped_reason: str
    scanned_at: datetime


def extract_first_url(text: str) -> str | None:
    match = URL_RE.search(text or "")
    if not match:
        return None
    return match.group(0).rstrip(".,);]}>")


def validate_public_url(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme.lower() not in {"http", "https"}:
        raise ScanError("Поддерживаются только ссылки http:// и https://.")
    if not parts.hostname:
        raise ScanError("В ссылке не найден домен.")
    if parts.username or parts.password:
        raise ScanError("Ссылки с логином или паролем не поддерживаются.")
    try:
        port = parts.port
    except ValueError as error:
        raise ScanError("В ссылке указан некорректный порт.") from error
    if port not in {None, 80, 443}:
        raise ScanError("Разрешены только стандартные порты 80 и 443.")

    hostname = parts.hostname.rstrip(".").lower()
    if hostname == "localhost" or hostname.endswith(".localhost"):
        raise ScanError("Локальные адреса запрещены.")
    try:
        addresses = socket.getaddrinfo(hostname, port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        raise ScanError(f"Не удалось найти домен {hostname}.") from error
    if not addresses:
        raise ScanError(f"Не удалось найти IP-адрес домена {hostname}.")
    for item in addresses:
        address = item[4][0].split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(address)
        except ValueError as error:
            raise ScanError("Домен вернул некорректный IP-адрес.") from error
        if not ip.is_global:
            raise ScanError("Локальные и служебные IP-адреса запрещены.")
    return urllib.parse.urlunsplit(parts)


class _PublicOnlyRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class SafeHtmlFetcher:
    def __init__(self, timeout_seconds: float = 25, attempts: int = 2) -> None:
        self.timeout_seconds = timeout_seconds
        self.attempts = attempts
        self.opener = urllib.request.build_opener(_PublicOnlyRedirectHandler())

    def fetch(self, url: str) -> FetchResponse:
        safe_url = validate_public_url(url)
        request = urllib.request.Request(
            safe_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept-Language": "uk-UA,uk;q=0.9,ru;q=0.8,en;q=0.7",
                "Accept": "text/html,application/xhtml+xml",
            },
        )
        for attempt in range(self.attempts):
            try:
                with self.opener.open(request, timeout=self.timeout_seconds) as response:
                    final_url = validate_public_url(response.geturl())
                    raw = response.read()
                    charset = response.headers.get_content_charset() or "utf-8"
                    return FetchResponse(
                        url=final_url,
                        html=raw.decode(charset, errors="replace"),
                    )
            except (TimeoutError, urllib.error.URLError, http.client.IncompleteRead) as error:
                if attempt == self.attempts - 1:
                    if isinstance(error, http.client.IncompleteRead) and error.partial:
                        return FetchResponse(
                            url=safe_url,
                            html=error.partial.decode("utf-8", errors="replace"),
                        )
                    raise ScanError(f"Не удалось загрузить страницу продавца: {error}") from error
                time.sleep(0.5 * (attempt + 1))
        raise ScanError("Не удалось загрузить страницу продавца.")


def _walk(value: Any) -> Iterable[Any]:
    yield value
    if isinstance(value, list):
        for item in value:
            yield from _walk(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _walk(item)


def _json_ld_items(page_html: str) -> Iterable[dict[str, Any]]:
    for match in JSON_LD_RE.finditer(page_html):
        raw = html_module.unescape(match.group(1).strip())
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            continue
        for item in _walk(payload):
            if isinstance(item, dict):
                yield item


def _organization_name(page_html: str) -> str:
    for item in _json_ld_items(page_html):
        if item.get("@type") == "Organization" and item.get("name"):
            return " ".join(str(item["name"]).split())
    return ""


def _offer_items(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
    elif isinstance(value, list):
        for item in value:
            if isinstance(item, dict):
                yield item


def _price(value: Any) -> float | None:
    try:
        result = float(str(value).replace(" ", "").replace(",", "."))
    except (TypeError, ValueError):
        return None
    return result if result > 0 else None


def _is_in_stock(availability: Any) -> bool:
    return str(availability or "").strip().lower().endswith("instock")


def parse_storefront_page(page_html: str, base_url: str) -> tuple[str, list[SellerProduct]]:
    organization = _organization_name(page_html)
    products: list[SellerProduct] = []
    seen: set[str] = set()
    for item in _json_ld_items(page_html):
        if item.get("@type") != "Product":
            continue
        name = " ".join(str(item.get("name") or "").split())
        if not name:
            continue
        for offer in _offer_items(item.get("offers")):
            availability = str(offer.get("availability") or "")
            price = _price(offer.get("price") or offer.get("lowPrice"))
            if not _is_in_stock(availability) or price is None:
                continue
            raw_url = str(offer.get("url") or item.get("url") or "").strip()
            if not raw_url:
                continue
            product_url = urllib.parse.urljoin(base_url, raw_url)
            key = product_url.casefold()
            if key in seen:
                continue
            seen.add(key)
            seller = offer.get("seller") or {}
            seller_name = ""
            if isinstance(seller, dict):
                seller_name = " ".join(str(seller.get("name") or "").split())
            products.append(
                SellerProduct(
                    name=name,
                    price=price,
                    currency=str(offer.get("priceCurrency") or "UAH").strip() or "UAH",
                    sku=" ".join(str(item.get("sku") or "").split()),
                    url=product_url,
                    seller_name=seller_name or organization,
                    availability=availability,
                )
            )
    return organization or (products[0].seller_name if products else ""), products


def looks_like_prom_storefront(page_html: str, final_url: str) -> bool:
    host = (urllib.parse.urlsplit(final_url).hostname or "").lower()
    lowered = page_html.lower()
    return (
        host == "prom.ua"
        or host.endswith(".prom.ua")
        or "prom.ua" in lowered
        or "сайт створений на маркетплейсі" in lowered
        or "сайт создан на маркетплейсе" in lowered
    )


def _origin(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, "", "", ""))


def catalog_url_for_store(store_url: str) -> str:
    parts = urllib.parse.urlsplit(store_url)
    path = parts.path or "/"
    match = re.search(r"(?P<prefix>/(?:ua|ru)?/?product_list)(?:/page_\d+)?", path, re.I)
    if match:
        catalog_path = match.group("prefix")
    else:
        language = "ru" if path.startswith("/ru/") or path == "/ru" else "ua"
        catalog_path = f"/{language}/product_list"
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, catalog_path, "", ""))


def catalog_page_url(catalog_url: str, page_number: int) -> str:
    parts = urllib.parse.urlsplit(catalog_url)
    path = re.sub(r"/page_\d+/?$", "", parts.path.rstrip("/"), flags=re.I)
    if page_number > 1:
        path = f"{path}/page_{page_number}"
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _parse_apollo(page_html: str) -> dict[str, Any] | None:
    marker = "window.ApolloCacheState = "
    start = page_html.find(marker)
    if start < 0:
        return None
    start += len(marker)
    try:
        value, _end = json.JSONDecoder().raw_decode(page_html[start:].lstrip())
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _seller_site_from_marketplace_product(page_html: str, source_url: str) -> str:
    state = _parse_apollo(page_html)
    if not state:
        raise ScanError("Не удалось определить сайт продавца из карточки Prom.ua.")
    product_id_match = SIMPLE_PRODUCT_PATH_RE.search(urllib.parse.urlsplit(source_url).path)
    product_id = product_id_match.group(1) if product_id_match else ""
    candidates: list[str] = []
    for item in _walk(state):
        if not isinstance(item, dict):
            continue
        if product_id and str(item.get("id") or item.get("productId") or "") != product_id:
            continue
        company = item.get("company") or {}
        if isinstance(company, dict) and company.get("webSiteUrl"):
            candidates.append(str(company["webSiteUrl"]))
    if not candidates:
        for item in _walk(state):
            if not isinstance(item, dict):
                continue
            company = item.get("company") or {}
            if isinstance(company, dict) and company.get("webSiteUrl"):
                candidates.append(str(company["webSiteUrl"]))
    if not candidates:
        raise ScanError("У карточки Prom.ua не найден публичный сайт продавца.")
    return candidates[0]


class SellerScanner:
    def __init__(
        self,
        max_pages: int = 1000,
        max_products: int = 25000,
        request_delay_seconds: float = 0.35,
        request_timeout_seconds: float = 25,
        fetcher: SafeHtmlFetcher | None = None,
    ) -> None:
        self.max_pages = max_pages
        self.max_products = max_products
        self.request_delay_seconds = request_delay_seconds
        self.fetcher = fetcher or SafeHtmlFetcher(request_timeout_seconds)

    def _first_catalog_page(self, source_url: str) -> FetchResponse:
        safe_source = validate_public_url(source_url)
        host = (urllib.parse.urlsplit(safe_source).hostname or "").lower()
        source_path = urllib.parse.urlsplit(safe_source).path
        if host in {"prom.ua", "www.prom.ua"}:
            if not SIMPLE_PRODUCT_PATH_RE.search(source_path):
                raise ScanError(
                    "Для ссылки prom.ua отправьте карточку товара продавца или ссылку на его витрину."
                )
            product_page = self.fetcher.fetch(safe_source)
            safe_source = _seller_site_from_marketplace_product(
                product_page.html, product_page.url
            )

        catalog_page = self.fetcher.fetch(catalog_url_for_store(safe_source))
        if not looks_like_prom_storefront(catalog_page.html, catalog_page.url):
            raise ScanError("По ссылке не найдена публичная витрина продавца Prom.ua.")
        return catalog_page

    def scan(
        self,
        source_url: str,
        on_progress: Callable[[int, int], None] | None = None,
    ) -> ScanResult:
        first_page = self._first_catalog_page(source_url)
        canonical_catalog = catalog_page_url(first_page.url, 1)
        products: list[SellerProduct] = []
        seen: set[str] = set()
        seller_name = ""
        pages_scanned = 0
        stopped_reason = "Каталог закончился."

        for page_number in range(1, self.max_pages + 1):
            page = first_page if page_number == 1 else self.fetcher.fetch(
                catalog_page_url(canonical_catalog, page_number)
            )
            pages_scanned += 1
            page_seller, page_products = parse_storefront_page(page.html, page.url)
            seller_name = seller_name or page_seller
            new_items = 0
            for product in page_products:
                key = product.url.casefold()
                if key in seen:
                    continue
                seen.add(key)
                products.append(product)
                new_items += 1
                if len(products) >= self.max_products:
                    stopped_reason = (
                        f"Достигнут лимит SCAN_PROM_MAX_PRODUCTS={self.max_products}."
                    )
                    break

            if on_progress:
                on_progress(page_number, len(products))
            if len(products) >= self.max_products:
                break
            if not page_products:
                stopped_reason = "Каталог закончился: следующая страница пуста."
                break
            if page_number > 1 and new_items == 0:
                stopped_reason = "Каталог закончился: следующая страница повторяет товары."
                break
            if page_number < self.max_pages and self.request_delay_seconds:
                time.sleep(self.request_delay_seconds)
        else:
            stopped_reason = (
                f"Достигнут лимит SCAN_PROM_MAX_CATALOG_PAGES={self.max_pages}."
            )

        if not products:
            raise ScanError(
                "На витрине не найдено активных товаров с ценами. "
                "Проверьте ссылку или доступность каталога."
            )
        return ScanResult(
            source_url=source_url,
            catalog_url=canonical_catalog,
            seller_name=seller_name or products[0].seller_name or "Без названия",
            products=products,
            pages_scanned=pages_scanned,
            stopped_reason=stopped_reason,
            scanned_at=datetime.now(ZoneInfo("Europe/Kyiv")),
        )

