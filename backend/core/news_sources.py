"""The topics of the news briefing and the publishers each of them is read from.

A feed has to answer on this very address (redirects are refused), over https and with less than a megabyte.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, get_args

from core.folding import fold

Topic = Literal["world", "economy", "technology", "science", "health", "sports", "culture", "games"]
TOPICS: tuple[Topic, ...] = get_args(Topic)
TOPIC_NAMES: dict[Topic, tuple[str, str]] = {
    "world": ("Dünya", "World"),
    "economy": ("Ekonomi", "Economy"),
    "technology": ("Teknoloji", "Technology"),
    "science": ("Bilim", "Science"),
    "health": ("Sağlık", "Health"),
    "sports": ("Spor", "Sports"),
    "culture": ("Kültür sanat", "Culture"),
    "games": ("Oyun", "Games"),
}


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    feed_url: str
    topic: Topic
    language: Literal["tr", "en"]


SOURCES = (
    Source("bbc-turkce", "BBC Türkçe", "https://feeds.bbci.co.uk/turkce/rss.xml", "world", "tr"),
    Source("trt-world", "TRT Haber", "https://www.trthaber.com/dunya_articles.rss", "world", "tr"),
    Source("ntv-world", "NTV", "https://www.ntv.com.tr/dunya.rss", "world", "tr"),
    Source("trt-economy", "TRT Haber", "https://www.trthaber.com/ekonomi_articles.rss", "economy", "tr"),
    Source("aa-economy", "Anadolu Ajansı", "https://www.aa.com.tr/tr/rss/default?cat=ekonomi", "economy", "tr"),
    Source("webtekno", "Webtekno", "https://www.webtekno.com/rss.xml", "technology", "tr"),
    Source("donanimhaber", "DonanımHaber", "https://www.donanimhaber.com/rss/tum/", "technology", "tr"),
    Source("ntv-technology", "NTV", "https://www.ntv.com.tr/teknoloji.rss", "technology", "tr"),
    Source("evrim-agaci", "Evrim Ağacı", "https://evrimagaci.org/rss.xml", "science", "tr"),
    Source("matematiksel", "Matematiksel", "https://www.matematiksel.org/feed/", "science", "tr"),
    Source("trt-health", "TRT Haber", "https://www.trthaber.com/saglik_articles.rss", "health", "tr"),
    Source("ntv-health", "NTV", "https://www.ntv.com.tr/saglik.rss", "health", "tr"),
    Source("trt-sports", "TRT Haber", "https://www.trthaber.com/spor_articles.rss", "sports", "tr"),
    Source("ntv-sports", "NTV", "https://www.ntv.com.tr/sporskor.rss", "sports", "tr"),
    Source("trt-culture", "TRT Haber", "https://www.trthaber.com/kultur_sanat_articles.rss", "culture", "tr"),
    Source("aa-culture", "Anadolu Ajansı", "https://www.aa.com.tr/tr/rss/default?cat=kultur", "culture", "tr"),
    Source("merlin", "Merlin'in Kazanı", "https://www.merlininkazani.com/rss", "games", "tr"),
    Source("frpnet", "FRPNET", "https://frpnet.net/feed", "games", "tr"),
    Source("bbc-world", "BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml", "world", "en"),
    Source("guardian-world", "The Guardian", "https://www.theguardian.com/world/rss", "world", "en"),
    Source("bbc-economy", "BBC News", "https://feeds.bbci.co.uk/news/business/rss.xml", "economy", "en"),
    Source("guardian-economy", "The Guardian", "https://www.theguardian.com/uk/business/rss", "economy", "en"),
    Source("bbc-technology", "BBC News", "https://feeds.bbci.co.uk/news/technology/rss.xml", "technology", "en"),
    Source("guardian-technology", "The Guardian", "https://www.theguardian.com/uk/technology/rss", "technology", "en"),
    Source("bbc-science", "BBC News", "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml", "science", "en"),
    Source("guardian-science", "The Guardian", "https://www.theguardian.com/science/rss", "science", "en"),
    Source("bbc-health", "BBC News", "https://feeds.bbci.co.uk/news/health/rss.xml", "health", "en"),
    Source("guardian-health", "The Guardian", "https://www.theguardian.com/society/health/rss", "health", "en"),
    Source("bbc-sports", "BBC Sport", "https://feeds.bbci.co.uk/sport/rss.xml", "sports", "en"),
    Source("guardian-sports", "The Guardian", "https://www.theguardian.com/uk/sport/rss", "sports", "en"),
    Source("bbc-culture", "BBC News", "https://feeds.bbci.co.uk/news/entertainment_and_arts/rss.xml", "culture", "en"),
    Source("guardian-culture", "The Guardian", "https://www.theguardian.com/uk/culture/rss", "culture", "en"),
    Source("guardian-games", "The Guardian", "https://www.theguardian.com/games/rss", "games", "en"),
    Source("eurogamer", "Eurogamer", "https://www.eurogamer.net/feed/news", "games", "en"),
)

_BY_NAME = {fold(name): topic for topic, names in TOPIC_NAMES.items() for name in (topic, *names)}


def topic_named(name: str) -> Topic | None:
    """The topic behind its id or its name in either language."""
    return _BY_NAME.get(fold(name.strip()))
