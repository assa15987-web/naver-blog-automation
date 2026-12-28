from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from google import genai
from google.genai import types

from config import AppConfig, DRAFTS_DIR
from photo_analyzer import PhotoInfo, make_thumbnail_bytes, scan_photos


@dataclass
class DraftSection:
    heading: str
    body_before: str = ""
    photo_indices: list[int] = field(default_factory=list)
    photo_captions: list[str] = field(default_factory=list)
    body_after: str = ""
    insert_sticker: bool = False
    insert_divider: bool = True


@dataclass
class BlogDraft:
    category: str
    place_name: str
    title_candidates: list[str]
    selected_title: str
    summary_quote: str
    intro: str
    sections: list[DraftSection]
    outro: str
    hashtags: list[str]
    photo_paths: list[str]
    created_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "BlogDraft":
        sections = [DraftSection(**s) for s in data.get("sections", [])]
        return cls(
            category=data.get("category", "맛집/카페"),
            place_name=data.get("place_name", ""),
            title_candidates=data.get("title_candidates", []),
            selected_title=data.get("selected_title", ""),
            summary_quote=data.get("summary_quote", ""),
            intro=data.get("intro", ""),
            sections=sections,
            outro=data.get("outro", ""),
            hashtags=data.get("hashtags", []),
            photo_paths=data.get("photo_paths", []),
            created_at=data.get("created_at", ""),
        )

    def to_preview_text(self) -> str:
        lines: list[str] = []
        lines.append(f"[제목] {self.selected_title}")
        if self.title_candidates:
            lines.append("\n[제목 후보]")
            for idx, title in enumerate(self.title_candidates, start=1):
                lines.append(f"  {idx}. {title}")
        if self.place_name:
            lines.append(f"\n[지도 삽입 장소] {self.place_name}")
        if self.summary_quote:
            lines.append(f"\n[핵심 요약 인용구]\n{self.summary_quote}")
        lines.append(f"\n[도입부]\n{self.intro}")

        for idx, sec in enumerate(self.sections, start=1):
            lines.append(f"\n--- 섹션 {idx}: {sec.heading} ---")
            if sec.body_before:
                lines.append(sec.body_before)
            for p_idx, photo_num in enumerate(sec.photo_indices):
                caption = sec.photo_captions[p_idx] if p_idx < len(sec.photo_captions) else ""
                lines.append(f"  [사진 #{photo_num}] {caption}")
            if sec.body_after:
                lines.append(sec.body_after)
            tags = []
            if sec.insert_sticker:
                tags.append("스티커")
            if sec.insert_divider:
                tags.append("구분선")
            if tags:
                lines.append(f"  (에디터 요소: {', '.join(tags)})")

        lines.append(f"\n[마무리]\n{self.outro}")
        if self.hashtags:
            lines.append("\n[해시태그]\n" + " ".join(f"#{t.lstrip('#')}" for t in self.hashtags))
        return "\n".join(lines)


def save_draft(draft: BlogDraft, path: Optional[Path] = None) -> Path:
    DRAFTS_DIR.mkdir(exist_ok=True)
    if path is None:
        safe_name = re.sub(r'[\\/:*?"<>|\s]+', "_", draft.place_name or draft.selected_title)[:30]
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = DRAFTS_DIR / f"{timestamp}_{safe_name or 'draft'}.json"
    path.write_text(json.dumps(draft.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_draft(path: Path) -> BlogDraft:
    data = json.loads(path.read_text(encoding="utf-8"))
    return BlogDraft.from_dict(data)


def _build_prompt(
    category: str,
    place_name: str,
    memo: str,
    photos: list[PhotoInfo],
    blog_tone: str,
    sticker_count: int,
) -> str:
    photo_meta_lines = []
    for p in photos:
        meta = f"- 사진 #{p.index}: 파일명={p.filename}"
        if p.taken_at:
            meta += f", 촬영시각={p.taken_at}"
        if p.latitude is not None and p.longitude is not None:
            meta += f", GPS=({p.latitude}, {p.longitude})"
        photo_meta_lines.append(meta)

    category_guide = (
        """
[맛집/카페 특화 포인트]
- 검색자들이 가장 궁금해하는 요소(외관/분위기, 웨이팅·주차, 메뉴 구성과 맛의 구체적 식감·풍미, 가격대·가성비, 재방문 의사)를 사진 순서에 맞춰 자연스럽게 풀어내세요.
- 음식 사진은 실제 사진에 보이는 색감, 플레이팅, 토핑, 양 등을 구체적으로 묘사하세요.
"""
        if "맛집" in category
        else """
[여행/나들이 특화 포인트]
- 검색자들이 가장 궁금해하는 요소(방문 동선, 주차·입장 팁, 포토존과 풍경 분위기, 소요 시간, 함께 가기 좋은 대상)를 사진 순서에 맞춰 생생하게 풀어내세요.
- 풍경/공간 사진은 실제 사진에 보이는 날씨, 빛, 공간감, 포인트를 구체적으로 묘사하세요.
"""
    )

    return f"""당신은 네이버 블로그 애드포스트 수익화와 검색 상위 노출(D.I.A.+ / C-Rank)에 정통한 전문 블로그 작가입니다.
아래 제공된 실제 촬영 사진들과 사용자 메모를 바탕으로, **사람이 직접 방문하고 정성스럽게 쓴 것 같은** 고품질 네이버 블로그 원고를 JSON 형식으로 작성하세요.

[입력 정보]
- 카테고리: {category}
- 장소명: {place_name or "(사진과 메모를 보고 유추)"}
- 사용자 메모: {memo or "(별도 메모 없음 - 사진을 세밀하게 관찰해서 자연스럽게 작성)"}
- 말투/페르소나: {blog_tone}
- 총 사진 개수: {len(photos)}장
- 스티커 삽입 목표 개수: 전체 섹션 중 약 {sticker_count}개 섹션에 insert_sticker=true 설정

[사진 메타데이터]
{chr(10).join(photo_meta_lines)}

{category_guide}

[네이버 검색 노출 & 애드포스트 클릭률(CTR) 최적화 규칙]
1. 제목 후보(title_candidates) 3개:
   - 지역명 + 장소명/메인 키워드 + 클릭을 부르는 구체적 포인트(솔직후기, 꿀팁, 메뉴추천, 주차, 웨이팅, 데이트코스 등)를 조합하세요.
   - 낚시성/과장 광고 문구("대박!", "무조건 가야함!!!")는 피하고 신뢰감 있게 쓰세요.
2. 모바일 가독성과 체류시간:
   - 본문 문단은 모바일 화면에서 읽기 편하게 2~3문장마다 줄바꿈(\\n\\n)을 넣으세요.
   - 전체 본문 분량은 공백 포함 1,300~1,800자 내외로 충실하게 작성하세요 (애드포스트 광고가 자연스럽게 배치될 수 있는 적정 길이).
3. 거짓 정보 금지:
   - 메모나 사진에 없는 구체적 가격, 영업시간, 주소 숫자를 지어내지 마세요. 확실하지 않은 정보는 "방문 전 네이버 지도에서 영업시간 확인 추천"처럼 자연스럽게 처리하세요.
4. 모든 사진 활용:
   - 1번부터 {len(photos)}번까지 모든 사진 번호를 빠짐없이 각 섹션의 `photo_indices`에 흐름대로 배치하세요 (중복 없이).
   - 각 사진마다 짧고 자연스러운 캡션(`photo_captions`)을 1문장으로 작성하세요.
5. 자연스러운 사람 느낌 & 친근한 실용 블로거 문체 반영:
   - "결론적으로", "이상으로 포스팅을 마칩니다", "다양한 메뉴가 준비되어 있습니다" 같은 뻔한 AI 문구를 절대 쓰지 마세요.
   - 아래 실제 블로거 스타일의 문체 특징을 자연스럽게 녹여내세요:
     * 도입부는 경쾌하고 바로 본론으로 들어가기 (예: "오늘은 OOO 소개!!", "OOO 어디 갈지 고민이셨죠? 여기입니당", "안녕하세요 오늘은 ~ 다녀온 후기를 남겨드립니다.")
     * 정보·위치·동선 설명은 `~입니다 / ~합니다`로 깔끔하게 쓰고, 본인 경험·꿀팁·느낌은 `~했어요!`, `~있는데요`, `~입니당`, `일단 추천 !`, `결론 먼저 말씀드리면~`처럼 구어체와 느낌표/물음표(`!`, `!!`, `??`, `~`)를 적당히 섞어 생동감 있게 작성
     * 독자가 헤매지 않도록 실제 방문 동선, 팁, 솔직한 추천 여부를 앞쪽과 중간에 시원하게 짚어주기
     * 제목은 `[지역명 맛집/여행] 장소명 핵심 키워드 솔직 후기` 또는 `장소명 다녀온 후기｜차별화 포인트` 형식을 적극 활용

[반드시 아래 JSON 형식으로만 응답하세요]
{{
  "place_name": "지도 검색에 사용할 정확한 장소명",
  "title_candidates": ["제목 후보 1", "제목 후보 2", "제목 후보 3"],
  "summary_quote": "핵심 정보 2~4줄 요약 (인용구 박스에 들어갈 내용)",
  "intro": "독자의 공감을 끄는 도입부 2~4문장",
  "sections": [
    {{
      "heading": "섹션 소제목 (이모지 1개 정도 자연스럽게 활용 가능)",
      "body_before": "사진을 보여주기 전 자연스러운 연결 문단",
      "photo_indices": [1, 2],
      "photo_captions": ["사진 1에 대한 짧은 설명", "사진 2에 대한 짧은 설명"],
      "body_after": "사진을 본 뒤 구체적인 후기와 팁 문단",
      "insert_sticker": false,
      "insert_divider": true
    }}
  ],
  "outro": "방문 총평, 추천 대상, 자연스러운 마무리 인사",
  "hashtags": ["태그1", "태그2", "태그3", "태그4", "태그5", "태그6", "태그7", "태그8"]
}}
"""


def generate_blog_draft(
    cfg: AppConfig,
    photo_folder: Path,
    category: str,
    place_name: str,
    memo: str,
    max_photos: int = 15,
    log: Optional[Callable[[str], None]] = None,
) -> BlogDraft:
    def emit(msg: str) -> None:
        if log:
            log(msg)

    if not cfg.gemini_api_key:
        raise ValueError(
            "GEMINI_API_KEY가 설정되어 있지 않습니다.\n"
            "설정 메뉴에서 무료 Gemini API 키를 입력해 주세요. (발급: https://aistudio.google.com/apikey)"
        )

    emit("사진 폴더를 스캔하고 촬영 시간 순으로 정렬하는 중...")
    photos = scan_photos(photo_folder, max_photos=max_photos)
    emit(f"총 {len(photos)}장의 사진을 불러왔습니다.")

    prompt = _build_prompt(
        category=category,
        place_name=place_name,
        memo=memo,
        photos=photos,
        blog_tone=cfg.blog_tone,
        sticker_count=cfg.sticker_count,
    )

    parts: list[types.Part] = [types.Part.from_text(text=prompt)]
    emit("AI가 사진을 분석할 수 있도록 이미지를 준비하는 중...")
    for p in photos:
        img_bytes = make_thumbnail_bytes(p.path, max_side=768, quality=72)
        parts.append(types.Part.from_text(text=f"[사진 #{p.index}: {p.filename}]"))
        parts.append(types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"))

    # SDK 내부에서 503/429를 5번씩 1분 넘게 대기하며 멈추는 현상 방지 -> 즉시 다음 모델로 전환
    client = genai.Client(
        api_key=cfg.gemini_api_key,
        http_options=types.HttpOptions(
            timeout=45000,
            retry_options=types.HttpRetryOptions(attempts=1),
        ),
    )
    gen_config = types.GenerateContentConfig(
        response_mime_type="application/json",
        temperature=0.75,
    )
    contents = [types.Content(role="user", parts=parts)]

    # 503(서버 혼잡) / 429(한도 초과) / 404(모델 종료) 발생 시 자동으로 다음 모델로 전환
    fallback_order = [
        cfg.gemini_model,
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
    ]
    candidate_models: list[str] = []
    for m in fallback_order:
        if m and m not in candidate_models:
            candidate_models.append(m)

    response = None
    last_error: Optional[Exception] = None

    for idx, model_name in enumerate(candidate_models):
        try:
            if idx == 0:
                emit(f"Gemini AI({model_name})로 맛집/여행 SEO 원고를 생성하는 중... (15~30초 소요)")
            else:
                emit(f"대체 모델({model_name})로 자동 전환하여 다시 생성 중...")

            response = client.models.generate_content(
                model=model_name,
                contents=contents,
                config=gen_config,
            )
            cfg.gemini_model = model_name
            break
        except Exception as e:
            last_error = e
            err_str = str(e)
            is_retryable = any(
                code in err_str
                for code in ("503", "UNAVAILABLE", "429", "RESOURCE_EXHAUSTED", "404", "NOT_FOUND", "Timeout", "timed out")
            )
            if not is_retryable:
                raise

            if "503" in err_str or "UNAVAILABLE" in err_str:
                emit(f"모델({model_name})이 일시적 트래픽 과부하(503) 상태입니다. 다른 모델로 넘어갑니다...")
            elif "429" in err_str or "RESOURCE_EXHAUSTED" in err_str:
                emit(f"모델({model_name})의 무료 한도가 부족(429)합니다. 다른 모델로 넘어갑니다...")
            elif "404" in err_str or "NOT_FOUND" in err_str:
                emit(f"모델({model_name})을 사용할 수 없습니다(404). 다른 모델로 넘어갑니다...")
            else:
                emit(f"모델({model_name}) 응답 지연으로 다른 모델로 넘어갑니다...")

            time.sleep(1.0)

    if response is None:
        raise RuntimeError(
            f"사용 가능한 모든 Gemini 모델이 현재 혼잡하거나 한도에 도달했습니다. 잠시 후 다시 시도해 주세요.\n(마지막 오류: {last_error})"
        )

    raw_text = (response.text or "").strip()
    if not raw_text:
        raise RuntimeError("AI 응답이 비어 있습니다. 다시 시도해 주세요.")

    # 혹시 코드펜스로 감싸져 온 경우 제거
    if raw_text.startswith("```"):
        raw_text = re.sub(r"^```(?:json)?\s*", "", raw_text)
        raw_text = re.sub(r"\s*```$", "", raw_text)

    data = json.loads(raw_text)
    titles = data.get("title_candidates") or [f"{place_name} 솔직 방문 후기"]
    sections = []
    used_indices: set[int] = set()

    for sec in data.get("sections", []):
        valid_indices = [
            int(i) for i in sec.get("photo_indices", []) if 1 <= int(i) <= len(photos)
        ]
        used_indices.update(valid_indices)
        captions = [str(c) for c in sec.get("photo_captions", [])]
        sections.append(
            DraftSection(
                heading=str(sec.get("heading", "")).strip(),
                body_before=str(sec.get("body_before", "")).strip(),
                photo_indices=valid_indices,
                photo_captions=captions,
                body_after=str(sec.get("body_after", "")).strip(),
                insert_sticker=bool(sec.get("insert_sticker", False)),
                insert_divider=bool(sec.get("insert_divider", True)),
            )
        )

    # AI가 누락한 사진이 있다면 마지막 섹션에 안전하게 포함
    missing = [i for i in range(1, len(photos) + 1) if i not in used_indices]
    if missing and sections:
        sections[-1].photo_indices.extend(missing)
        sections[-1].photo_captions.extend([""] * len(missing))

    hashtags = [
        str(tag).strip().lstrip("#").replace(" ", "")
        for tag in data.get("hashtags", [])
        if str(tag).strip()
    ][:10]

    draft = BlogDraft(
        category=category,
        place_name=place_name.strip() or str(data.get("place_name", "")).strip(),
        title_candidates=[str(t).strip() for t in titles if str(t).strip()],
        selected_title=str(titles[0]).strip(),
        summary_quote=str(data.get("summary_quote", "")).strip(),
        intro=str(data.get("intro", "")).strip(),
        sections=sections,
        outro=str(data.get("outro", "")).strip(),
        hashtags=hashtags,
        photo_paths=[str(p.path) for p in photos],
    )

    saved_path = save_draft(draft)
    emit(f"원고 생성 완료! 초안 파일 저장됨: {saved_path.name}")
    return draft
