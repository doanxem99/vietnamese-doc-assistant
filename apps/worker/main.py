import logging
import time

logger = logging.getLogger(__name__)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logger.info('{"event": "worker_started"}')
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()
