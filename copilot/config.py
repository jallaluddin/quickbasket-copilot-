
import os
from datetime import date

from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.rate_limiters import InMemoryRateLimiter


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


if __name__ == "__main__":
    model = get_model()
    response = model.invoke("Say hello to QuickBasket in one short sentence.")
    print(response.content)
