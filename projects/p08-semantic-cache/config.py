"""All the app's settings in one place, read from environment variables.

Part 6: one image runs everywhere (laptop, Docker, cloud). Only the environment variables change.

- Locally you can put them in projects/p08-semantic-cache/.env (copy .env.example).
  .env is git-ignored and never copied into the image.
- In Docker / the cloud they are real environment variables (compose, Cloud Run, a secret
  manager). A real environment variable always wins over .env.
"""

import os
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings

HERE = os.path.dirname(os.path.abspath(__file__))

# Copy .env into os.environ (only variables that aren't set already), so libraries that read
# os.environ themselves (Langfuse, the MCP server process) see the same values.
load_dotenv(os.path.join(HERE, ".env"))


# Each field is read from the environment variable with the same name, in capitals
# (ollama_host <- OLLAMA_HOST). The type is checked: a bad value stops the server at startup
# with a clear error, instead of failing later on some user's request.
class Settings(BaseSettings):
    ollama_host: HttpUrl = HttpUrl("http://localhost:11434")
    ollama_model: str = "llama3.2"  # must support tool calling
    ollama_embed_model: str = "nomic-embed-text"
    # Where conversations are saved. In the cloud this becomes a managed database.
    checkpoint_db: str = os.path.join(HERE, "checkpoints.sqlite")
    # Secrets are SecretStr: printing or logging them shows '**********', not the value.
    langfuse_public_key: str = ""
    langfuse_secret_key: SecretStr = SecretStr("")
    # Part 8: how much to log. DEBUG also logs every health check. Any other value is an error.
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Part 9: protecting /chat.
    # The key callers send as "Authorization: Bearer <key>". No default on purpose: the server
    # won't start without one, so it can never run open by mistake. At least 16 characters.
    api_key: SecretStr = Field(min_length=16)
    # Requests per minute per API key. Each question costs model time (or money with a
    # hosted model), so one caller mustn't be able to use it all.
    rate_limit_per_minute: int = Field(default=10, gt=0)
    # Longest the agent may work on one question before we give up with 504.
    request_timeout_s: float = Field(default=60, gt=0)
    # Part 10b: how many times to try a failed model call again (0 = never), and how long
    # /chat remembers an answer by its Idempotency-Key.
    model_max_retries: int = Field(default=3, ge=0)
    idempotency_ttl_s: float = Field(default=3600, gt=0)
    # p08 part 2: the semantic cache (Redis Stack from the root docker-compose.yml).
    cache_enabled: bool = True
    redis_url: str = "redis://localhost:6379"
    # Cosine distance (1 - similarity). 0.1 = "at least 90% similar". Part 6 tunes it.
    cache_distance_threshold: float = Field(default=0.1, ge=0, le=2)
    # A day. Keeps answers from living forever after the documents change.
    cache_ttl_s: int = Field(default=86400, gt=0)
    # p08 part 7: model routing. Off = every question goes to ollama_model (the small one).
    router_enabled: bool = False
    ollama_model_large: str = "qwen3:8b"  # must support tool calling, like ollama_model


# api_key has no default, so pyright thinks it's missing here; pydantic reads it from the
# environment at run time (and stops with a clear error if it isn't there).
settings = Settings()  # pyright: ignore[reportCallIssue]
