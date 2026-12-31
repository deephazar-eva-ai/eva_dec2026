"""Everything that touches the internet: the CISA catalogue of exploited vulnerabilities, and one public page.

The page address comes from an LLM, which may have read it on a page that somebody else wrote. So fetch_page
refuses anything that is not a public web server: this computer, the clinic's own network, a cloud's internal
address. The name is looked up once, every address is checked, and the connection goes to that checked address
(not to the name again, which could answer differently the second time). Each redirect is checked the same way.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx2

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
KEV_FRESH = timedelta(hours=6)
KEV_MAX_BYTES = 20 * 1024 * 1024
PAGE_MAX_BYTES = 2 * 1024 * 1024
PAGE_MAX_CHARS = 6000
PAGE_SECONDS = 20
USER_AGENT = "clinic-patch-desk/1.0"
_CVE = re.compile(r"^CVE-\d{4}-\d{4,}$")


class WebError(Exception):
    """A problem to report to the model as it is: the message says what to do next."""


# ---- The CISA catalogue --------------------------------------------------------------------

def _entry(v: dict) -> dict:
    links = [u for u in re.split(r"[;\s]+", str(v.get("notes") or "")) if u.startswith("https://")]
    vendor_links = [u for u in links if "cisa.gov" not in u and "nvd.nist.gov" not in u]
    return {
        "cve": v["cveID"], "vendor": str(v["vendorProject"]), "product": str(v["product"]), "name": str(v.get("vulnerabilityName") or ""),
        "added": date.fromisoformat(v["dateAdded"]).isoformat(), "what": str(v.get("shortDescription") or "")[:1000],
        "ransomware": v.get("knownRansomwareCampaignUse") == "Known",
        "advisory": vendor_links[0] if vendor_links else f"https://nvd.nist.gov/vuln/detail/{v['cveID']}",
    }


def parse_catalogue(raw: bytes) -> list[dict]:
    """The entries we can use, newest first. Raises ValueError if this is not the catalogue."""
    data = json.loads(raw)
    items = data.get("vulnerabilities") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise ValueError("not the catalogue")
    out = []
    for v in items:
        try:
            if _CVE.match(v["cveID"]):
                out.append(_entry(v))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue  # one bad entry must not hide the other 1,800
    if not out:
        raise ValueError("no usable entries")
    return sorted(out, key=lambda e: (e["added"], e["cve"]), reverse=True)


class Catalogue:
    """The catalogue, downloaded at most every 6 hours. Offline, the last copy is used, and says how old it is."""

    def __init__(self, cache: Path | str, *, url: str | None = None, now=lambda: datetime.now(timezone.utc)):
        self.cache = Path(cache)
        self.url = url or os.environ.get("DESK_KEV_URL") or KEV_URL  # only the tests change it
        self.now = now
        self.entries: list[dict] = []
        self.fetched: datetime | None = None
        self.stale = False
        self._retry_after = 0.0

    def _download(self) -> bytes:
        with httpx2.Client(timeout=httpx2.Timeout(15, connect=8), follow_redirects=True, headers={"user-agent": USER_AGENT}) as http:
            with http.stream("GET", self.url) as r:
                r.raise_for_status()
                body, end = b"", time.monotonic() + 40
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > KEV_MAX_BYTES or time.monotonic() > end:
                        raise ValueError("the download is too large or too slow")
                return body

    def _read_cache(self) -> None:
        try:
            fetched = datetime.fromtimestamp(self.cache.stat().st_mtime, timezone.utc)
            self.entries, self.fetched = parse_catalogue(self.cache.read_bytes()), fetched
        except (OSError, ValueError, RecursionError):
            pass  # no copy, or a damaged one: as if there were none

    def load(self) -> list[dict]:
        if not self.entries:
            self._read_cache()
        age = self.now() - self.fetched if self.fetched else None
        if self.entries and age is not None and timedelta(0) <= age < KEV_FRESH:
            self.stale = False
            return self.entries
        if time.monotonic() < self._retry_after and self.entries:
            return self.entries
        try:
            raw = self._download()
            self.entries, self.fetched, self.stale = parse_catalogue(raw), self.now(), False
        except (httpx2.HTTPError, OSError, ValueError, RecursionError):
            self._retry_after = time.monotonic() + 60  # don't make every call wait for a dead network
            if not self.entries:
                raise WebError("The CISA catalogue could not be downloaded, and there is no earlier copy. Tell the user to check the internet "
                               "connection and try again. Do not name vulnerabilities from memory.") from None
            self.stale = True
            return self.entries
        try:
            self.cache.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(dir=self.cache.parent, prefix=".kev.")
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            os.replace(name, self.cache)
        except OSError:
            pass  # the copy is only a convenience
        return self.entries

    def known(self, cves: list[str]) -> list[dict]:
        """The entries with these ids, from what is already here: saving a task must not wait for a download."""
        if not self.entries:
            self._read_cache()
        return [e for e in self.entries if e["cve"] in cves]

    def source(self) -> dict:
        out = {"catalogue": "CISA Known Exploited Vulnerabilities", "downloaded_at": self.fetched.isoformat(timespec="minutes") if self.fetched else None}
        if self.stale:
            out["warning"] = "No connection to CISA: this is an earlier copy, so newer vulnerabilities may be missing. Tell the user."
        return out

    def search(self, words: str, *, since: date | None = None, ransomware_only: bool = False) -> list[dict]:
        """Entries whose vendor, product or name contain every word (as the start of a word), or whose CVE id matches."""
        terms = re.findall(r"[\w.+-]+", words.casefold())
        if not terms:
            raise WebError("query has no words to search for. Give a product or vendor name, such as 'FortiOS', and call the tool again.")
        entries = self.load()
        return [e for e in entries if (not since or e["added"] >= since.isoformat()) and (e["ransomware"] or not ransomware_only) and _matches(terms, e)]

    def for_software(self, item: dict, *, since: date) -> list[dict]:
        """Entries for one line of the clinic's software list: the same vendor, and one of its product names."""
        vendor, products = item["vendor"].casefold(), [p.casefold() for p in item["products"]]
        return [e for e in self.load() if e["added"] >= since.isoformat() and vendor == e["vendor"].casefold()
                and any(_has_word(p, e["product"].casefold()) for p in products)]


def _has_word(word: str, text: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(word)}", text) is not None


def _matches(terms: list[str], e: dict) -> bool:
    text = f"{e['cve']} {e['vendor']} {e['product']} {e['name']}".casefold()
    # CISA files Chrome's bugs under the engine's name, "Chromium".
    return all(_has_word(t, text) or (t == "chrome" and _has_word("chromium", text)) for t in terms)


# ---- The clinic's software list --------------------------------------------------------------

def load_software(path: Path | str) -> list[dict]:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data["software"]
        for i in items:
            if not all(isinstance(i[k], str) and i[k].strip() for k in ("name", "vendor", "where")) or not i["products"] \
                    or not all(isinstance(p, str) and p.strip() for p in i["products"]):
                raise ValueError
        if not items:
            raise ValueError
    except FileNotFoundError:
        raise WebError(f"The clinic's software list {path.name} does not exist. Tell the user to copy data/clinic_software.example.json to it. "
                       "Meanwhile, search_exploited_vulnerabilities works for one product at a time.") from None
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise WebError(f"The clinic's software list {path.name} is damaged or empty. Tell the user: each entry needs name, vendor, products and where. "
                       "Meanwhile, search_exploited_vulnerabilities works for one product at a time.") from None
    return items


# ---- One public page -------------------------------------------------------------------------

def resolve(host: str, port: int) -> list[str]:
    return [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    inner = getattr(ip, "ipv4_mapped", None) or getattr(ip, "sixtofour", None)
    if inner:
        ip = inner
    if ip.version == 6 and ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64: an IPv4 address inside
        ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return ip.is_global and not ip.is_multicast


def _checked(url: str) -> tuple[str, str, str]:
    """(the address with the IP in place of the name, the Host header, the name for TLS), or a WebError."""
    help_ = "Use a public address that a tool returned (the advisory field), and call the tool again."
    try:
        u = urlsplit(url.strip())
        host, port = u.hostname, u.port
        host = host.encode("idna").decode() if host and not host.isascii() else host
    except (ValueError, UnicodeError):
        raise WebError(f"That is not a valid web address. {help_}") from None
    if u.scheme not in ("http", "https") or not host:
        raise WebError(f"Only full http and https addresses can be read. {help_}")
    if u.username or u.password:
        raise WebError(f"An address with a user name or password in it is refused. {help_}")
    if port not in (None, 80, 443):
        raise WebError(f"Only the normal web ports are allowed. {help_}")
    port = port or (443 if u.scheme == "https" else 80)
    try:
        addresses = resolve(host, port)
    except (OSError, UnicodeError):
        raise WebError(f"No website was found at {host[:80]}. Check the spelling, or use another source. Do not guess what the page says.") from None
    if not addresses or not all(is_public(a) for a in addresses):
        raise WebError("That address is inside this computer or a private network, so it is refused. Do not try another way to reach it. " + help_)
    ip = addresses[0]
    netloc = f"[{ip}]:{port}" if ":" in ip else f"{ip}:{port}"
    host_header = f"[{host}]" if ":" in host else host
    return urlunsplit((u.scheme, netloc, u.path or "/", u.query, "")), host_header, host


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "nav", "footer", "form", "iframe", "select", "button"}
    BLOCK = {"p", "div", "li", "tr", "br", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "ul", "ol", "dt", "dd", "pre"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.title = ""
        self._skip: list[str] = []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip.append(tag)
        elif tag == "title":
            self._in_title = True
        elif tag in self.BLOCK:
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" | ")

    def handle_endtag(self, tag):
        if tag in self._skip:  # also closes tags that the page forgot to close
            del self._skip[self._skip.index(tag):]
        elif tag == "title":
            self._in_title = False
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if self._in_title and not self.title:
            self.title = " ".join(data.split())[:200]
        elif not self._skip:
            self.out.append(data)


def page_text(body: str, kind: str) -> tuple[str, str]:
    title = ""
    if "html" in kind:
        p = _Text()
        p.feed(body)
        p.close()
        title, body = p.title, "".join(p.out)
    lines = (" ".join(line.split()) for line in body.splitlines())
    return title, "\n".join(line for line in lines if line)


NVD_PAGE = re.compile(r"https?://nvd\.nist\.gov/vuln/detail/(CVE-\d{4}-\d{4,})/?(?:[?#].*)?", re.I)


def fetch_page(url: str) -> dict:
    """The readable text of one public page. NVD's own pages need JavaScript, so for those its public data service is read."""
    nvd = NVD_PAGE.fullmatch(url.strip())
    if nvd:
        cve = nvd[1].upper()
        page = _fetch(f"https://services.nvd.nist.gov/rest/json/cves/2.0?cveId={cve}", most=60_000)
        return {**page, "url": f"https://nvd.nist.gov/vuln/detail/{cve}", "title": f"{cve} in the National Vulnerability Database", **_nvd_text(page["text"], cve)}
    return _fetch(url)


def _nvd_text(raw: str, cve: str) -> dict:
    """Description, score, affected versions and links, from NVD's JSON. If it was cut or has changed, the plain text is still useful."""
    try:
        found = json.loads(raw)["vulnerabilities"]
        if not found:
            raise WebError(f"The National Vulnerability Database has no {cve}. Check the id with search_exploited_vulnerabilities; do not guess it.")
        c = found[0]["cve"]
        lines = [next(d["value"] for d in c["descriptions"] if d["lang"] == "en")]
        for group in c.get("metrics", {}).values():
            lines.append(f"Severity: {group[0]['cvssData'].get('baseScore')} {group[0]['cvssData'].get('baseSeverity', '')}")
            break
        for m in [m for x in c.get("configurations", []) for n in x["nodes"] for m in n["cpeMatch"] if m.get("vulnerable")][:25]:
            limits = [f"{word} {m[key]}" for key, word in (("versionStartIncluding", "from"), ("versionStartExcluding", "after"), ("versionEndIncluding", "up to and including"),
                                                            ("versionEndExcluding", "before")) if key in m]
            name = m["criteria"].split(":")
            lines.append(f"Affected: {name[3]} {name[4]} {' '.join(limits) or name[5]}".replace("_", " "))
        lines += [f"Reference: {r['url']}" for r in c.get("references", [])[:6]]
        text = "\n".join(dict.fromkeys(lines))
        return {"text": text[:PAGE_MAX_CHARS], "shortened": len(text) > PAGE_MAX_CHARS}
    except (ValueError, KeyError, IndexError, StopIteration, TypeError):
        return {"text": raw[:PAGE_MAX_CHARS], "shortened": True}


def _fetch(url: str, most: int = PAGE_MAX_CHARS) -> dict:
    end = time.monotonic() + PAGE_SECONDS
    current = url
    try:
        with httpx2.Client(timeout=httpx2.Timeout(8), follow_redirects=False, trust_env=False) as http:
            for _ in range(5):
                target, host, tls_name = _checked(current)
                headers = {"host": host, "user-agent": USER_AGENT, "accept": "text/html,text/plain,application/json;q=0.8"}
                with http.stream("GET", target, headers=headers, extensions={"sni_hostname": tls_name}) as r:
                    if r.is_redirect and r.headers.get("location"):
                        current = urljoin(current, r.headers["location"])
                        continue
                    if r.status_code != 200:
                        raise WebError(f"The website answered HTTP {r.status_code}. Do not guess what the page says. Use the information you already have, "
                                       "or give the user the address to open.")
                    kind = r.headers.get("content-type", "").split(";")[0].strip().lower()
                    if kind not in ("text/html", "application/xhtml+xml", "text/plain", "application/json", "text/markdown"):
                        raise WebError(f"That address is a {kind or 'file of unknown type'}, not a page of text. Give the user the address to open.")
                    body, cut = b"", False
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) > PAGE_MAX_BYTES or time.monotonic() > end:
                            body, cut = body[:PAGE_MAX_BYTES], True
                            break
                    try:
                        text = body.decode(r.charset_encoding or "utf-8", "replace")
                    except LookupError:
                        text = body.decode("utf-8", "replace")
                    break
            else:
                raise WebError("The address redirects too many times. Give the user the address to open.")
    except (httpx2.HTTPError, httpx2.InvalidURL, OSError):
        raise WebError("The website did not answer properly. Try once more at most; then use the information you already have, "
                       "or give the user the address to open.") from None
    title, text = page_text(text, kind)
    if len(text) < 40:
        raise WebError("The page has no readable text (it may need JavaScript). Do not guess what it says. "
                       "For a CVE, call the tool again with https://nvd.nist.gov/vuln/detail/ and the CVE id; otherwise give the user the address to open.")
    return {"url": current, "title": title, "text": text[:most], "shortened": cut or len(text) > most}
