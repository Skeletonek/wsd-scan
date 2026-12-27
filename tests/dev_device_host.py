#!/usr/bin/env python3
"""Standalone WSD scan-device host for testing discovery of this machine.

Runs ONLY the device-host side: WS-Discovery responder (UDP 3702) + HTTP
listener answering WS-Transfer Get and ScanAvailableEvent. No subscriptions
are pushed to any device. Use this to check whether a printer that builds
its WSD destination list by probing (Windows model) now lists this machine.

Usage: python tests/dev_device_host.py [-s SELF_IP] [-p PORT] [-d]
"""

import argparse
import logging
import signal
import sys
import time

sys.path.insert(0, ".")

from wsd_scan import wsd_device_host
from wsd_scan import wsd_globals
from wsd_scan import wsd_scan__events

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%H:%M:%S",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "-s",
        "--self",
        default=None,
        help="Local IP the scanner can reach (default: auto-detect)",
    )
    parser.add_argument("-p", "--port", type=int, default=6666)
    parser.add_argument("-d", "--debug", action="store_true")
    args = parser.parse_args()

    if args.debug:
        wsd_globals.debug = True
        logging.getLogger("wsd_scan").setLevel(logging.DEBUG)

    if args.self is None:
        import socket

        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        args.self = s.getsockname()[0]
        s.close()

    logging.info(
        "Device host starting: self=%s port=%d name=%s",
        args.self,
        args.port,
        wsd_device_host.friendly_name(),
    )

    context = {
        "queues": wsd_scan__events.QueuesSet(),
        "device": wsd_device_host.discovery_fields(args.self, args.port),
    }
    responder = wsd_device_host.DiscoveryResponder(args.self, args.port)
    responder.start()

    server = wsd_scan__events.HTTPServerWithContext(
        ("", args.port), wsd_scan__events.RequestHandler, context
    )
    listener = server.serve_forever
    import threading

    threading.Thread(target=listener, daemon=True).start()

    logging.info("Device host ready. Walk to the printer and open its scan menu.")

    def stop(sig, frame):
        logging.info("Stopping device host...")
        responder.stop()
        import os

        os._exit(0)

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    while True:
        time.sleep(5)


if __name__ == "__main__":
    main()
