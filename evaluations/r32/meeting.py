"""Reproduce the four public F samples through the authenticated studio in an empty sandbox."""
from html import escape
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from evaluations.r31.scenarios import sample
from evaluations.r32.fixtures import fixture
from quantpact import market, meeting_reader, quotes
from quantpact.common import checksum


SCENES = [
    ("K1", "ma", {}, "严肃稿"),
    ("M2", "turn", {}, "短稿"),
    ("A01", "reach", {"length": "深度", "charts": 2}, "投资体验"),
    ("D01", "draw", {"length": "深度", "tone": "自嘲"}, "深度稿 · 自嘲"),
]


def client_for(root, data):
    root.mkdir(mode=0o700, parents=True)
    saved = market.publish(root, data)
    client = TestClient(quotes.create_app(None, watch_root=root.parent/"watch", market_root=root),
                        base_url="http://127.0.0.1")
    client.headers["X-QuantPact"] = re.search('name="market-token" content="([^"]+)"', client.get("/").text)[1]
    params = dict(day=max(saved["days"]), digest=saved["digest"])

    def post(**request):
        res = client.post("/api/market/studio/meeting", json=dict(**params, request=request))
        assert res.status_code == 200, res.text
        return res.json()
    return post


def samples(root):
    assert os.environ.get("QUANTPACT_MEETING_REHEARSAL") == "1"
    links, articles = [], []
    for i, (name, key, options, genre) in enumerate(SCENES, 1):
        data = fixture(name) if name.endswith("01") else sample(name)
        post = client_for(root/name/"market", data)
        view = post()
        card = next(c for c in view["cards"] if c["key"] == key)
        view = post(stamp=view["stamp"], action="写", key=key, layout=dict(claim=card["claims"][0], **options))
        assert view["state"] == "写" and view["synthetic"] and not view["publishable"]
        article = view["article"]
        html = meeting_reader.render(article)
        assert view["html"] == meeting_reader.page(html)
        print(name, view["trace"]["batch"], checksum(article))
        links.append(f'<a href="#story{i}"><span>{genre}</span>{escape(article["title"])}</a>')
        articles.append(f'<section id="story{i}">'+html+'</section>')
    return meeting_reader.page('<nav><header>市场手记　/　合成样刊 · 待主编评审</header><h1>四篇选题试读</h1>'+
        "".join(links)+"<small>请看标题、开头、图和结论有没有回答同一个问题。样本全部虚构，不可发布。</small></nav>"+
        "".join(articles))


if __name__ == "__main__":
    os.environ["QUANTPACT_MEETING_REHEARSAL"] = "1"
    with TemporaryDirectory() as tmp:
        Path(__file__).with_name("meeting.html").write_text(samples(Path(tmp)), encoding="utf-8")
