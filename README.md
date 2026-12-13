# DevPilot
I built an AI agent that reviews pull requests, fixes the bugs it finds, and proves every fix with tests. 
DevPilot: an AI agent that reviews and fixes pull requests
One-liner (GitHub "About" box, or the LinkedIn Featured title):

An AI agent that reviews pull requests, fixes security bugs automatically, and proves every fix with tests.

Short description (GitHub README intro, LinkedIn Featured, portfolio):

DevPilot reviews a pull request like a senior engineer and then does the fixing too. It reads the change from git, finds security and bug issues (SQL injection, unsafe eval(), shell injection, hard-coded secrets), runs the test suite, and predicts incident risk with a machine-learning model. It then fixes issues one at a time on a separate branch, rerunning every test after each fix and rolling back anything that breaks. For every security fix it writes a regression test and confirms that test fails on the original code. On a demo PR it fixed 7 of 7 issues, took tests from 3/4 to 8/8 passing, removed all 3 critical vulnerabilities, and cut predicted incident risk from 98% to 6%.

Tech: Python · AST analysis · Git · pytest · scikit-learn

Resume bullets:

Built an AI code-review agent that detects security vulnerabilities in pull requests, applies fixes automatically, and checks each fix by rerunning the full test suite.
Designed a test-gated fix loop: a fix is kept only if no tests fail, and each security fix gets a generated regression test confirmed to catch the original bug.
Trained a gradient-boosting merge-risk model (0.80 AUC on held-out data) that explains why a PR is risky; on a demo PR, predicted incident risk dropped from 98% to 6% after the fixes.
60-second spoken pitch (interviews, demos):

"Code reviews are rushed, so security bugs still reach production. I built DevPilot, an agent that reviews a pull request and fixes what it finds. It scans the changed code for issues like SQL injection or leaked API keys, runs the tests, and predicts the risk of an incident. Then it fixes each issue on its own branch and reruns every test after each change, so a fix that breaks something is rolled back. For each security fix it also writes a test and proves that test would have caught the original bug. On the demo, it fixed all seven issues, took tests from three of four to eight of eight passing, and cut predicted risk from 98% to 6%. The main idea is that nothing is trusted without proof."

PilotTPM: an AI copilot for technical program managers
One-liner:

An AI copilot that predicts project delays, maps cross-team blockers, and writes the weekly status report automatically.

Short description:

PilotTPM takes the busywork out of program management. It brings together Jira tickets, GitHub pull requests, Slack messages and meeting notes, then predicts which milestones will slip and explains why. It forecasts realistic finish dates by running 5,000 simulations per milestone based on each team's real pace, maps dependencies to find the critical path and blocked teams, and turns meeting notes into action items with owners and due dates. It also keeps the risks, issues and decisions log current and writes the weekly status report. Nothing is sent without human approval. On a demo program with 5 teams and 7 milestones, it forecast a key milestone 13 days late, found 6 cross-team blockers, and showed the launch had only 2 days of buffer left.

Tech: Python · scikit-learn · Monte Carlo simulation · NetworkX

Resume bullets:

Built an AI program-management copilot that predicts milestone slippage with a gradient-boosting model (0.81 AUC on held-out data) and explains the main causes.
Built dependency-aware delivery forecasts using 5,000 simulations per milestone, plus critical-path and cross-team blocker detection.
Automated status reporting, meeting action-item extraction and risk/issue/decision logging, with a human approval step before anything is sent.
60-second spoken pitch:

"Program managers spend hours every week chasing updates and writing status reports that are already out of date. I built PilotTPM to do that work. It pulls in tickets, pull requests, Slack messages and meeting notes, then predicts which milestones will slip and why: slow reviews, growing scope, or blocked work. It forecasts realistic dates, finds the critical path and cross-team blockers, turns meetings into action items, and writes the status report. Every action waits for a human to approve it. On the demo it caught a milestone heading 13 days late and showed the launch had only two days of buffer. The point isn't replacing program managers; it's giving them their time back."
