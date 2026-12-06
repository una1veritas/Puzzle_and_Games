'''
Created on 2026/12/06

@author: sin
'''

import sqlite3, zipfile, zlib, gzip, xml.etree.ElementTree as ET

conn = sqlite3.connect("tenhou_pf4.sqlite")
saved = {r[0] for r in conn.execute("SELECT match_id FROM matches")}

with zipfile.ZipFile("/Volumes/Media_SSD/Downloads/Dataset/mjlog_pf4-20_n30.zip") as z:
    for f in z.namelist():
        if not f.endswith("/") and (f.endswith(".mjlog") or f.endswith(".xml")) and f not in saved:
            raw = z.read(f)
            try:
                xml_str = zlib.decompress(raw, -zlib.MAX_WBITS).decode("utf-8", errors="ignore")
            except Exception:
                xml_str = gzip.decompress(raw).decode("utf-8", errors="ignore")
            root = ET.fromstring(xml_str)
            go = root.find("GO")
            print(f, "bytes:", len(xml_str), "GO:", go.attrib if go is not None else None)

'''
• GO: {'type': '...'} に 0x10（三麻）や 0x02（赤なし）が入っていれば「ルールフィルタが正しく仕事をして弾いた」と確定します。
• もし bytes が極端に小さく GO: None なら「中身のない壊れたログを安全にスキップした」と確定します。
'''