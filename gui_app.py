from __future__ import annotations

import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Optional

from config import AppConfig, DRAFTS_DIR, POSTS_DIR, load_config, save_config
from content_generator import BlogDraft, generate_blog_draft, load_draft, save_draft
from naver_editor import EditorOptions, NaverSmartEditorAutomator, open_naver_login


class SettingsDialog(tk.Toplevel):
    def __init__(self, parent: tk.Tk, cfg: AppConfig, on_saved) -> None:
        super().__init__(parent)
        self.title("환경 설정 (API 키 / 블로그 정보)")
        self.geometry("560x360")
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.cfg = cfg
        self.on_saved = on_saved

        frame = ttk.Frame(self, padding=16)
        frame.pack(fill=tk.BOTH, expand=True)

        # Gemini API Key
        ttk.Label(frame, text="Gemini API 키 (무료 발급 가능):").grid(
            row=0, column=0, sticky=tk.W, pady=(0, 4)
        )
        key_row = ttk.Frame(frame)
        key_row.grid(row=1, column=0, sticky=tk.EW, pady=(0, 10))
        self.api_key_var = tk.StringVar(value=cfg.gemini_api_key)
        ttk.Entry(key_row, textvariable=self.api_key_var, width=48, show="*").pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )
        ttk.Button(
            key_row,
            text="무료 키 발급",
            command=lambda: webbrowser.open("https://aistudio.google.com/apikey"),
        ).pack(side=tk.LEFT, padx=(6, 0))

        # Gemini Model
        ttk.Label(frame, text="AI 모델:").grid(row=2, column=0, sticky=tk.W, pady=(0, 4))
        self.model_var = tk.StringVar(value=cfg.gemini_model)
        ttk.Combobox(
            frame,
            textvariable=self.model_var,
            values=[
                "gemini-3.6-flash",
                "gemini-3.5-flash",
                "gemini-3.5-flash-lite",
                "gemini-3.8-flash",
                "gemini-4-neon",
            ],
            width=30,
        ).grid(row=3, column=0, sticky=tk.W, pady=(0, 10))

        # Naver Blog ID
        ttk.Label(
            frame, text="네이버 블로그 아이디 (비워두면 로그인된 계정으로 자동 이동):"
        ).grid(row=4, column=0, sticky=tk.W, pady=(0, 4))
        self.blog_id_var = tk.StringVar(value=cfg.naver_blog_id)
        ttk.Entry(frame, textvariable=self.blog_id_var, width=35).grid(
            row=5, column=0, sticky=tk.W, pady=(0, 10)
        )

        # Blog Tone
        ttk.Label(frame, text="내 블로그 말투/스타일:").grid(
            row=6, column=0, sticky=tk.W, pady=(0, 4)
        )
        self.tone_var = tk.StringVar(value=cfg.blog_tone)
        ttk.Entry(frame, textvariable=self.tone_var, width=68).grid(
            row=7, column=0, sticky=tk.EW, pady=(0, 10)
        )

        # Sticker Count
        sticker_row = ttk.Frame(frame)
        sticker_row.grid(row=8, column=0, sticky=tk.W, pady=(0, 14))
        ttk.Label(sticker_row, text="글 1편당 스티커 삽입 개수 (0~5):").pack(side=tk.LEFT)
        self.sticker_var = tk.IntVar(value=cfg.sticker_count)
        ttk.Spinbox(sticker_row, from_=0, to=5, textvariable=self.sticker_var, width=5).pack(
            side=tk.LEFT, padx=(8, 0)
        )

        # Save / Cancel
        btn_row = ttk.Frame(frame)
        btn_row.grid(row=9, column=0, sticky=tk.E)
        ttk.Button(btn_row, text="취소", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(btn_row, text="저장", command=self._save).pack(side=tk.RIGHT)

        frame.columnconfigure(0, weight=1)

    def _save(self) -> None:
        new_cfg = AppConfig(
            gemini_api_key=self.api_key_var.get().strip(),
            gemini_model=self.model_var.get().strip() or "gemini-4-neon",
            naver_blog_id=self.blog_id_var.get().strip(),
            blog_tone=self.tone_var.get().strip(),
            sticker_count=int(self.sticker_var.get()),
        )
        save_config(new_cfg)
        self.on_saved(new_cfg)
        messagebox.showinfo("저장 완료", "설정이 저장되었습니다.")
        self.destroy()


class BlogAutoApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("네이버 맛집·여행 블로그 자동화 (임시저장 전용)")
        self.geometry("920x760")
        self.minsize(820, 680)

        self.cfg = load_config()
        self.current_draft: Optional[BlogDraft] = None
        self.is_busy = False

        self._build_ui()
        self._log("프로그램이 준비되었습니다. 처음 사용 시 [설정]과 [네이버 로그인 설정]을 진행해 주세요.")

    def _build_ui(self) -> None:
        # Top Header Bar
        top_bar = ttk.Frame(self, padding=(14, 10))
        top_bar.pack(fill=tk.X)

        ttk.Label(
            top_bar,
            text="네이버 맛집·여행 블로그 자동화",
            font=("Malgun Gothic", 14, "bold"),
        ).pack(side=tk.LEFT)

        ttk.Button(top_bar, text="네이버 로그인 설정 (최초 1회)", command=self._run_login).pack(
            side=tk.RIGHT, padx=(6, 0)
        )
        ttk.Button(top_bar, text="설정 (API 키 / 말투)", command=self._open_settings).pack(
            side=tk.RIGHT
        )

        # Main Form Frame
        form = ttk.LabelFrame(self, text="포스팅 정보 입력", padding=12)
        form.pack(fill=tk.X, padx=14, pady=(0, 8))

        # Row 0: Category
        row0 = ttk.Frame(form)
        row0.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(row0, text="카테고리:", width=14).pack(side=tk.LEFT)
        self.category_var = tk.StringVar(value="맛집/카페")
        ttk.Radiobutton(row0, text="맛집/카페", variable=self.category_var, value="맛집/카페").pack(
            side=tk.LEFT, padx=(0, 14)
        )
        ttk.Radiobutton(row0, text="여행/나들이", variable=self.category_var, value="여행/나들이").pack(
            side=tk.LEFT
        )

        # Row 1: Photo Folder
        row1 = ttk.Frame(form)
        row1.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(row1, text="사진 폴더:", width=14).pack(side=tk.LEFT)
        self.folder_var = tk.StringVar(value="")
        ttk.Entry(row1, textvariable=self.folder_var).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8)
        )
        ttk.Button(row1, text="폴더 선택", command=self._select_folder).pack(side=tk.LEFT)

        # Row 2: Place Name
        row2 = ttk.Frame(form)
        row2.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(row2, text="장소명 (지도용):", width=14).pack(side=tk.LEFT)
        self.place_var = tk.StringVar(value="")
        ttk.Entry(row2, textvariable=self.place_var).pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Row 3: Memo
        row3 = ttk.Frame(form)
        row3.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(row3, text="간단 메모:", width=14).pack(side=tk.LEFT, anchor=tk.N, pady=(4, 0))
        self.memo_text = tk.Text(row3, height=3, font=("Malgun Gothic", 9))
        self.memo_text.pack(side=tk.LEFT, fill=tk.X, expand=True)

        # Row 4: Options
        row4 = ttk.Frame(form)
        row4.pack(fill=tk.X)
        ttk.Label(row4, text="에디터 옵션:", width=14).pack(side=tk.LEFT)
        self.opt_map = tk.BooleanVar(value=True)
        self.opt_sticker = tk.BooleanVar(value=True)
        self.opt_quote = tk.BooleanVar(value=True)
        self.opt_keep_open = tk.BooleanVar(value=True)
        ttk.Checkbutton(row4, text="지도(장소) 자동 삽입", variable=self.opt_map).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        ttk.Checkbutton(row4, text="스티커 자동 삽입", variable=self.opt_sticker).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        ttk.Checkbutton(row4, text="인용구/구분선 적용", variable=self.opt_quote).pack(
            side=tk.LEFT, padx=(0, 12)
        )
        ttk.Checkbutton(row4, text="임시저장 후 브라우저 열어두기", variable=self.opt_keep_open).pack(
            side=tk.LEFT
        )

        # Action Buttons
        actions = ttk.Frame(self, padding=(14, 4))
        actions.pack(fill=tk.X)

        self.btn_generate = ttk.Button(
            actions, text="1단계: 사진 분석 & AI 원고 생성", command=self._run_generate
        )
        self.btn_generate.pack(side=tk.LEFT, padx=(0, 8))

        self.btn_upload = ttk.Button(
            actions, text="2단계: 네이버 블로그 임시저장 실행", command=self._run_naver_draft
        )
        self.btn_upload.pack(side=tk.LEFT, padx=(0, 8))

        ttk.Button(actions, text="저장된 초안 불러오기", command=self._load_existing_draft).pack(
            side=tk.RIGHT
        )

        # Title Selector + Preview
        preview_frame = ttk.LabelFrame(self, text="생성된 원고 미리보기", padding=10)
        preview_frame.pack(fill=tk.BOTH, expand=True, padx=14, pady=(4, 8))

        title_row = ttk.Frame(preview_frame)
        title_row.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(title_row, text="선택된 제목:").pack(side=tk.LEFT, padx=(0, 6))
        self.title_var = tk.StringVar(value="")
        self.title_combo = ttk.Combobox(title_row, textvariable=self.title_var, state="normal")
        self.title_combo.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.title_combo.bind("<<ComboboxSelected>>", self._on_title_changed)

        self.preview_text = scrolledtext.ScrolledText(
            preview_frame, height=12, font=("Malgun Gothic", 9), wrap=tk.WORD
        )
        self.preview_text.pack(fill=tk.BOTH, expand=True)

        # Log Box
        log_frame = ttk.LabelFrame(self, text="진행 로그", padding=8)
        log_frame.pack(fill=tk.X, padx=14, pady=(0, 12))
        self.log_text = scrolledtext.ScrolledText(
            log_frame, height=6, font=("Malgun Gothic", 9), state=tk.DISABLED
        )
        self.log_text.pack(fill=tk.X)

    def _log(self, msg: str) -> None:
        def append():
            self.log_text.configure(state=tk.NORMAL)
            self.log_text.insert(tk.END, f"• {msg}\n")
            self.log_text.see(tk.END)
            self.log_text.configure(state=tk.DISABLED)

        self.after(0, append)

    def _set_busy(self, busy: bool) -> None:
        self.is_busy = busy
        state = tk.DISABLED if busy else tk.NORMAL
        self.after(0, lambda: self.btn_generate.configure(state=state))
        self.after(0, lambda: self.btn_upload.configure(state=state))

    def _open_settings(self) -> None:
        SettingsDialog(self, self.cfg, on_saved=self._on_config_saved)

    def _on_config_saved(self, new_cfg: AppConfig) -> None:
        self.cfg = new_cfg
        self._log("설정이 업데이트되었습니다.")

    def _select_folder(self) -> None:
        initial = str(POSTS_DIR) if POSTS_DIR.exists() else str(Path.home())
        selected = filedialog.askdirectory(title="사진이 들어있는 폴더 선택", initialdir=initial)
        if not selected:
            return
        self.folder_var.set(selected)
        memo_file = Path(selected) / "memo.txt"
        if memo_file.exists():
            try:
                content = memo_file.read_text(encoding="utf-8").strip()
                if content:
                    self.memo_text.delete("1.0", tk.END)
                    self.memo_text.insert("1.0", content)
                    self._log("폴더 안의 memo.txt 내용을 자동으로 불러왔습니다.")
            except Exception:
                pass

    def _on_title_changed(self, _event=None) -> None:
        if self.current_draft:
            self.current_draft.selected_title = self.title_var.get().strip()

    def _show_draft(self, draft: BlogDraft) -> None:
        self.current_draft = draft
        self.title_combo.configure(values=draft.title_candidates)
        self.title_var.set(draft.selected_title)
        if draft.place_name and not self.place_var.get().strip():
            self.place_var.set(draft.place_name)

        self.preview_text.delete("1.0", tk.END)
        self.preview_text.insert("1.0", draft.to_preview_text())

    def _load_existing_draft(self) -> None:
        path = filedialog.askopenfilename(
            title="저장된 초안 JSON 선택",
            initialdir=str(DRAFTS_DIR),
            filetypes=[("JSON 파일", "*.json")],
        )
        if not path:
            return
        try:
            draft = load_draft(Path(path))
            self._show_draft(draft)
            self._log(f"초안을 불러왔습니다: {Path(path).name}")
        except Exception as e:
            messagebox.showerror("불러오기 실패", str(e))

    def _run_login(self) -> None:
        if self.is_busy:
            return
        self._set_busy(True)

        def worker():
            try:
                open_naver_login(log=self._log)
            except Exception as e:
                self._log(f"로그인 오류: {e}")
                self.after(0, lambda: messagebox.showerror("로그인 오류", str(e)))
            finally:
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()

    def _run_generate(self) -> None:
        if self.is_busy:
            return
        folder = self.folder_var.get().strip()
        if not folder:
            messagebox.showwarning("사진 폴더 필요", "먼저 사진이 들어있는 폴더를 선택해 주세요.")
            return
        if not self.cfg.gemini_api_key:
            messagebox.showwarning(
                "API 키 필요",
                "먼저 상단의 [설정 (API 키 / 말투)]에서 무료 Gemini API 키를 입력해 주세요.",
            )
            self._open_settings()
            return

        category = self.category_var.get()
        place_name = self.place_var.get().strip()
        memo = self.memo_text.get("1.0", tk.END).strip()

        self._set_busy(True)

        def worker():
            try:
                draft = generate_blog_draft(
                    cfg=self.cfg,
                    photo_folder=Path(folder),
                    category=category,
                    place_name=place_name,
                    memo=memo,
                    log=self._log,
                )
                self.after(0, lambda: self._show_draft(draft))
            except Exception as e:
                self._log(f"원고 생성 오류: {e}")
                self.after(0, lambda: messagebox.showerror("원고 생성 오류", str(e)))
            finally:
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()

    def _run_naver_draft(self) -> None:
        if self.is_busy:
            return
        if not self.current_draft:
            messagebox.showwarning(
                "원고 없음", "먼저 [1단계: 사진 분석 & AI 원고 생성]을 실행하거나 초안을 불러와 주세요."
            )
            return

        # 사용자가 제목이나 장소명을 수정했을 수 있으므로 반영
        self.current_draft.selected_title = (
            self.title_var.get().strip() or self.current_draft.selected_title
        )
        if self.place_var.get().strip():
            self.current_draft.place_name = self.place_var.get().strip()
        save_draft(self.current_draft)

        options = EditorOptions(
            insert_map=self.opt_map.get(),
            insert_stickers=self.opt_sticker.get(),
            insert_quote_and_dividers=self.opt_quote.get(),
            keep_browser_open=self.opt_keep_open.get(),
        )

        self._set_busy(True)

        def worker():
            try:
                automator = NaverSmartEditorAutomator(
                    cfg=self.cfg, options=options, log=self._log
                )
                automator.write_and_save_draft(self.current_draft)
            except Exception as e:
                self._log(f"네이버 에디터 오류: {e}")
                self.after(0, lambda: messagebox.showerror("자동화 오류", str(e)))
            finally:
                self._set_busy(False)

        threading.Thread(target=worker, daemon=True).start()


def launch_gui() -> None:
    app = BlogAutoApp()
    app.mainloop()


if __name__ == "__main__":
    launch_gui()
