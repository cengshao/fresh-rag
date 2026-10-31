"""构建 3 分钟答辩版：无配音母版（带 BGM）+ 字幕预览版。"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(r"D:/桌面/高校迎新/results/video-3min")
ASSETS = Path(r"D:/桌面/高校迎新/results/video-20261031")
OUT_MASTER = ROOT / "rag-demo-3min-master.mp4"
OUT_PREVIEW = ROOT / "rag-demo-3min-preview.mp4"
SCENES = ROOT / "scenes"
SCENES.mkdir(exist_ok=True)

TIMELINE = [
    ("S01", "image", "../video-20261031/cards/title.png", 10.0, 0.0),
    ("S02", "image", "../video-20261031/assets/campus-crop.png", 18.0, 0.0),
    ("S03", "admin", "raw/admin-overview.webm", 20.0, 0.0),
    ("S04", "admin", "raw/admin-knowledge.webm", 18.0, 0.0),
    ("S05", "admin", "raw/admin-test.webm", 24.0, 0.0),
    ("S06", "h5", "raw/h5-single.webm", 20.0, 0.0),
    ("S07", "h5", "raw/h5-multi.webm", 24.0, 7.0),
    ("S08", "h5", "raw/h5-abstain.webm", 15.0, 0.0),
    ("S09", "image", "../video-20261031/cards/chart.png", 16.0, 0.0),
    ("S10", "image", "../../docs/assets/architecture-one-page.png", 15.0, 0.0),
]
TOTAL = sum(x[3] for x in TIMELINE)


def run(cmd: list[str]) -> None:
    print(" ".join(str(x) for x in cmd[:10]), "...")
    subprocess.run(cmd, cwd=ROOT, check=True)


def image_scene(sid: str, source: str, duration: float) -> None:
    src = ROOT / source
    vf = (
        f"scale=1920:1080,zoompan=z='min(zoom+0.00020,1.05)'"
        f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d=1:s=1920x1080:fps=30,trim=duration={duration},setpts=PTS-STARTPTS"
    )
    run(
        [
            "ffmpeg", "-y", "-loop", "1", "-i", str(src), "-vf", vf,
            "-t", str(duration), "-r", "30", "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", f"scenes/{sid}.mp4",
        ]
    )


def admin_scene(sid: str, source: str, duration: float) -> None:
    vf = (
        f"scale=1920:1080,fps=30,tpad=stop_mode=clone:stop_duration=5,"
        f"trim=duration={duration},setpts=PTS-STARTPTS"
    )
    run(
        [
            "ffmpeg", "-y", "-i", source, "-vf", vf, "-t", str(duration), "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", f"scenes/{sid}.mp4",
        ]
    )


def h5_scene(sid: str, source: str, duration: float, trim_start: float) -> None:
    filter_complex = (
        "[0:v]scale=1920:1080,boxblur=18:5,eq=brightness=-0.28:saturation=0.8,"
        f"trim=duration={duration},setpts=PTS-STARTPTS[bg];"
        f"[1:v]crop=480:960:0:0,scale=460:920,pad=480:940:10:10:color=0x0f172a,"
        f"tpad=stop_mode=clone:stop_duration=5,trim=duration={duration},setpts=PTS-STARTPTS[phone];"
        "[bg][phone]overlay=(W-w)/2:50:shortest=1,format=yuv420p[v]"
    )
    run(
        [
            "ffmpeg", "-y", "-loop", "1", "-i", "../video-20261031/assets/network-crop.png",
            "-ss", str(trim_start), "-i", source, "-filter_complex", filter_complex,
            "-map", "[v]", "-t", str(duration), "-r", "30", "-an",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-pix_fmt", "yuv420p", f"scenes/{sid}.mp4",
        ]
    )


def srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def main() -> None:
    scenes = {s["id"]: s for s in json.loads((ROOT / "scenes.json").read_text(encoding="utf-8"))}
    for sid, kind, source, duration, trim_start in TIMELINE:
        if kind == "image":
            image_scene(sid, source, duration)
        elif kind == "admin":
            admin_scene(sid, source, duration)
        else:
            h5_scene(sid, source, duration, trim_start)

    cursor = 0.0
    lines: list[str] = []
    cue = 0
    for sid, _kind, _source, duration, _trim in TIMELINE:
        # 最后一页架构图底部有三条决策，字幕会遮挡；用旁白和画面文字承担。
        if sid != "S10":
            cue += 1
            lines += [
                str(cue),
                f"{srt_time(cursor)} --> {srt_time(cursor + duration)}",
                scenes[sid]["subtitle"],
                "",
            ]
        cursor += duration
    (ROOT / "subtitles.srt").write_text("\n".join(lines), encoding="utf-8")

    (ROOT / "concat.txt").write_text(
        "\n".join(f"file 'scenes/{sid}.mp4'" for sid, *_ in TIMELINE) + "\n",
        encoding="utf-8",
    )
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "concat.mp4"])

    # 母版：画面 + BGM，无人声；留给人声后期。
    run(
        [
            "ffmpeg", "-y", "-i", "concat.mp4", "-i", "bgm.m4a",
            "-filter_complex",
            f"[1:a]atrim=0:{TOTAL},volume=1.0,afade=t=in:st=0:d=1.5,"
            f"afade=t=out:st={TOTAL - 2}:d=2[a]",
            "-map", "0:v", "-map", "[a]", "-t", str(TOTAL),
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
            "-movflags", "+faststart", str(OUT_MASTER),
        ]
    )

    # 字幕预览：方便对时/试听 BGM，不用于最终交付。
    style = (
        "FontName=Microsoft YaHei,FontSize=26,PrimaryColour=&H00FFFFFF,"
        "OutlineColour=&H00101828,BackColour=&H80000000,BorderStyle=3,Outline=1,"
        "Shadow=0,MarginV=48,Alignment=2"
    )
    run(
        [
            "ffmpeg", "-y", "-i", str(OUT_MASTER), "-vf",
            f"subtitles=subtitles.srt:force_style='{style}',"
            f"fade=t=in:st=0:d=0.4,fade=t=out:st={TOTAL - 0.6}:d=0.6",
            "-c:v", "libx264", "-preset", "medium", "-crf", "20",
            "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart",
            str(OUT_PREVIEW),
        ]
    )
    print(f"written {OUT_MASTER}")
    print(f"written {OUT_PREVIEW}")


if __name__ == "__main__":
    main()
