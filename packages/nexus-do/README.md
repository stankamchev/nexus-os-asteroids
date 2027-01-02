# nexus-do

Turns one typed or spoken sentence into a phone action, in English and Bulgarian, without AI and without the internet.

```
$ nexus-do "turn on bluetooth"
{"kind": "done", "say": "Bluetooth is on."}
$ nexus-do "събуди ме утре в седем и половина"
{"kind": "done", "say": "Алармата е утре в 07:30."}
$ nexus-do "restart the phone"
{"kind": "ask", "say": "Restart the phone?", "token": "..."}
$ nexus-do "should I turn on bluetooth?"
{"kind": "agent", "say": "", "text": "should I turn on bluetooth?"}
```

- It acts only when a whole sentence fits, from the first to the last word, apart from "please" and the like. Everything else
  is for the AI agent. A sentence that only contains an order does nothing, and neither does an order with a question mark.
- Restart, power off, airplane mode on, mobile data off, hotspot on and deleting an alarm are asked first.
  `nexus-do --approve TOKEN` carries out exactly what was asked, once, within 2 minutes. The open questions are in
  `$XDG_RUNTIME_DIR/nexus-do`, readable only for their user.
- One clearly misheard word is corrected ("blutooth"), but never for the orders above, nor for alarms, programs or the words for on and off.
- No word of the sentence reaches a shell. Programs are only opened if they are installed. Everything has a time limit.
- `nexus-do --actions` lists what it can do. `/usr/share/nexus-do/SKILL.md` tells AI agents how to use it; nothing is set up for them by itself.

An agent that runs as the phone's user could approve its own question. The token stops accidents, not a program with bad intentions.

## More sentences

They are in `nexusdo/phrases.py`, one line each: `(a|b)` is a choice, `[x]` may be missing, `{when}` `{dur}` `{pct}` `{toggle}`
`{app}` `{text}` are slots. Times and numbers are read in `nexusdo/words.py`, actions are in `nexusdo/actions.py`. Add the sentence to
`test/test_sentences.py` as well. `test/all` runs every check.
