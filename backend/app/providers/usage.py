from pydantic import BaseModel


class UsageRecord(BaseModel):
    provider: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    duration_ms: float = 0.0


class UsageTracker:
    """Tracks model usage, latency, and reported tokens without inventing missing values."""

    def __init__(self) -> None:
        self._records: list[UsageRecord] = []

    def record(self, rec: UsageRecord) -> None:
        self._records.append(rec)

    def summary(self) -> dict:
        return {
            "total_requests": len(self._records),
            "records": [r.model_dump() for r in self._records[-50:]],
        }


usage_tracker = UsageTracker()
