"""CLI: run (loop), check-once (single pass), export (Excel)."""
from __future__ import annotations
import argparse, asyncio, logging, sys
from .config import Config, ConfigError, load_config
from .exporter import export_excel
from .fetcher import FetchError, OlxFetcher, build_search_url
from .notifier import TelegramNotifier
from .parser import parse_search
from .storage import Storage

log = logging.getLogger("watchtower")

async def check_once(config: Config) -> int:
    alerts = 0
    notifier = TelegramNotifier.from_config(config.telegram)
    with Storage(config.database_path) as storage:
        async with OlxFetcher(min_delay_seconds=config.request.min_delay_seconds,
                              max_delay_seconds=config.request.max_delay_seconds,
                              timeout_seconds=config.request.timeout_seconds,
                              user_agents=config.request.user_agents) as fetcher:
            for query in config.queries:
                try:
                    html = await fetcher.fetch(build_search_url(query.query, query.max_price))
                except FetchError as exc:
                    log.error("%s: %s", query.name, exc); continue
                listings = parse_search(html, query=query.name)
                if query.max_price is not None:
                    listings = [l for l in listings if l.price is None or l.price <= query.max_price]
                events = storage.record(listings)
                log.info("%s: %d listings, %d events", query.name, len(listings), len(events))
                for event in events:
                    if event.is_alert and await notifier.notify(event): alerts += 1
    return alerts

async def run_forever(config: Config) -> None:
    while True:
        await check_once(config)
        log.info("Sleeping %.0f minutes", config.interval_minutes)
        await asyncio.sleep(config.interval_minutes * 60)

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="watchtower", description="OLX.pl listing monitor")
    parser.add_argument("-c", "--config", default="config.yaml")
    parser.add_argument("command", choices=["run", "check-once", "export"])
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr); return 2
    if args.command == "export":
        with Storage(config.database_path) as storage:
            print(export_excel(storage, config.export_path))
        return 0
    try:
        if args.command == "check-once":
            print(f"Alerts sent: {asyncio.run(check_once(config))}")
        else:
            asyncio.run(run_forever(config))
    except KeyboardInterrupt:
        return 130
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
