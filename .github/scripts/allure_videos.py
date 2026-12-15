#!/usr/bin/env python3
"""실패 영상이 너무 크면 Allure 리포트 밖(videos 폴더)으로 빼고, 리포트에는 '어느 파일을 보면 되는지' 안내를 남긴다.

Allure 3 한 파일 리포트(index.html)는 첨부를 전부 HTML 안에 넣는다. 평소에는 영상을 리포트 안에서 바로
재생할 수 있어 편하지만, 실패가 몰린 날은 파일이 커진다(실패 테스트 17개 x 재시도 3회 = 117MB, 2026-12-15 실측).
그래서 영상 합계가 기준(기본 100MB)을 넘을 때만 영상을 빼낸다.

    python .github/scripts/allure_videos.py <allure-results> <영상을 옮길 폴더> [--threshold-mb 100]

- 기준 이하: 아무것도 바꾸지 않는다(영상은 리포트 안에 들어간다).
- 기준 초과: mp4 를 <영상을 옮길 폴더>/<첨부 이름>.mp4 로 옮기고, 그 자리에 안내 첨부(text/plain)를 넣는다.
  워크플로가 리포트를 만든 뒤 이 폴더를 allure-report/videos 로 옮긴다.
- 오류가 나도 종료 코드는 0 이다 — 영상 정리 때문에 리포트 생성이 멈추면 안 된다.
"""
import argparse
import datetime as dt
import json
import os
import re
import struct
import sys
from pathlib import Path

KST = dt.timezone(dt.timedelta(hours=9))
VIDEO_TYPE = "video/mp4"


def log(msg):
    print(f"[videos] {msg}", file=sys.stderr)


def warn(msg):
    # 런 화면(Annotations)에도 보이게 GitHub 경고 형식으로 남긴다
    print(f"::warning title=Allure 영상 정리::{msg}", flush=True)
    log(msg)


def mp4_seconds(path):
    # mp4 의 mvhd 상자에서 길이(초)를 읽는다 — ffprobe 같은 외부 도구 없이
    try:
        with open(path, "rb") as fh:
            data = fh.read()
        i = data.find(b"mvhd")
        if i < 0:
            return None
        if data[i + 4] == 1:  # version 1: 64비트 길이
            timescale, duration = struct.unpack(">IQ", data[i + 24:i + 36])
        else:
            timescale, duration = struct.unpack(">II", data[i + 16:i + 24])
        return duration / timescale if timescale else None
    except Exception:
        return None


def kst(ms):
    return dt.datetime.fromtimestamp(ms / 1000, KST).strftime("%H:%M:%S")


def videos_in(node):
    # 결과와 단계(step) 안의 영상 첨부를 모두 모은다
    found = [a for a in (node.get("attachments") or []) if a.get("type") == VIDEO_TYPE]
    for step in node.get("steps") or []:
        found += videos_in(step)
    return found


def safe_name(name):
    # 첨부 이름을 파일 이름으로 쓸 수 있게 다듬는다 — 경로 구분자와 upload-artifact 가 거부하는 문자(" : < > | * ? 줄바꿈)를 바꾼다.
    # 거부 문자가 하나라도 있으면 아티팩트 업로드가 통째로 실패한다(parametrize 값에 URL 이 들어가는 경우 등).
    name = re.sub(r'[\\/:*?"<>|\r\n]+', "_", name or "video").strip() or "video"
    return name if name.lower().endswith(".mp4") else f"{name}.mp4"


def note_lines(result, target, tag, seconds):
    lines = [
        f"영상 파일: videos/{target.name}",
        "  → 이 리포트(index.html)와 같은 폴더의 videos 폴더 안에 있어요.",
        "  → 파일 이름 끝의 시각은 UTC예요(한국 시각보다 9시간 느려요).",
        "",
        f"테스트: {result.get('fullName') or result.get('name', '?')}  ({tag})",
    ]
    if isinstance(result.get("start"), int) and isinstance(result.get("stop"), int):
        took = (result["stop"] - result["start"]) / 1000
        lines.append(f"테스트 시간: {kst(result['start'])} ~ {kst(result['stop'])} KST ({took:.1f}초)")
    lines += [
        f"영상 길이: {seconds:.1f}초" if seconds else "영상 길이: 확인 못 함",
        "실패 장면: 영상 끝부분이에요. 녹화는 이 테스트를 시작할 때 켜지고 실패 직후 멈춰요.",
        "같은 순간의 화면은 이 테스트의 screenshot_failed_… 첨부에도 있어요.",
    ]
    return lines


def split(results_dir, video_dir, threshold_mb):
    results = []
    for path in results_dir.glob("*-result.json"):
        try:
            results.append((path, json.loads(path.read_text(encoding="utf-8"))))
        except Exception as exc:  # 깨진 결과 파일은 건너뛴다
            warn(f"결과 파일을 읽지 못해 건너뛰어요 {path.name}: {exc!r}")

    total = 0
    for _, result in results:
        for att in videos_in(result):
            src = results_dir / str(att.get("source", ""))
            if src.is_file():
                total += src.stat().st_size
    total_mb = total / 1048576
    if total_mb <= threshold_mb:
        log(f"영상 합계 {total_mb:.1f}MB (기준 {threshold_mb}MB 이하) — 리포트 안에 넣어요")
        return
    log(f"영상 합계 {total_mb:.1f}MB (기준 {threshold_mb}MB 초과) — {video_dir} 로 옮겨요")

    # 같은 테스트의 재시도를 시작 시각 순으로 세어 '총 n번 실행 중 k번째' 를 붙인다
    order = {}
    for _, result in sorted(results, key=lambda r: r[1].get("start") or 0):
        key = result.get("historyId") or result.get("fullName") or result.get("uuid")
        order.setdefault(key, []).append(result.get("uuid"))

    video_dir.mkdir(parents=True, exist_ok=True)
    moved = 0
    for path, result in results:
        atts = videos_in(result)
        if not atts:
            continue
        key = result.get("historyId") or result.get("fullName") or result.get("uuid")
        runs = order.get(key, [result.get("uuid")])
        tag = f"총 {len(runs)}번 실행 중 {runs.index(result.get('uuid')) + 1}번째"
        for att in atts:
            src = results_dir / str(att.get("source", ""))
            if not src.is_file():
                continue
            name = safe_name(att.get("name"))
            target, n = video_dir / name, 2
            while target.exists():  # 이름이 겹치면 번호를 붙인다
                target, n = video_dir / f"{name[:-4]}_{n}.mp4", n + 1
            seconds = mp4_seconds(src)
            src.replace(target)
            note = f"{src.stem}-video-note.txt"
            (results_dir / note).write_text("\n".join(note_lines(result, target, tag, seconds)) + "\n", encoding="utf-8")
            att.update(name=f"🎬 영상은 videos 폴더에 → {target.name}", source=note, type="text/plain")
            moved += 1
        # 이 결과의 영상을 다 옮긴 뒤에 결과 파일을 고친다(옮긴 영상과 첨부 정보가 어긋나지 않게).
        # 임시 파일에 다 쓴 다음 바꿔 끼워, 중간에 끊겨도 결과 파일이 반쯤 쓰인 채로 남지 않게 한다.
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    log(f"영상 {moved}개를 옮겼어요")


def main():
    parser = argparse.ArgumentParser(description="큰 실패 영상을 Allure 리포트 밖으로 뺀다")
    parser.add_argument("results_dir", type=Path)
    parser.add_argument("video_dir", type=Path)
    parser.add_argument("--threshold-mb", type=float, default=100.0)
    args = parser.parse_args()
    try:
        if args.results_dir.is_dir():
            split(args.results_dir, args.video_dir, args.threshold_mb)
        else:
            log(f"{args.results_dir} 가 없어요 — 건너뛰어요")
    except Exception as exc:
        warn(f"영상 정리 실패(리포트는 그대로 만들어요): {exc!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
