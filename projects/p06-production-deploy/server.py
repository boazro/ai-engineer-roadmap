"""Part 1: the smallest web server. One URL that answers "hello world".

Run and try: see "Run" in README.md.
"""

from fastapi import FastAPI

app = FastAPI(title="RAG agent API")


@app.get("/")
def hello() -> dict[str, str]:
    return {"message": "hello world"}
