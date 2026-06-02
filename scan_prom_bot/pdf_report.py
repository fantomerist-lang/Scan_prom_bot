from __future__ import annotations

from pathlib import Path
from statistics import mean

from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from .scraper import ScanResult, SellerProduct


WIDTH = 1080
HEIGHT = 1920
MARGIN = 56
BODY_TOP = 294
BODY_BOTTOM = 1812
ROW_H = 68
ROW_GAP = 6
ROWS_PER_PAGE = (BODY_BOTTOM - BODY_TOP) // (ROW_H + ROW_GAP)

BG = HexColor("#f6f8fc")
PANEL = HexColor("#ffffff")
INK = HexColor("#172033")
MUTED = HexColor("#657186")
LINE = HexColor("#dbe3ef")
GREEN = HexColor("#16a34a")
GREEN_BG = HexColor("#effdf4")
BLUE = HexColor("#2563eb")
BLUE_BG = HexColor("#eaf1ff")
ORANGE = HexColor("#f59e0b")
ORANGE_BG = HexColor("#fff8df")
GRAY = HexColor("#8b95a7")
GRAY_BG = HexColor("#f1f4f8")

FONT_REGULAR = "ScanPromDejaVu"
FONT_BOLD = "ScanPromDejaVuBold"


def _register_fonts() -> None:
    package_dir = Path(__file__).resolve().parent
    fonts_dir = package_dir / "assets" / "fonts"
    if FONT_REGULAR not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(
            TTFont(FONT_REGULAR, str(fonts_dir / "DejaVuSans.ttf"))
        )
    if FONT_BOLD not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(
            TTFont(FONT_BOLD, str(fonts_dir / "DejaVuSans-Bold.ttf"))
        )


def money(value: float, currency: str = "UAH") -> str:
    label = "грн" if currency.upper() == "UAH" else currency.upper()
    if abs(value - round(value)) < 0.005:
        number = f"{value:,.0f}"
    else:
        number = f"{value:,.2f}"
    return f"{number.replace(',', ' ')} {label}"


def _pages(items: list[SellerProduct]) -> list[list[SellerProduct]]:
    return [
        items[index:index + ROWS_PER_PAGE]
        for index in range(0, len(items), ROWS_PER_PAGE)
    ]


def render_scan_report(scan: ScanResult, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _register_fonts()
    product_pages = _pages(scan.products)
    total_pages = 1 + len(product_pages)
    report = canvas.Canvas(str(output_path), pagesize=(WIDTH, HEIGHT))
    report.setTitle(f"Scan_prom_bot: {scan.seller_name}")
    painter = _Painter(report)
    painter.summary(scan, total_pages)
    painter.footer(1, total_pages)
    report.showPage()
    for page_number, items in enumerate(product_pages, start=2):
        painter.listing(scan, items, page_number, total_pages)
        painter.footer(page_number, total_pages)
        report.showPage()
    report.save()
    return output_path


class _Painter:
    def __init__(self, report: canvas.Canvas) -> None:
        self.report = report

    def background(self) -> None:
        self.report.setFillColor(BG)
        self.report.rect(0, 0, WIDTH, HEIGHT, fill=1, stroke=0)

    def summary(self, scan: ScanResult, total_pages: int) -> None:
        self.background()
        prices = [product.price for product in scan.products]
        self.text(MARGIN, 82, "Сканирование продавца Prom.ua", FONT_BOLD, 39, INK)
        self.text(
            MARGIN,
            118,
            f"активный ассортимент • PDF 1/{total_pages}",
            FONT_REGULAR,
            18,
            MUTED,
        )
        self.pill(806, 58, 218, 42, "SCAN PROM BOT", BLUE, BLUE_BG)

        self.rounded(MARGIN, 170, 968, 236, 28, PANEL, LINE)
        self.text(92, 224, "Продавец", FONT_REGULAR, 16, MUTED)
        self.text(
            92,
            264,
            self.fit(scan.seller_name, FONT_BOLD, 33, 860),
            FONT_BOLD,
            33,
            INK,
        )
        self.text(92, 310, "Публичная витрина", FONT_REGULAR, 15, MUTED)
        source = self.fit(scan.catalog_url, FONT_REGULAR, 16, 830)
        self.text(92, 344, source, FONT_REGULAR, 16, BLUE)
        self.link(scan.catalog_url, 92, 324, 940, 356)

        cards = (
            ("Активных товаров", str(len(scan.products)), GREEN, GREEN_BG),
            ("Страниц каталога", str(scan.pages_scanned), BLUE, BLUE_BG),
            ("Минимальная цена", money(min(prices)), ORANGE, ORANGE_BG),
            ("Максимальная цена", money(max(prices)), GRAY, GRAY_BG),
        )
        x = MARGIN
        for label, value, color, fill in cards:
            self.rounded(x, 450, 230, 142, 22, fill)
            self.text(x + 20, 490, label, FONT_REGULAR, 15, MUTED)
            self.text(x + 20, 548, self.fit(value, FONT_BOLD, 27, 194), FONT_BOLD, 27, color)
            x += 246

        self.rounded(MARGIN, 642, 968, 170, 24, PANEL, LINE)
        self.text(92, 696, "Средняя цена активного ассортимента", FONT_BOLD, 25, INK)
        self.text(92, 756, money(mean(prices)), FONT_BOLD, 36, GREEN)
        self.text(
            436,
            748,
            self.fit(
                f"Сканирование завершено: {scan.stopped_reason}",
                FONT_REGULAR,
                15,
                550,
            ),
            FONT_REGULAR,
            15,
            MUTED,
        )

        self.text(MARGIN, 902, "Что находится в отчёте", FONT_BOLD, 31, INK)
        notes = (
            "Только товары, которые публичная витрина продавца помечает как InStock.",
            "Для каждой позиции указаны название, цена, SKU и название продавца.",
            "Синие ссылки в PDF кликабельны и ведут на карточки товаров.",
            "Scan_prom_bot использует только публичные страницы и не входит в кабинет Prom.",
        )
        y = 964
        for index, note in enumerate(notes, start=1):
            self.rounded(72, y - 26, 42, 42, 21, BLUE_BG)
            self.centered(93, y + 1, str(index), FONT_BOLD, 17, BLUE)
            self.text(136, y, note, FONT_REGULAR, 18, INK)
            y += 70

        self.rounded(MARGIN, 1322, 968, 190, 26, PANEL, LINE)
        self.text(92, 1382, "Дата сканирования", FONT_REGULAR, 16, MUTED)
        self.text(
            92,
            1430,
            scan.scanned_at.strftime("%d.%m.%Y %H:%M Europe/Kyiv"),
            FONT_BOLD,
            24,
            INK,
        )
        self.text(
            92,
            1480,
            self.fit(f"Источник: {scan.source_url}", FONT_REGULAR, 14, 860),
            FONT_REGULAR,
            14,
            MUTED,
        )

    def listing(
        self,
        scan: ScanResult,
        items: list[SellerProduct],
        page_number: int,
        total_pages: int,
    ) -> None:
        self.background()
        self.text(MARGIN, 74, "Активный ассортимент продавца", FONT_BOLD, 37, INK)
        self.text(
            MARGIN,
            110,
            f"{self.fit(scan.seller_name, FONT_REGULAR, 18, 690)} • страница {page_number}/{total_pages}",
            FONT_REGULAR,
            18,
            MUTED,
        )
        self.pill(806, 54, 218, 42, "ЧЁТКИЙ PDF", BLUE, BLUE_BG)
        self.rounded(MARGIN, 154, 968, 100, 24, PANEL, LINE)
        cards = (
            ("на странице", len(items), BLUE, BLUE_BG),
            ("всего активно", len(scan.products), GREEN, GREEN_BG),
            ("продавец", scan.seller_name, ORANGE, ORANGE_BG),
        )
        x = 76
        widths = (190, 190, 522)
        for (label, value, color, fill), width in zip(cards, widths):
            self.rounded(x, 174, width, 60, 17, fill)
            self.text(x + 16, 197, label, FONT_REGULAR, 13, MUTED)
            self.text(
                x + 16,
                222,
                self.fit(str(value), FONT_BOLD, 17, width - 30),
                FONT_BOLD,
                17,
                color,
            )
            x += width + 18

        y = BODY_TOP
        start_index = (page_number - 2) * ROWS_PER_PAGE + 1
        for index, product in enumerate(items, start=start_index):
            self.row(index, product, y)
            y += ROW_H + ROW_GAP

    def row(self, index: int, product: SellerProduct, y: int) -> None:
        self.rounded(MARGIN, y, 968, ROW_H, 14, PANEL, LINE)
        self.rounded(MARGIN, y, 7, ROW_H, 3, GREEN)
        self.text(MARGIN + 22, y + 19, str(index), FONT_BOLD, 16, GREEN)
        name_lines = self.wrap(product.name, FONT_BOLD, 14, 500, 2)
        for line_index, line in enumerate(name_lines):
            self.text(MARGIN + 62, y + 20 + line_index * 17, line, FONT_BOLD, 14, INK)
        meta = product.seller_name or "Без названия"
        if product.sku:
            meta = f"{meta} • SKU: {product.sku}"
        self.text(
            MARGIN + 62,
            y + 60,
            self.fit(meta, FONT_REGULAR, 11, 500),
            FONT_REGULAR,
            11,
            MUTED,
        )
        self.text(664, y + 22, "в активной продаже", FONT_REGULAR, 11, MUTED)
        self.text(664, y + 47, self.fit(product.url, FONT_REGULAR, 10, 180), FONT_REGULAR, 10, BLUE)
        self.link(product.url, 654, y + 34, 854, y + 61)
        self.rounded(866, y + 18, 138, 34, 17, GREEN_BG)
        self.centered(935, y + 41, self.fit(money(product.price, product.currency), FONT_BOLD, 15, 120), FONT_BOLD, 15, GREEN)

    def footer(self, page_number: int, total_pages: int) -> None:
        self.line(MARGIN, 1842, 1024, 1842, LINE, 2)
        self.text(
            MARGIN,
            1874,
            "Scan_prom_bot • публичный ассортимент продавца Prom.ua • кликабельные ссылки",
            FONT_REGULAR,
            13,
            MUTED,
        )
        self.text(944, 1874, f"{page_number}/{total_pages}", FONT_REGULAR, 13, MUTED)

    def rounded(
        self,
        x: float,
        y_top: float,
        width: float,
        height: float,
        radius: float,
        fill: HexColor,
        stroke: HexColor | None = None,
    ) -> None:
        self.report.setFillColor(fill)
        self.report.setStrokeColor(stroke or fill)
        self.report.roundRect(
            x,
            HEIGHT - y_top - height,
            width,
            height,
            radius,
            fill=1,
            stroke=1 if stroke else 0,
        )

    def pill(
        self,
        x: float,
        y_top: float,
        width: float,
        height: float,
        label: str,
        color: HexColor,
        fill: HexColor,
    ) -> None:
        self.rounded(x, y_top, width, height, height / 2, fill)
        self.centered(x + width / 2, y_top + 27, label, FONT_REGULAR, 15, color)

    def text(
        self,
        x: float,
        y_top: float,
        value: str,
        font: str,
        size: int,
        color: HexColor,
    ) -> None:
        self.report.setFillColor(color)
        self.report.setFont(font, size)
        self.report.drawString(x, HEIGHT - y_top, str(value))

    def centered(
        self,
        x_center: float,
        y_top: float,
        value: str,
        font: str,
        size: int,
        color: HexColor,
    ) -> None:
        self.report.setFillColor(color)
        self.report.setFont(font, size)
        self.report.drawCentredString(x_center, HEIGHT - y_top, str(value))

    def line(
        self,
        x1: float,
        y1_top: float,
        x2: float,
        y2_top: float,
        color: HexColor,
        width: float,
    ) -> None:
        self.report.setStrokeColor(color)
        self.report.setLineWidth(width)
        self.report.line(x1, HEIGHT - y1_top, x2, HEIGHT - y2_top)

    def link(self, url: str, x1: float, y1_top: float, x2: float, y2_top: float) -> None:
        self.report.linkURL(
            url,
            (x1, HEIGHT - y2_top, x2, HEIGHT - y1_top),
            relative=0,
            thickness=0,
        )

    def fit(self, value: str, font: str, size: int, max_width: float) -> str:
        value = str(value or "")
        if pdfmetrics.stringWidth(value, font, size) <= max_width:
            return value
        current = value
        while current and pdfmetrics.stringWidth(current + "...", font, size) > max_width:
            current = current[:-1]
        return current + "..." if current else "..."

    def wrap(
        self,
        value: str,
        font: str,
        size: int,
        max_width: float,
        max_lines: int,
    ) -> list[str]:
        words = str(value or "").split()
        if not words:
            return [""]
        lines: list[str] = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if not current or pdfmetrics.stringWidth(candidate, font, size) <= max_width:
                current = candidate
                continue
            lines.append(current)
            current = word
            if len(lines) == max_lines - 1:
                break
        if current:
            lines.append(current)
        return [self.fit(line, font, size, max_width) for line in lines[:max_lines]]
