"""
Web search client for source verification
"""

import requests
import threading
import time
from typing import List, Dict, Optional
from dataclasses import dataclass

@dataclass
class SearchResult:
    query: str
    heading: Optional[str]
    results: List[Dict[str, str]]
    error: Optional[str] = None

class SearchClient:
    def __init__(self, rate_limit_delay: float = 1.0, max_concurrent: int = 3):
        self.rate_limit_delay = rate_limit_delay
        self.last_search_time = 0.0
        self.semaphore = threading.Semaphore(max_concurrent)
        self._lock = threading.Lock()
    
    def search(self, query: str, max_results: int = 5) -> SearchResult:
        """Search using DuckDuckGo Instant Answer API"""

        with self.semaphore:
            wait_time = 0.0
            with self._lock:
                now = time.time()
                elapsed = now - self.last_search_time
                if elapsed < self.rate_limit_delay:
                    wait_time = self.rate_limit_delay - elapsed
                    self.last_search_time = now + wait_time
                else:
                    self.last_search_time = now

            if wait_time > 0:
                time.sleep(wait_time)

            try:
                url = "https://api.duckduckgo.com/"
                params = {
                    "q": query,
                    "format": "json",
                    "no_html": "1",
                    "skip_disambig": "1"
                }

                response = requests.get(url, params=params, timeout=10)
                with self._lock:
                    self.last_search_time = time.time()

                if response.status_code != 200:
                    return SearchResult(
                        query=query,
                        heading=None,
                        results=[],
                        error=f"HTTP {response.status_code}"
                    )

                data = response.json()
                results = []

                if data.get("AbstractText"):
                    results.append({
                        "title": data.get("Heading", "Abstract"),
                        "snippet": data["AbstractText"],
                        "url": data.get("AbstractURL", "")
                    })

                for topic in data.get("RelatedTopics", [])[: max_results - 1]:
                    if isinstance(topic, dict) and "Text" in topic:
                        results.append({
                            "title": topic.get("FirstURL", "").split("/")[-1].replace("_", " "),
                            "snippet": topic["Text"],
                            "url": topic.get("FirstURL", "")
                        })

                return SearchResult(
                    query=query,
                    heading=data.get("Heading"),
                    results=results
                )
            except Exception as e:
                return SearchResult(
                    query=query,
                    heading=None,
                    results=[],
                    error=str(e)
                )
    
    def search_multiple(self, queries: List[str]) -> List[SearchResult]:
        """Run multiple searches"""
        return [self.search(q) for q in queries]
