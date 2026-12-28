from __future__ import annotations

import argparse
from pathlib import Path

from config import load_config
from content_generator import generate_blog_draft, load_draft
from gui_app import launch_gui
from naver_editor import EditorOptions, NaverSmartEditorAutomator, open_naver_login


def main() -> None:
    parser = argparse.ArgumentParser(
        description="네이버 맛집·여행 블로그 자동화 프로그램 (임시저장 전용)"
    )
    parser.add_argument("--login", action="store_true", help="네이버 1회 로그인 브라우저 실행")
    parser.add_argument("--folder", type=str, help="사진 폴더 경로 (CLI 모드)")
    parser.add_argument(
        "--category",
        type=str,
        default="맛집/카페",
        choices=["맛집/카페", "여행/나들이"],
        help="포스팅 카테고리",
    )
    parser.add_argument("--place", type=str, default="", help="지도 검색용 장소명")
    parser.add_argument("--memo", type=str, default="", help="방문 메모")
    parser.add_argument("--draft", type=str, help="기존 생성된 초안 JSON으로 바로 임시저장")
    parser.add_argument("--no-map", action="store_true", help="지도 삽입 생략")
    parser.add_argument("--no-sticker", action="store_true", help="스티커 삽입 생략")
    parser.add_argument("--generate-only", action="store_true", help="원고 JSON만 생성하고 종료")

    args = parser.parse_args()
    cfg = load_config()

    if args.login:
        open_naver_login(log=print)
        return

    if args.draft:
        draft = load_draft(Path(args.draft))
        automator = NaverSmartEditorAutomator(
            cfg=cfg,
            options=EditorOptions(
                insert_map=not args.no_map,
                insert_stickers=not args.no_sticker,
            ),
            log=print,
        )
        automator.write_and_save_draft(draft)
        return

    if args.folder:
        folder_path = Path(args.folder)
        memo_text = args.memo
        memo_file = folder_path / "memo.txt"
        if not memo_text and memo_file.exists():
            memo_text = memo_file.read_text(encoding="utf-8").strip()

        draft = generate_blog_draft(
            cfg=cfg,
            photo_folder=folder_path,
            category=args.category,
            place_name=args.place,
            memo=memo_text,
            log=print,
        )
        print("\n" + "=" * 60)
        print(draft.to_preview_text())
        print("=" * 60 + "\n")

        if args.generate_only:
            return

        automator = NaverSmartEditorAutomator(
            cfg=cfg,
            options=EditorOptions(
                insert_map=not args.no_map,
                insert_stickers=not args.no_sticker,
            ),
            log=print,
        )
        automator.write_and_save_draft(draft)
        return

    # 인자가 없으면 기본으로 쉬운 GUI 창 실행
    launch_gui()


if __name__ == "__main__":
    main()
