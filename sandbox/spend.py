"""Print the OpenRouter key's total spend so far (never the key), to measure a B3 run's cost.

    uv run python -m sandbox.spend
"""

import json
import os
import urllib.request

req = urllib.request.Request("https://openrouter.ai/api/v1/key",
                             headers={"Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}"})
with urllib.request.urlopen(req, timeout=30) as resp:
    data = json.load(resp)["data"]
print(json.dumps({"usage_usd": data.get("usage"), "limit_usd": data.get("limit")}))
