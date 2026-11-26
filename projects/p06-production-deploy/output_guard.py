"""p05 part 6: the output layer. Hide personal data (PII) in query results before the agent
sees them.

The DB view (readonly_user.sql) already masks customer contact columns: that is the hard rule.
This is the safety net for PII the view doesn't know about. Presidio scans the result text with
patterns (emails, phones, cards...) and a spaCy model, and replaces what it finds: <EMAIL_ADDRESS>.

PERSON and LOCATION are left out on purpose: in a music store DB they hit artists and composers
("Frank Sinatra", "Brian Johnson"), so the agent couldn't answer music questions.

Try it alone:
    uv run --package p06-production-deploy python projects/p06-production-deploy/output_guard.py
"""

from functools import cache

from presidio_analyzer import AnalyzerEngine
from presidio_anonymizer import AnonymizerEngine

ENTITIES = ["EMAIL_ADDRESS", "PHONE_NUMBER", "CREDIT_CARD", "IBAN_CODE", "US_SSN", "IP_ADDRESS"]
MIN_SCORE = 0.4  # Presidio's confidence; phone numbers without a country code score ~0.4


@cache
def engines() -> tuple[AnalyzerEngine, AnonymizerEngine]:
    # Loads the spaCy model once (a few seconds), then reused.
    return AnalyzerEngine(), AnonymizerEngine()


def mask_pii(text: str) -> str:
    analyzer, anonymizer = engines()
    found = analyzer.analyze(text, language="en", entities=ENTITIES, score_threshold=MIN_SCORE)
    return anonymizer.anonymize(text, found).text  # type: ignore[arg-type]


if __name__ == "__main__":
    sample = (
        "name | contact\nFrank Harris | fharris@google.com, +1 (650) 253-0000\nFrank Sinatra | -"
    )
    print(mask_pii(sample))
