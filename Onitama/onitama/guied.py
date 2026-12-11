from dataclasses import dataclass, field, InitVar
from typing import ClassVar
import random
from itertools import product
import tkinter as tk
import math
#from duckdb._expression import col

@dataclass
class GameState:
    PLAYER_NONE: ClassVar[int] = 0
    PLAYER_BLUE: ClassVar[int] = 1
    PLAYER_RED:  ClassVar[int] = 2
    
    CARD_SUIT: ClassVar[tuple[tuple[str, list]]] = (
        # --- BLUE (0..7) ---
        ("Tiger",  [(-2, 0), (1, 0)]),
        ("Crab",   [(-1, 0), (0, -2), (0, 2)]),
        ("Monkey", [(-1, -1), (-1, 1), (1, -1), (1, 1)]),
        ("Crane",  [(-1, 0), (1, -1), (1, 1)]),
        ("Rabbit", [(0, 2), (-1, 1), (1, -1)]),    # Frogの鏡像
        ("Goose",  [(-1, -1), (0, -1), (0, 1), (1, 1)]), # Roosterの鏡像
        ("Ox",     [(-1, 0), (0, 1), (1, 0)]),     # Horseの鏡像
        ("Eel",    [(-1, -1), (0, 1), (1, -1)]),   # Cobraの鏡像
    
        # --- RED (8..15) ---
        ("Dragon",   [(-1, -2), (-1, 2), (1, -1), (1, 1)]),
        ("Elephant", [(-1, -1), (-1, 1), (0, -1), (0, 1)]),
        ("Mantis",   [(-1, -1), (-1, 1), (1, 0)]),
        ("Boar",     [(-1, 0), (0, -1), (0, 1)]),
        ("Frog",     [(0, -2), (-1, -1), (1, 1)]),   # Rabbitの鏡像
        ("Rooster",  [(-1, 1), (0, -1), (0, 1), (1, -1)]), # Gooseの鏡像
        ("Horse",    [(-1, 0), (0, -1), (1, 0)]),    # Oxの鏡像
        ("Cobra",    [(-1, 1), (0, -1), (1, 1)]),    # Eelの鏡像
    )
    
    # maps card ID (starts with 1) to card name
    CARD_NAMES: ClassVar[tuple[str]] = tuple(card[0] for card in CARD_SUIT)
    # maps card name to card ID
    CARD_ID: ClassVar[dict] = {name: i for i, name in enumerate(CARD_NAMES[:len(set(CARD_NAMES))])}
    CARD_MOVES: ClassVar[dict] = {card[0]: card[1] for card in CARD_SUIT }
    
    PIECE_ID: ClassVar[dict] = {"empty": 0, "master": 1, "student": 2}
    PIECE_NAMES = (
        " ", 
        #"onmyoji", "shikigami",
        "master", "student",
        #"seirei", "sylph",
    )
    
    board: bytearray = field(default_factory=lambda: bytearray(25))
    # cards[0:2]: BLUEの手札, cards[2]: 交換用, cards[3:5]: REDの手札
    cards: bytearray = field(default_factory=lambda: bytearray(5))
    turn: int = PLAYER_BLUE
    
    #optional init values
    init_cards: InitVar[tuple[str, ...] | None] = None

    @staticmethod
    def piece(cellval):
        # player id, piece type
        return ((cellval >> 2) & 3, cellval & 3)
    
    @staticmethod
    def card_stamp(card_id):
        if 15 < card_id :
            raise ValueError(f"card ID out of range: {card_id}")
        return ("blue", "red")[card_id>>3]
    
    @staticmethod
    def card_stamp_byname(card_name):
        if card_name not in GameState.CARD_NAMES :
            raise ValueError(f"unknown card name: {card_name}")
        return GameState.card_stamp(GameState.CARD_ID[card_name])

    @staticmethod
    def board_index(row, col):
        return row*5 + col
    
    @staticmethod
    def board_rc(ix):
        return ix // 5, ix % 5

    def __post_init__(self, init_cards):
        if any(self.board):
            return
        # self.cards (blue[2], deck, red[2]
        # 指定があればその5枚を、なければランダムに5枚選ぶ
        chosen = init_cards if init_cards is not None else random.sample(self.CARD_NAMES, 5)
        for i, name in enumerate(chosen):
            self.cards[i] = self.CARD_ID[name]
        # 3枚目(交換用)のスタンプ色で先手決定
        self.turn = self.PLAYER_BLUE if self.card_stamp(self.cards[2]) == "blue" else self.PLAYER_RED

        # BLUEは下(row 4)、REDは上(row 0)に固定
        for col in range(5):
            pctype = self.PIECE_ID["master"] if col == 2 else self.PIECE_ID["student"]
            self.board[4 * 5 + col] = (self.PLAYER_BLUE << 2) | pctype
            self.board[0 * 5 + col] = (self.PLAYER_RED << 2) | pctype

    
    #privatemethod
    def to_int(self):
        val = 0
        for ix in range(25) :
            val = (val << 4)| (self.board[ix] & 0x0f)
        for ix in range(5) :
            val = (val << 4) | self.cards[ix] & 0x0f
        
        val = (val << 2) | self.turn
        return val
    
    def set_int(self, bitval: int) -> None:
        self.turn = bitval & 0x03
        bitval >>= 2
        for ix in range(4, -1, -1):
            self.cards[ix] = bitval & 0x0f
            bitval >>= 4
        for ix in range(24, -1, -1):
            self.board[ix] = bitval & 0x0f
            bitval >>= 4
    
    @classmethod
    def from_int(cls, val: int) -> "GameState":
        obj = cls.__new__(cls)
        obj.board = bytearray(25)
        obj.cards = bytearray(5)
        obj.set_int(val)
        return obj

    def __hash__(self) -> int:
        # Pythonの int の hash はそのままその整数値（の剰余）を返すため O(1) で極めて高速
        return hash(self.to_int())

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, GameState):
            return NotImplemented
        # return self.to_int() == other.to_int()
        return self.turn == other.turn \
            and self.board == other.board \
            and self.cards == other.cards

    def piece_at(self, row, col):
        cellval = self.board[row * 5 + col]
        # player id, piece type
        return ((cellval >> 2) & 3, cellval & 3)
    
    def legal_destinations(self, r, c, card_id):
        """(r, c)の駒に card_id を使ったときの合法な移動先リストを返す"""
        player, _ = self.piece_at(r, c)
        if player != self.turn:
            return []
        card_name = self.CARD_NAMES[card_id]
        sign = 1 if player == self.PLAYER_BLUE else -1
        dests = []
        for dr, dc in self.CARD_MOVES[card_name]:
            nr, nc = r + sign * dr, c + sign * dc
            if 0 <= nr < 5 and 0 <= nc < 5:
                target_player, _ = self.piece_at(nr, nc)
                if target_player != player:  # 自駒の上には移動不可
                    dests.append((nr, nc))
        return dests
    
    # クラス初期化時などに1回だけ事前計算するテーブル:
    # MOVE_TABLE[turn][card_id][src_ix] -> tuple of dst_ix (0..24)
    # ※ 事前計算しない場合でも、以下のように 1次元インデックスで直接 yield できます

    def legal_moves(self):
        """探索用: 現在の手番のすべての合法手 (src_ix, dst_ix, card_slot) を yield する"""
        turn = self.turn
        sign = 1 if turn == self.PLAYER_BLUE else -1
        slots = (0, 1) if turn == self.PLAYER_BLUE else (3, 4)
        moved = False

        for src in range(25):
            cell = self.board[src]
            if (cell >> 2) != turn:
                continue
            r, c = divmod(src, 5)
            for slot in slots:
                card_name = self.CARD_NAMES[self.cards[slot]]
                for dr, dc in self.CARD_MOVES[card_name]:
                    nr, nc = r + sign * dr, c + sign * dc
                    if 0 <= nr < 5 and 0 <= nc < 5:
                        dst = nr * 5 + nc
                        if (self.board[dst] >> 2) != turn:
                            moved = True
                            yield src, dst, slot

        # 合法手が1つもなかった場合の公式ルール（駒を動かさずカードだけ交換）
        if not moved:
            for slot in slots:
                yield -1, -1, slot

        
    def apply_move(self, r, c, nr, nc, card_slot):
        """駒を移動し、使用したカード(card_slot: 0,1 or 3,4)を中央(2)と交換"""
        self.board[nr * 5 + nc] = self.board[r * 5 + c]
        self.board[r * 5 + c] = 0
        self.cards[card_slot], self.cards[2] = self.cards[2], self.cards[card_slot]
        self.turn = self.PLAYER_RED if self.turn == self.PLAYER_BLUE else self.PLAYER_BLUE
        
    def make_move(self, src: int, dst: int, slot: int) -> int:
        captured = self.board[dst]
        self.board[dst] = self.board[src]
        self.board[src] = 0
        self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
        self.turn ^= 0x3
        return captured
    
    def unmake_move(self, src: int, dst: int, slot: int, captured: int) -> None:
        self.turn ^= 0x3
        self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
        self.board[src] = self.board[dst]
        self.board[dst] = captured

    # def board_square(self, row, col):
    #     return self.board[row*5 + col]

    def winner(self) -> int:
        """
        勝者のプレイヤーIDを返す。
        決着がついていない場合は PLAYER_NONE (0) を返す。
        """
        # 1. Way of the Stream（玉座への到達判定）
        # BLUEの王がREDの玉座(0, 2)にいるか
        p_top, t_top = self.piece_at(0, 2)
        if p_top == self.PLAYER_BLUE and t_top == self.PIECE_ID["master"]:
            return self.PLAYER_BLUE

        # REDの王がBLUEの玉座(4, 2)にいるか
        p_bot, t_bot = self.piece_at(4, 2)
        if p_bot == self.PLAYER_RED and t_bot == self.PIECE_ID["master"]:
            return self.PLAYER_RED

        # 2. Way of the Stone（王の生存確認）
        blue_master_alive = False
        red_master_alive = False
        for cellval in self.board:
            player, ptype = self.piece(cellval)
            if ptype == self.PIECE_ID["master"]:
                if player == self.PLAYER_BLUE:
                    blue_master_alive = True
                elif player == self.PLAYER_RED:
                    red_master_alive = True

        if not red_master_alive:
            return self.PLAYER_BLUE
        if not blue_master_alive:
            return self.PLAYER_RED

        return self.PLAYER_NONE

    def is_game_over(self) -> bool:
        """勝負がついている（これ以上手を進められない）なら True を返す"""
        return self.winner() != self.PLAYER_NONE

    def __str__(self):
        resstr = ""
        resstr += self.CARD_NAMES[self.cards[3]] + ", " + self.CARD_NAMES[self.cards[4]]
        resstr += "\nRed\n+-+-+-+-+-+\n"
        for r, c in product(range(5), range(5)) :
            player_id, pc_type = self.piece_at(r,c)
            resstr += '|'
            if player_id == self.PLAYER_NONE:
                resstr += ' '
            elif player_id == self.PLAYER_RED :
                resstr += 'R' if self.PIECE_NAMES[pc_type] == 'master' else 'r'
            elif player_id == self.PLAYER_BLUE :
                resstr += 'B' if self.PIECE_NAMES[pc_type] == 'master' else 'b'
            if (c % 5) == 4 :
                resstr += '|'
                if r == 2 :
                    resstr += ' ' + self.CARD_NAMES[self.cards[2]]
                resstr += '\n+-+-+-+-+-+\n'
        resstr += 'Blue\n'
        resstr += self.CARD_NAMES[self.cards[0]] + ", " + self.CARD_NAMES[self.cards[1]]
        return resstr

    def evaluate(self) -> int:
        """BLUE視点の評価値（BLUE有利なら正、RED有利なら負）"""
        win = self.winner()
        if win == self.PLAYER_BLUE:
            return 10000
        if win == self.PLAYER_RED:
            return -10000

        # 途中経過の評価: 生存している弟子(student)の数の差（1枚=100点）
        score = 0
        for cell in self.board:
            if cell != 0:
                player, ptype = (cell >> 2) & 3, cell & 3
                if ptype == self.PIECE_ID["student"]:
                    score += 100 if player == self.PLAYER_BLUE else -100
        return score

    def minimax(self, depth: int, is_maximizing: bool) -> int:
        if depth == 0 or self.is_game_over():
            # 深い位置（早い手数）での勝利ほど高く評価するなら depth を足す
            base = self.evaluate()
            if base == 10000:
                return base + depth
            if base == -10000:
                return base - depth
            return base

        if is_maximizing:
            best = -math.inf
            for src, dst, slot in self.legal_moves():
                # before = st.to_int()
                if src == -1:  # パス（カード交換のみ）
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                    self.turn ^= 0x3
                    val = self.minimax(depth - 1, False)
                    self.turn ^= 0x3
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                else:
                    captured = self.make_move(src, dst, slot)
                    val = self.minimax(depth - 1, False)
                    self.unmake_move(src, dst, slot, captured)
                if val > best:
                    best = val
                # assert st.to_int() == before, f"ああああ！状態が壊れたようだよ at {depth}: {hex(before)} != {hex(st.to_int())}"
            return best
        else:
            best = math.inf
            for src, dst, slot in self.legal_moves():
                # before = st.to_int()
                if src == -1:
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                    self.turn ^= 0x3
                    val = self.minimax(depth - 1, True)
                    self.turn ^= 0x3
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                else:
                    captured = self.make_move(src, dst, slot)
                    val = self.minimax(depth - 1, True)
                    self.unmake_move(src, dst, slot, captured)
                if val < best:
                    best = val
                # assert st.to_int() == before, f"ああああ！状態が壊れたようだよ at {depth}: {hex(before)} != {hex(st.to_int())}"
            return best

    def minimax_memorized(self, depth: int, is_maximizing: bool, memo: dict | None = None) -> int:
        if memo is None:
            memo = {}
        # 同じ局面でも残り深さが違えば評価値が変わるため、depth もキーに含める
        key = (self.to_int() << 4) | depth
        if key in memo:
            return memo[key]
        
        if depth == 0 or self.is_game_over():
            # 深い位置（早い手数）での勝利ほど高く評価するなら depth を足す
            base = self.evaluate()
            if base == 10000:
                base += depth
            if base == -10000:
                base -= depth
            memo[key] = base
            return base

        if is_maximizing:
            best = -math.inf
            for src, dst, slot in self.legal_moves():
                # before = st.to_int()
                if src == -1:  # パス（カード交換のみ）
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                    self.turn ^= 0x3
                    val = self.minimax_memorized(depth - 1, False, memo)
                    self.turn ^= 0x3
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                else:
                    captured = self.make_move(src, dst, slot)
                    val = self.minimax_memorized(depth - 1, False, memo)
                    self.unmake_move(src, dst, slot, captured)
                if val > best:
                    best = val
                # assert st.to_int() == before, f"ああああ！状態が壊れたようだよ at {depth}: {hex(before)} != {hex(st.to_int())}"
            memo[key] = best
            return best
        else:
            best = math.inf
            for src, dst, slot in self.legal_moves():
                # before = st.to_int()
                if src == -1:
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                    self.turn ^= 0x3
                    val = self.minimax_memorized(depth - 1, True, memo)
                    self.turn ^= 0x3
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                else:
                    captured = self.make_move(src, dst, slot)
                    val = self.minimax_memorized(depth - 1, True, memo)
                    self.unmake_move(src, dst, slot, captured)
                if val < best:
                    best = val
                # assert st.to_int() == before, f"ああああ！状態が壊れたようだよ at {depth}: {hex(before)} != {hex(st.to_int())}"
            memo[key] = best
            return best

    def best_move(self, depth: int):
        """現在の手番の最善手 (src, dst, slot) と評価値を返す"""
        is_max = (self.turn == self.PLAYER_BLUE)
        best_val = -100000 if is_max else 100000
        best_mv = None
        memo = dict()

        for src, dst, slot in self.legal_moves():
            captured = self.make_move(src, dst, slot)
            #val = self.minimax(depth - 1, not is_max)
            val = self.alphabeta(depth - 1, -10000, 10000, not is_max)
            self.unmake_move(src, dst, slot, captured)

            if (is_max and val > best_val) or (not is_max and val < best_val):
                best_val = val
                best_mv = (src, dst, slot)
        if memo is not None :
            print(f'memo size = {len(memo)}')
        return best_mv, best_val
    
    # ★引数に alpha, beta を追加
    def alphabeta(self, depth: int, alpha: int, beta: int, is_maximizing: bool) -> int:
        if depth == 0 or self.is_game_over():
            base = self.evaluate()
            if base == 10000:
                return base + depth
            if base == -10000:
                return base - depth
            return base

        if is_maximizing:
            best = -100000
            for src, dst, slot in self.legal_moves():
                if src == -1:
                    '''合法手がない場合'''
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                    self.turn ^= 0x3
                    val = self.alphabeta(depth - 1, alpha, beta, False)
                    self.turn ^= 0x3
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                else:
                    captured = self.make_move(src, dst, slot)
                    val = self.alphabeta(depth - 1, alpha, beta, False)
                    self.unmake_move(src, dst, slot, captured)
                if val > best:
                    best = val
                if best > alpha:
                    alpha = best
                if beta <= alpha:
                    break  # βカット
            return best
        else:
            best = 100000
            for src, dst, slot in self.legal_moves():
                if src == -1:
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                    self.turn ^= 0x3
                    val = self.alphabeta(depth - 1, alpha, beta, True)
                    self.turn ^= 0x3
                    self.cards[slot], self.cards[2] = self.cards[2], self.cards[slot]
                else:
                    captured = self.make_move(src, dst, slot)
                    val = self.alphabeta(depth - 1, alpha, beta, True)
                    self.unmake_move(src, dst, slot, captured)
                if val < best:
                    best = val
                if best < beta:
                    beta = best
                if beta <= alpha:
                    break  # αカット
            return best

class BitSolver:
    # 各要素のLSBからのビットオフセット（上位から board[0..24], cards[0..4], turn(2bit) の場合）
    # board[i] の開始ビット: 2 + 20 + (24 - i) * 4 = 118 - i * 4
    # cards[s] の開始ビット: 2 + (4 - s) * 4 = 18 - s * 4
    @staticmethod
    def apply_move_int(state: int, src: int, dst: int, slot: int) -> int:
        src_shift = 118 - src * 4
        dst_shift = 118 - dst * 4
        slot_shift = 18 - slot * 4
        deck_shift = 10  # 18 - 2 * 4 (cards[2])
    
        # 移動する駒と交換するカードを取り出す
        piece = (state >> src_shift) & 0xf
        c_hand = (state >> slot_shift) & 0xf
        c_deck = (state >> deck_shift) & 0xf
    
        # 変更箇所のビットをゼロクリアするマスク
        clear_mask = ~(
            (0xf << src_shift)
            | (0xf << dst_shift)
            | (0xf << slot_shift)
            | (0xf << deck_shift)
            | 0x3
        )
    
        # 次の手番 (1 <-> 2 は 0x3 との XOR で反転)
        next_turn = (state & 0x3) ^ 0x3
    
        return (
            (state & clear_mask)
            | (piece << dst_shift)
            | (c_deck << slot_shift)
            | (c_hand << deck_shift)
            | next_turn
        )

    @staticmethod
    def search(state: int, depth: int) -> int:
        ...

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

if __name__ == "__main__":
    import time
    
    st = GameState(init_cards=("Ox", "Frog", "Tiger", "Monkey", "Elephant"))
    print(st)
    # before = st.to_int()
    t0 = time.perf_counter()
    mv, score = st.best_move(depth=10)
    t1 = time.perf_counter()
    #assert st.to_int() == before, f"ああああ！状態が壊れたようだよ: {hex(before)} != {hex(st.to_int())}"
    sr, sc = mv[0]//5, mv[0]%5
    dr, dc = mv[1]//5, mv[1]%5
    print(f"best_move={sr, sc} -> {dr, dc}, score={score}, time={t1 - t0:.4f}s")
    
    exit(0)

if __name__ == "__main__":
    root = tk.Tk()
    app = OnitamaGUI(root)
    print(app.state)
    root.mainloop()
    # gsta = app.state
    # val = gsta.to_int()
    # print(gsta, hex(val))
    # gsta.set_int(val)
    # print(gsta, hex(gsta.to_int()))
