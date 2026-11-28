"""
core/connectors/__init__.py — Conectores de datos RAG para ERIS.

Proporciona conectores para ingestar datos de múltiples fuentes (Notion, Obsidian,
Dropbox, Outlook, Spotify, Strava, Weather, etc.) e infraestructura RAG
(chunker, embedding_store, hybrid_search, retriever, pipeline, store).

Modelo: OpenJarvis core/connectors/.

Uso típico:
    from core.connectors import NotionConnector, ObsidianConnector, DropboxConnector
    from core.connectors.rag import RAGPipeline, Chunker, EmbeddingStore

    notion = NotionConnector(token="...")
    docs = notion.fetch_documents()
    pipeline = RAGPipeline()
    pipeline.ingest(docs)
"""

from core.connectors.base import DataConnector, ConnectorResult
from core.connectors.notion import NotionConnector
from core.connectors.obsidian import ObsidianConnector
from core.connectors.dropbox import DropboxConnector
from core.connectors.outlook import OutlookConnector
from core.connectors.spotify import SpotifyConnector
from core.connectors.strava import StravaConnector
from core.connectors.weather import WeatherConnector
from core.connectors.apple_calendar import AppleCalendarConnector
from core.connectors.apple_contacts import AppleContactsConnector
from core.connectors.apple_health import AppleHealthConnector
from core.connectors.apple_music import AppleMusicConnector
from core.connectors.apple_notes import AppleNotesConnector
from core.connectors.github_notifications import GitHubNotificationsConnector
from core.connectors.gmail_imap import GmailIMAPConnector
from core.connectors.google_tasks import GoogleTasksConnector
from core.connectors.granola import GranolaConnector
from core.connectors.hackernews import HackerNewsConnector
from core.connectors.hybrid_search import HybridSearchConnector
from core.connectors.imessage import IMessageConnector
from core.connectors.news_rss import NewsRSSConnector
from core.connectors.oura import OuraConnector
from core.connectors.slack_connector import SlackConnector
from core.connectors.whatsapp import WhatsAppConnector

# Infraestructura RAG
from core.connectors.attachment_store import AttachmentStore
from core.connectors.chunker import Chunker, Chunk
from core.connectors.embedding_store import EmbeddingStore
from core.connectors.hybrid_search import HybridSearch
from core.connectors.pipeline import RAGPipeline
from core.connectors.retriever import Retriever
from core.connectors.store import DocumentStore
from core.connectors.sync_engine import SyncEngine

__all__ = [
    # Conectores base
    "DataConnector",
    "ConnectorResult",
    # Conectores de datos
    "NotionConnector",
    "ObsidianConnector",
    "DropboxConnector",
    "OutlookConnector",
    "SpotifyConnector",
    "StravaConnector",
    "WeatherConnector",
    "AppleCalendarConnector",
    "AppleContactsConnector",
    "AppleHealthConnector",
    "AppleMusicConnector",
    "AppleNotesConnector",
    "GitHubNotificationsConnector",
    "GmailIMAPConnector",
    "GoogleTasksConnector",
    "GranolaConnector",
    "HackerNewsConnector",
    "HybridSearchConnector",
    "IMessageConnector",
    "NewsRSSConnector",
    "OuraConnector",
    "SlackConnector",
    "WhatsAppConnector",
    # Infraestructura RAG
    "AttachmentStore",
    "Chunker",
    "Chunk",
    "EmbeddingStore",
    "HybridSearch",
    "RAGPipeline",
    "Retriever",
    "DocumentStore",
    "SyncEngine",
]
