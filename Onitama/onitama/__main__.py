'''
Created on 2026/11/14

@author: sin
'''
from typing import ClassVar
from dataclasses import dataclass, field
from itertools import product
import random
from Onitama import GameState 
from OnitamaGUI import OnitamaGUI
import time
import sys
import tkinter as tk

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--search_test" :
        if len(sys.argv) > 2 :
            search_depth = max(5, int(sys.argv[2]))
        else:
            search_depth = 8
        st = GameState(init_cards=("Ox", "Frog", "Tiger", "Monkey", "Elephant"))
        print(st)
        # before = st.to_int()
        t0 = time.perf_counter()
        mv, score = st.iterative_deepening(max_depth=search_depth)
        t1 = time.perf_counter()
        #assert st.to_int() == before, f"ああああ！状態が壊れたようだよ: {hex(before)} != {hex(st.to_int())}"
        sr, sc = mv[0]//5, mv[0]%5
        dr, dc = mv[1]//5, mv[1]%5
        print(f"best_move={sr, sc} -> {dr, dc}")
        print(f"depth    score    time (sec)\n{search_depth}    {score}    {t1 - t0:.4f}")
        
        exit(0)

    root = tk.Tk()
    app = OnitamaGUI(root)
    print(app.state)
    root.mainloop()
    # gsta = app.state
    # val = gsta.to_int()
    # print(gsta, hex(val))
    # gsta.set_int(val)
    # print(gsta, hex(gsta.to_int()))
