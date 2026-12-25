"""BrowserTarget against a real headless Chrome with a throwaway profile."""

import http.server
import os
import socket
import threading
import time
from urllib.parse import quote

import pytest

from voice_cua.browser import CHROME, BrowserTarget
from voice_cua.types import Stopped

pytestmark = pytest.mark.skipif(not os.path.exists(CHROME), reason="Chrome is not installed")

PAGES = {
    "/pane": "<body style='margin:0'><div style='height:100vh;overflow:auto'>"
             + "".join(f"<p><button>Item {i}</button></p>" for i in range(100)) + "</div>",
    "/side": "<body style='margin:0;overflow:hidden'><div style='position:absolute;left:0;top:0;width:300px;height:100vh;"
             "overflow:auto'>" + "".join(f"<p><button>Row {i}</button></p>" for i in range(100)) + "</div>",
    "/body": "<style>html,body{height:100%;margin:0;overflow-x:hidden}</style>"
             + "".join(f"<p><button>Line {i}</button></p>" for i in range(100)),
    "/two": "<body style='margin:0;overflow:hidden'><div style='position:absolute;left:0;top:0;width:45%;height:100vh;"
            "overflow:auto'>" + "".join(f"<p><button>Row {i}</button></p>" for i in range(100))
            + "</div><div id=box style='position:absolute;left:50%;top:45%;width:200px;height:200px;margin-left:-20px;"
            "overflow:auto'><p style='height:900px'>small</p></div><script>box.scrollTop=9999</script>",
    "/plain": "".join(f"<p><button>Line {i}</button></p>" for i in range(100)),
    "/wrap": "<p style='width:310px;font:16px Helvetica'>Some words that come before it, see the "
             "<a href='#there'>full quarterly report</a> which has all the rest of the text in it.</p>",
    "/popup": "<button onclick=\"window.open('/wrap'); alert('allow popups')\">Go</button>",
}


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): ...

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.end_headers()
        self.wfile.write(PAGES.get(self.path, "").encode())


@pytest.fixture(scope="module")
def site():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


@pytest.fixture
def chrome():
    t = BrowserTarget(headless=True)
    t.start(lambda e: None)
    t.arm()
    yield t
    t.close()


def find(obs, label):
    return next(e for e in obs.elements if e.label == label)


@pytest.mark.parametrize("page", ["/pane", "/side", "/body", "/two", "/plain"])
def test_scrolls_a_pane(chrome, site, page):
    chrome.open_url(site + page)
    o = chrome.observe()
    assert o.more_below
    chrome.scroll("down")
    time.sleep(0.5)
    n = chrome.observe()
    assert n.more_above and n.elements[0].label != o.elements[0].label


def test_a_frame_may_scroll(chrome):
    chrome.open_url("data:text/html," + quote("<body style='margin:0'><iframe style='width:100vw;height:98vh;border:0'>"))
    assert chrome.observe().more_below is None


def test_clicks_a_wrapped_link(chrome, site):
    for width in range(180, 420, 40):  # wherever the line breaks
        chrome.open_url(site + "/wrap")
        chrome._eval(f"document.querySelector('p').style.width='{width}px'; location.hash=''")
        o = chrome.observe()
        chrome.press(o, find(o, "full quarterly report"))
        assert chrome._eval("location.hash") == "#there", width


def test_answers_a_dialog_opened_next_to_a_popup(chrome, site):
    chrome.open_url(site + "/popup")
    o = chrome.observe()
    chrome.press(o, find(o, "Go"))
    time.sleep(0.5)
    o = chrome.observe()
    assert o.window == "alert dialog"
    chrome.press(o, find(o, "OK"))
    time.sleep(0.5)
    assert chrome.observe().url.endswith("/wrap")


def test_stop_ends_a_slow_page(chrome):
    with socket.create_server(("127.0.0.1", 0)) as silent:
        threading.Timer(0.5, chrome.halt, ("stop",)).start()
        t0 = time.monotonic()
        with pytest.raises(Stopped):
            chrome.open_url(f"http://127.0.0.1:{silent.getsockname()[1]}/")
        assert time.monotonic() - t0 < 2


def test_recovers_after_the_last_tab_is_closed(chrome, site):
    chrome.observe()
    chrome._call("Target.createTarget", {"url": "about:blank"}, session="")  # keeps headless Chrome alive
    for t in chrome._call("Target.getTargets", session="")["targetInfos"]:
        if t["type"] == "page":
            chrome._call("Target.closeTarget", {"targetId": t["targetId"]}, session="")
    time.sleep(0.3)
    chrome.observe()
    chrome.open_url("data:text/html," + quote("<button>Back</button>"))
    assert find(chrome.observe(), "Back")
