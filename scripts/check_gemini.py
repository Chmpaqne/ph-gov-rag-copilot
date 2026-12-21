"""
check_gemini.py - Phase 0 test: can my laptop talk to Gemini?

Run from the project root:   python -m scripts.check_gemini
"""

from google import genai

from src.config import require_gemini_key, settings

# 1. Create a client: the object that sends requests to Google using our key.
client = genai.Client(api_key=require_gemini_key())

# 2. List the Gemini models this key can use to write text.
#    Model names change over time, so we ask the API instead of guessing.
print("Models your key can use (generateContent):")
for m in client.models.list():
    if "generateContent" in (m.supported_actions or []) and "gemini" in m.name:
        print("  ", m.name.replace("models/", ""))

# 3. Ask the model from .env a simple question and print the answer.
print(f"\nAsking {settings.gemini_model} ...")
response = client.models.generate_content(
    model=settings.gemini_model,
    contents="In one sentence, what is 13th month pay in the Philippines?",
)
print("Gemini says:", response.text)
