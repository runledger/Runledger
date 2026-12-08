# Record the fictional double-refund gate. scripts/record_refund_demo.sh
# prepares the directory, installs this repo, and runs this tape with VHS.
# Visible commands are the real CLI: import, inspect --gate (exits 1), then
# the one-refund-per-order detail from inspection/evaluation.json.

Output refund-ci-fail.gif

Require runledger
Require python3

Set Shell bash
Set FontFamily "JetBrains Mono"
Set FontSize 17
Set Width 1040
Set Height 680
Set Padding 18
Set LineHeight 1.25
Set Framerate 10
Set TypingSpeed 11ms
Set Theme "Dracula"
Set WindowBar Rings

Hide
Type "export PS1='$ '" Enter
Type "export PS2='> '" Enter
Type "clear" Enter
Show

Type "runledger incident import production-example.json --out imported" Enter
Sleep 2s

Type "runledger incident inspect imported/incident.json --out inspection --gate" Enter
Sleep 1.8s

Type 'echo "exit:$?"' Enter
Sleep 1.4s

Type "python3 - <<'PY'" Enter
Type "import json" Enter
Type "for rule in json.load(open('inspection/evaluation.json'))['assertions']:" Enter
Type "    if rule['id'] == 'one-refund-per-order':" Enter
Type "        print(rule['id'], rule['type'], rule['status'])" Enter
Type "        print(rule['detail'])" Enter
Type "PY" Enter
Sleep 5.6s
