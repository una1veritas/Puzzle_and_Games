# -*- coding: utf-8 -*-
"""入出力・テストデータ生成・CSV保存・人間入力"""

import csv
import copy
import random
from models import Dice, BattlePage, Librarian, SpeedDice
from battle_engine import FindLibrarianBySpeedDice, GetEnemySpeedDiceList
from evaluator import CanUseCandidate


def PrintCandidate(candidate, ally_team, enemy_team):
    for action in candidate:
        speed_dice = action["speed_dice"]
        page = action["page"]
        target = action["target"]
        owner = FindLibrarianBySpeedDice(speed_dice, ally_team)

        page_name = "なし" if page is None else page.name
        if target is None:
            target_info = "なし"
        else:
            target_owner = FindLibrarianBySpeedDice(target, enemy_team)
            target_info = (
                f"司書{target_owner.no}・速度ダイス{target.no} "
                f"(速度: {target.speed})"
            )

        print(
            f"司書{owner.no}・速度ダイス{speed_dice.no} "
            f"(速度: {speed_dice.speed}) ページ: {page_name} 対象: {target_info}"
        )


def PrintBattlePage(page):
    print(f"ページ名: {page.name}")
    for i, dice in enumerate(page.dice_list):
        print(f"ダイス{i + 1}: 属性={dice.attribute}, 出目={dice.start}～{dice.end}")


def PrintBattleInfo(ally_team, enemy_team):
    def PrintTeam(team, team_name, is_enemy=False):
        print("\n" + "=" * 50)
        print(f"【{team_name}】")
        print("=" * 50)

        for librarian in team:
            print(f"\n司書番号: {librarian.no}")
            print(f"HP: {librarian.hp}/{librarian.maxhp}")
            print(f"混乱抵抗値: {librarian.cp}/{librarian.maxcp}")
            print(f"光: {librarian.light}/{librarian.maxlight}")

            print("\n--- 速度ダイス ---")
            for i, speed_dice in enumerate(librarian.speed_dice_list):
                print(f"速度ダイス{i + 1}: {speed_dice.speed}")
                if is_enemy:
                    if speed_dice.page is not None:
                        print(f"  使用ページ: {speed_dice.page.name}")
                    else:
                        print("  使用ページ: なし")

                    if speed_dice.ini_target is not None:
                        target_name = "不明"
                        for ally in ally_team:
                            for j, ally_speed in enumerate(ally.speed_dice_list):
                                if ally_speed is speed_dice.ini_target:
                                    target_name = (
                                        f"司書{ally.no}の速度ダイス{j + 1}"
                                    )
                        print(f"  初期ターゲット: {target_name}")
                    else:
                        print("  初期ターゲット: なし")

            print("\n--- 所持バトルページ ---")
            for page_index, page in enumerate(librarian.page_list):
                print(f"\nページ{page_index + 1}: {page.name}")
                print(f"  消費光: {page.dec_light}")
                if page.inc_light != 0:
                    print(f"  光増加: {page.inc_light}")
                if page.inc_page != 0:
                    print(f"  ページ増加: {page.inc_page}")
                print("  ダイス構成:")
                for dice_index, dice in enumerate(page.dice_list):
                    print(
                        f"    ダイス{dice_index + 1}: "
                        f"{dice.attribute} {dice.start}～{dice.end}"
                    )

    PrintTeam(ally_team, "味方チーム")
    PrintTeam(enemy_team, "敵チーム", is_enemy=True)
    print("\n" + "=" * 50)
    print("【表示終了】")
    print("=" * 50)


def GenerateRandomBattlePage(name, min_dice, max_dice):
    dice_list = []
    num_of_dice = random.randint(min_dice, max_dice)
    for _ in range(num_of_dice):
        start = random.randint(1, 6)
        end = random.randint(start, 8)
        attribute = random.choice(Dice.ATTRIBUTES)
        dice_list.append(Dice(start, end, attribute))
    return BattlePage(name, dice_list, 1, 0, 0)


def GenerateRandomLibrarian(
    no,
    min_speed_dice,
    max_speed_dice,
    speed_min,
    speed_max,
    page_count,
    min_page_dice,
    max_page_dice,
):
    num_of_speed_dice = random.randint(min_speed_dice, max_speed_dice)
    speed_dice_list = [
        SpeedDice(i + 1, speed_min, speed_max) for i in range(num_of_speed_dice)
    ]
    page_list = [
        GenerateRandomBattlePage(
            f"司書{no}_ページ{i + 1}", min_page_dice, max_page_dice
        )
        for i in range(page_count)
    ]
    return Librarian(
        no,
        page_list,
        speed_dice_list,
        6,
        6,
        100,
        100,
        50,
        50,
        1.0,
        1.0,
        1.0,
        1.0,
        1.0,
        1.0,
    )


def GenerateTestData(
    ally_count,
    enemy_count,
    min_speed_dice=1,
    max_speed_dice=1,
    speed_min=1,
    speed_max=8,
    page_count=3,
    min_page_dice=1,
    max_page_dice=3,
):
    if ally_count < 1 or enemy_count < 1:
        raise ValueError("味方と敵はそれぞれ1人以上必要です")
    if min_speed_dice < 1 or min_speed_dice > max_speed_dice:
        raise ValueError("速度ダイス数の指定が不正です")
    if speed_min > speed_max:
        raise ValueError("速度の範囲が不正です")
    if page_count < max_speed_dice:
        raise ValueError("ページ数は最大速度ダイス数以上にしてください")
    if min_page_dice < 1 or min_page_dice > max_page_dice:
        raise ValueError("ページのダイス数の指定が不正です")

    ally_team = [
        GenerateRandomLibrarian(
            i + 1,
            min_speed_dice,
            max_speed_dice,
            speed_min,
            speed_max,
            page_count,
            min_page_dice,
            max_page_dice,
        )
        for i in range(ally_count)
    ]
    enemy_team = [
        GenerateRandomLibrarian(
            ally_count + i + 1,
            min_speed_dice,
            max_speed_dice,
            speed_min,
            speed_max,
            page_count,
            min_page_dice,
            max_page_dice,
        )
        for i in range(enemy_count)
    ]

    ally_speed_dice_list = []
    for librarian in ally_team:
        ally_speed_dice_list.extend(librarian.speed_dice_list)

    for librarian in enemy_team:
        for i, speed_dice in enumerate(librarian.speed_dice_list):
            speed_dice.page = librarian.page_list[i]
            speed_dice.ini_target = random.choice(ally_speed_dice_list)

    return ally_team, enemy_team


def PreparePresetTestData(ally_team, enemy_team):
    ally_team = copy.deepcopy(ally_team)
    enemy_team = copy.deepcopy(enemy_team)

    ally_speed_dice_list = []
    for librarian in ally_team:
        ally_speed_dice_list.extend(librarian.speed_dice_list)

    if not ally_speed_dice_list:
        raise ValueError("味方の速度ダイスが存在しません")

    for librarian in enemy_team:
        if len(librarian.page_list) < len(librarian.speed_dice_list):
            raise ValueError(f"司書{librarian.no}のページ数が不足しています")

    for librarian in ally_team:
        for speed_dice in librarian.speed_dice_list:
            speed_dice.roll()
            speed_dice.page = None
            speed_dice.ini_target = None
            speed_dice.target = None

    for librarian in enemy_team:
        selected_pages = random.sample(
            librarian.page_list, len(librarian.speed_dice_list)
        )
        for speed_dice, page in zip(librarian.speed_dice_list, selected_pages):
            speed_dice.roll()
            speed_dice.page = page
            speed_dice.ini_target = random.choice(ally_speed_dice_list)
            speed_dice.target = None

    return ally_team, enemy_team


def PageToDict(page):
    if page is None:
        return None
    return {
        "name": page.name,
        "dec_light": page.dec_light,
        "inc_light": page.inc_light,
        "inc_page": page.inc_page,
        "dice": [
            {"attribute": dice.attribute, "start": dice.start, "end": dice.end}
            for dice in page.dice_list
        ],
    }


def SpeedDiceToDict(speed_dice, team):
    owner = FindLibrarianBySpeedDice(speed_dice, team)
    if owner is None:
        return None
    return {
        "librarian_no": owner.no,
        "speed_dice_no": speed_dice.no,
        "speed": speed_dice.speed,
        "start": speed_dice.start,
        "end": speed_dice.end,
    }


def TeamToDict(team, is_enemy=False, ally_team=None):
    team_data = []
    for librarian in team:
        librarian_data = {
            "no": librarian.no,
            "hp": librarian.hp,
            "maxhp": librarian.maxhp,
            "cp": librarian.cp,
            "maxcp": librarian.maxcp,
            "light": librarian.light,
            "maxlight": librarian.maxlight,
            "dead": librarian.dead,
            "confused_turn": librarian.confused_turn,
            "resistances": {
                "slash": librarian.resi_slash,
                "con_slash": librarian.resi_con_slash,
                "thrust": librarian.resi_thrust,
                "con_thrust": librarian.resi_con_thrust,
                "blow": librarian.resi_blow,
                "con_blow": librarian.resi_con_blow,
            },
            "speed_dice": [],
            "pages": [PageToDict(page) for page in librarian.page_list],
        }

        for speed_dice in librarian.speed_dice_list:
            speed_data = {
                "no": speed_dice.no,
                "speed": speed_dice.speed,
                "start": speed_dice.start,
                "end": speed_dice.end,
            }
            if is_enemy:
                speed_data["page"] = (
                    speed_dice.page.name if speed_dice.page is not None else None
                )
                speed_data["initial_target"] = (
                    SpeedDiceToDict(speed_dice.ini_target, ally_team)
                    if speed_dice.ini_target is not None
                    else None
                )
            speed_data["page"] = speed_data.get("page")
            librarian_data["speed_dice"].append(speed_data)

        team_data.append(librarian_data)
    return team_data


def BattleToDict(ally_team, enemy_team):
    return {
        "ally_team": TeamToDict(ally_team),
        "enemy_team": TeamToDict(enemy_team, is_enemy=True, ally_team=ally_team),
    }


def CandidateToDict(candidate, ally_team, enemy_team):
    if candidate is None:
        return None
    actions = []
    for action in candidate:
        speed_dice = action["speed_dice"]
        page = action["page"]
        target = action["target"]
        owner = FindLibrarianBySpeedDice(speed_dice, ally_team)
        target_info = (
            SpeedDiceToDict(target, enemy_team) if target is not None else None
        )
        actions.append(
            {
                "librarian_no": owner.no,
                "speed_dice_no": speed_dice.no,
                "speed": speed_dice.speed,
                "page": page.name if page is not None else None,
                "target": target_info,
            }
        )
    return actions


def SaveExperimentResults(results, filename_prefix="experiment"):
    battle_filename = filename_prefix + "_battle.csv"
    max_speed_dice_count = max(
        (
            len(librarian["speed_dice"])
            for test in results
            for side in ("ally_team", "enemy_team")
            for librarian in test["battle"][side]
        ),
        default=0,
    )

    fieldnames = [
        "test_no",
        "side",
        "librarian_no",
        "hp",
        "maxhp",
        "cp",
        "maxcp",
        "light",
        "maxlight",
        "dead",
        "confused_turn",
        "resi_slash",
        "resi_con_slash",
        "resi_thrust",
        "resi_con_thrust",
        "resi_blow",
        "resi_con_blow",
    ]
    for i in range(1, max_speed_dice_count + 1):
        prefix = f"speed_dice_{i}_"
        fieldnames.extend(
            [
                prefix + "no",
                prefix + "speed",
                prefix + "start",
                prefix + "end",
                prefix + "page",
                prefix + "initial_target_librarian_no",
                prefix + "initial_target_speed_dice_no",
                prefix + "initial_target_speed",
            ]
        )

    with open(battle_filename, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for test in results:
            battle = test["battle"]
            for side in ("ally_team", "enemy_team"):
                for librarian in battle[side]:
                    row = {
                        "test_no": test["test_no"],
                        "side": side,
                        "librarian_no": librarian["no"],
                        "hp": librarian["hp"],
                        "maxhp": librarian["maxhp"],
                        "cp": librarian["cp"],
                        "maxcp": librarian["maxcp"],
                        "light": librarian["light"],
                        "maxlight": librarian["maxlight"],
                        "dead": librarian["dead"],
                        "confused_turn": librarian["confused_turn"],
                    }
                    for name, value in librarian["resistances"].items():
                        row["resi_" + name] = value
                    for i, speed_dice in enumerate(librarian["speed_dice"], start=1):
                        prefix = f"speed_dice_{i}_"
                        row[prefix + "no"] = speed_dice["no"]
                        row[prefix + "speed"] = speed_dice["speed"]
                        row[prefix + "start"] = speed_dice["start"]
                        row[prefix + "end"] = speed_dice["end"]
                        row[prefix + "page"] = speed_dice["page"]
                        target = speed_dice.get("initial_target")
                        if target is not None:
                            row[prefix + "initial_target_librarian_no"] = target[
                                "librarian_no"
                            ]
                            row[prefix + "initial_target_speed_dice_no"] = target[
                                "speed_dice_no"
                            ]
                            row[prefix + "initial_target_speed"] = target["speed"]
                    writer.writerow(row)

    battle_pages_filename = filename_prefix + "_battle_pages.csv"
    max_dice_count = max(
        (
            len(page["dice"])
            for test in results
            for side in ("ally_team", "enemy_team")
            for librarian in test["battle"][side]
            for page in librarian["pages"]
            if page is not None
        ),
        default=0,
    )

    fieldnames = [
        "test_no",
        "side",
        "librarian_no",
        "page_no",
        "page_name",
        "dec_light",
        "inc_light",
        "inc_page",
    ]
    for i in range(1, max_dice_count + 1):
        prefix = f"dice_{i}_"
        fieldnames.extend([prefix + "attribute", prefix + "start", prefix + "end"])

    with open(
        battle_pages_filename, "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for test in results:
            battle = test["battle"]
            for side in ("ally_team", "enemy_team"):
                for librarian in battle[side]:
                    for page_no, page in enumerate(librarian["pages"], start=1):
                        if page is None:
                            continue
                        row = {
                            "test_no": test["test_no"],
                            "side": side,
                            "librarian_no": librarian["no"],
                            "page_no": page_no,
                            "page_name": page["name"],
                            "dec_light": page["dec_light"],
                            "inc_light": page["inc_light"],
                            "inc_page": page["inc_page"],
                        }
                        for i, dice in enumerate(page["dice"], start=1):
                            prefix = f"dice_{i}_"
                            row[prefix + "attribute"] = dice["attribute"]
                            row[prefix + "start"] = dice["start"]
                            row[prefix + "end"] = dice["end"]
                        writer.writerow(row)

    result_filename = filename_prefix + "_result.csv"
    with open(result_filename, "w", newline="", encoding="utf-8-sig") as file:
        fieldnames = [
            "test_no",
            "algorithm",
            "evaluation",
            "elapsed_time",
            "candidate_count",
        ]
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for test in results:
            for result in test["results"]:
                writer.writerow(
                    {
                        "test_no": test["test_no"],
                        "algorithm": result["algorithm"],
                        "evaluation": result["evaluation"],
                        "elapsed_time": result["elapsed_time"],
                        "candidate_count": result["candidate_count"],
                    }
                )

    candidate_filename = filename_prefix + "_candidate.csv"
    fieldnames = [
        "test_no",
        "algorithm",
        "candidate_type",
        "librarian_no",
        "speed_dice_no",
        "speed",
        "page",
        "target_librarian_no",
        "target_speed_dice_no",
        "target_speed",
    ]
    with open(candidate_filename, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        for test in results:
            for result in test["results"]:
                if result["algorithm"] == "全探索 最善手":
                    candidates = [("最善手", result["candidate"])]
                elif result["algorithm"] == "全探索 最悪手":
                    candidates = [("最悪手", result["candidate"])]
                else:
                    candidates = [("選択手", result["candidate"])]

                for candidate_type, candidate in candidates:
                    if candidate is None:
                        continue
                    for action in candidate:
                        target = action["target"]
                        row = {
                            "test_no": test["test_no"],
                            "algorithm": result["algorithm"],
                            "candidate_type": candidate_type,
                            "librarian_no": action["librarian_no"],
                            "speed_dice_no": action["speed_dice_no"],
                            "speed": action["speed"],
                            "page": action["page"],
                        }
                        if target is not None:
                            row["target_librarian_no"] = target["librarian_no"]
                            row["target_speed_dice_no"] = target["speed_dice_no"]
                            row["target_speed"] = target["speed"]
                        writer.writerow(row)

    print("\n========== 保存完了 ==========")
    print("戦闘状況:", battle_filename)
    print("バトルページ:", battle_pages_filename)
    print("実験結果:", result_filename)
    print("選択候補:", candidate_filename)
    return (
        battle_filename,
        battle_pages_filename,
        result_filename,
        candidate_filename,
    )


def InputHumanCandidate(ally_team, enemy_team):
    enemy_speed_dice_list = GetEnemySpeedDiceList(enemy_team)

    while True:
        candidate = []
        print("\n========== 人間による候補入力 ==========")

        for librarian in ally_team:
            for speed_dice in librarian.speed_dice_list:
                print("\n--------------------------------")
                print(
                    f"司書{librarian.no} 速度ダイス{speed_dice.no} "
                    f"(速度={speed_dice.speed})"
                )
                print("\n【使用するページ】")
                print("0: ページなし")
                for i, page in enumerate(librarian.page_list, start=1):
                    print(f"{i}: {page.name}")

                while True:
                    try:
                        page_no = int(input("ページ番号を入力: "))
                        if 0 <= page_no <= len(librarian.page_list):
                            break
                        print("範囲内の番号を入力してください。")
                    except ValueError:
                        print("数字を入力してください。")

                if page_no == 0:
                    page = None
                    target = None
                else:
                    page = librarian.page_list[page_no - 1]
                    print("\n【攻撃対象】")
                    print("0: 対象なし")
                    for i, enemy_speed_dice in enumerate(
                        enemy_speed_dice_list, start=1
                    ):
                        owner = FindLibrarianBySpeedDice(
                            enemy_speed_dice, enemy_team
                        )
                        print(
                            f"{i}: 司書{owner.no} 速度ダイス{enemy_speed_dice.no} "
                            f"(速度={enemy_speed_dice.speed})"
                        )

                    while True:
                        try:
                            target_no = int(input("対象番号を入力: "))
                            if 0 <= target_no <= len(enemy_speed_dice_list):
                                break
                            print("範囲内の番号を入力してください。")
                        except ValueError:
                            print("数字を入力してください。")

                    target = (
                        None
                        if target_no == 0
                        else enemy_speed_dice_list[target_no - 1]
                    )

                candidate.append(
                    {"speed_dice": speed_dice, "page": page, "target": target}
                )

        if CanUseCandidate(ally_team, candidate):
            print("\n候補の入力が完了しました。")
            return candidate

        print("\nこの候補は光が足りないため使用できません。")
        print("もう一度候補を入力してください。")
