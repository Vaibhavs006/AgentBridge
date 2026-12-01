import json

from openai import OpenAI


async def generate_summary(text: str, client: OpenAI | None = None) -> str:
    client = client or OpenAI()
    result = client.chat.completions.create(model="x", messages=[{"role": "user", "content": text}])
    return json.dumps({"summary": result.choices[0].message.content})


def run_nightly_task(records):
    out = []
    for r in records:
        if r.get("kind") == "a":
            out.append(r)
    return out
