'''
Created on 2026/12/07

@author: sin
'''
def layers_to_str(layers, player_chars=(". ", "B", "R")):
    """
    layers: [layer_a(9), layer_b(9), layer_c(9)]
    3x3 の3行文字列を返す（重なりがあるマスは上から順に '/' で連結）。
    """
    cell_strs = []
    for pos in range(9):
        stack = []
        for layer_idx, layer in enumerate(layers):
            v = layer[pos]
            if v != 0:
                p_ch = player_chars[v] if v < len(player_chars) else str(v)
                stack.append(f"{p_ch}{layer_idx}")
        cell_strs.append("/".join(stack) if stack else ".")

    # 見やすいように各セルを固定幅で揃えて3行にする
    width = max(len(s) for s in cell_strs)
    lines = []
    for r in range(3):
        row = " ".join(f"{cell_strs[r * 3 + c]:>{width}}" for c in range(3))
        lines.append(row)
    return "\n".join(lines)

def abc_to_str(a, b, c, g_mod=g):
    layers = [
        g_mod._single_size_states[a],
        g_mod._single_size_states[b],
        g_mod._single_size_states[c],
    ]
    return layers_to_str(layers)


def canon_to_str(canon, radix=RADIX, g_mod=g):
    a, b, c = g_mod.unpack_full_index(canon, radix)
    return abc_to_str(a, b, c, g_mod)

"""
B0  . R0
 . B0  .
 .  . R0
 """
 
 """
 ちょっと確認しておきたい点
layers[0]（a）と layers[2]（c）のどちらが「大」でどちらが「小」か（build_top_view では a 優先で上に来ています）の表示順は、今の 0 -> 1 -> 2 のままで問題ないですか？
逆遷移（prev）をログに出すとき、「どのマス・どの層のコマを取り除いて prev になったか」も一緒に印字したいですか？
"""
