"""Shared RAG / pgvector constants.

Keep the embedding dimension here so models, migrations, and the embedder
stay in lockstep. A later model change requires a new column or a rebuild.
"""

EMBEDDING_DIMENSIONS = 1536
DEFAULT_EMBEDDING_MODEL = "text-embedding-3-small"

# ~500 tokens / ~50 overlap using a 4-char-per-token estimate.
CHARS_PER_TOKEN = 4
CHUNK_TOKEN_TARGET = 500
CHUNK_TOKEN_OVERLAP = 50
CHUNK_CHAR_TARGET = CHUNK_TOKEN_TARGET * CHARS_PER_TOKEN
CHUNK_CHAR_OVERLAP = CHUNK_TOKEN_OVERLAP * CHARS_PER_TOKEN

SOURCE_ANCHORS = "anchors"
SOURCE_ARTICLES = "articles"
SOURCE_TRANSCRIPTS = "transcripts"
SOURCE_MINUTES = "minutes"
SOURCE_AGENDAS = "agendas"
ALL_SOURCES = (
    SOURCE_ANCHORS,
    SOURCE_ARTICLES,
    SOURCE_TRANSCRIPTS,
    SOURCE_MINUTES,
    SOURCE_AGENDAS,
)

# Chat retrieve + writer limits (Grok context window is 256k tokens).
CHAT_MAX_HITS = 80
CHAT_DEFAULT_HITS = 48
CHAT_WRITER_HITS = 24
CHAT_RECORD_TEXT_CHARS = 2400
CHAT_HISTORY_TURN_CHARS = 1200
CHAT_HISTORY_TURNS = 8
