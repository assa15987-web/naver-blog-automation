from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from PIL import ExifTags, Image, ImageOps

from config import SUPPORTED_IMAGE_EXTENSIONS


@dataclass
class PhotoInfo:
    index: int  # 1-based index after sorting
    path: Path
    filename: str
    taken_at: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    width: int = 0
    height: int = 0


def _ratio_to_float(val) -> float:
    try:
        return float(val)
    except Exception:
        if isinstance(val, tuple) and len(val) == 2 and val[1] != 0:
            return float(val[0]) / float(val[1])
        return 0.0


def _dms_to_decimal(dms, ref: str) -> Optional[float]:
    try:
        if not dms or len(dms) != 3:
            return None
        deg = _ratio_to_float(dms[0])
        minutes = _ratio_to_float(dms[1])
        seconds = _ratio_to_float(dms[2])
        decimal = deg + (minutes / 60.0) + (seconds / 3600.0)
        if ref in ("S", "W"):
            decimal = -decimal
        return round(decimal, 6)
    except Exception:
        return None


def _extract_exif(image: Image.Image) -> tuple[Optional[str], Optional[float], Optional[float]]:
    taken_at: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None

    try:
        exif = image.getexif()
        if not exif:
            return taken_at, lat, lon

        tag_map = {ExifTags.TAGS.get(k, k): v for k, v in exif.items()}
        raw_dt = tag_map.get("DateTimeOriginal") or tag_map.get("DateTime")
        if isinstance(raw_dt, str) and raw_dt.strip():
            try:
                parsed = datetime.strptime(raw_dt.strip(), "%Y:%m:%d %H:%M:%S")
                taken_at = parsed.strftime("%Y-%m-%d %H:%M")
            except ValueError:
                taken_at = raw_dt.strip()

        gps_ifd = None
        if hasattr(exif, "get_ifd"):
            try:
                gps_ifd = exif.get_ifd(0x8825)
            except Exception:
                gps_ifd = None

        if gps_ifd:
            gps_tags = {ExifTags.GPSTAGS.get(k, k): v for k, v in gps_ifd.items()}
            if "GPSLatitude" in gps_tags and "GPSLatitudeRef" in gps_tags:
                lat = _dms_to_decimal(gps_tags["GPSLatitude"], str(gps_tags["GPSLatitudeRef"]))
            if "GPSLongitude" in gps_tags and "GPSLongitudeRef" in gps_tags:
                lon = _dms_to_decimal(gps_tags["GPSLongitude"], str(gps_tags["GPSLongitudeRef"]))
    except Exception:
        pass

    return taken_at, lat, lon


def scan_photos(folder: Path, max_photos: int = 20) -> list[PhotoInfo]:
    """폴더 내 이미지를 촬영 시간 순(없으면 파일명 순)으로 정렬해 반환합니다."""
    if not folder.exists() or not folder.is_dir():
        raise FileNotFoundError(f"사진 폴더를 찾을 수 없습니다: {folder}")

    candidates = [
        p
        for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_EXTENSIONS
    ]
    if not candidates:
        raise ValueError(f"폴더에 지원하는 이미지 파일이 없습니다: {folder}")

    raw_items: list[tuple[str, PhotoInfo]] = []
    for path in candidates:
        taken_at = None
        lat = None
        lon = None
        w, h = 0, 0
        try:
            with Image.open(path) as img:
                w, h = img.size
                taken_at, lat, lon = _extract_exif(img)
        except Exception:
            pass

        sort_key = taken_at if taken_at else f"9999-99-99 {path.name.lower()}"
        raw_items.append(
            (
                sort_key,
                PhotoInfo(
                    index=0,
                    path=path.resolve(),
                    filename=path.name,
                    taken_at=taken_at,
                    latitude=lat,
                    longitude=lon,
                    width=w,
                    height=h,
                ),
            )
        )

    raw_items.sort(key=lambda item: (item[0], item[1].filename.lower()))
    selected = [item[1] for item in raw_items[:max_photos]]
    for idx, info in enumerate(selected, start=1):
        info.index = idx

    return selected


def make_thumbnail_bytes(photo_path: Path, max_side: int = 1024, quality: int = 80) -> bytes:
    """AI 비전 분석용 경량 JPEG 바이트를 생성합니다 (원본 파일은 변경하지 않음)."""
    with Image.open(photo_path) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        elif img.mode == "L":
            img = img.convert("RGB")

        img.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()
