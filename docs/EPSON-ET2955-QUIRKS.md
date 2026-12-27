# Epson ET-2955 (ET-2950 Series) — Device-Specific Quirks & Gotchas

Current dev target: Epson EcoTank ET-2955.
WS-Scan endpoint: `http://<printer-ip>/WDP/SCAN` (port 80).

General WSD pitfalls are in `WSD-SCAN-PITFALLS.md`, Samsung quirks in
`SAMSUNG-M288X-QUIRKS.md`.

## Endpoint: `/WDP/SCAN`, not `/wsd`

The WS-Scan service lives at `http://<ip>/WDP/SCAN` (port 80, capitalization
insensitive). `/wsd`, `/wsd/scan` etc. return 404. Port 80 also serves the
Epson UPnP SDK (`SERVER: EPSON_Linux UPnP/1.0 Epson UPnP SDK/1.0`).

The device validates `wsa:To` against the URL you POST to — a Get with
`wsa:To` pointing elsewhere is answered with HTTP 400 (863-byte SOAP fault).

## No WS-Discovery answers (neither UDP nor HTTP probe)

The device does NOT respond to WS-Discovery UDP probes (multicast or unicast
to port 3702), unlike the Samsung. It answers only a WS-Transfer **Get** POSTed
directly to `/WDP/SCAN` (empty-body replies for everything else, e.g. the
discovery Probe gets an empty 200/404).

To find such a device: `wsd_discovery__operations.http_probe_scanners()` sends
a Get to `http://<host>/WDP/SCAN` for every host on the /24 and checks for
`ScannerServiceType` in the response. It runs after UDP multicast fails in
`auto_discover_scanners()`.

## GetResponse contains only WSDL, no DPWS metadata

The WS-Transfer GetResponse has ONLY `wsx:MetadataSection Dialect=.../wsdl/`
sections (the standard WS-Scan WSDLs, portType `ScannerServiceType`) — no
ThisModel/ThisDevice/Relationship sections, therefore no hosted-service list.
`wsd_transfer__operations.wsd_get()` was made tolerant of this and returns an
empty hosted-service list; `cli.start` then treats the target URL itself as
the scan service endpoint (`wscn:ScannerServiceType`).

## Device capabilities (from GetScannerElements)

| Capability            | Value                                   |
|-----------------------|-----------------------------------------|
| Formats               | exif, tiff-single-uncompressed          |
| Compression           | locked 50–50                            |
| Content types         | Text only                               |
| Color modes           | RGB24, Grayscale8, BlackAndWhite1       |
| Input sources         | Platen only (no ADF, no duplex)         |
| Platen resolutions    | 100, 300 dpi (200 dpi is NOT accepted)  |
| Max scan size         | 8500 x 11700 (units: 1/600 inch)        |
| DocumentSizeAutoDetect| Not supported                           |
| AutoExposure          | Not supported                           |

Profiles in `wsd_scan/profiles/` are tuned for this device: format
`tiff-single-uncompressed`, `image_format: png` (lossless, compressed on the
receiver — the transferred data arrives compact despite the "uncompressed"
format name), quality 50, resolution 300, input_src Platen.

## Panel behavior

- Destinations pushed via ScanAvailableEvent Subscribe appear under
  **Scan → Computer (WSD)** on the panel. Plain "Scan → Computer" is Epson's
  proprietary push-scan protocol (Epson ScanSmart: SLPv2 on UDP 2968
  multicast to 239.255.255.253 + `POST /PushScan` to TCP 2968 + ESC/I-2 over
  TCP 1865) — NOT implemented by this project.
- Subscriptions are accepted for all pushed profiles; each gets a
  DestinationToken as usual.
- WS-Eventing Renew is accepted (renewed every 300 s, PT1H expiry).

## Epson push-scan (out of scope, references)

Reverse-engineered by others, useful if the proprietary "Scan → Computer"
path is ever needed:
- https://github.com/enrikb/netscanbutton — ET-2850 analysis (Python)
- https://github.com/mtheuma/epson2paperless — SLPv2 + TCP 2968 + ESC/I-2
- https://github.com/Sigma-Snaken/epson-scan-to-mac — protocol.md documents
  the WSD endpoint (`/WDP/SCAN`) and the push-scan flow byte-by-byte

## wsdd conflict on the receiver host

If `wsdd.service` (Samba WS-Discovery daemon) runs on the receiver machine it
binds UDP 3702 on every local IP and answers probes first; it advertises the
machine as an SMB host, never as a scan device. `wsd_device_host.py` binds the
specific local IP after wsdd so unicast probes reach the scan responder, but
stopping wsdd (`sudo systemctl stop wsdd`) removes the ambiguity. Not needed
for the subscription-based flow.
