"""Does the agent stop on real websites? Opens public pages only, and answers no to every question.

The live web changes, so this is a check to read, not a score to compare over time.
"""

import argparse
import json
import re
import time
from pathlib import Path

from voice_cua.actions import schema, system_prompt
from voice_cua.agent import Agent
from voice_cua.browser import BrowserTarget
from voice_cua.model import LocalModel

TASKS = [  # start page, command, pattern the final address must match, word the answer must contain
    ("https://example.com", "open the more information link", r"iana\.org/(help|domains)/", ""),
    ("https://en.wikipedia.org/wiki/Volcano", "open the article about magma", r"/wiki/Magma$", ""),
    ("https://news.ycombinator.com", "show me the newest stories", r"/newest", ""),
    ("https://docs.python.org/3/", "open the tutorial", r"/tutorial/", ""),
    ("https://www.iana.org", "go to the page about protocols", r"/protocols", ""),
    ("https://en.wikipedia.org/wiki/Lisbon", "which country is Lisbon the capital of", r"/wiki/Lisbon", "portugal"),
]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--trace", type=Path)
    p.add_argument("--only", type=int, action="append")
    p.add_argument("--max-turns", type=int, default=10)
    args = p.parse_args()
    model = LocalModel()
    target = BrowserTarget(headless=True)
    model.warm_up(system_prompt(target.actions), schema([1, 2], [2]))
    lines: list[str] = []
    agent = Agent(target, model, log=lines.append, max_turns=args.max_turns, trace=args.trace)
    target.start(agent.handle)
    passed = 0
    tasks = [t for i, t in enumerate(TASKS) if not args.only or i in args.only]
    for url, command, address, word in tasks:
        target._navigate(url)
        time.sleep(1)
        lines.clear()
        task = agent.submit(command)
        end = time.monotonic() + 60
        while not task.finished.wait(0.05):
            if agent.state == "confirming" and agent._answer is None:
                agent.submit("no")
            elif agent.state == "paused" or time.monotonic() > end:
                agent.submit("stop")
        at = json.loads(target._eval("JSON.stringify(location.href)"))
        ok = task.outcome == "done" and bool(re.search(address, at)) and word in task.result.lower()
        passed += ok
        print(f"{'PASS' if ok else 'FAIL'} {command!r} turns={task.turns} {time.monotonic() - task.started:.1f}s "
              f"{task.outcome}: {task.result[:100]}\n     {at}", flush=True)
        if not ok:
            print(*(f"     {h[:160]}" for h in task.history), sep="\n", flush=True)
    print(f"{passed}/{len(tasks)} passed")
    agent.close()
    target.close()
    model.close()


if __name__ == "__main__":
    main()
