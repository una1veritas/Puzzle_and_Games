
# from dbaccess import MjlogDatabaseWriter
# from analyzer import mjlog_zip_reader, ingest_zip_to_db

# if __name__ == "__main__":
    # zip_path = "/Volumes/Media_SSD/Downloads/Dataset/mjlog_pf4-20_n30.zip"
    #
    # # DuckDB を使う場合は use_duckdb=True, db_path="tenhou.duckdb" に変更するだけ
    # writer = MjlogDatabaseWriter("tenhou.duckdb", use_duckdb=True)
    #
    # for count, (filename, xmlroot) in enumerate(mjlog_zip_reader(zip_path), start=1):
    #     writer.parse_and_insert_match(filename, xmlroot)
    #     if count % 100 == 0:
    #         print(f"{count} 半荘 格納完了...")
    #
    # print("全件格納完了")

# if __name__ == "__main__":
#     zip_path = "/Volumes/Media_SSD/Downloads/Dataset/mjlog_pf4-20_n30.zip"
#     # DuckDB を使う場合は use_duckdb=True, db_path="tenhou_pf4.duckdb" に変更
#     ingest_zip_to_db(zip_path, "/Volumes/Media_SSD/Downloads/Dataset/tenhou_pf4.sqlite", use_duckdb=False)

# __main__.py
from analyzer import run_feature_extraction_sample

if __name__ == "__main__":
    db_path = "/Volumes/Media_SSD/Downloads/Dataset/tenhou_pf4.sqlite"
    run_feature_extraction_sample(db_path, sample_limit=100)

'''
性能・運用上の補足
• ウィンドウ関数の実行スコープ: 上記の SQL では WITH action_state で actions 全体にウィンドウ関数を適用した後に WHERE で絞っています。数百万行に対して全件走査すると SQLite では数十秒かかるため、特定半荘・特定局に絞って抽出する場合は、WITH action_state 内の FROM actions a に WHERE a.kyoku_id <= 1000 のような事前フィルタを入れるとミリ秒単位で返ってきます。 
• calc_shanten の呼び出しコスト: 既存の discard_reason._regular は Python の再帰 DFS 実装なので、1回あたり数十マイクロ秒かかります。数万サンプルの抽出ならそのまま数秒〜数十秒で終わりますが、全500万打牌を回す場合は、@functools.lru_cache(maxsize=200_000) を tuple(counts) 引数で噛ませておくと重複手牌形の再計算が省けて数倍速くなります。 
'''