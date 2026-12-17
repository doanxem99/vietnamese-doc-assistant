from fastapi import FastAPI

app = FastAPI(title="Vietnamese Document Assistant API")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
