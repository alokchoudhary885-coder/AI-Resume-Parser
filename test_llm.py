"""Run explicitly with python test_llm.py. Pytest collection stays offline."""

import sys

from services.access import setting
from services.llm_service import ProviderError, generate_response


def main() -> int:
    try:
        answer = generate_response(
            system_prompt="Explain technical concepts clearly to a beginner.",
            user_prompt="Explain what an AI Resume Parser is in two sentences.",
        )
        # Only display the answer, never configuration or raw exceptions.
        for name in ("GROQ_API_KEY", "GEMINI_API_KEY"):
            key = setting(name)
            if key:
                answer = answer.replace(key, "[REDACTED]")
        print(answer)
        return 0
    except ProviderError as error:
        print(f"AI test failed: {error}", file=sys.stderr)
    except Exception:
        print("AI test failed unexpectedly. Check SDK configuration.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    from services.access import run_cli

    sys.exit(run_cli(main))
