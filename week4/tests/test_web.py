"""The internet tools, without the internet: a bad network, a bad catalogue and addresses that must not be read."""

import json
import os
import time

import pytest

from conftest import CATALOGUE, ROOT
from patch_desk import web
from patch_desk.web import Catalogue, WebError, fetch_page, is_public, load_software, page_text, parse_catalogue


def test_one_bad_entry_does_not_hide_the_others():
    assert [e["cve"] for e in parse_catalogue(json.dumps({"vulnerabilities": CATALOGUE}).encode())] == ["CVE-2026-2222", "CVE-2026-1111", "CVE-2026-2223", "CVE-2019-3333"]
    for bad in (b"<html>captive portal</html>", b"[]", b'{"vulnerabilities": []}', b'{"vulnerabilities": 3}'):
        with pytest.raises(ValueError):
            parse_catalogue(bad)


def test_offline_with_an_old_copy_says_so(tmp_path, kev_url):
    cache = tmp_path / "kev.json"
    Catalogue(cache, url=kev_url).load()
    old = time.time() - 9 * 3600
    os.utime(cache, (old, old))
    c = Catalogue(cache, url="http://127.0.0.1:9/")
    assert len(c.load()) == 4 and "earlier copy" in c.source()["warning"]


def test_offline_with_no_copy_or_a_damaged_one(tmp_path):
    cache = tmp_path / "kev.json"
    for content in (None, b"{"):
        if content:
            cache.write_bytes(content)
        with pytest.raises(WebError, match="Do not name vulnerabilities from memory"):
            Catalogue(cache, url="http://127.0.0.1:9/").load()


def test_a_fresh_copy_is_not_downloaded_again(tmp_path, kev_url):
    Catalogue(tmp_path / "kev.json", url=kev_url).load()
    c = Catalogue(tmp_path / "kev.json", url="http://127.0.0.1:9/")
    assert len(c.load()) == 4 and "warning" not in c.source()


def test_search(tmp_path, kev_url):
    c = Catalogue(tmp_path / "kev.json", url=kev_url)
    assert [e["cve"] for e in c.search("google chrome")] == ["CVE-2026-2222", "CVE-2026-2223"]   # CISA says Chromium
    assert [e["cve"] for e in c.search("cve-2026-1111")] == ["CVE-2026-1111"]
    assert c.search("ortios") == [] and len(c.search("FORTI")) == 1   # the start of a word
    assert c.search("a.*") == []   # not a pattern


@pytest.mark.parametrize("address, public", [
    ("8.8.8.8", True), ("127.0.0.1", False), ("10.1.2.3", False), ("192.168.1.1", False), ("169.254.169.254", False), ("100.64.0.1", False), ("0.0.0.0", False), ("::1", False),
    ("::ffff:127.0.0.1", False), ("64:ff9b::7f00:1", False), ("2002:7f00:1::", False), ("fe80::1%eth0", False), ("fd00::1", False), ("224.0.0.1", False)])
def test_which_addresses_are_public(address, public):
    assert is_public(address) is public


@pytest.mark.parametrize("url", ["http://localhost/", "http://127.0.0.1:8795/api/patients", "http://2130706433/", "http://[::1]/", "file:///etc/passwd", "ftp://example.com/",
                                 "http://user:secret@example.com/", "http://example.com:22/", "javascript:alert(1)", "not an address", "http://", "http://[bad"])
def test_addresses_that_are_refused(url):
    with pytest.raises(WebError):
        fetch_page(url)


def test_a_name_that_points_to_this_network_is_refused(monkeypatch):
    monkeypatch.setattr(web, "resolve", lambda host, port: ["93.184.216.34", "192.168.1.1"])   # one bad address is enough
    with pytest.raises(WebError, match="public"):
        fetch_page("https://innocent.example/")


def test_page_text_drops_scripts():
    title, text = page_text("<title>Fix</title><script>evil()</script><style>x{}</style><p>Update to 7.4.3 &amp; restart</p>", "text/html")
    assert title == "Fix" and "Update to 7.4.3 & restart" in text and "evil" not in text


def test_nvd_pages_are_read_through_its_data_service(monkeypatch):
    seen = []
    cve = {"cve": {"descriptions": [{"lang": "en", "value": "A bug."}], "metrics": {"cvssMetricV31": [{"cvssData": {"baseScore": 9.8, "baseSeverity": "CRITICAL"}}]}, "references": [],
                   "configurations": [{"nodes": [{"cpeMatch": [{"vulnerable": True, "criteria": "cpe:2.3:o:fortinet:fortios:*:*", "versionEndExcluding": "7.4.3"}]}]}]}}
    monkeypatch.setattr(web, "_fetch", lambda url, most=0: seen.append(url) or {"url": url, "title": "", "text": json.dumps({"vulnerabilities": [cve]}), "shortened": False})
    r = fetch_page("https://nvd.nist.gov/vuln/detail/cve-2026-1111")
    assert seen == ["https://services.nvd.nist.gov/rest/json/cves/2.0?cveId=CVE-2026-1111"]
    assert r["text"] == "A bug.\nSeverity: 9.8 CRITICAL\nAffected: fortinet fortios before 7.4.3"


@pytest.mark.parametrize("content", ["", "{}", '{"software": []}', '{"software": [{"name": "x"}]}', '{"software": [{"name": "x", "vendor": "y", "where": "z", "products": [1]}]}'])
def test_a_damaged_software_list(tmp_path, content):
    (tmp_path / "s.json").write_text(content)
    with pytest.raises(WebError, match="each entry needs name, vendor, products and where"):
        load_software(tmp_path / "s.json")


def test_the_example_list_is_valid():
    assert len(load_software(ROOT / "data" / "clinic_software.example.json")) == 7


def test_a_redirect_into_this_network_is_refused(monkeypatch):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(302)
            self.send_header("location", "http://169.254.169.254/latest/meta-data")
            self.send_header("content-length", "0")
            self.end_headers()

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    first, real = f"http://127.0.0.1:{srv.server_address[1]}/", web._checked
    checked = []

    def check(url):   # only the first address, our own server, is let through
        checked.append(url)
        return (url, "public.example", "public.example") if url == first else real(url)

    monkeypatch.setattr(web, "_checked", check)
    try:
        with pytest.raises(WebError, match="public"):
            fetch_page(first)
    finally:
        srv.shutdown()
        srv.server_close()
    assert checked == [first, "http://169.254.169.254/latest/meta-data"]
