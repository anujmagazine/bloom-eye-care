"""Builds walk-guide.mp3 and walk-steps.json: the hands-free walking routine as one audio track.

Pre-recorded audio is used because browsers pause page timers and speech synthesis once the
phone screen locks, but keep playing a media file. Needs Windows (System.Speech) and ffmpeg.
Run: python gen_walk_audio.py
"""
import json, math, os, struct, subprocess, tempfile, wave

RATE = 22050
VOICE = "Microsoft Zira Desktop"
HERE = os.path.dirname(os.path.abspath(__file__))
COUNT = ["One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"]

# ('section', id, title, detail, credit) marks a step shown in the app.
# ('say', text) speaks; ('pause', s) is silence; ('beat', text, s) speaks then pads to s seconds; ('chime',).
SCRIPT = [
    ('section', 'intro', 'Before you start', 'Eyes open and on your path. Skip the blink sets near traffic or crossings.', False),
    ('chime',),
    ('say', "Welcome to your walking routine. It takes about seven minutes, and you won't need your hands."),
    ('say', "Keep your eyes open and on your path. Only do the blink sets where it's safe, never while crossing a road."),
    ('say', "If anything hurts, or your vision blurs or doubles, stop the exercise and just walk."),
    ('pause', 2),

    ('section', 'blink1', 'Complete blinks', '10 full blinks — lids meet fully, then open. Quick, not squeezed.', False),
    ('chime',),
    ('say', "Eyes first. Complete blinks. Let your upper lids come all the way down to meet the lower lids, then open. Quick and full, not squeezed. Follow my count."),
    ('pause', 1),
    *[('beat', 'Blink', 4) for _ in range(10)],
    ('say', "Good. Just walk and breathe."),
    ('pause', 4),

    ('section', 'gaze', 'Soft far gaze', 'Rest your eyes on something far ahead for 20 seconds. Keep blinking normally.', False),
    ('chime',),
    ('say', "Pick something far ahead on your route. A tree, a building, the end of the street. Let your eyes rest on it softly, and keep blinking normally."),
    ('pause', 20),
    ('say', "And let your gaze move naturally again."),
    ('pause', 3),

    # Shoulder: one plain sentence per move, then a spoken cue for every movement and a rep count.
    ('section', 'swing', 'Arm swing', 'Swing your left arm the same as your right.', True),
    ('chime',),
    ('say', "Now your shoulder. Three easy moves."),
    ('say', "Move one. Swing your left arm, the same as your right."),
    ('pause', 20),
    ('say', "If it feels okay, swing both arms a little more."),
    ('pause', 25),
    ('say', "Good. Normal walking."),
    ('pause', 3),

    ('section', 'squeeze', 'Shoulders back', '8 times: pull your shoulders back, hold, relax.', True),
    ('chime',),
    ('say', "Move two. Shoulders back. Pull your shoulders back, like standing tall. Then relax. Eight times."),
    ('pause', 1),
    *[item for n in COUNT for item in (('beat', f"{n}. Pull back", 3), ('beat', 'Hold', 2), ('beat', 'Relax', 3))],
    ('pause', 2),

    ('section', 'rolls', 'Shoulder circles', '8 times: shoulders up, back, down.', True),
    ('chime',),
    ('say', "Move three. Shoulder circles. Shoulders up, then back, then down. Eight times."),
    ('pause', 1),
    *[item for n in COUNT for item in (('beat', f"{n}. Up", 2), ('beat', 'Back', 2), ('beat', 'Down', 2.5))],
    ('say', "Well done. Shoulders done."),
    ('pause', 2),

    ('section', 'blink2', 'Complete blinks, again', '10 more full blinks to refresh the tear film.', True),
    ('chime',),
    ('say', "One more set of complete blinks. Lids all the way down, then open."),
    ('pause', 1),
    *[('beat', 'Blink', 4) for _ in range(10)],

    ('section', 'done', 'Done', 'Counts as today’s eye break. Your home shoulder session is still the main treatment.', True),
    ('chime',),
    ('say', "That's your walking routine done. It counts as today's eye break. Your shoulder session at home is still the main treatment for the stiffness. These walking exercises add to it. Enjoy the rest of your walk."),
    ('pause', 2),
]


def tts_all(texts, outdir):
    """Render every unique phrase to its own WAV with one PowerShell process."""
    lines = [
        "Add-Type -AssemblyName System.Speech",
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer",
        f"$s.SelectVoice('{VOICE}')",
        "$s.Rate = -1",
        f"$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo({RATE}, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)",
    ]
    files = {}
    for i, t in enumerate(texts):
        path = os.path.join(outdir, f"say{i}.wav")
        files[t] = path
        esc = t.replace("'", "''")
        lines += [f"$s.SetOutputToWaveFile('{path}', $fmt)", f"$s.Speak('{esc}')"]
    lines.append("$s.SetOutputToNull()")
    ps1 = os.path.join(outdir, "tts.ps1")
    with open(ps1, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(lines))
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1], check=True)
    return files


def read_pcm(path):
    with wave.open(path, "rb") as w:
        assert w.getframerate() == RATE and w.getnchannels() == 1 and w.getsampwidth() == 2
        return w.readframes(w.getnframes())


def silence(seconds):
    return b"\x00\x00" * int(RATE * seconds)


def chime():
    """Two soft rising tones, matching the app's chime."""
    out = bytearray()
    for freq, dur in ((660, 0.22), (880, 0.32)):
        n = int(RATE * dur)
        for i in range(n):
            env = math.exp(-5 * i / n) * min(1, i / (RATE * 0.01))
            out += struct.pack("<h", int(9000 * env * math.sin(2 * math.pi * freq * i / RATE)))
        out += silence(0.05)
    return bytes(out) + silence(0.4)


def main():
    texts = sorted({item[1] for item in SCRIPT if item[0] in ("say", "beat")})
    with tempfile.TemporaryDirectory() as tmp:
        wavs = tts_all(texts, tmp)
        pcm = {t: read_pcm(p) for t, p in wavs.items()}
        track, steps = bytearray(), []
        for item in SCRIPT:
            kind = item[0]
            if kind == "section":
                _, sid, title, detail, credit = item
                steps.append({"id": sid, "title": title, "detail": detail, "start": round(len(track) / 2 / RATE, 2), "credit": credit})
            elif kind == "say":
                track += pcm[item[1]] + silence(0.35)
            elif kind == "beat":
                clip = pcm[item[1]]
                track += clip + silence(max(0.0, item[2] - len(clip) / 2 / RATE))
            elif kind == "pause":
                track += silence(item[1])
            elif kind == "chime":
                track += chime()
        wav_path = os.path.join(tmp, "walk.wav")
        with wave.open(wav_path, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
            w.writeframes(bytes(track))
        mp3 = os.path.join(HERE, "walk-guide.mp3")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav_path, "-ac", "1", "-b:a", "48k", mp3], check=True)
    duration = round(len(track) / 2 / RATE, 2)
    with open(os.path.join(HERE, "walk-steps.json"), "w", encoding="utf-8") as f:
        json.dump({"duration": duration, "steps": steps}, f, indent=2, ensure_ascii=False)
    print(f"walk-guide.mp3: {duration:.0f}s, {os.path.getsize(mp3)/1e6:.1f} MB, {len(steps)} steps")


if __name__ == "__main__":
    main()
