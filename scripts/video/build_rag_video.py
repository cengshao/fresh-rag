"""把录屏、AI 空镜、图表与旁白拼成 16:9 演示视频。"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(r"D:/桌面/高校迎新/results/video-20261031")
RAW = ROOT / "raw"
AUDIO = ROOT / "audio"
SCENES = ROOT / "scenes"
OUT = ROOT / "rag-demo-5min.mp4"

SCENES.mkdir(exist_ok=True)

# (id, kind, source, audio, duration, trim_start)
# kind: image / admin / h5
TIMELINE = [
    ("S01", "image", "cards/title.png", "audio/S01.wav", 23.5, 0),
    ("S02", "image", "assets/campus-crop.png", "audio/S02.wav", 32.1, 0),
    ("S03", "admin", "raw/admin-overview.webm", "audio/S03.wav", 26.6, 0),
    ("S04", "admin", "raw/admin-knowledge.webm", "audio/S04.wav", 23.9, 0),
    ("S05", "admin", "raw/admin-chunks.webm", "audio/S05.wav", 19.5, 0),
    ("S06", "admin", "raw/admin-test.webm", "audio/S06.wav", 26.6, 0),
    ("S07", "h5", "raw/h5-home.webm", "audio/S07.wav", 17.0, 0),
    ("S08", "h5", "raw/h5-single.webm", "audio/S08.wav", 20.0, 0),
    ("S09", "h5", "raw/h5-multi.webm", "audio/S09.wav", 21.1, 12.5),
    ("S10", "h5", "raw/h5-abstain.webm", "audio/S10.wav", 22.5, 0),
    ("S11", "h5", "raw/h5-single.webm", "audio/S11.wav", 20.3, 5.0),
    ("S12", "image", "cards/chart.png", "audio/S12.wav", 36.0, 0),
    ("S13", "image", "D:/桌面/高校迎新/docs/assets/architecture-one-page.png", "audio/S13.wav", 28.2, 0),
]


def run(cmd: list[str]) -> None:
    print(" ".join(str(x) for x in cmd[:10]), "...")
    subprocess.run(cmd, cwd=ROOT, check=True)


def image_scene(sid: str, source: str, audio: str, duration: float) -> None:
    frames = int(duration * 30)
    vf = (
        f"scale=1920:1080,zoompan=z='min(zoom+0.00022,1.07)'"
        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d=1:s=1920x1080:fps=30,trim=duration={duration},setpts=PTS-STARTPTS"
    )
    run(
        [
            "ffmpeg", "-y", "-loop", "1", "-i", source, "-i", audio,
            "-vf", vf, "-t", str(duration), "-r", "30",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            f"scenes/{sid}.mp4",
        ]
    )


def admin_scene(sid: str, source: str, audio: str, duration: float) -> None:
    vf = (
        f"scale=1920:1080,fps=30,tpad=stop_mode=clone:stop_duration=4,"
        f"trim=duration={duration},setpts=PTS-STARTPTS"
    )
    run(
        [
            "ffmpeg", "-y", "-i", source, "-i", audio,
            "-vf", vf, "-t", str(duration),
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            f"scenes/{sid}.mp4",
        ]
    )


def h5_scene(sid: str, source: str, audio: str, duration: float, trim_start: float) -> None:
    filter_complex = (
        "[0:v]scale=1920:1080,boxblur=18:5,eq=brightness=-0.28:saturation=0.8,"
        f"trim=duration={duration},setpts=PTS-STARTPTS[bg];"
        f"[1:v]crop=480:960:0:0,scale=460:920,pad=480:940:10:10:color=0x0f172a,"
        f"tpad=stop_mode=clone:stop_duration=4,trim=duration={duration},setpts=PTS-STARTPTS[phone];"
        "[bg][phone]overlay=(W-w)/2:50:shortest=1,format=yuv420p[v]"
    )
    run(
        [
            "ffmpeg", "-y", "-loop", "1", "-i", "assets/network-crop.png",
            "-ss", str(trim_start), "-i", source, "-i", audio,
            "-filter_complex", filter_complex, "-map", "[v]", "-map", "2:a",
            "-t", str(duration), "-r", "30",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            f"scenes/{sid}.mp4",
        ]
    )


def srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main() -> None:
    scenes = json.loads((ROOT / "script/scenes.json").read_text(encoding="utf-8"))
    subs = {s["id"]: s["subtitle"] for s in scenes}
    for sid, kind, source, audio, duration, trim_start in TIMELINE:
        if (SCENES / f"{sid}.mp4").exists():
            print(f"skip existing scenes/{sid}.mp4")
            continue
        if kind == "image":
            image_scene(sid, source, audio, duration)
        elif kind == "admin":
            admin_scene(sid, source, audio, duration)
        else:
            h5_scene(sid, source, audio, duration, trim_start)

    # SRT：每个镜头一条字幕，覆盖该镜头时长。
    cursor = 0.0
    lines: list[str] = []
    cue = 0
    for sid, _kind, _source, _audio, duration, _trim in TIMELINE:
        # 最后一页架构图底部有三条关键决策，字幕会遮挡，交给旁白与画面文字。
        if sid != "S13" and subs.get(sid):
            cue += 1
            lines += [str(cue), f"{srt_time(cursor)} --> {srt_time(cursor + duration)}", subs[sid], ""]
        cursor += duration
    (ROOT / "subtitles.srt").write_text("\n".join(lines), encoding="utf-8")

    concat = ROOT / "concat.txt"
    concat.write_text(
        "\n".join(f"file 'scenes/{sid}.mp4'" for sid, *_ in TIMELINE) + "\n",
        encoding="utf-8",
    )
    run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt",
            "-c", "copy", "concat.mp4",
        ]
    )
    total = sum(x[4] for x in TIMELINE)
    style = (
        "FontName=Microsoft YaHei,FontSize=26,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00101828,BackColour=&H80000000,BorderStyle=3,Outline=1,"
        "Shadow=0,MarginV=48,Alignment=2"
    )
    run(
        [
            "ffmpeg", "-y", "-i", "concat.mp4",
            "-vf",
            f"subtitles=subtitles.srt:force_style='{style}',"
            f"fade=t=in:st=0:d=0.4,fade=t=out:st={total - 0.6}:d=0.6",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
            str(OUT),
        ]
    )
    print(f"written {OUT}, duration ~{total:.1f}s")


if __name__ == "__main__":
    main()
