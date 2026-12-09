"""Turns free text into a validated TripQuery. Mock mode needs no key and no network."""
import os

from dotenv import load_dotenv
from pydantic import ValidationError

from mock_llm import mock_parse_trip_request
from schemas import TripQuery

load_dotenv()


class LLMError(Exception):
    """The model gave an empty or invalid reply. The endpoint turns this into HTTP 502."""


def _gemini_parse(text):
    """Optional hosted mode (LLM_MODE=gemini). Not needed for grading."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=text,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=TripQuery,
            system_instruction=(
                "Extract origin, destination, max_fare_inr and bus_type (AC Sleeper, AC Seater "
                "or Non-AC Seater) from a bus-trip request. Use null for anything missing."
            ),
        ),
    )
    return response.text or ""


def extract_trip_query(text):
    mode = os.getenv("LLM_MODE", "mock").strip().lower()
    try:
        raw = _gemini_parse(text) if mode == "gemini" else mock_parse_trip_request(text)
    except Exception as exc:  # hosted-model failure (network, key, quota)
        raise LLMError(f"model call failed: {exc}") from exc
    if not raw or not raw.strip():
        raise LLMError("model returned an empty reply")
    try:
        return TripQuery.model_validate_json(raw)
    except ValidationError as exc:
        raise LLMError("model returned an invalid reply") from exc