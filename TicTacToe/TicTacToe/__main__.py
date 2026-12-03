'''
Created on 2025/04/16

@author: sin
'''

from collections import deque
import operator

class bitarray:

    # @classmethod
    # def set_bitwidth(cls, width=6):
    #     if width <= 0:
    #         raise ValueError("bitwidth must be positive.")
    #     cls.BITWIDTH = width
    #     cls.BITMASK = (1 << width) - 1

    def __init__(self, initval=0, bitwidth = 6):
        self.BITWIDTH = bitwidth
        self.BITMASK = (1 << self.BITWIDTH) - 1
        if isinstance(initval, bitarray):
            self.bits = initval.bits
        elif isinstance(initval, int):
            if initval < 0:
                raise ValueError("initval must be non-negative.")
            self.bits = initval
        else:
            raise NotImplementedError(f"{initval!r} is invalid as an initializer.")

    def __int__(self):
        return self.bits

    def __len__(self):
        if self.bits <= 0:
            return 0
        return (self.bits.bit_length() + self.BITWIDTH - 1) // self.BITWIDTH

    def get_element(self, ix):
        if ix < 0:
            raise IndexError("bitarray index out of range")
        return self.BITMASK & (self.bits >> (self.BITWIDTH * ix))

    def set_element(self, ix, val):
        if ix < 0:
            raise IndexError("bitarray index out of range")
        ival = operator.index(val) & self.BITMASK
        mask = self.BITMASK << (self.BITWIDTH * ix)
        self.bits = (self.bits & ~mask) | (ival << (self.BITWIDTH * ix))

    def __getitem__(self, index):
        if isinstance(index, slice):
            start, stop, step = index.indices(len(self))
            newbits = 0
            for out_ix, src_ix in enumerate(range(start, stop, step)):
                val = self.get_element(src_ix)
                newbits |= val << (self.BITWIDTH * out_ix)
            return bitarray(newbits)

        ix = operator.index(index)
        return self.get_element(ix)

    def __setitem__(self, index, value):
        if isinstance(index, slice):
            start, stop, step = index.indices(len(self))
            indices = list(range(start, stop, step))
            vals = list(value)
            if len(vals) != len(indices):
                raise ValueError(
                    f"attempt to assign sequence of size {len(vals)} "
                    f"to extended slice of size {len(indices)}"
                )
            for ix, v in zip(indices, vals):
                self.set(ix, v)
            return

        ix = operator.index(index)
        self.set_element(ix, value)

    def __repr__(self):
        return f"bitarray({self})"

    def __str__(self):
        return str(tuple(self[i] for i in range(len(self))))

    def rotright(self, start, stop, moves):
        part = [self[i] for i in range(start, stop)]
        n = len(part)
        if n == 0:
            return
        for ix in range(start, stop):
            self[ix] = part[(ix + moves) % n]

    def reverse(self, start, stop):
        part = [self[i] for i in range(start, stop)]
        n = len(part)
        for ix in range(n):
            self[start + ix] = part[n - 1 - ix]

    def hex(self):
        return hex(self.bits)

    def bin(self):
        return bin(self.bits)


class TicTacToe:
    SYMBOLS = " XO"
    """
    左上起点の時計回りのセルインデックス
    幾何的対称盤面の制御用
    """
    CIRINDEX = {
        (0, 0): 0, (0, 1): 1, (0, 2): 2,
        (1, 2): 3, (2, 2): 4, (2, 1): 5,
        (2, 0): 6, (1, 0): 7, (1, 1): 8,
    }
    WIN_LINES = (
        (0, 1, 2), (7, 8, 3), (6, 5, 4),  # rows
        (0, 7, 6), (1, 8, 5), (2, 3, 4),  # cols
        (0, 8, 4), (2, 8, 6),              # diagonals
    )

    def __init__(self, t3board=None):
        if t3board is None:
            self.board = bitarray(bitwidth=2)
        elif isinstance(t3board, TicTacToe):
            self.board = bitarray(int(t3board.board), bitwidth=2)
        else:
            raise TypeError(f"Invalid t3board: {t3board!r}")

    def _cell(self, row, col):
        return self.board[self.CIRINDEX[(row, col)]]

    def _set_cell(self, row, col, val):
        self.board[self.CIRINDEX[(row, col)]] = val

    def __eq__(self, other):
        if not isinstance(other, TicTacToe):
            return NotImplemented
        return self.signature() == other.signature()

    def __hash__(self):
        return self.signature()

    def iter_transforms(self):
        """D4対称変換（4回転 × 反転有無 = 8通り）の盤面を順に生成する。"""
        cur = TicTacToe(self)
        for _ in range(2):
            for _ in range(4):
                yield TicTacToe(cur)
                cur.board.rotright(0, 8, 2)
            cur.board.reverse(1, 8)
    
    def signature(self):
        return min(int(cand.board) for cand in self.iter_transforms())

    def canonical(self):
        """signature() と一致する整数値を持つ代表元盤面を返す。"""
        return min(self.iter_transforms(), key=lambda cand: int(cand.board))

    def __str__(self):
        lines = []
        for r in range(3):
            row_str = "|".join(self.SYMBOLS[self._cell(r, c)] for c in range(3))
            lines.append(row_str)
        return "\n-+-+-\n".join(lines) + "\n"

    def __repr__(self):
        return str(self)

    def next_player(self):
        """次に打つ駒（1: 'X', 2: 'O'）を返す。"""
        xc = (int(self.board) & 0x15555).bit_count()
        oc = (int(self.board) & 0x2aaaa).bit_count()
        return 2 if xc > oc else 1
        
        # """
        # 合法手盤面であることを前提にコマ／印の数だけで判定
        # """
        # placed = int(self.board).bit_count()
        # return 2 if (placed & 1) else 1
    
    """
    （次のターンのプレーヤーとして）行、列に打つ
    """
    def place(self, row, col):
        if self._cell(row, col) != 0:
            return False
        self._set_cell(row, col, self.next_player())
        return True

    def winner(self):
        for line in self.WIN_LINES:
            first = self.board[line[0]]
            if first in (1, 2) and all(self.board[ix] == first for ix in line[1:]):
                return 1 if first == 1 else -1
        return 0



def depth_first_tic_tac_toe(root=None, verbose=False):
    if root is None:
        root = TicTacToe()

    settled = set()   # 勝敗がついた終局盤面（D4同値類ごと）
    visited = {root}  # 探索キュー/スタックに投入済みの盤面（D4同値類ごと）
    stack = deque([[root, 0]])

    while stack:
        current, next_ix = stack[-1]
        for ix in range(next_ix, 9):
            child = TicTacToe(current)
            if not child.place(ix // 3, ix % 3):
                continue

            # 現在のノードから次に試す手を更新
            stack[-1][1] = ix + 1

            wonby = child.winner()
            if wonby != 0:
                if child not in settled:
                    if verbose:
                        print(f"won by {wonby}\n{child}")
                    settled.add(child)
                # 終局盤面はこれ以上展開しない
                continue

            # D4対称形を含めて未訪問の途中盤面のみスタックへ積む
            if child not in visited:
                visited.add(child)
                stack.append([child, 0])
                break
        else:
            stack.pop()

    return settled, visited

    
def DepthFirstTicTacToe(ttt):
    settled = set()
    path = deque()
    path.append( [ttt, 0] )
    while len(path) > 0 :
        t3board, lastmove = path[-1]
        for ix in range(lastmove, 9):
            newt3 = TicTacToe(t3board)
            if newt3.place(ix//3, ix %3) :
                wonby = newt3.winner()
                if wonby != 0 and newt3 not in settled :
                    print(f'won by {wonby}\n{newt3}\n')
                    settled.add( newt3 )
                else:
                    path[-1][1] = ix+1
                    path.append( [newt3, 0] )
                    #print(f'move {(ix//3, ix%3)}\n{newt3}\n')
                    break
        else:
            path.pop()
    return settled
    
def apply_grid_transform(grid_3x3, kind: int):
    """
    3x3の2次元リストに対して8種類の対称変換を直接適用する参照実装。
    kind: 0..3 は 90*kind 度時計回り回転、4..7 は水平反転後に 90*(kind-4) 度回転。
    """
    g = [row[:] for row in grid_3x3]

    if kind >= 4:
        # 水平反転（左右反転）
        g = [list(reversed(row)) for row in g]
        rot = kind - 4
    else:
        rot = kind

    for _ in range(rot):
        # 時計回り90度回転: new[c][2-r] = old[r][c]
        nxt = [[None] * 3 for _ in range(3)]
        for r in range(3):
            for c in range(3):
                nxt[c][2 - r] = g[r][c]
        g = nxt

    return g


def board_to_ttt(grid_3x3):
    ttt = TicTacToe()
    for r in range(3):
        for c in range(3):
            val = grid_3x3[r][c]
            if val != 0:
                ttt.board[ttt.CIRINDEX[(r, c)]] = val
    return ttt


def verify_d4_symmetry():
    # 1. 非対称なサンプル盤面で、8変換すべての signature() が一致するか検証
    sample = [
        [1, 2, 0],
        [1, 0, 2],
        [0, 1, 0],
    ]
    base_sig = board_to_ttt(sample).signature()
    transformed_sigs = {
        board_to_ttt(apply_grid_transform(sample, k)).signature()
        for k in range(8)
    }
    assert transformed_sigs == {base_sig}, f"Mismatch in 8 transforms: {transformed_sigs}"

    # 2. 全 3^9 = 19,683 盤面で同値類を分割し、各グループの要素数が 8 の約数（1, 2, 4, 8）か検証
    #    また、各グループ内の全盤面を8変換で閉じた集合がグループ自身と一致するか検証
    all_boards = []
    for mask in range(3 ** 9):
        x = mask
        g = [[0] * 3 for _ in range(3)]
        for idx in range(9):
            g[idx // 3][idx % 3] = x % 3
            x //= 3
        all_boards.append(board_to_ttt(g))

    buckets = {}
    for ttt in all_boards:
        sig = ttt.signature()
        buckets.setdefault(sig, set()).add(int(ttt.board))

    orbit_sizes = {}
    for sig, bit_set in buckets.items():
        sz = len(bit_set)
        assert 8 % sz == 0, f"Invalid orbit size {sz} for sig={sig}"
        orbit_sizes[sz] = orbit_sizes.get(sz, 0) + 1

        # 代表元1つから8変換を生成した集合が bucket と一致するか確認
        any_bits = next(iter(bit_set))
        g0 = [[0] * 3 for _ in range(3)]
        tmp = bitarray(any_bits)
        for (r, c), cell_ix in TicTacToe.CIRINDEX.items():
            g0[r][c] = tmp[cell_ix]

        generated_bits = {
            int(board_to_ttt(apply_grid_transform(g0, k)).board)
            for k in range(8)
        }
        assert generated_bits == bit_set, f"Orbit closure mismatch for sig={sig}"

    print("All D4 symmetry checks passed!")
    print("Total 3^9 boards:", len(all_boards))
    print("Unique signatures (equivalence classes):", len(buckets))
    print("Orbit size distribution (size: count of classes):", orbit_sizes)


# if __name__ == "__main__":
#     verify_d4_symmetry()

if __name__ == "__main__":
    settled, visited = depth_first_tic_tac_toe()
    print("Unique terminal win/loss states (up to D4):", len(settled))
    print("Unique reachable states (up to D4):", len(visited))
    print()

    # 各終局盤面を代表元（canonical）に変換し、代表元の整数値でソート
    canonical_settled = [t3.canonical() for t3 in settled]
    canonical_settled.sort(key=lambda rep: int(rep.board))

    for idx, rep in enumerate(canonical_settled, start=1):
        sig = rep.signature()
        assert int(rep.board) == sig, f"Canonical mismatch: {int(rep.board)} != {sig}"
        print(f"[{idx}] winner={rep.winner()} board_int={int(rep.board)} sig={hex(sig)}")
        print(rep)
# if __name__ == '__main__':
#     t3 = TicTacToe()
#     # t3.place(0,1)
#     # t3.place(1,1)
#     # t3.place(2,2)
#     # print(t3.signature())
#     settled = DepthFirstTicTacToe(t3)
#     print(len(settled))
#     print()
#
#     a = list(settled)
#     a.sort(key = lambda t3 : int(t3.board))
#     for t3 in a:
#         print(t3, f'{hex(t3.signature())}\n')
#
#     verify_d4_symmetry()
