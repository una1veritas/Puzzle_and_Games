# -*- coding: utf-8 -*-
"""1幕の戦闘解決・乱数管理エンジン"""

import random
from models import BattleResult, GetExpectedDiceValue


def GenerateCommonRandomData(ally_team, enemy_team, num_of_try):
    random_data = {}
    team_list = [("ally", ally_team), ("enemy", enemy_team)]

    for team_name, team in team_list:
        for librarian in team:
            for page_no, page in enumerate(librarian.page_list):
                for dice_no, dice in enumerate(page.dice_list):
                    for trial_no in range(num_of_try):
                        key = (team_name, librarian.no, page_no, dice_no, trial_no)
                        random_data[key] = random.random()

    return random_data


def GenerateDiceKeyMap(ally_team, enemy_team):
    dice_key_map = {}
    team_list = [("ally", ally_team), ("enemy", enemy_team)]

    for team_name, team in team_list:
        for librarian in team:
            for page_no, page in enumerate(librarian.page_list):
                for dice_no, dice in enumerate(page.dice_list):
                    dice_key_map[id(dice)] = (
                        team_name,
                        librarian.no,
                        page_no,
                        dice_no,
                    )

    return dice_key_map


def GetCommonRandomValue(
    dice, dice_key_map=None, common_random_data=None, trial_no=None
):
    if dice_key_map is None or common_random_data is None or trial_no is None:
        return None
    key = dice_key_map[id(dice)] + (trial_no,)
    return common_random_data[key]


def StatusCheck(librarian):
    if librarian.dead:
        return
    if librarian.hp <= 0:
        librarian.dead = True
        librarian.confused_turn = 0
    elif librarian.cp <= 0:
        librarian.confused_turn = 2


def SeparateRemainingDice(librarian, page):
    attack_dice = []
    while page.dice_list:
        dice = page.dice_list.pop(0)
        if dice.is_defensive():
            librarian.stock.append(dice)
        else:
            attack_dice.append(dice)
    return attack_dice


def LimitStatus(librarian):
    librarian.hp = max(librarian.minhp, min(librarian.hp, librarian.maxhp))
    librarian.cp = max(librarian.mincp, min(librarian.cp, librarian.maxcp))
    librarian.light = max(
        librarian.minlight, min(librarian.light, librarian.maxlight)
    )


def ChangeStatus(librarian, hp_change=0, cp_change=0, light_change=0):
    librarian.hp += hp_change
    librarian.cp += cp_change
    librarian.light += light_change
    LimitStatus(librarian)


def DiceMatch(
    librarian1,
    dice1,
    librarian2,
    dice2,
    dice_key_map=None,
    common_random_data=None,
    trial_no=None,
):
    common_value1 = GetCommonRandomValue(
        dice1, dice_key_map, common_random_data, trial_no
    )
    common_value2 = GetCommonRandomValue(
        dice2, dice_key_map, common_random_data, trial_no
    )
    dice1.roll(common_value1)
    dice2.roll(common_value2)

    receive_damage_winner = 0
    receive_damage_loser = 0
    receive_confuse_winner = 0
    receive_confuse_loser = 0
    dice_break = 0

    if dice1.showing() > dice2.showing():
        win = 1
        winner, winner_dice = librarian1, dice1
        loser, loser_dice = librarian2, dice2
    elif dice2.showing() > dice1.showing():
        win = 2
        winner, winner_dice = librarian2, dice2
        loser, loser_dice = librarian1, dice1
    else:
        return (
            receive_damage_winner,
            receive_confuse_winner,
            receive_damage_loser,
            receive_confuse_loser,
            dice_break,
        )

    diff = winner_dice.showing() - loser_dice.showing()

    if winner_dice.is_offensive() and loser_dice.is_offensive():
        receive_damage_loser += winner_dice.showing()
        receive_confuse_loser += winner_dice.showing()
    elif winner_dice.is_offensive() and loser_dice.is_defensive():
        if loser_dice.attr() == "guard":
            receive_damage_loser += diff
            receive_confuse_loser += diff
        elif loser_dice.attr() == "avoid":
            receive_damage_loser += winner_dice.showing()
            receive_confuse_loser += winner_dice.showing()
    elif winner_dice.is_defensive() and loser_dice.is_offensive():
        if winner_dice.attr() == "guard":
            receive_confuse_loser += diff
        elif winner_dice.attr() == "avoid":
            receive_confuse_winner -= winner_dice.showing()
            dice_break = 2 if win == 1 else 1
    elif winner_dice.is_defensive() and loser_dice.is_defensive():
        if winner_dice.attr() == "guard":
            receive_confuse_loser += winner_dice.showing()
        elif winner_dice.attr() == "avoid":
            if loser_dice.attr() == "guard":
                receive_confuse_winner -= winner_dice.showing()

    if winner_dice.is_offensive():
        att = winner_dice.attr()
        resi_hp = getattr(loser, f"resi_{att}")
        resi_cp = getattr(loser, f"resi_con_{att}")
        receive_damage_loser *= resi_hp
        receive_confuse_loser *= resi_cp

    if win == 1:
        return (
            receive_damage_winner,
            receive_confuse_winner,
            receive_damage_loser,
            receive_confuse_loser,
            dice_break,
        )
    else:
        return (
            receive_damage_loser,
            receive_confuse_loser,
            receive_damage_winner,
            receive_confuse_winner,
            dice_break,
        )


def EstimateDiceMatch(librarian1, dice1, librarian2, dice2):
    value1 = GetExpectedDiceValue(dice1)
    value2 = GetExpectedDiceValue(dice2)

    if value1 == value2:
        return 0, 0, 0, 0

    if value1 > value2:
        winner, winner_dice = librarian1, dice1
        loser, loser_dice = librarian2, dice2
    else:
        winner, winner_dice = librarian2, dice2
        loser, loser_dice = librarian1, dice1

    diff = abs(value1 - value2)
    damage = 0
    confuse = 0

    if winner_dice.is_offensive() and loser_dice.is_offensive():
        damage = value1 if winner is librarian1 else value2
        confuse = damage
    elif winner_dice.is_offensive() and loser_dice.is_defensive():
        if loser_dice.attr() == "guard":
            damage = diff
            confuse = diff
        elif loser_dice.attr() == "avoid":
            damage = value1 if winner is librarian1 else value2
            confuse = damage
    elif winner_dice.is_defensive() and loser_dice.is_offensive():
        if winner_dice.attr() == "guard":
            confuse = diff
        elif winner_dice.attr() == "avoid":
            confuse = -(value1 if winner is librarian1 else value2)
    elif winner_dice.is_defensive() and loser_dice.is_defensive():
        if winner_dice.attr() == "guard":
            confuse = value1 if winner is librarian1 else value2
        elif winner_dice.attr() == "avoid":
            if loser_dice.attr() == "guard":
                confuse = -(value1 if winner is librarian1 else value2)

    if winner_dice.is_offensive():
        att = winner_dice.attr()
        damage *= getattr(loser, f"resi_{att}")
        confuse *= getattr(loser, f"resi_con_{att}")

    if winner is librarian1:
        return 0, 0, damage, confuse
    else:
        return damage, confuse, 0, 0


def OnesidedAttack(
    attacker,
    target,
    dice_list,
    result,
    target_result=None,
    dice_key_map=None,
    common_random_data=None,
    trial_no=None,
):
    for current_dice in dice_list:
        if attacker.dead or target.dead:
            break

        common_value = GetCommonRandomValue(
            current_dice, dice_key_map, common_random_data, trial_no
        )
        roll = current_dice.roll(common_value)

        if target.confused_turn > 0:
            reci_damage = roll * 2.0
            reci_confuse = roll * 2.0
        else:
            att = current_dice.attr()
            if att in ("guard", "avoid"):
                reci_damage = 0
                reci_confuse = 0
            else:
                resi_hp = getattr(target, f"resi_{att}")
                resi_cp = getattr(target, f"resi_con_{att}")
                reci_damage = roll * resi_hp
                reci_confuse = roll * resi_cp

        result.damage_dealt += reci_damage
        result.confuse_dealt += reci_confuse

        if target_result is not None:
            target_result.damage_received += reci_damage
            target_result.confuse_received += reci_confuse

        ChangeStatus(target, hp_change=-reci_damage, cp_change=-reci_confuse)
        StatusCheck(target)

        if target.dead:
            result.enemy_dead = True
            if target_result is not None:
                target_result.self_dead = True
            break
        if target.confused_turn > 0:
            result.enemy_confused = True
            if target_result is not None:
                target_result.self_confused = True


def EstimateOnesidedAttack(
    attacker, target, dice_list, result, target_result=None
):
    for current_dice in dice_list:
        if attacker.dead or target.dead:
            break
        if not current_dice.is_offensive():
            continue

        value = GetExpectedDiceValue(current_dice)
        if target.confused_turn > 0:
            receive_damage = value * 2.0
            receive_confuse = value * 2.0
        else:
            att = current_dice.attr()
            resi_hp = getattr(target, f"resi_{att}")
            resi_cp = getattr(target, f"resi_con_{att}")
            receive_damage = value * resi_hp
            receive_confuse = value * resi_cp

        result.damage_dealt += receive_damage
        result.confuse_dealt += receive_confuse

        if target_result is not None:
            target_result.damage_received += receive_damage
            target_result.confuse_received += receive_confuse

        ChangeStatus(target, hp_change=-receive_damage, cp_change=-receive_confuse)
        StatusCheck(target)

        if target.dead:
            result.enemy_dead = True
            if target_result is not None:
                target_result.self_dead = True
            break
        if target.confused_turn > 0:
            result.enemy_confused = True
            if target_result is not None:
                target_result.self_confused = True
            break


def PageMatch(
    librarian1,
    page1,
    librarian2,
    page2,
    dice_key_map=None,
    common_random_data=None,
    trial_no=None,
):
    result1 = BattleResult()
    result2 = BattleResult()

    while not (page1.dice_list == [] or page2.dice_list == []):
        (
            receive_damage1,
            receive_confuse1,
            receive_damage2,
            receive_confuse2,
            dice_break,
        ) = DiceMatch(
            librarian1,
            page1.dice_list[0],
            librarian2,
            page2.dice_list[0],
            dice_key_map,
            common_random_data,
            trial_no,
        )

        result1.damage_dealt += receive_damage2
        result1.damage_received += receive_damage1
        result1.confuse_dealt += receive_confuse2
        result1.confuse_received += receive_confuse1

        result2.damage_dealt += receive_damage1
        result2.damage_received += receive_damage2
        result2.confuse_dealt += receive_confuse1
        result2.confuse_received += receive_confuse2

        ChangeStatus(
            librarian1, hp_change=-receive_damage1, cp_change=-receive_confuse1
        )
        ChangeStatus(
            librarian2, hp_change=-receive_damage2, cp_change=-receive_confuse2
        )

        if dice_break == 0:
            del page1.dice_list[0]
            del page2.dice_list[0]
        elif dice_break == 1:
            del page1.dice_list[0]
        elif dice_break == 2:
            del page2.dice_list[0]

        StatusCheck(librarian1)
        StatusCheck(librarian2)

        if librarian1.dead:
            result1.self_dead = True
            result2.enemy_dead = True
            page1.dice_list.clear()
            librarian1.stock.clear()
            SeparateRemainingDice(librarian2, page2).clear()
            break
        if librarian2.dead:
            result2.self_dead = True
            result1.enemy_dead = True
            page2.dice_list.clear()
            librarian2.stock.clear()
            SeparateRemainingDice(librarian1, page1).clear()
            break

        if librarian1.confused_turn > 0:
            result1.self_confused = True
            result2.enemy_confused = True
            page1.dice_list.clear()
            librarian1.stock.clear()
            remaining_attack2 = SeparateRemainingDice(librarian2, page2)
            OnesidedAttack(
                librarian2,
                librarian1,
                remaining_attack2,
                result2,
                result1,
                dice_key_map,
                common_random_data,
                trial_no,
            )
            break
        if librarian2.confused_turn > 0:
            result2.self_confused = True
            result1.enemy_confused = True
            page2.dice_list.clear()
            librarian2.stock.clear()
            remaining_attack1 = SeparateRemainingDice(librarian1, page1)
            OnesidedAttack(
                librarian1,
                librarian2,
                remaining_attack1,
                result1,
                result2,
                dice_key_map,
                common_random_data,
                trial_no,
            )
            break

    if page1.dice_list:
        remaining_attack1 = SeparateRemainingDice(librarian1, page1)
        OnesidedAttack(
            librarian1,
            librarian2,
            remaining_attack1,
            result1,
            result2,
            dice_key_map,
            common_random_data,
            trial_no,
        )
    elif page2.dice_list:
        remaining_attack2 = SeparateRemainingDice(librarian2, page2)
        OnesidedAttack(
            librarian2,
            librarian1,
            remaining_attack2,
            result2,
            result1,
            dice_key_map,
            common_random_data,
            trial_no,
        )

    return librarian1, librarian2, result1, result2


def EstimatePageMatch(librarian1, page1, librarian2, page2):
    result1 = BattleResult()
    result2 = BattleResult()

    while not (page1.dice_list == [] or page2.dice_list == []):
        dice1 = page1.dice_list[0]
        dice2 = page2.dice_list[0]

        (
            receive_damage1,
            receive_confuse1,
            receive_damage2,
            receive_confuse2,
        ) = EstimateDiceMatch(librarian1, dice1, librarian2, dice2)

        result1.damage_dealt += receive_damage2
        result1.damage_received += receive_damage1
        result1.confuse_dealt += receive_confuse2
        result1.confuse_received += receive_confuse1

        result2.damage_dealt += receive_damage1
        result2.damage_received += receive_damage2
        result2.confuse_dealt += receive_confuse1
        result2.confuse_received += receive_confuse2

        ChangeStatus(
            librarian1, hp_change=-receive_damage1, cp_change=-receive_confuse1
        )
        ChangeStatus(
            librarian2, hp_change=-receive_damage2, cp_change=-receive_confuse2
        )

        del page1.dice_list[0]
        del page2.dice_list[0]

        StatusCheck(librarian1)
        StatusCheck(librarian2)

        if librarian1.dead:
            result1.self_dead = True
            result2.enemy_dead = True
            page1.dice_list.clear()
            librarian1.stock.clear()
            SeparateRemainingDice(librarian2, page2).clear()
            break
        if librarian2.dead:
            result2.self_dead = True
            result1.enemy_dead = True
            page2.dice_list.clear()
            librarian2.stock.clear()
            SeparateRemainingDice(librarian1, page1).clear()
            break

        if librarian1.confused_turn > 0:
            result1.self_confused = True
            result2.enemy_confused = True
            page1.dice_list.clear()
            librarian1.stock.clear()
            remaining_attack2 = SeparateRemainingDice(librarian2, page2)
            EstimateOnesidedAttack(
                librarian2, librarian1, remaining_attack2, result2, result1
            )
            break
        if librarian2.confused_turn > 0:
            result2.self_confused = True
            result1.enemy_confused = True
            page2.dice_list.clear()
            librarian2.stock.clear()
            remaining_attack1 = SeparateRemainingDice(librarian1, page1)
            EstimateOnesidedAttack(
                librarian1, librarian2, remaining_attack1, result1, result2
            )
            break

    if page1.dice_list:
        remaining_attack1 = SeparateRemainingDice(librarian1, page1)
        EstimateOnesidedAttack(
            librarian1, librarian2, remaining_attack1, result1, result2
        )
    elif page2.dice_list:
        remaining_attack2 = SeparateRemainingDice(librarian2, page2)
        EstimateOnesidedAttack(
            librarian2, librarian1, remaining_attack2, result2, result1
        )

    return librarian1, librarian2, result1, result2


def CanMatch(libr_speed, enemy_speed):
    if enemy_speed.ini_target is libr_speed:
        return True
    if libr_speed.speed > enemy_speed.speed:
        return True
    return False


def GetMatchInfo(ally_action, enemy_speed):
    libr_speed = ally_action["speed_dice"]
    libr_page = ally_action["page"]
    enemy_page = enemy_speed.page

    if libr_page is None or enemy_page is None:
        return None
    if not CanMatch(libr_speed, enemy_speed):
        return None

    return {
        "ally_speed": libr_speed,
        "ally_page": libr_page,
        "enemy_speed": enemy_speed,
        "enemy_page": enemy_page,
    }


def ResolveFinalTargets(candidate, enemy_speed_dice_list):
    final_targets = {
        enemy_speed: enemy_speed.ini_target for enemy_speed in enemy_speed_dice_list
    }

    for action in candidate:
        libr_speed = action["speed_dice"]
        page = action["page"]
        enemy_speed = action["target"]

        if page is None or enemy_speed is None:
            continue
        if enemy_speed.page is None:
            continue
        if CanMatch(libr_speed, enemy_speed):
            final_targets[enemy_speed] = libr_speed

    return final_targets


def BuildResolvedMatchList(candidate, enemy_speed_dice_list, final_targets):
    match_list = []

    for action in candidate:
        ally_speed = action["speed_dice"]
        ally_target = action["target"]

        if action["page"] is None or ally_target is None:
            continue
        if ally_target.page is None:
            continue
        if final_targets[ally_target] is not ally_speed:
            continue

        match_info = GetMatchInfo(action, ally_target)
        if match_info is None:
            continue

        resolution_speed = max(ally_speed.speed, ally_target.speed)
        match_list.append(
            {
                "ally_action": action,
                "enemy_speed": ally_target,
                "match_info": match_info,
                "resolution_speed": resolution_speed,
            }
        )

    match_list.sort(key=lambda item: item["resolution_speed"], reverse=True)
    return match_list


def BuildResolvedTurnOrder(
    candidate, enemy_speed_dice_list, final_targets, match_list
):
    turn_order = []
    matched_ally = set()
    matched_enemy = set()

    for match in match_list:
        ally_speed = match["ally_action"]["speed_dice"]
        enemy_speed = match["enemy_speed"]
        matched_ally.add(ally_speed)
        matched_enemy.add(enemy_speed)

        turn_order.append(
            {
                "type": "match",
                "info": match,
                "order_speed": match["resolution_speed"],
                "side_order": 0,
                "formation_order": candidate.index(match["ally_action"]),
            }
        )

    for i, action in enumerate(candidate):
        ally_speed = action["speed_dice"]
        if (
            action["page"] is None
            or action["target"] is None
            or ally_speed in matched_ally
        ):
            continue

        turn_order.append(
            {
                "type": "ally_onesided",
                "info": action,
                "order_speed": ally_speed.speed,
                "side_order": 0,
                "formation_order": i,
            }
        )

    for i, enemy_speed in enumerate(enemy_speed_dice_list):
        if enemy_speed.page is None or enemy_speed in matched_enemy:
            continue
        target = final_targets[enemy_speed]
        if target is None:
            continue

        turn_order.append(
            {
                "type": "enemy_onesided",
                "info": {
                    "speed_dice": enemy_speed,
                    "page": enemy_speed.page,
                    "target": target,
                },
                "order_speed": enemy_speed.speed,
                "side_order": 1,
                "formation_order": i,
            }
        )

    turn_order.sort(
        key=lambda action: (
            -action["order_speed"],
            action["side_order"],
            action["formation_order"],
        )
    )
    return turn_order


def FindLibrarianBySpeedDice(speed_dice, librarian_team):
    for librarian in librarian_team:
        if speed_dice in librarian.speed_dice_list:
            return librarian
    return None


def GetEnemySpeedDiceList(enemy_team):
    enemy_speed_dice_list = []
    for librarian in enemy_team:
        enemy_speed_dice_list.extend(librarian.speed_dice_list)
    return enemy_speed_dice_list


def MergeBattleResult(total, new):
    total.damage_dealt += new.damage_dealt
    total.damage_received += new.damage_received
    total.confuse_dealt += new.confuse_dealt
    total.confuse_received += new.confuse_received
    total.enemy_confused |= new.enemy_confused
    total.self_confused |= new.self_confused
    total.enemy_dead |= new.enemy_dead
    total.self_dead |= new.self_dead


def ExecuteTurn(
    ally_team,
    enemy_team,
    candidate,
    enemy_speed_dice_list,
    common_random_data=None,
    trial_no=None,
):
    if common_random_data is not None and trial_no is not None:
        dice_key_map = GenerateDiceKeyMap(ally_team, enemy_team)
    else:
        dice_key_map = None

    result1 = BattleResult()
    result2 = BattleResult()

    final_targets = ResolveFinalTargets(candidate, enemy_speed_dice_list)
    match_list = BuildResolvedMatchList(
        candidate, enemy_speed_dice_list, final_targets
    )
    turn_order = BuildResolvedTurnOrder(
        candidate, enemy_speed_dice_list, final_targets, match_list
    )

    all_team = ally_team + enemy_team

    for action in turn_order:
        for librarian in all_team:
            StatusCheck(librarian)

        if action["type"] == "match":
            info = action["info"]
            match = info["match_info"]
            ally_speed = info["ally_action"]["speed_dice"]
            enemy_speed = info["enemy_speed"]

            ally_librarian = FindLibrarianBySpeedDice(ally_speed, ally_team)
            enemy_librarian = FindLibrarianBySpeedDice(enemy_speed, enemy_team)
            if ally_librarian is None or enemy_librarian is None:
                raise ValueError("マッチ参加者の司書を特定できません")

            ally_page = match["ally_page"]
            enemy_page = match["enemy_page"]

            if ally_librarian.dead or enemy_librarian.dead:
                ally_page.dice_list.clear()
                enemy_page.dice_list.clear()
                if ally_librarian.dead:
                    ally_librarian.stock.clear()
                if enemy_librarian.dead:
                    enemy_librarian.stock.clear()
                continue

            if ally_librarian.confused_turn > 0 and enemy_librarian.confused_turn > 0:
                ally_page.dice_list.clear()
                enemy_page.dice_list.clear()
                ally_librarian.stock.clear()
                enemy_librarian.stock.clear()
                continue

            if ally_librarian.confused_turn > 0:
                ally_page.dice_list.clear()
                ally_librarian.stock.clear()
                remaining_attack = SeparateRemainingDice(enemy_librarian, enemy_page)
                OnesidedAttack(
                    enemy_librarian,
                    ally_librarian,
                    remaining_attack,
                    result2,
                    result1,
                    dice_key_map,
                    common_random_data,
                    trial_no,
                )
                continue

            if enemy_librarian.confused_turn > 0:
                enemy_page.dice_list.clear()
                enemy_librarian.stock.clear()
                remaining_attack = SeparateRemainingDice(ally_librarian, ally_page)
                OnesidedAttack(
                    ally_librarian,
                    enemy_librarian,
                    remaining_attack,
                    result1,
                    result2,
                    dice_key_map,
                    common_random_data,
                    trial_no,
                )
                continue

            _, _, match_result1, match_result2 = PageMatch(
                ally_librarian,
                ally_page,
                enemy_librarian,
                enemy_page,
                dice_key_map,
                common_random_data,
                trial_no,
            )
            MergeBattleResult(result1, match_result1)
            MergeBattleResult(result2, match_result2)

        elif action["type"] == "ally_onesided":
            info = action["info"]
            page = info["page"]
            ally_librarian = FindLibrarianBySpeedDice(info["speed_dice"], ally_team)
            enemy_librarian = FindLibrarianBySpeedDice(info["target"], enemy_team)
            if ally_librarian is None or enemy_librarian is None:
                raise ValueError("味方の一方攻撃の参加者を特定できません")

            if ally_librarian.dead or ally_librarian.confused_turn > 0:
                page.dice_list.clear()
                ally_librarian.stock.clear()
                continue
            if enemy_librarian.dead:
                page.dice_list.clear()
                continue

            remaining_attack = SeparateRemainingDice(ally_librarian, page)
            OnesidedAttack(
                ally_librarian,
                enemy_librarian,
                remaining_attack,
                result1,
                result2,
                dice_key_map,
                common_random_data,
                trial_no,
            )

        elif action["type"] == "enemy_onesided":
            info = action["info"]
            page = info["page"]
            enemy_librarian = FindLibrarianBySpeedDice(info["speed_dice"], enemy_team)
            ally_librarian = FindLibrarianBySpeedDice(info["target"], ally_team)
            if ally_librarian is None or enemy_librarian is None:
                raise ValueError("敵の一方攻撃の参加者を特定できません")

            if enemy_librarian.dead or enemy_librarian.confused_turn > 0:
                page.dice_list.clear()
                enemy_librarian.stock.clear()
                continue
            if ally_librarian.dead:
                page.dice_list.clear()
                continue

            remaining_attack = SeparateRemainingDice(enemy_librarian, page)
            OnesidedAttack(
                enemy_librarian,
                ally_librarian,
                remaining_attack,
                result2,
                result1,
                dice_key_map,
                common_random_data,
                trial_no,
            )

    return ally_team, enemy_team, result1, result2
