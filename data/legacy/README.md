# Legacy v1 dataset

`dataset-v1.jsonl` is the first version of this repo (18/12/2026): 100 hand-written
scenario descriptions ("Storyboard sem o robô Olimach") with string checks. It is kept
because its notes list the rules the evals grew from.

It is not used for results. The inputs describe situations instead of containing
real artifacts, so no agent can be run on them. The v1 results file was withdrawn:
its "outputs" were rebuilt from each case's answer key rather than produced by an
agent, so the automatic scores measured nothing. v2 replaces it with real production
data (`data/production/`) and a checker eval built from real approved storyboards
(`data/checker/`).

`evals/score.py` still scores this file (string cases; cases with no expected strings
are reported as manual and never auto-approved).
