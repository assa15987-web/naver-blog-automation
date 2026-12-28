from __future__ import annotations

import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from playwright.sync_api import Frame, Page, TimeoutError as PlaywrightTimeoutError, sync_playwright

from config import AppConfig, PROFILE_DIR
from content_generator import BlogDraft


@dataclass
class EditorOptions:
    insert_map: bool = True
    insert_stickers: bool = True
    insert_quote_and_dividers: bool = True
    keep_browser_open: bool = True


def _human_delay(min_s: float = 0.35, max_s: float = 0.85) -> None:
    time.sleep(random.uniform(min_s, max_s))


def _launch_persistent(playwright):
    PROFILE_DIR.mkdir(exist_ok=True)
    common_args = dict(
        user_data_dir=str(PROFILE_DIR),
        headless=False,
        viewport={"width": 1380, "height": 900},
        locale="ko-KR",
        args=["--disable-blink-features=AutomationControlled"],
    )
    try:
        # Windows 기본 Edge 브라우저 우선 사용 (별도 다운로드 불필요, 일반 브라우저 환경 유지)
        return playwright.chromium.launch_persistent_context(channel="msedge", **common_args)
    except Exception:
        return playwright.chromium.launch_persistent_context(**common_args)


def open_naver_login(log: Optional[Callable[[str], None]] = None) -> None:
    """사용자가 직접 네이버에 1회 로그인하여 세션을 저장할 수 있도록 브라우저를 엽니다."""
    def emit(msg: str) -> None:
        if log:
            log(msg)

    emit("네이버 로그인 브라우저를 여는 중...")
    with sync_playwright() as p:
        context = _launch_persistent(p)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://nid.naver.com/nidlogin.login", wait_until="domcontentloaded")
        emit("열린 브라우저에서 네이버 로그인을 완료해 주세요. (로그인 후 브라우저를 닫으면 세션이 저장됩니다)")
        try:
            # 사용자가 로그인 완료 후 브라우저를 닫을 때까지 대기
            page.wait_for_event("close", timeout=0)
        except Exception:
            pass
        finally:
            try:
                context.close()
            except Exception:
                pass
    emit("네이버 로그인 세션이 저장되었습니다.")


class NaverSmartEditorAutomator:
    def __init__(
        self,
        cfg: AppConfig,
        options: Optional[EditorOptions] = None,
        log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.cfg = cfg
        self.options = options or EditorOptions()
        self.log = log

    def _emit(self, msg: str) -> None:
        if self.log:
            self.log(msg)

    def _resolve_scope(self, page: Page) -> Page | Frame:
        """스마트에디터 ONE이 메인 페이지에 있는지 iframe(#mainFrame)에 있는지 자동 판별합니다."""
        for _ in range(20):
            try:
                if page.locator(".se-documentTitle, .se-toolbar").count() > 0:
                    return page
            except Exception:
                pass
            main_frame = page.frame(name="mainFrame")
            if main_frame:
                try:
                    if main_frame.locator(".se-documentTitle, .se-toolbar").count() > 0:
                        return main_frame
                except Exception:
                    pass
            time.sleep(0.5)
        return page

    def _dismiss_initial_popups(self, scope: Page | Frame) -> None:
        # "작성 중인 글이 있습니다" 팝업 -> 취소 눌러 새 글 작성
        for sel in [
            "button.se-popup-button-cancel",
            ".se-popup-alert-confirm button.se-popup-button-cancel",
        ]:
            try:
                btn = scope.locator(sel).first
                if btn.is_visible(timeout=1500):
                    btn.click()
                    self._emit("이전 작성 팝업을 닫고 새 글로 시작합니다.")
                    _human_delay(0.4, 0.7)
            except Exception:
                pass

        # 우측 도움말 패널 닫기
        for sel in [
            "button.se-help-panel-close-button",
            ".se-help-panel button[class*='close']",
        ]:
            try:
                btn = scope.locator(sel).first
                if btn.is_visible(timeout=1000):
                    btn.click()
                    _human_delay(0.3, 0.5)
            except Exception:
                pass

    def _type_multiline(self, page: Page, text: str) -> None:
        lines = text.splitlines()
        for idx, line in enumerate(lines):
            if line:
                page.keyboard.insert_text(line)
            if idx < len(lines) - 1:
                page.keyboard.press("Enter")
                _human_delay(0.08, 0.2)

    def _focus_last_body_paragraph(self, scope: Page | Frame, page: Page) -> None:
        try:
            paragraphs = scope.locator(".se-component.se-text .se-text-paragraph")
            count = paragraphs.count()
            if count > 0:
                paragraphs.nth(count - 1).click()
                _human_delay(0.2, 0.4)
                return
        except Exception:
            pass
        page.keyboard.press("Enter")

    def _insert_title(self, scope: Page | Frame, page: Page, title: str) -> None:
        self._emit(f"제목 입력: {title}")
        for sel in [
            ".se-documentTitle .se-text-paragraph",
            ".se-title-text .se-text-paragraph",
            ".se-placeholder:has-text('제목')",
        ]:
            loc = scope.locator(sel).first
            try:
                if loc.is_visible(timeout=3000):
                    loc.click()
                    _human_delay(0.25, 0.5)
                    page.keyboard.insert_text(title)
                    _human_delay(0.3, 0.6)
                    return
            except Exception:
                continue
        raise RuntimeError("스마트에디터 제목 입력란을 찾지 못했습니다.")

    def _insert_quotation(self, scope: Page | Frame, page: Page, quote_text: str) -> None:
        if not quote_text or not self.options.insert_quote_and_dividers:
            return
        self._emit("핵심 요약 인용구 삽입 중...")
        try:
            btn = scope.locator('button[data-name="quotation"]').first
            if btn.is_visible(timeout=2000):
                btn.click()
                _human_delay(0.4, 0.7)

                # 인용구 스타일 선택 팝업이 뜨면 첫 번째 스타일 클릭
                style_opt = scope.locator(
                    ".se-toolbar-option-quotation button, .se-toolbar-option-quotation-line-button"
                ).first
                try:
                    if style_opt.is_visible(timeout=1000):
                        style_opt.click()
                        _human_delay(0.3, 0.6)
                except Exception:
                    pass

                self._type_multiline(page, quote_text)
                _human_delay(0.3, 0.5)

                # 인용구 블록 밖(본문)으로 커서 이동
                page.keyboard.press("ArrowDown")
                page.keyboard.press("ArrowDown")
                _human_delay(0.2, 0.4)
                self._focus_last_body_paragraph(scope, page)
                return
        except Exception as e:
            self._emit(f"인용구 버튼 클릭 실패(일반 텍스트로 대체): {e}")

        self._type_multiline(page, f"[핵심 요약]\n{quote_text}")
        page.keyboard.press("Enter")
        page.keyboard.press("Enter")

    def _insert_divider(self, scope: Page | Frame, page: Page) -> None:
        if not self.options.insert_quote_and_dividers:
            return
        try:
            btn = scope.locator('button[data-name="horizontal-line"]').first
            if btn.is_visible(timeout=1500):
                btn.click()
                _human_delay(0.35, 0.65)
                opt = scope.locator(".se-toolbar-option-horizontal-line button").first
                try:
                    if opt.is_visible(timeout=800):
                        opt.click()
                        _human_delay(0.3, 0.5)
                except Exception:
                    pass
                return
        except Exception:
            pass
        page.keyboard.press("Enter")

    def _upload_photo(
        self, scope: Page | Frame, page: Page, photo_path: Path, caption: str = ""
    ) -> None:
        if not photo_path.exists():
            self._emit(f"사진 파일을 찾을 수 없어 건너뜁니다: {photo_path.name}")
            return

        self._emit(f"사진 업로드 중: {photo_path.name}")
        img_btn = scope.locator('button[data-name="image"]').first
        try:
            with page.expect_file_chooser(timeout=8000) as fc_info:
                img_btn.click()
            fc_info.value.set_files(str(photo_path))
        except Exception as e:
            self._emit(f"사진 업로드 실패({photo_path.name}): {e}")
            return

        # 업로드 완료 대기 (로딩 스피너 사라질 때까지)
        time.sleep(2.2)
        try:
            scope.locator(".se-image-uploading, .se-loading").wait_for(
                state="detached", timeout=15000
            )
        except Exception:
            pass
        _human_delay(0.5, 0.9)

        # 사진 설명(캡션) 입력 시도
        if caption:
            try:
                captions = scope.locator(".se-caption .se-text-paragraph, .se-caption")
                if captions.count() > 0:
                    last_cap = captions.nth(captions.count() - 1)
                    if last_cap.is_visible(timeout=1500):
                        last_cap.click()
                        _human_delay(0.2, 0.4)
                        page.keyboard.insert_text(caption)
                        _human_delay(0.2, 0.4)
            except Exception:
                pass

        # 사진 다음 본문 줄로 이동
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        _human_delay(0.3, 0.5)

    def _insert_sticker(self, scope: Page | Frame, page: Page) -> None:
        if not self.options.insert_stickers:
            return
        self._emit("스티커 삽입 중...")
        try:
            btn = scope.locator('button[data-name="sticker"]').first
            if not btn.is_visible(timeout=2000):
                self._emit("스티커 버튼을 찾지 못해 건너뜁니다.")
                return
            btn.click()
            _human_delay(0.6, 1.0)

            sticker_items = scope.locator(
                ".se-sidebar-element-sticker button.se-sidebar-element-sticker-item-button, "
                ".se-sticker-list button, "
                "button.se-sticker-item-button"
            )
            count = sticker_items.count()
            if count > 0:
                pick = random.randint(0, min(count - 1, 15))
                sticker_items.nth(pick).click()
                _human_delay(0.4, 0.7)
                self._emit("스티커를 삽입했습니다.")
            else:
                self._emit("표시된 스티커 목록이 없어 건너뜁니다.")

            # 사이드바 닫기
            close_btn = scope.locator(".se-sidebar-close-button, button[class*='sidebar-close']").first
            try:
                if close_btn.is_visible(timeout=1000):
                    close_btn.click()
                    _human_delay(0.25, 0.45)
            except Exception:
                pass

            page.keyboard.press("Enter")
        except Exception as e:
            self._emit(f"스티커 삽입 중 예외(건너뜀): {e}")

    def _insert_map(self, scope: Page | Frame, page: Page, place_name: str) -> None:
        if not place_name or not self.options.insert_map:
            return
        self._emit(f"네이버 지도(장소) 검색 및 삽입 중: {place_name}")
        try:
            map_btn = scope.locator('button[data-name="map"]').first
            if not map_btn.is_visible(timeout=2500):
                self._emit("장소(지도) 버튼을 찾지 못해 건너뜁니다.")
                return
            map_btn.click()
            _human_delay(0.7, 1.2)

            # 장소 검색 입력창 찾기
            search_input = scope.locator(
                "input.react-autosuggest__input, "
                ".se-place-search-input input, "
                'input[placeholder*="장소"], '
                'input[placeholder*="검색"]'
            ).first
            search_input.wait_for(state="visible", timeout=5000)
            search_input.click()
            _human_delay(0.2, 0.4)
            page.keyboard.insert_text(place_name)
            _human_delay(0.3, 0.5)
            page.keyboard.press("Enter")
            time.sleep(1.5)

            # 첫 번째 검색 결과 선택 -> 추가 -> 확인
            result_item = scope.locator(
                ".se-place-map-search-result-item, li.se-place-search-result-item"
            ).first
            result_item.wait_for(state="visible", timeout=5000)
            result_item.hover()
            _human_delay(0.2, 0.4)

            add_btn = result_item.locator(
                "button.se-place-add-button, button:has-text('추가')"
            ).first
            if add_btn.is_visible(timeout=2000):
                add_btn.click()
            else:
                result_item.click()
            _human_delay(0.4, 0.7)

            confirm_btn = scope.locator(
                "button.se-popup-button-confirm, button:has-text('확인')"
            ).first
            confirm_btn.wait_for(state="visible", timeout=4000)
            confirm_btn.click()
            _human_delay(0.6, 1.0)
            self._emit(f"지도 삽입 완료: {place_name}")
            page.keyboard.press("Enter")
        except Exception as e:
            self._emit(f"지도 삽입 실패(글 작성은 계속 진행): {e}")
            # 팝업이 열려 있으면 닫기
            try:
                close_btn = scope.locator("button.se-popup-close-button").first
                if close_btn.is_visible(timeout=1000):
                    close_btn.click()
            except Exception:
                pass

    def _click_save_draft(self, scope: Page | Frame) -> bool:
        self._emit("임시저장 버튼 클릭 중...")
        selectors = [
            "button.save_btn__bzc5B",
            'button[class*="save_btn"]',
            'button:has-text("저장")',
        ]
        for sel in selectors:
            buttons = scope.locator(sel)
            count = buttons.count()
            for idx in range(count):
                btn = buttons.nth(idx)
                try:
                    if not btn.is_visible(timeout=1000):
                        continue
                    text = (btn.inner_text() or "").strip()
                    # '발행' 버튼이나 숫자만 있는 목록 버튼은 제외
                    if "발행" in text:
                        continue
                    if text == "저장" or "save_btn" in (btn.get_attribute("class") or ""):
                        btn.click()
                        time.sleep(1.5)
                        self._emit("임시저장이 완료되었습니다! 브라우저에서 확인 후 직접 발행해 주세요.")
                        return True
                except Exception:
                    continue
        self._emit("임시저장 버튼을 자동으로 찾지 못했습니다. 열린 브라우저 상단의 '저장' 버튼을 눌러주세요.")
        return False

    def write_and_save_draft(self, draft: BlogDraft) -> bool:
        write_url = (
            f"https://blog.naver.com/{self.cfg.naver_blog_id}/postwrite"
            if self.cfg.naver_blog_id
            else "https://blog.naver.com/GoBlogWrite.naver"
        )
        self._emit(f"네이버 블로그 글쓰기 페이지로 이동 중... ({write_url})")

        with sync_playwright() as p:
            context = _launch_persistent(p)
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(write_url, wait_until="domcontentloaded", timeout=30000)
            time.sleep(2.5)

            if "nid.naver.com" in page.url:
                context.close()
                raise RuntimeError(
                    "네이버 로그인이 필요합니다. 먼저 '네이버 로그인 설정' 버튼을 눌러 1회 로그인해 주세요."
                )

            scope = self._resolve_scope(page)
            self._dismiss_initial_popups(scope)

            # 1. 제목 입력
            self._insert_title(scope, page, draft.selected_title)

            # 2. 본문 영역 포커스
            self._focus_last_body_paragraph(scope, page)

            # 3. 도입부
            if draft.intro:
                self._emit("도입부 작성 중...")
                self._type_multiline(page, draft.intro)
                page.keyboard.press("Enter")
                page.keyboard.press("Enter")
                _human_delay(0.4, 0.7)

            # 4. 핵심 요약 인용구
            if draft.summary_quote:
                self._insert_quotation(scope, page, draft.summary_quote)
                page.keyboard.press("Enter")

            # 5. 섹션별 본문 + 사진 + 스티커 + 구분선
            for s_idx, sec in enumerate(draft.sections, start=1):
                self._emit(f"섹션 {s_idx}/{len(draft.sections)} 작성 중: {sec.heading}")
                if sec.heading:
                    page.keyboard.press("Control+b")
                    page.keyboard.insert_text(sec.heading)
                    page.keyboard.press("Control+b")
                    page.keyboard.press("Enter")
                    page.keyboard.press("Enter")
                    _human_delay(0.3, 0.6)

                if sec.body_before:
                    self._type_multiline(page, sec.body_before)
                    page.keyboard.press("Enter")
                    page.keyboard.press("Enter")
                    _human_delay(0.3, 0.6)

                for p_pos, photo_num in enumerate(sec.photo_indices):
                    if 1 <= photo_num <= len(draft.photo_paths):
                        p_path = Path(draft.photo_paths[photo_num - 1])
                        caption = (
                            sec.photo_captions[p_pos]
                            if p_pos < len(sec.photo_captions)
                            else ""
                        )
                        self._upload_photo(scope, page, p_path, caption=caption)

                if sec.body_after:
                    self._type_multiline(page, sec.body_after)
                    page.keyboard.press("Enter")
                    page.keyboard.press("Enter")
                    _human_delay(0.3, 0.6)

                if sec.insert_sticker:
                    self._insert_sticker(scope, page)

                if sec.insert_divider and s_idx < len(draft.sections):
                    self._insert_divider(scope, page)
                    page.keyboard.press("Enter")

            # 6. 지도(장소) 삽입
            if draft.place_name:
                self._insert_map(scope, page, draft.place_name)
                page.keyboard.press("Enter")

            # 7. 마무리 및 해시태그
            if draft.outro:
                self._emit("마무리 글 작성 중...")
                self._type_multiline(page, draft.outro)
                page.keyboard.press("Enter")
                page.keyboard.press("Enter")

            if draft.hashtags:
                tags_line = " ".join(f"#{t.lstrip('#')}" for t in draft.hashtags)
                self._emit("해시태그 입력 중...")
                page.keyboard.insert_text(tags_line)
                page.keyboard.press("Enter")
                _human_delay(0.4, 0.7)

            # 8. 임시저장 클릭
            saved = self._click_save_draft(scope)

            if self.options.keep_browser_open:
                self._emit("확인을 위해 브라우저를 열어두었습니다. 확인 후 브라우저 창을 닫아주세요.")
                try:
                    page.wait_for_event("close", timeout=0)
                except Exception:
                    pass

            try:
                context.close()
            except Exception:
                pass
            return saved
