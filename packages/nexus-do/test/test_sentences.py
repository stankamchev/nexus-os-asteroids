"""What is understood as what. One line each: the sentence, then the action and its arguments."""
import datetime as dt

import pytest

from nexusdo import guide
from nexusdo.understand import understand

MONDAY = dt.date(2027, 1, 4)
APPS = [{"id": n, "names": ns} for n, ns in (("brave", ["Brave"]), ("yt", ["YouTube"]), ("maps", ["Maps"]), ("cam", ["Camera", "Камера"]), ("foot", ["Foot"]), ("files", ["Files"]),
                                             ("obs", ["Obsidian"]), ("foots", ["Foot Server"]), ("nm", ["Network Manager"]), ("ns", ["Network Scanner"]))]


def on(name): return "toggle", {"name": name, "on": True}
def off(name): return "toggle", {"name": name, "on": False}
def at(h, m=0, **kw): return {"time": (h, m), "sure": False, **kw}
def sure(h, m=0, **kw): return {"time": (h, m), "sure": True, **kw}
def al(w, **kw): return "alarm", {"when": w, **kw}
def rem(w, text): return "remind", {"when": w, "text": text}


WORK, ALL = [0, 1, 2, 3, 4], [0, 1, 2, 3, 4, 5, 6]
DO = [
    # switches, English
    ("turn on bluetooth", on("bluetooth")), ("Turn on Bluetooth.", on("bluetooth")), ("turn bluetooth off", off("bluetooth")), ("TURN OFF BLUETOOTH!", off("bluetooth")),
    ("please turn on the wifi", on("wifi")), ("turn on Wi-Fi please", on("wifi")), ("Could you please turn on the Wi-Fi?", on("wifi")), ("can you switch off wi fi for me", off("wifi")),
    ("hey nexus, turn on the flashlight", on("torch")), ("turn of the torch", off("torch")), ("torch on", on("torch")), ("turn on blue tooth", on("bluetooth")),
    ("turn on blutooth", on("bluetooth")), ("turn on the flashlite", on("torch")), ("turn off mobile data", off("data")), ("turn mobile data on", on("data")),
    ("enable airplane mode", on("airplane")), ("turn off flight mode", off("airplane")), ("turn on the hotspot", on("hotspot")), ("disable nfc", off("nfc")),
    ("turn on location", on("location")), ("turn off GPS", off("location")), ("turn on battery saver", on("saver")), ("turn on low power mode", on("saver")),
    ("turn off the glyph lights", off("glyph")), ("turn on night light", on("night")), ("turn on dark mode", on("dark")), ("switch to light mode", off("dark")),
    ("turn off the microphone", off("mic")), ("mute the microphone", off("mic")), ("mute the phone", off("sound")), ("mute", off("sound")), ("unmute", on("sound")),
    ("turn on do not disturb", on("dnd")), ("do not disturb off", off("dnd")), ("turn off auto-rotate", off("rotate")), ("keep the screen on", on("awake")),
    ("record the screen", on("record")), ("stop recording", off("record")), ("start screen recording", on("record")), ("turn off the sound", off("sound")),
    # switches, Bulgarian
    ("включи блутут", on("bluetooth")), ("Включи блутута, моля.", on("bluetooth")), ("изключи Bluetooth", off("bluetooth")), ("моля те спри блутута", off("bluetooth")),
    ("може ли да включиш блутут?", on("bluetooth")), ("би ли включил уайфая?", on("wifi")), ("пусни уай фай", on("wifi")), ("изключи безжичния интернет", off("wifi")),
    ("включи мобилните данни", on("data")), ("изключи мобилния интернет", off("data")), ("включи самолетен режим", on("airplane")), ("пусни хотспот", on("hotspot")),
    ("включи фенера", on("torch")), ("спри фенерчето", off("torch")), ("включи фенерчето сега", on("torch")), ("изключи местоположението", off("location")),
    ("включи режим не безпокой", on("dnd")), ("включи тъмния режим", on("dark")), ("изключи нощната светлина", off("night")), ("заглуши телефона", off("sound")), ("пусни звука", on("sound")),
    ("спри звука", off("sound")), ("заглуши микрофона", off("mic")), ("включи автоматичното завъртане", on("rotate")), ("включи пестене на батерия", on("saver")),
    ("запиши екрана", on("record")), ("спри записа на екрана", off("record")), ("дръж екрана включен", on("awake")), ("включи глифа", on("glyph")), ("ИЗКЛЮЧИ НФС", off("nfc")),
    # volume and brightness
    ("set the volume to 50%", ("volume", {"pct": 50})), ("volume 30", ("volume", {"pct": 30})), ("volume fifty percent", ("volume", {"pct": 50})), ("turn the volume up", ("volume", {"by": 10})),
    ("turn up the volume", ("volume", {"by": 10})), ("turn the volume down a bit", ("volume", {"by": -10})), ("turn down the volume", ("volume", {"by": -10})), ("louder", ("volume", {"by": 10})),
    ("increase the volume by 20 percent", ("volume", {"by": 20})), ("set volume to max", ("volume", {"pct": 100})), ("volume twenty-five", ("volume", {"pct": 25})), ("what's the volume?", ("volume", {"tell": True})),
    ("turn the volume down to 20%", ("volume", {"pct": 20})), ("turn the volume down by twenty percent", ("volume", {"by": -20})),
    ("намали звука", ("volume", {"by": -10})), ("увеличи звука малко", ("volume", {"by": 10})), ("намали звука на 30%", ("volume", {"pct": 30})), ("намали звука с 20 процента", ("volume", {"by": -20})),
    ("сложи звука на петдесет процента", ("volume", {"pct": 50})), ("звук на максимум", ("volume", {"pct": 100})), ("по-тихо", ("volume", {"by": -10})), ("усили звука до 80 на сто", ("volume", {"pct": 80})),
    ("set brightness to 40%", ("brightness", {"pct": 40})), ("make the screen brighter", ("brightness", {"by": 15})), ("dim the screen", ("brightness", {"by": -15})), ("brightness 100", ("brightness", {"pct": 100})),
    ("set the brightnes to 40", ("brightness", {"pct": 40})), ("turn the brightness down", ("brightness", {"by": -15})),
    ("яркост 40%", ("brightness", {"pct": 40})), ("намали яркостта", ("brightness", {"by": -15})), ("направи екрана по-ярък", ("brightness", {"by": 15})), ("яркостта на екрана на двайсет и пет процента", ("brightness", {"pct": 25})),
    ("set the screen timeout to 2 minutes", ("timeout", {"dur": 120})), ("turn off the screen after thirty seconds", ("timeout", {"dur": 30})), ("изключвай екрана след 5 минути", ("timeout", {"dur": 300})),
    ("keep the screen on for 10 minutes", ("timeout", {"dur": 600})),
    # alarms
    ("set an alarm for 7:30", al(at(7, 30))), ("wake me up at seven thirty", al(at(7, 30))), ("wake me at half past six", al(at(6, 30))), ("set an alarm for 07:30", al(sure(7, 30))),
    ("set an alarm for quarter to seven tomorrow", al(at(6, 45, plus=1))), ("wake me up tomorrow at 7", al(at(7, plus=1))), ("wake me up at 7 tomorrow morning", al(sure(7, plus=1))),
    ("set an alarm for 6:45 every weekday", al(at(6, 45, days=WORK))), ("wake me up every day at 7", al(at(7, days=ALL))), ("alarm 7 pm", al(sure(19))), ("set a 7am alarm", al(sure(7))),
    ("set an alarm for 8 on Saturday", al(at(8, plus=5, named=True))), ("set an alarm for 9 every saturday and sunday", al(at(9, days=[5, 6]))), ("wake me from monday to thursday at 6", al(at(6, days=[0, 1, 2, 3]))),
    ("set an alarm for 7 called Take pills", al(at(7), text="Take pills")), ("wake me in 20 minutes", al({"in": 1200})), ("wake me up in eight hours", al({"in": 28800})), ("set an alarm for noon", al(sure(12))),
    ("set an alarm for seven oh five", al(at(7, 5))), ("set an alarm for 7 o'clock", al(at(7))), ("wake me on february 5th at 6", al(at(6, plus=32))),
    ("събуди ме в 7", al(at(7))), ("събуди ме утре в седем и половина", al(at(7, 30, plus=1))), ("сложи аларма за 6:30", al(at(6, 30))), ("аларма в 7 часа", al(at(7))), ("аларма за седем без петнайсет", al(at(6, 45))),
    ("нагласи будилника за шест и петнадесет", al(at(6, 15))), ("събуди ме всеки делничен ден в 6 и 45", al(at(6, 45, days=WORK))), ("буди ме всяка сутрин в 7", al(sure(7, days=ALL))),
    ("събуди ме след половин час", al({"in": 1800})), ("аларма за 7 сутринта", al(sure(7))), ("събуди ме утре сутрин в осем", al(sure(8, plus=1))), ("сложи аларма за 22 часа", al(sure(22))),
    ("сложи аларма за 7 с име Лекарство", al(at(7), text="Лекарство")), ("събуди ме в понеделник в 7", al(at(7, plus=7, named=True))), ("аларма за всеки вторник и четвъртък в 18:15", al(sure(18, 15, days=[1, 3]))),
    ("събуди ме на 5 февруари в 6", al(at(6, plus=32))), ("събуди ме в двайсет и два и трийсет", al(sure(22, 30))),
    ("set a timer for 10 minutes", ("timer", {"dur": 600})), ("set a ten minute timer", ("timer", {"dur": 600})), ("timer for an hour and a half", ("timer", {"dur": 5400})), ("start a 5-minute timer for pasta", ("timer", {"dur": 300, "text": "Pasta"})),
    ("90 second timer", ("timer", {"dur": 90})), ("таймер за 10 минути", ("timer", {"dur": 600})), ("пусни таймер за час и половина", ("timer", {"dur": 5400})), ("сложи таймер за 1 час и 20 минути", ("timer", {"dur": 4800})),
    ("засечи 3 минути", ("timer", {"dur": 180})), ("таймер за десет минути за яйцата", ("timer", {"dur": 600, "text": "Яйцата"})),
    ("remind me to call mum at 5", rem(at(5), "Call mum")), ("remind me in 10 minutes to check the oven", rem({"in": 600}, "Check the oven")), ("remind me tomorrow at 9 about the Dentist", rem(at(9, plus=1), "The Dentist")),
    ("please remind me to buy 2 apples in an hour", rem({"in": 3600}, "Buy 2 apples")), ("remind me tonight at 8 to take out the trash", rem(sure(20, plus=0), "Take out the trash")),
    ("напомни ми да се обадя на мама след 10 минути", rem({"in": 600}, "Да се обадя на мама")), ("напомни ми утре в 10 за лекарството", rem(at(10, plus=1), "Лекарството")),
    ("напомни ми в 5 следобед да купя хляб", rem(sure(17), "Да купя хляб")), ("след 20 минути ми напомни да спра фурната", rem({"in": 1200}, "Да спра фурната")), ("напомни ми довечера в 8 че има мач", rem(sure(20, plus=0), "Има мач")),
    ("stop the alarm", ("ring", {"do": "stop"})), ("snooze", ("ring", {"do": "snooze"})), ("snooze for 5 minutes", ("ring", {"do": "snooze", "dur": 300})), ("спри алармата", ("ring", {"do": "stop"})),
    ("отложи алармата с 5 минути", ("ring", {"do": "snooze", "dur": 300})), ("още 10 минути", ("ring", {"do": "snooze", "dur": 600})),
    ("delete the 7:30 alarm", ("forget", {"when": at(7, 30)})), ("cancel my alarm", ("forget", {})), ("delete all alarms", ("forget", {"all": True})), ("cancel the timer", ("forget", {"kind": "timer"})),
    ("изтрий алармата за 7", ("forget", {"when": at(7)})), ("изтрий всички аларми", ("forget", {"all": True})), ("спри таймера", ("forget", {"kind": "timer"})),
    ("turn off the 7 o'clock alarm", ("rest", {"on": False, "when": at(7)})), ("turn on the 7:30 alarm", ("rest", {"on": True, "when": at(7, 30)})), ("turn off the alarm", ("rest", {"on": False})),
    ("изключи алармата за 7:30", ("rest", {"on": False, "when": at(7, 30)})), ("when is my next alarm?", ("alarms", {"next": True})), ("show my alarms", ("alarms", {})), ("кога е следващата аларма?", ("alarms", {"next": True})),
    ("какви аларми имам?", ("alarms", {})), ("how much time is left on the timer?", ("alarms", {"kind": "timer"})),
    # battery and charging
    ("how much battery do I have left?", ("battery", {"what": "percent"})), ("battery", ("battery", {"what": "percent"})), ("what's my battery percentage", ("battery", {"what": "percent"})),
    ("how long will my battery last?", ("battery", {"what": "time"})), ("how hot is the phone?", ("battery", {"what": "heat"})), ("what used my battery today?", ("battery", {"what": "use"})),
    ("what is draining my battery", ("battery", {"what": "use"})), ("what used the battery this week", ("battery", {"what": "use", "week": True})), ("колко батерия имам?", ("battery", {"what": "percent"})),
    ("колко ще издържи батерията?", ("battery", {"what": "time"})), ("какво изхаби батерията днес?", ("battery", {"what": "use"})), ("колко горещ е телефонът", ("battery", {"what": "heat"})),
    ("limit charging to 80%", ("charge", {"do": "limit", "pct": 80})), ("stop charging at eighty five percent", ("charge", {"do": "limit", "pct": 85})), ("charge to 100%", ("charge", {"do": "now"})),
    ("charge the phone fully now", ("charge", {"do": "now"})), ("when will the phone be charged?", ("charge", {"do": "when"})), ("turn on smart charging", ("charge", {"do": "auto", "on": True})),
    ("ограничи зареждането до 80 процента", ("charge", {"do": "limit", "pct": 80})), ("зареди докрай", ("charge", {"do": "now"})), ("кога ще се зареди телефонът?", ("charge", {"do": "when"})), ("изключи умното зареждане", ("charge", {"do": "auto", "on": False})),
    # the rest
    ("open Brave", ("open", {"app": "brave"})), ("launch youtube", ("open", {"app": "yt"})), ("open the browser", ("open", {"app": "brave"})), ("open the camera app", ("open", {"app": "cam"})), ("open foot", ("open", {"app": "foot"})),
    ("отвори камерата", ("open", {"app": "cam"})), ("пусни ютуб", ("open", {"app": "yt"})), ("отвори Obsidian", ("open", {"app": "obs"})), ("open obsidien", ("open", {"app": "obs"})),
    ("take a screenshot", ("screenshot", {})), ("направи скрийншот", ("screenshot", {})), ("lock the phone", ("lock", {})), ("заключи екрана", ("lock", {})),
    ("how much storage is left?", ("storage", {})), ("how much free space do I have", ("storage", {})), ("колко свободно място имам?", ("storage", {})), ("what time is it?", ("time", {})), ("колко е часът?", ("time", {})),
    ("what's the date?", ("date", {})), ("кой ден е днес", ("date", {})), ("restart", ("restart", {})), ("please restart my phone", ("restart", {})), ("turn off the phone", ("poweroff", {})), ("shut down", ("poweroff", {})),
    ("рестартирай телефона", ("restart", {})), ("изключи телефона", ("poweroff", {})),
]

AGENT = """
should I turn on bluetooth?
turn on bluetooth?
bluetooth on?
don't turn on bluetooth
never turn off the wifi
do not restart the phone
why should I restart the phone
I turned on bluetooth
did you turn on bluetooth
is it safe to turn on bluetooth
how do I turn on bluetooth
turn on bluetooth and write me a poem about it
turn on bluetooth and wifi
turn on bluetooth at 7
turn on the bluetooth speaker in the kitchen
turn on the lights
turn off the tv
write an email that says turn off the phone
what happens when I turn off the phone
what does airplane mode do
restart the router
restart the wifi service
restrt the phone
start the phone call
shut down the company
the volume of a sphere
volume 120
set the volume to 140%
set the brightness
open the door
open the pod bay doors
open network
open https://example.com
open brave and search for shoes
open ../../bin/sh
open foo.desktop
set an alarm
set an alarm for 25:00
set an alarm for tomorrow
set an alarm for next monday at 7
set an alarm for monday and friday at 7
wake me up when it stops raining
wake me up before you go
set a timer
set a timer for ten apples
remind me to call mum
remind me to buy milk when I get home
what should I do today
delete all my photos
delete the alarm app
cancel my subscription
stop
battery replacement cost
how long does a battery last in an electric car
what is the best battery
charge my credit card
charge to 20 dollars
what time is it in Tokyo
what's the date of Easter
how much storage does a photo take
take a screenshot and send it to Ivan
lock the door
mute the group chat in Discord
explain the sentence "turn on airplane mode"
fix the bluetooth, it does not turn on
$(reboot)
turn on wifi; reboot
restart the phone?
трябва ли да включа блутут?
защо да рестартирам телефона
не включвай блутут
не изключвай телефона
включих блутута
включен ли е блутутът?
как да включа горещата точка
включи блутут и ми напиши стихотворение
включи лампата в хола
какво прави самолетният режим
изключи телефона на Иван
рестартирай рутера
отвори вратата
отвори прозореца
събуди ме като спре дъждът
сложи аларма
напомни ми да купя мляко
изтрий всички снимки
колко е часът в Токио
колко място заема една снимка
кажи ми какво изхаби батерията и как да го спра
намали сметката за ток
рестартирай телефона?
мерси
hello
please
?
""".strip().splitlines()


@pytest.mark.parametrize("text, want", DO, ids=[x[0] for x in DO])
def test_understood(text, want):
    r = understand(text, MONDAY, lambda: APPS)
    assert r, "went to the agent"
    lang, action, args = r
    if "app" in args:
        args["app"] = args["app"]["id"]
    assert (action, args) == want
    assert lang == ("bg" if any("а" <= c <= "я" for c in text.lower()) else "en")


@pytest.mark.parametrize("text", AGENT)
def test_for_the_agent(text):
    assert understand(text, MONDAY, lambda: APPS) is None


@pytest.mark.parametrize("action, what, en, bg", guide.EXAMPLES)
def test_examples_in_the_guide(action, what, en, bg):
    assert [understand(x, MONDAY, lambda: APPS)[1] for x in (en, bg)] == [action, action]
