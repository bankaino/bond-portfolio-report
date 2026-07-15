"""The prompt library is complete and consistent with the code's schemas."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def test_all_library_files_exist_and_not_empty():
    for name in ["README.md", "weekly_summary_system.md",
                 "verification_system.md",
                 "weekly_summary_example_input.json",
                 "weekly_summary_example_output.json"]:
        path = PROMPTS_DIR / name
        assert path.exists(), f"missing prompt file: {name}"
        assert path.read_text().strip(), f"empty prompt file: {name}"


def test_example_output_matches_response_schema():
    from ai_summary import RESPONSE_SCHEMA
    example = json.loads(
        (PROMPTS_DIR / "weekly_summary_example_output.json").read_text())
    required = set(RESPONSE_SCHEMA["schema"]["required"])
    assert required == set(example.keys())
    assert all({"ticker", "comment"} == set(m.keys())
               for m in example["key_movers"])


def test_prompts_load_into_module():
    import ai_summary
    assert "облигаци" in ai_summary.SYSTEM_PROMPT
    assert "контролёр" in ai_summary.VERIFICATION_PROMPT.lower()
    assert ai_summary.EXAMPLE_INPUT["bonds_total"] > 0
