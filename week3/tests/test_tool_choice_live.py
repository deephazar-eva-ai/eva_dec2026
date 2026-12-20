"""Live check of tool choice: the nine examples against the real Gemini and the demo clinic.

Not a unit test: the LLM may choose differently from run to run. Run it before recording:

    pytest -m live            (uses the provider and key in week3/.env; about 2–4 minutes)
    pytest -m live -k example-5

Each run is written to the LLM trace, so the console window shows it live.
"""

import json

import pytest

from clinic_agent.examples import EXAMPLES, run_questions
from clinic_agent.config import llm_settings
from clinic_agent.llm import make_llm
from clinic_agent.trace import Tracer

pytestmark = pytest.mark.live
SECRETS = ["Asha Demo-Patil", "Kiran Sample", "Neel Testwala", "Farah Example", "+91 98"]


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e.name)
def test_the_agent_picks_the_expected_tools(example, demo_clinic, tmp_path):
    chosen = llm_settings()
    if not chosen.api_key:
        pytest.skip(f"no {chosen.label} key: put it in week3/.env")
    model = f"{chosen.label}: {chosen.model}"
    tracer = Tracer(run=f"live-{example.name}")   # the default trace file, so the console shows it
    llm = make_llm(chosen, tracer=tracer)
    result = run_questions(example.questions, llm=llm, clinic_url=demo_clinic, role=example.role, logs_dir=None,
                           log_name=None, reports_dir=tmp_path, model=model, example=example)
    assert result.check() == [], f"tools used: {result.tools}"
    unexpected = set(result.tools) - example.expected_tools - example.may_also_use
    if unexpected:
        print(f"{example.name}: also used {sorted(unexpected)}")
    everything = json.dumps(result.contents, ensure_ascii=False) + " ".join(result.answers)
    assert not [s for s in SECRETS if s in everything]
