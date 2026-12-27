#!/usr/bin/env python3
# -*- encoding: utf-8 -*-

"""
Device-host side of WS-Discovery: makes this Linux machine discoverable by
printers that list WSD scan destinations by probing the network (the Windows
model), instead of (or in addition to) subscriptions pushed to the device.
"""

import logging
import os
import socket
import threading
import uuid

from . import wsd_common

logger = logging.getLogger("wsd_scan")

mcast_v4 = "239.255.255.250"
udp_port = 3702

wsdp_ns = "http://schemas.xmlsoap.org/ws/2006/02/devprof"
scan_ns = "http://schemas.microsoft.com/windows/2006/08/wdp/scan"

# Prefixes as used inside discovery template/datagram documents (note: the
# repo-wide NSMAP calls this namespace "wsd", but incoming datagrams bind "d").
disc_nsmap = {
    "d": "http://schemas.xmlsoap.org/ws/2005/04/discovery",
    "a": "http://schemas.xmlsoap.org/ws/2004/08/addressing",
}


def stable_device_urn() -> str:
    """
    A stable per-host device URN so printers do not accumulate stale
    destinations across daemon restarts.
    """
    machine_id = ""
    for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            with open(p) as f:
                machine_id = f.read().strip()
            if machine_id:
                break
        except OSError:
            pass
    if not machine_id:
        machine_id = str(uuid.getnode())
    return "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_DNS, "wsd-scan:" + machine_id))


def friendly_name() -> str:
    """Name shown on the printer panel as the scan destination."""
    name = os.environ.get("WSD_SCAN_DEVICE_NAME", "")
    if not name:
        name = socket.gethostname()
    return name


def discovery_fields(self_ip: str, port: int) -> dict:
    """
    Values shared by the discovery replies and the WS-Transfer Get response.
    """
    return {
        "DEVICE_URN": stable_device_urn(),
        "XADDRS": "http://%s:%d/wsd" % (self_ip, port),
        "SCAN_SERVICE_ADDR": "http://%s:%d/wsd/scan" % (self_ip, port),
        "FRIENDLY_NAME": friendly_name(),
        "MODEL_NAME": "WS-Scan Receiver",
        "MODEL_NUMBER": "1",
        "MANUFACTURER": "wsd-scan",
        "FW_VERSION": "1.0",
        "SERIAL_NUMBER": socket.gethostname().upper()[:32],
        "SELF_IP": self_ip,
    }


def _probe_matches_requested(probe_types_text):
    """
    True if the probe's d:Types filter (may be None) matches a DPWS device or
    a WSD scan device. Matching is by local name because namespace prefixes
    in probe content are arbitrary.
    """
    if not probe_types_text:
        return True
    for t in probe_types_text.split():
        local = t.rsplit(":", 1)[-1]
        if local in ("Device", "ScanDeviceType"):
            return True
    return False


class DiscoveryResponder(threading.Thread):
    """
    Answers WS-Discovery Probe and Resolve received on UDP 3702, advertising
    this machine as a DPWS device hosting a WSD scan service.
    """

    daemon = True

    def __init__(self, self_ip: str, port: int):
        super().__init__(name="wsd-discovery-responder")
        self.self_ip = self_ip
        self.fields = discovery_fields(self_ip, port)
        self.stop_flag = threading.Event()

    def run(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # Bind the specific local IP, not the wildcard: another WS-Discovery
        # daemon may be running (e.g. wsdd for Samba). On Linux a unicast
        # datagram goes to the most specific (or most recently bound) socket,
        # so binding this IP after wsdd's bindings makes this process receive
        # probes directed at the host.
        sock.bind((self.self_ip, udp_port))
        try:
            sock.setsockopt(
                socket.IPPROTO_IP,
                socket.IP_ADD_MEMBERSHIP,
                socket.inet_aton(mcast_v4) + socket.inet_aton(self.self_ip),
            )
        except OSError as e:
            logger.warning("Could not join WS-Discovery multicast group: %s", e)
        logger.info(
            "WS-Discovery responder listening on UDP %d (%s)", udp_port, self.self_ip
        )
        self.send_hello()
        while not self.stop_flag.is_set():
            try:
                data, addr = sock.recvfrom(65536)
            except OSError:
                break
            try:
                self.handle_datagram(sock, data, addr)
            except Exception as e:
                logger.debug("Discovery datagram from %s failed: %s", addr, e)

    def stop(self):
        self.stop_flag.set()

    def handle_datagram(self, sock, data, addr):
        x = None
        try:
            x = wsd_common.etree.fromstring(data)
        except Exception:
            logger.debug("Non-XML datagram on UDP %d from %s", udp_port, addr)
            return
        action = wsd_common.get_action_id(x)
        if wsd_globals_debug():
            logger.debug(
                "##\n## DISCOVERY %s from %s\n##\n%s",
                action,
                addr,
                wsd_common.etree.tostring(
                    x, pretty_print=True, xml_declaration=True
                ).decode("ASCII", "replace"),
            )
        if action and action.endswith("/Probe"):
            types = x.find(".//d:Types", disc_nsmap)
            if not _probe_matches_requested(types.text if types is not None else None):
                return
            self.reply(sock, addr, "ws-discovery__probe_match.xml", x)
        elif action and action.endswith("/Resolve"):
            self.reply(sock, addr, "ws-discovery__resolve_match.xml", x)

    def reply(self, sock, addr, template, request):
        msg_id = request.find(".//a:MessageID", disc_nsmap)
        to = request.find(".//a:ReplyTo/a:Address", disc_nsmap)
        if to is None:
            to = request.find(".//a:From/a:Address", disc_nsmap)
        msg_id = msg_id.text if msg_id is not None else ""
        to = (
            to.text
            if to is not None
            else "urn:schemas-xmlsoap-org:ws:2005:04:discovery"
        )
        fields = dict(self.fields)
        fields["RELATES_TO"] = msg_id or ""
        fields["TO"] = to
        sock.sendto(
            wsd_common.message_from_file(
                wsd_common.abs_path("templates/%s" % template), **fields
            ).encode("ASCII"),
            addr,
        )
        logger.info(
            "Answered %s from %s (%s)",
            template.split("__")[1].split(".")[0],
            addr,
            self.fields["XADDRS"],
        )

    def send_hello(self):
        """
        Announce presence on the multicast group, like a device powering on.
        """
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 4)
        try:
            for _ in range(3):
                sock.sendto(
                    wsd_common.message_from_file(
                        wsd_common.abs_path("templates/ws-discovery__hello.xml"),
                        **self.fields,
                    ).encode("ASCII"),
                    (mcast_v4, udp_port),
                )
            logger.info(
                "Sent WS-Discovery Hello (device %s)", self.fields["DEVICE_URN"]
            )
        finally:
            sock.close()


def wsd_globals_debug():
    from . import wsd_globals

    return wsd_globals.debug


def build_get_response(request_tree, fields: dict) -> bytes:
    """
    Build a WS-Transfer GetResponse with this machine's device metadata.
    """
    out = dict(fields)
    out["RELATES_TO"] = wsd_common.get_message_id(request_tree) or ""
    return wsd_common.message_from_file(
        wsd_common.abs_path("templates/ws-transfer__get_response.xml"), **out
    ).encode("ASCII")
