"""Run explicitly with python test_llm.py. Pytest collection stays offline."""

import os
import sys

from services.llm_service import GeminiError, generate_response


def main() -> int:
    try:
        answer = generate_response(
            system_prompt="Explain technical concepts clearly to a beginner.",
            user_prompt="Explain what an AI Resume Parser is in two sentences.",
        )
        # Only display the answer, never configuration or raw exceptions.
        key = os.environ["GEMINI_API_KEY"].strip()
        print(answer.replace(key, "[REDACTED]"))
        return 0
    except GeminiError as error:
        print(f"Gemini test failed: {error}", file=sys.stderr)
    except Exception:
        print("Gemini test failed unexpectedly. Check SDK configuration.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
