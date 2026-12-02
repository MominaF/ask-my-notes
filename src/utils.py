import re
from pathlib import Path

from openai import OpenAI

client = OpenAI()

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

SMALLTALK_PATTERN = re.compile(
    r"^\s*(hi|hello|hey|howdy|how are you|how('s| is) it going|what'?s up|"
    r"good (morning|afternoon|evening)|thanks|thank you|bye|goodbye)\s*[!?.]*\s*$",
    re.IGNORECASE,
)


def load_prompt(filename: str, replacements: dict = None) -> str:
    text = (PROMPTS_DIR / filename).read_text(encoding="utf-8")
    for key, value in (replacements or {}).items():
        text = text.replace(key, value)
    return text


def is_smalltalk(question: str) -> bool:
    return bool(SMALLTALK_PATTERN.match(question))


def is_task_question(question: str, classifier_prompt: str, previous_question: str = "",
                     model: str = "gpt-4.1-mini") -> bool:
    """Cheap judge call: True if the user wants new content generated rather than notes recalled."""
    user_content = question
    if previous_question:
        user_content = f"Previous question: {previous_question}\nCurrent question: {question}"
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": classifier_prompt},
            {"role": "user", "content": user_content},
        ],
        max_tokens=5,
        temperature=0,
    )
    return response.choices[0].message.content.strip().upper().startswith("TASK")
