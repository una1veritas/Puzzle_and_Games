'''
Created on 2026/12/12

@author: sin
'''
import tkinter as tk
from Onitama import GameState

class OnitamaGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Onitama Prototype")
        self.state = GameState()
        self.selected_sq = None    # (r, c)
        self.selected_slot = None  # 0, 1 (BLUE) or 3, 4 (RED)

        self.info_label = tk.Label(root, font=("Helvetica", 14, "bold"))
        self.info_label.pack(pady=5)

        # RED (上側) のカード表示エリア
        self.red_frame = tk.Frame(root)
        self.red_frame.pack(pady=5)

        # 中央エリア（盤面 + 交換用カード）
        mid_frame = tk.Frame(root)
        mid_frame.pack(pady=5)

        self.board_canvas = tk.Canvas(mid_frame, width=300, height=300, bg="#e8d0a9")
        self.board_canvas.pack(side=tk.LEFT, padx=10)
        self.board_canvas.bind("<Button-1>", self.on_board_click)

        self.side_frame = tk.Frame(mid_frame)
        self.side_frame.pack(side=tk.LEFT, padx=10)

        # BLUE (下側) のカード表示エリア
        self.blue_frame = tk.Frame(root)
        self.blue_frame.pack(pady=5)

        self.draw_all()


    def draw_card(self, parent, card_id, slot=None, rotate=False):
        name = self.state.CARD_NAMES[card_id]
        is_selected = (slot is not None and slot == self.selected_slot)
        bg = "#fff2cc" if is_selected else "#f0f0f0"
        relief = tk.SUNKEN if is_selected else tk.RAISED

        frame = tk.Frame(parent, bd=2, relief=relief, bg=bg, padx=4, pady=4)

        # ラベル(高さ22px) + 5x5グリッド(75px) を1つのCanvasにまとめる
        cv = tk.Canvas(frame, width=75, height=97, bg=bg, highlightthickness=0)
        cv.pack()

        if rotate:
            # 180度回転時: グリッドを上(y=0..75)、逆さまのカード名を下(y=86)に配置
            grid_y0 = 0
            cv.create_text(37, 86, text=name, font=("Helvetica", 10, "bold"), angle=180)
        else:
            # 通常時: カード名を上(y=11)、グリッドを下(y=22..97)に配置
            grid_y0 = 22
            cv.create_text(37, 11, text=name, font=("Helvetica", 10, "bold"))

        sign = -1 if rotate else 1
        moves = {(2 + sign * dr, 2 + sign * dc) for dr, dc in self.state.CARD_MOVES[name]}
        stamp_color = "#4a90e2" if self.state.card_stamp_byname(name) == "blue" else "#e24a4a"

        for r in range(5):
            for c in range(5):
                color = "white"
                if (r, c) == (2, 2):
                    color = "#444444"
                elif (r, c) in moves:
                    color = stamp_color
                y1 = grid_y0 + r * 15
                cv.create_rectangle(c * 15, y1, (c + 1) * 15, y1 + 15, fill=color, outline="#cccccc")

        if slot is not None:
            for w in (frame, cv):
                w.bind("<Button-1>", lambda e, s=slot: self.on_card_click(s))
        return frame

    def draw_all(self):
        print(hex(self.state.to_int()))
        win = self.state.winner()
        if win == GameState.PLAYER_BLUE:
            self.info_label.config(text="勝負あり！ BLUE (下) の勝ち！", fg="#1f6feb")
        elif win == GameState.PLAYER_RED:
            self.info_label.config(text="勝負あり！ RED (上) の勝ち！", fg="#d73a49")
        else:
            turn_str = "BLUE (下)" if self.state.turn == GameState.PLAYER_BLUE else "RED (上)"
            self.info_label.config(text=f"Turn: {turn_str}", fg="black")

        # カード領域クリア＆再描画
        for f in (self.red_frame, self.side_frame, self.blue_frame):
            for w in f.winfo_children():
                w.destroy()

        for slot in (3, 4):
            self.draw_card(self.red_frame, self.state.cards[slot], slot, rotate=True).pack(side=tk.LEFT, padx=5)

        tk.Label(self.side_frame, text="Next Card").pack()
        self.draw_card(self.side_frame, self.state.cards[2], slot=None).pack()

        for slot in (0, 1):
            self.draw_card(self.blue_frame, self.state.cards[slot], slot, rotate=False).pack(side=tk.LEFT, padx=5)

        # 盤面描画
        self.board_canvas.delete("all")
        dests = []
        if self.selected_sq and self.selected_slot is not None:
            dests = self.state.legal_destinations(*self.selected_sq, self.state.cards[self.selected_slot])

        for r in range(5):
            for c in range(5):
                x1, y1, x2, y2 = c * 60, r * 60, (c + 1) * 60, (r + 1) * 60
                fill = "#e8d0a9"
                if (r, c) in ((0, 2), (4, 2)):  # 玉座（Temple Arch）
                    fill = "#d4b483"
                if self.selected_sq == (r, c):
                    fill = "#ffe066"
                elif (r, c) in dests:
                    fill = "#a8e6cf"

                self.board_canvas.create_rectangle(x1, y1, x2, y2, fill=fill, outline="#5c4033")

                player, ptype = self.state.piece(self.state.board[r * 5 + c])
                if player != 0:
                    pcolor = "#1f6feb" if player == GameState.PLAYER_BLUE else "#d73a49"
                    pad = 10 if ptype == 1 else 18
                    self.board_canvas.create_oval(x1+pad, y1+pad, x2-pad, y2-pad, fill=pcolor, outline="white", width=2)
                    if ptype == 1:
                        self.board_canvas.create_text(x1+30, y1+30, text="王", fill="white", font=("Helvetica", 12, "bold"))

    def on_card_click(self, slot):
        if self.state.is_game_over():
            return
        is_blue_slot = slot in (0, 1)
        if (self.state.turn == GameState.PLAYER_BLUE and is_blue_slot) or \
           (self.state.turn == GameState.PLAYER_RED and not is_blue_slot):
            self.selected_slot = slot
            self.draw_all()

    def on_board_click(self, event):
        c, r = event.x // 60, event.y // 60
        if not (0 <= r < 5 and 0 <= c < 5):
            return

        # 移動先をクリックした場合
        if self.selected_sq and self.selected_slot is not None:
            dests = self.state.legal_destinations(*self.selected_sq, self.state.cards[self.selected_slot])
            if (r, c) in dests:
                self.state.apply_move(*self.selected_sq, r, c, self.selected_slot)
                self.selected_sq = None
                self.selected_slot = None
                self.draw_all()
                return

        # 自分の駒を選択した場合
        player, _ = self.state.piece(self.state.board[r * 5 + c])
        if player == self.state.turn:
            self.selected_sq = (r, c)
            # 手札をまだ選んでいなければ1枚目を自動選択
            if self.selected_slot is None:
                self.selected_slot = 0 if self.state.turn == GameState.PLAYER_BLUE else 3
            self.draw_all()
