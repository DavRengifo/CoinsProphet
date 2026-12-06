import hashlib
import json
import os
import re
import socket
import time
from email.utils import parsedate_to_datetime

import feedparser
import redis
import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

# feedparser has no timeout option: bound every socket instead
socket.setdefaulttimeout(30)

load_dotenv()

# An article URL seen less than SEEN_TTL_SECONDS ago is not downloaded again.
# The RSS feeds return the same articles cycle after cycle, and the worker never
# overwrites the content of an article already in the database, so downloading
# it again only wasted bandwidth and triggered rate limits (HTTP 429 on CoinDesk).
SEEN_TTL_SECONDS = 24 * 3600

# RSS feeds for crypto news — replaces CryptoPanic API (discontinued April 2026)
RSS_FEEDS = [
    "https://www.coindesk.com/arc/outboundfeeds/rss/",
    "https://cointelegraph.com/rss",
    "https://decrypt.co/feed",
]

class NewsCollector:
    """
    Collects cryptocurrency news with content extraction.
    Primary source  : RSS feed (CoinDesk, CoinTelegraph, Decrypt)
    Content source  : BeautifulSoup (full article text from URL)
    """

    def __init__(self):
        """
        Initialize NewsCollector with Redis client and API configuration.

        Args:
            None
        """
        self.redis_client = redis.Redis(
            host=os.getenv("REDIS_HOST", "redis"),
            port=int(os.getenv("REDIS_PORT", 6379)),
            decode_responses=True
        )
        self.session = requests.Session()

    def is_new_url(self, url):
        """
        Tell whether an article URL is seen for the first time in SEEN_TTL_SECONDS.
        Uses an atomic Redis SET NX with expiry, so the check and the marking
        happen in a single call.

        Args:
            url : URL of the news article

        Returns:
            bool : True if the URL is new (its content must be downloaded),
                   False if it was already seen. True as well if Redis is
                   unreachable, so that collection keeps working.
        """
        key = "news:seen:" + hashlib.sha1(url.encode()).hexdigest()
        try:
            return bool(self.redis_client.set(key, 1, nx=True, ex=SEEN_TTL_SECONDS))
        except redis.exceptions.RedisError as e:
            print(f"Redis unavailable for URL deduplication: {e}")
            return True

    def fetch_news(self, symbol=None):
        """
        Fetch latest news from RSS feeds.
        Replaces CryptoPanic API (discontinued free plan April 2026).

        Args:
            symbol : token symbol to filter news (e.g. 'BTC'), None for all news

        Returns:
            list : list of dicts with keys title, url, source, published_at, symbol
        """
        news = []

        for feed_url in RSS_FEEDS:
            try:
                feed = feedparser.parse(feed_url)
                for entry in feed.entries[:10]:
                    title = entry.get("title", "")
                    
                    # Filter by symbol if provided
                    if symbol and symbol.upper() not in title.upper():
                        continue 

                    # Parse RSS date string (RFC 2822) into ISO 8601
                    # e.g. "Thu, 18 Apr 2026 12:00:00 +0000" → "2026-04-18T12:00:00+00:00"
                    raw_date = entry.get("published", "")
                    try:
                        dt = parsedate_to_datetime(raw_date)
                        published_at = dt.isoformat()
                    except Exception:
                        published_at = None   # None if date is missing or malformed
                    
                    news.append({
                        "title"         : title,
                        "url"           : entry.get("link", ""),
                        "source"        : feed.feed.get("title", feed_url),
                        "published_at"  : published_at,
                        "symbol"       : symbol
                    })
                    
            except Exception as e:
                print(f"RSS feed failed for {feed_url}: {e}")

        return news

    def fetch_article_content(self, url):
        """
        Fetch full article content from URL using BeautifulSoup.
        Tries multiple common HTML structures for compatibility
        across different news sources.
        
        Args:
            url : URL of the news article
            
        Returns:
            str : full text content of the article, or None if extraction fails
        """
        try:
            response = self.session.get(url, timeout=10)
            response.raise_for_status()
            soup = BeautifulSoup(response.content, "html.parser")
            
            # Try common article containers in order of reliability
            for selector in [
                soup.find("article"),
                soup.find("div", class_="article-body"),
                soup.find("div", class_="post-content"),
                soup.find("main"),
            ]:
                if selector:
                    return selector.get_text(strip=True)
                
            return None  # Return None if no content found
        
        except Exception as e:
            print(f"Content extraction failed for {url}: {e}")
            return None
        
    def fetch(self):
        """
        Fetch news from RSS feeds and enrich each article with full content.
        Detects crypto symbols mentioned in article titles for token association.
        
        Args:
            None
        Returns:
            list : list of enriched article dicts
        """
        SYMBOLS = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE", "ADA", "DOT",
            "Bitcoin", "Ethereum", "Solana", "BNB", "Ripple", "Dogecoin",
            "Cardano", "Polkadot"]

        SYMBOL_MAP = {
            "Bitcoin" : "BTC", "Ethereum": "ETH", "Solana"  : "SOL",
            "Ripple"  : "XRP", "Dogecoin": "DOGE","Cardano" : "ADA",
            "Polkadot": "DOT"
        }
        
        news = self.fetch_news()
        articles = []
        
        for article in news:
            # Download the full text only for articles not seen recently.
            # Known articles are still sent (content=None) so that the worker
            # can attach their token_id once the tokens table is populated.
            if self.is_new_url(article["url"]):
                content = self.fetch_article_content(article["url"])
            else:
                content = None
            
            # Detect which symbol is mentioned in the title.
            # \b ensures whole-word match: "ADA" won't fire on "ADAM", "SOL" won't fire on "SOLUTION".
            detected_symbol = None
            for sym in SYMBOLS:
                if re.search(r'\b' + re.escape(sym) + r'\b', article["title"], re.IGNORECASE):
                    detected_symbol = SYMBOL_MAP.get(sym, sym.upper())
                    break
                
            print(f"  [COLLECTOR] [{detected_symbol or 'NONE':>5}] {article['title'][:70]}")
            articles.append({
                "title"             : article["title"],
                "url"               : article["url"],
                "source"            : article["source"],
                "published_at"      : article["published_at"],
                "symbol"            : detected_symbol,
                "content"           : content
            })

        detected = sum(1 for a in articles if a["symbol"])
        print(f"[COLLECTOR] fetch complete — {len(articles)} articles, {detected} with symbol detected")
        return articles
    
    def send_to_redis(self, articles):
        """
        Serialize articles list to JSON and push to Redis news queue

        Args:
            articles : list of article dicts to send
        Returns:
            None
        """
        if not articles:
            print("No articles to send to Redis.")
            return

        payload = json.dumps(articles, default=str)  # Serialize with default=str to handle datetime
        self.redis_client.rpush("news_queue", payload)
        print(f"Sent {len(articles)} articles to Redis news queue.")
        
def main():
    """
    Main collector loop.
    Fetches news every 15 minutes and sends them to Redis.
    
    Args:
        None
    """
    collector = NewsCollector()
    print("Starting NewsCollector...")
    
    while True:
        articles = collector.fetch()
        collector.send_to_redis(articles)
        if os.getenv("RUN_ONCE"):
            break
        time.sleep(900)  # Wait for 15 minutes before next fetch
        
if __name__ == "__main__":
    main()