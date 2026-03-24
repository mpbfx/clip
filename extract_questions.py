#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

import cv2
import numpy as np


@dataclass
class FrameSample:
    time_sec: float
    frame: np.ndarray
    gray_signature: np.ndarray
    hash_signature: np.ndarray


@dataclass
class Segment:
    index: int
    start_time: float
    first_frame: np.ndarray
    candidate_frame: Optional[np.ndarray] = None
    candidate_time: Optional[float] = None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="根据画面变化自动从视频中导出题目截图。"
    )
    parser.add_argument("input", type=Path, help="输入视频路径")
    parser.add_argument(
        "-o",
        "--output-dir",
        type=Path,
        default=Path("output_questions"),
        help="输出目录，默认 output_questions",
    )
    parser.add_argument(
        "--sample-fps",
        type=float,
        default=2.0,
        help="检测用采样帧率，默认 2.0",
    )
    parser.add_argument(
        "--diff-threshold",
        type=float,
        default=6.0,
        help="判定为切换画面的综合阈值，默认 6.0",
    )
    parser.add_argument(
        "--stable-seconds",
        type=float,
        default=1.0,
        help="切换后等待多久再截取该段代表帧，默认 1.0 秒",
    )
    parser.add_argument(
        "--min-segment-seconds",
        type=float,
        default=2.0,
        help="最短片段长度，小于该值的片段视为噪声，默认 2.0 秒",
    )
    parser.add_argument(
        "--dedupe-threshold",
        type=float,
        default=3.0,
        help="导出前去重阈值，越小越严格，默认 3.0",
    )
    parser.add_argument(
        "--roi",
        type=str,
        help="仅对指定区域检测并导出，格式 x,y,w,h，例如 120,200,1400,900",
    )
    parser.add_argument(
        "--resize-width",
        type=int,
        default=320,
        help="比较前缩放宽度，默认 320",
    )
    parser.add_argument(
        "--prefix",
        type=str,
        default="question",
        help="输出图片前缀，默认 question",
    )
    return parser.parse_args()


def parse_roi(raw: Optional[str]) -> Optional[Tuple[int, int, int, int]]:
    if not raw:
        return None
    parts = [int(p.strip()) for p in raw.split(",")]
    if len(parts) != 4:
        raise ValueError("--roi 必须是 x,y,w,h")
    x, y, w, h = parts
    if w <= 0 or h <= 0:
        raise ValueError("--roi 的宽高必须大于 0")
    return x, y, w, h


def apply_roi(frame: np.ndarray, roi: Optional[Tuple[int, int, int, int]]) -> np.ndarray:
    if roi is None:
        return frame
    x, y, w, h = roi
    height, width = frame.shape[:2]
    x = max(0, min(x, width - 1))
    y = max(0, min(y, height - 1))
    w = min(w, width - x)
    h = min(h, height - y)
    return frame[y : y + h, x : x + w]


def make_signature(frame: np.ndarray, resize_width: int) -> np.ndarray:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape[:2]
    if width > resize_width:
        resize_height = max(1, int(height * resize_width / width))
        gray = cv2.resize(gray, (resize_width, resize_height), interpolation=cv2.INTER_AREA)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    return gray


def make_hash_signature(frame: np.ndarray, hash_size: int = 8) -> np.ndarray:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    reduced = cv2.resize(gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    return (reduced[:, 1:] > reduced[:, :-1]).flatten()


def mean_diff(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean(cv2.absdiff(a, b)))


def hamming_diff(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.count_nonzero(a != b))


def change_score(
    gray_a: np.ndarray, gray_b: np.ndarray, hash_a: np.ndarray, hash_b: np.ndarray
) -> float:
    return mean_diff(gray_a, gray_b) + hamming_diff(hash_a, hash_b) * 0.8


def capture_sample(
    cap: cv2.VideoCapture, time_sec: float, roi: Optional[Tuple[int, int, int, int]], resize_width: int
) -> Optional[FrameSample]:
    cap.set(cv2.CAP_PROP_POS_MSEC, max(time_sec, 0) * 1000.0)
    ok, frame = cap.read()
    if not ok or frame is None:
        return None
    cropped = apply_roi(frame, roi)
    if cropped.size == 0:
        return None
    signature = make_signature(cropped, resize_width)
    hash_signature = make_hash_signature(cropped)
    return FrameSample(
        time_sec=time_sec,
        frame=cropped,
        gray_signature=signature,
        hash_signature=hash_signature,
    )


def choose_export_frame(segment: Segment) -> Tuple[np.ndarray, float]:
    if segment.candidate_frame is not None and segment.candidate_time is not None:
        return segment.candidate_frame, segment.candidate_time
    return segment.first_frame, segment.start_time


def export_segment(
    segment: Segment,
    output_dir: Path,
    prefix: str,
    exported: list[tuple[float, Path]],
    previous_signature: Optional[Tuple[np.ndarray, np.ndarray]],
    dedupe_threshold: float,
    resize_width: int,
) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    frame, time_sec = choose_export_frame(segment)
    gray_signature = make_signature(frame, resize_width)
    hash_signature = make_hash_signature(frame)
    if previous_signature is not None:
        previous_gray, previous_hash = previous_signature
        if (
            change_score(gray_signature, previous_gray, hash_signature, previous_hash)
            < dedupe_threshold
        ):
            return previous_signature

    file_name = f"{prefix}_{segment.index:03d}_{format_time_for_name(time_sec)}.png"
    output_path = output_dir / file_name
    cv2.imwrite(str(output_path), frame)
    exported.append((time_sec, output_path))
    return gray_signature, hash_signature


def format_time_for_name(time_sec: float) -> str:
    total_ms = int(round(time_sec * 1000))
    hours = total_ms // 3_600_000
    minutes = (total_ms % 3_600_000) // 60_000
    seconds = (total_ms % 60_000) // 1000
    millis = total_ms % 1000
    return f"{hours:02d}-{minutes:02d}-{seconds:02d}-{millis:03d}"


def write_manifest(output_dir: Path, exported: list[tuple[float, Path]]) -> None:
    manifest_path = output_dir / "manifest.csv"
    with manifest_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["index", "time_sec", "image"])
        for idx, (time_sec, image_path) in enumerate(exported, start=1):
            writer.writerow([idx, f"{time_sec:.3f}", image_path.name])


def main() -> int:
    args = parse_args()
    roi = parse_roi(args.roi)

    if not args.input.exists():
        raise FileNotFoundError(f"输入视频不存在: {args.input}")
    if args.sample_fps <= 0:
        raise ValueError("--sample-fps 必须大于 0")

    output_dir = args.output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    cap = cv2.VideoCapture(str(args.input))
    if not cap.isOpened():
        raise RuntimeError(f"无法打开视频: {args.input}")

    fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
    frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
    duration = frame_count / fps if fps > 0 and frame_count > 0 else 0.0
    if duration <= 0:
        duration = 60.0

    step = 1.0 / args.sample_fps
    current_time = 0.0
    sample = capture_sample(cap, current_time, roi, args.resize_width)
    if sample is None:
        raise RuntimeError("无法读取视频首帧")

    segment_index = 1
    current_segment = Segment(
        index=segment_index,
        start_time=sample.time_sec,
        first_frame=sample.frame.copy(),
    )
    previous_sample = sample
    exported: list[tuple[float, Path]] = []
    previous_export_signature: Optional[Tuple[np.ndarray, np.ndarray]] = None

    while current_time + step < duration:
        current_time += step
        sample = capture_sample(cap, current_time, roi, args.resize_width)
        if sample is None:
            break

        elapsed = sample.time_sec - current_segment.start_time
        if current_segment.candidate_frame is None and elapsed >= args.stable_seconds:
            current_segment.candidate_frame = sample.frame.copy()
            current_segment.candidate_time = sample.time_sec

        diff_value = change_score(
            previous_sample.gray_signature,
            sample.gray_signature,
            previous_sample.hash_signature,
            sample.hash_signature,
        )
        if diff_value >= args.diff_threshold:
            segment_duration = sample.time_sec - current_segment.start_time
            if segment_duration >= args.min_segment_seconds:
                previous_export_signature = export_segment(
                    current_segment,
                    output_dir,
                    args.prefix,
                    exported,
                    previous_export_signature,
                    args.dedupe_threshold,
                    args.resize_width,
                )
                segment_index += 1
            current_segment = Segment(
                index=segment_index,
                start_time=sample.time_sec,
                first_frame=sample.frame.copy(),
            )

        previous_sample = sample

    final_duration = max(previous_sample.time_sec - current_segment.start_time, 0.0)
    if final_duration >= args.min_segment_seconds or not exported:
        export_segment(
            current_segment,
            output_dir,
            args.prefix,
            exported,
            previous_export_signature,
            args.dedupe_threshold,
            args.resize_width,
        )

    cap.release()
    write_manifest(output_dir, exported)

    print(f"导出完成，共输出 {len(exported)} 张图片")
    print(f"输出目录: {output_dir.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
