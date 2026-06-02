# Scan_prom_bot

Independent Telegram bot for scanning the public assortment of a Prom.ua seller.

Send a seller storefront URL to the bot. It walks the public `/ua/product_list`
pages, keeps only products published as `InStock`, and returns a designed PDF
with seller name, product names, prices, SKU values, and clickable product links.

## Independence From `prom_bot`

`Scan_prom_bot` is a separate project:

- it does not import modules from `prom_bot`;
- it does not read or write the `prom_bot` database;
- it does not use `PROM_API_TOKEN`;
- it uses a new Telegram token in `SCAN_PROM_BOT_TOKEN`;
- it stores its small settings database in `data/scan_prom_bot.db`;
- it must be deployed as a separate Railway service or, preferably, a separate
  Railway project.

The bundled DejaVu font files are static assets copied to keep the PDF visual
style and Cyrillic rendering consistent.

## Supported Links

The bot accepts:

```text
https://seller.prom.ua/ua/
https://seller-domain.example/ua/product_list
```

It can also accept a public Prom marketplace product card:

```text
https://prom.ua/ua/p123456789-product-name.html
```

For a marketplace product card, the bot tries to find the seller public
storefront and scan its catalog.

## Railway Deployment

1. Create a new bot with BotFather. Do not reuse the token of `prom_bot`.
2. Create a new Railway project and upload this project or connect its own Git
   repository.
3. Add a Railway volume mounted to `/app/data`.
4. Set variables:

```env
SCAN_PROM_BOT_TOKEN=...
SCAN_PROM_SETUP_KEY=your-private-first-start-key
SCAN_PROM_DATABASE_PATH=data/scan_prom_bot.db
SCAN_PROM_MAX_CATALOG_PAGES=1000
SCAN_PROM_MAX_PRODUCTS=25000
SCAN_PROM_REQUEST_DELAY_SECONDS=0.35
SCAN_PROM_REQUEST_TIMEOUT_SECONDS=25
```

5. Deploy. Railway starts the worker with `python main.py`.
6. In Telegram, bind the new bot once:

```text
/start your-private-first-start-key
```

You can set `SCAN_PROM_ADMIN_CHAT_ID` instead of the first-start binding.

## Local Run

```bash
python -m pip install -r requirements.txt
copy .env.example .env
python main.py
```

## Notes

- Scanning uses public pages only. It does not log in to Prom.ua.
- Requests are sequential with a configurable delay to keep load controlled.
- User-provided links are protected against access to local and service IP
  addresses.
- Prom.ua may change its storefront HTML later. The parser is intentionally
  isolated in `scan_prom_bot/scraper.py` so it can be updated independently.

