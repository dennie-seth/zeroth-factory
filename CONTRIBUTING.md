# Contributing

Use English for project documents, tests, logs and issue descriptions. Start with a small issue that states the expected result and how a convincing mistake would be detected. Include the affected roadmap stage.

For code changes, add a failing test and a healthy control, then implement the change. Run `python -m unittest discover -s tests -v` from the root. Describe the scope, evidence, limitations and rollback in the pull request. Request independent review of the final revision. Keep real credentials, private logs, game data and generated journals out of Git.

For architecture proposals, record the problem, alternatives, evidence, tradeoffs and reversal condition. Link any superseded decision. Do not claim production readiness from a fixture.
