
import os
import sys
from datetime import date

from dotenv import load_dotenv
from langchain_google_genai import (
    ChatGoogleGenerativeAI,
    GoogleGenerativeAIEmbeddings,
)
from langchain_core.rate_limiters import InMemoryRateLimiter
from pinecone import Pinecone
from pinecone.db_data.index import Index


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

    raw_dimension = os.getenv("EMBEDDING_DIM", "1024")
    try:
        dimension = int(raw_dimension)
    except ValueError:
        raise ValueError("EMBEDDING_DIM must be a whole number.") from None

    return GoogleGenerativeAIEmbeddings(
        model=model_name,
        output_dimensionality=dimension,
        google_api_key=api_key,
    )


def get_vector_client() -> Index:
    """Connect to the configured Pinecone index after checking its settings."""

    api_key = os.getenv("PINECONE_API_KEY")
    if not api_key:
        raise ValueError("PINECONE_API_KEY is missing from your .env file.")

    index_name = os.getenv("PINECONE_INDEX_NAME")
    if not index_name:
        raise ValueError("PINECONE_INDEX_NAME is missing from your .env file.")

    raw_dimension = os.getenv("EMBEDDING_DIM", "1024")
    try:
        dimension = int(raw_dimension)
    except ValueError:
        raise ValueError("EMBEDDING_DIM must be a whole number.") from None

    client = Pinecone(api_key=api_key)
    try:
        description = client.describe_index(index_name)
    except Exception:
        raise ValueError(
            f"PINECONE_INDEX_NAME: the index '{index_name}' does not exist "
            "or cannot be reached."
        ) from None

    if description.dimension != dimension:
        raise ValueError(
            f"PINECONE_INDEX_NAME: the index '{index_name}' has dimension "
            f"{description.dimension}, expected {dimension}."
        )

    if str(description.metric).lower() != "cosine":
        raise ValueError(
            f"PINECONE_INDEX_NAME: the index '{index_name}' must use the cosine metric."
        )

    return client.Index(index_name)


def _check_rag() -> int:
    """Check the embedding model and the Pinecone connection."""

    try:
        embeddings = get_embeddings()
        print(f"Embedding length: {len(embeddings.embed_query('QuickBasket help'))}")

        client = get_vector_client()
        client.describe_index_stats()
    except Exception as exc:
        print(f"RAG check failed: {exc}")
        return 1

    print("Pinecone OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run a config check: `rag` checks embeddings and Pinecone, no command checks the model."""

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
