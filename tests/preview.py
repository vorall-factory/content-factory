"""Local preview: hand-written scenes, estimated timing, no voice, doodle stickers."""
import sys, yaml
sys.path.insert(0, ".")
from factory import art, render, voice

cfg = yaml.safe_load(open("config.yaml"))
key = sys.argv[1] if len(sys.argv) > 1 else "inner_shadow"
ch = cfg["channels"][key]
S = lambda say, words, hl, pose, face, sticker="", layout="left", chapter="": dict(
    say=say, words=words.upper().split(), hl=hl, pose=pose, face=face, sticker=sticker, layout=layout, chapter=chapter)
scenes = [
    S("Have you ever noticed that the quietest person in the room is often the one controlling it?", "the QUIETEST person controls the room", [1], "think", "smug"),
    S("Today we open the files on silent power, and trust me, it gets weird.", "SILENT POWER", [0], "point", "shocked", "folder", "right"),
    S("People who talk less make you fill the silence, and when you fill it, you give away information.", "YOU fill the silence", [1, 3], "shrug", "neutral", "", "left", "The Silence Trap"),
    S("It's like a fishing hook, except the bait is an awkward pause.", "awkward pause = BAIT", [3], "facepalm", "sad", "fishing hook", "center"),
    S("Here's how to protect yourself: count to three before answering. Your brain will hate it. Do it anyway.", "COUNT to THREE", [0, 2], "cheer", "happy", "brain", "left"),
]
stickers = {sc["sticker"]: art.sticker(art.doodle_card(sc["sticker"], ch["style"]), 420) for sc in scenes if sc["sticker"]}
total = voice.silent_timing(scenes)
render.prepare(scenes, ch, stickers)
render.render(scenes, ch, total, None, f"out/preview_{key}.mp4", seconds=float(sys.argv[2]) if len(sys.argv) > 2 else None)
print("total", total)
