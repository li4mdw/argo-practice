"""Small helpers shared by the stages' check.py files."""
import json
import re
import sys
from pathlib import Path


def answer_from(file):
    """An agent's answer, or stop the pipeline if it didn't give a usable one."""
    result = json.loads(Path(file).read_text() or "{}")
    answer = result.get("structured_output")
    if result.get("is_error") or not answer:
        stop("The agent gave no usable answer: " + tidy(result.get("result", "nothing at all")))
    return answer, f"\nAgent turns: {result.get('num_turns')}. Estimated cost: ${result.get('total_cost_usd') or 0:.2f}"


def tidy(text, limit=200):
    """Make text from an agent or a web page safe to show in a summary."""
    return re.sub(r"[`|<>\[\]]", " ", " ".join(str(text).split()))[:limit]


def stop(*reasons):
    print("\n**Stopped here.** Nothing was passed to the next stage.")
    for reason in reasons:
        print(f"- {reason}")
    sys.exit(1)
