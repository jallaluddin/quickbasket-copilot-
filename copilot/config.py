
import os
import sys
from datetime import date

from dotenv import load_dotenv
from langchain_google_genai import (
    ChatGoogleGenerativeAI,
    GoogleGenerativeAIEmbeddings,
)
from langchain_core.rate_limiters import InMemoryRateLimiter
from qdrant_client import QdrantClient


load_dotenv()


def get_model() -> ChatGoogleGenerativeAI:
    """Create and return the configured Gemini chat model."""

    api_key = os.getenv("GOOGLE_API_KEY")
    model_name = os.getenv("MODEL")

    if not api_key:
        raise ValueError("GOOGLE_API_KEY is missing from your .env file.")

    if not model_name:
        raise ValueError("MODEL is missing from your .env file.")

    requests_per_minute = int(os.getenv("REQUESTS_PER_MINUTE", "6"))

    rate_limiter = InMemoryRateLimiter(
        requests_per_second=requests_per_minute / 60,
        check_every_n_seconds=0.1,
        max_bucket_size=1,
    )

    return ChatGoogleGenerativeAI(
        model=model_name.removeprefix("google_genai:"),
        google_api_key=api_key,
        max_retries=3,
        rate_limiter=rate_limiter,
    )


def store_today() -> str:
    """Return the configured store date."""

    return os.getenv("STORE_TODAY", date.today().isoformat())


def get_embeddings() -> GoogleGenerativeAIEmbeddings:
    """Create and return the configured Gemini embedding model."""

    model_name = os.getenv("EMBEDDING_MODEL")
    if not model_name:
        raise ValueError("EMBEDDING_MODEL is missing from your .env file.")

    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise ValueError("GOOGLE_API_KEY is missing from your .env file.")

    raw_dimension = os.getenv("EMBEDDING_DIM", "768")
    try:
        dimension = int(raw_dimension)
    except ValueError:
        raise ValueError("EMBEDDING_DIM must be a whole number.") from None

    return GoogleGenerativeAIEmbeddings(
        model=model_name,
        output_dimensionality=dimension,
        google_api_key=api_key,
    )


def get_vector_client() -> QdrantClient:
    """Create a Qdrant client for the cloud address or the local folder."""

    url = os.getenv("QDRANT_URL", "").strip()
    if url:
        return QdrantClient(url=url, api_key=os.getenv("QDRANT_API_KEY"))

    return QdrantClient(path=os.getenv("QDRANT_PATH", "qdrant_data"))


def _check_rag() -> int:
    """Check the embedding model and the Qdrant connection."""

    embeddings = get_embeddings()
    print(f"Embedding length: {len(embeddings.embed_query('QuickBasket help'))}")

    client = get_vector_client()
    try:
        client.get_collections()
        print("Qdrant OK")
    except Exception as exc:
        print(f"Qdrant is not available: {exc}")
        return 1
    finally:
        client.close()

    return 0


def main(argv: list[str] | None = None) -> int:
    """Run a config check: `rag` checks embeddings and Qdrant, no command checks the model."""

    args = list(sys.argv[1:] if argv is None else argv)

    if args[:1] == ["rag"]:
        return _check_rag()

    if args:
        print(f"Unknown command: {' '.join(args)}")
        return 2

    model = get_model()
    response = model.invoke("Say hello to QuickBasket in one short sentence.")
    print(response.content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
