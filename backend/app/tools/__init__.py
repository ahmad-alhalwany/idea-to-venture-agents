"""Agent tools — external capabilities used by LangGraph nodes."""

from app.tools.web_search import SearchHit, search_web

__all__ = ["SearchHit", "search_web"]
