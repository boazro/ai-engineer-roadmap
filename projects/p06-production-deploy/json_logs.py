"""Part 8: our log lines are JSON objects, written to stdout (with structlog).

Why JSON: a log platform (Cloud Logging, Datadog, ...) can then search and filter by field,
e.g. "all requests with status 500" or "requests slower than 20 s". Plain text needs regexes.
Why stdout: a container's files disappear with it. The platform collects stdout for us
(12-factor rule 11: treat logs as a stream of events, don't manage log files).

structlog: you log an event plus keyword fields, logger.info("request", status=200), and a
chain of small functions ("processors") turns that into the final line. The last one renders
JSON and structlog prints it to stdout.

Kept minimal: only our own structlog loggers are JSON. Libraries that use Python's standard
`logging` (uvicorn's startup and access lines) still print their usual text.
"""

import logging

import structlog


# A processor gets the event as a dict and returns it changed. This one renames two keys to
# the names Google Cloud Logging reads (part 10): "severity" (in capitals) and "message".
def cloud_logging_names(logger, method_name, event_dict):
    event_dict["severity"] = event_dict.pop("level", "info").upper()
    event_dict["message"] = event_dict.pop("event", "")
    return event_dict


def setup_logging(level: str) -> None:
    structlog.configure(
        processors=[
            # Add the fields bound to this request (request_id), see bind_contextvars in server.py.
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="time"),
            # On logger.exception(...): the traceback as one "exception" field, so one error
            # stays one line instead of 30 lines of text.
            structlog.processors.format_exc_info,
            cloud_logging_names,
            structlog.processors.JSONRenderer(),
        ],
        # Drop lines below LOG_LEVEL (e.g. DEBUG health checks at INFO).
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
    )
