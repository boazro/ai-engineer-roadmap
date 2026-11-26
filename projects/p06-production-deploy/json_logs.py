"""Part 8: every log line is one JSON object, written to stdout.

Why JSON: a log platform (Cloud Logging, Datadog, ...) can then search and filter by field,
e.g. "all requests with status 500" or "requests slower than 20 s". Plain text needs regexes.
Why stdout: a container's files disappear with it. The platform collects stdout for us
(12-factor rule 11: treat logs as a stream of events, don't manage log files).
"""

import json
import logging
import sys
from datetime import UTC, datetime


# A Formatter turns one log record into one line of text. Ours makes a JSON object.
# "severity" and "message" are the names Google Cloud Logging reads (part 10), so it shows
# the right level and summary for each line.
class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "severity": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Our own fields, passed as logger.info("...", extra={"fields": {...}}).
        line.update(getattr(record, "fields", {}))
        # On logger.exception(...), add the full error with its traceback, as one field,
        # so one error stays one line instead of 30 lines of text.
        if record.exc_info:
            line["error"] = self.formatException(record.exc_info)
        return json.dumps(line, default=str)


def setup_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    # One handler on the root logger: every library's logs go through it.
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # uvicorn set up its own text handlers before importing our app. Remove them so its
    # lines ("Started server process", errors) go through the root logger as JSON too.
    for name in ("uvicorn", "uvicorn.error"):
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
    # uvicorn's own access line ("POST /chat 200 OK") is replaced by our request log.
    logging.getLogger("uvicorn.access").disabled = True
    # httpx logs every call to Ollama at INFO: many lines per question, little value.
    logging.getLogger("httpx").setLevel(logging.WARNING)
