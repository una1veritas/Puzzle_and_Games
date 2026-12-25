# -*- coding: utf-8 -*-
"""候補の評価・正当性チェック"""

import copy
from models import BattleResult, AverageResult
from battle_engine import (
    CanMatch,
    ResolveFinalTargets,
    BuildResolvedMatchList,
    BuildResolvedTurnOrder,
    FindLibrarianBySpeedDice,
    GetEnemySpeedDiceList,
    StatusCheck,
    SeparateRemainingDice,
    EstimatePageMatch,
    EstimateOnesidedAttack,
    MergeBattleResult,
    ExecuteTurn,
)


def CalculateEvaluation(result):
    weight_damage = 1.0
    weight_confuse = 1.0
    weight_confused = 10.0
    weight_dead = 10.0
    weight_light = 3.0

    evaluation = (
        weight_damage * (result.ave_damage_dealt - result.ave_damage_received)
        + weight_confuse * (result.ave_confuse_dealt - result.ave_confuse_received)
        + weight_confused * (result.enemy_confused_rate - result.self_confused_rate)
        + weight_dead * (result.enemy_dead_rate - result.self_dead_rate)
        + weight_light * result.save_light
    )
    return evaluation


def VirtualTurn(
    ally_team,
    enemy_team,
    candidate,
    enemy_speed_dice_list,
    num_of_try,
    common_random_data,
):
    total_damage_dealt = 0
    total_damage_received = 0
    total_confuse_dealt = 0
    total_confuse_received = 0
    enemy_confused_count = 0
    self_confused_count = 0
    enemy_dead_count = 0
    self_dead_count = 0
    total_save_light = 0

    for i in range(num_of_try):
        (
            v_ally_team,
            v_enemy_team,
            v_candidate,
            v_enemy_speed_dice_list,
        ) = copy.deepcopy(
            (ally_team, enemy_team, candidate, enemy_speed_dice_list)
        )

        _, _, result1, _ = ExecuteTurn(
            v_ally_team,
            v_enemy_team,
            v_candidate,
            v_enemy_speed_dice_list,
            common_random_data,
            i,
        )

        total_damage_dealt += result1.damage_dealt
        total_damage_received += result1.damage_received
        total_confuse_dealt += result1.confuse_dealt
        total_confuse_received += result1.confuse_received

        if result1.enemy_confused:
            enemy_confused_count += 1
        if result1.self_confused:
            self_confused_count += 1
        if result1.enemy_dead:
            enemy_dead_count += 1
        if result1.self_dead:
            self_dead_count += 1

        used_pages = [
            action["page"] for action in v_candidate if action["page"] is not None
        ]
        save_light = (
            sum(librarian.light for librarian in v_ally_team)
            - sum(page.dec_light for page in used_pages)
            + sum(page.inc_light for page in used_pages)
            + sum(page.inc_page for page in used_pages)
        )
        total_save_light += save_light

    average_result = AverageResult()
    average_result.ave_damage_dealt = total_damage_dealt / num_of_try
    average_result.ave_damage_received = total_damage_received / num_of_try
    average_result.ave_confuse_dealt = total_confuse_dealt / num_of_try
    average_result.ave_confuse_received = total_confuse_received / num_of_try
    average_result.enemy_confused_rate = enemy_confused_count / num_of_try
    average_result.self_confused_rate = self_confused_count / num_of_try
    average_result.enemy_dead_rate = enemy_dead_count / num_of_try
    average_result.self_dead_rate = self_dead_count / num_of_try
    average_result.save_light = total_save_light / num_of_try

    return average_result


def CanUseCandidate(ally_team, candidate):
    total_cost = {librarian: 0 for librarian in ally_team}

    for action in candidate:
        page = action["page"]
        if page is None:
            continue

        owner = FindLibrarianBySpeedDice(action["speed_dice"], ally_team)
        if owner is None:
            return False
        if page not in owner.page_list:
            return False

        total_cost[owner] += page.dec_light

    return all(
        total_cost[librarian] <= librarian.light for librarian in ally_team
    )


def IsValidCandidate(candidate):
    penalty = 0
    for action in candidate:
        libr_speed = action["speed_dice"]
        page = action["page"]
        enemy_speed = action["target"]

        if page is None:
            penalty += 1
            continue
        if enemy_speed is None:
            return False
        if not CanMatch(libr_speed, enemy_speed):
            penalty += 1
            return False

    if penalty > 5:
        return False
    return True


def EvaluateCandidate(
    ally_team,
    enemy_team,
    candidate,
    enemy_speed_dice_list,
    num_of_try,
    common_random_data,
):
    result = VirtualTurn(
        ally_team,
        enemy_team,
        candidate,
        enemy_speed_dice_list,
        num_of_try,
        common_random_data,
    )
    return CalculateEvaluation(result)


def EvaluatePartialCandidate(candidate, ally_team, enemy_team):
    candidate, ally_team, enemy_team = copy.deepcopy(
        (candidate, ally_team, enemy_team)
    )

    enemy_speed_dice_list = GetEnemySpeedDiceList(enemy_team)
    final_targets = ResolveFinalTargets(candidate, enemy_speed_dice_list)
    match_list = BuildResolvedMatchList(
        candidate, enemy_speed_dice_list, final_targets
    )
    turn_order = BuildResolvedTurnOrder(
        candidate, enemy_speed_dice_list, final_targets, match_list
    )

    result1 = BattleResult()
    result2 = BattleResult()
    all_team = ally_team + enemy_team
    assigned_speed_dice = {action["speed_dice"] for action in candidate}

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
                EstimateOnesidedAttack(
                    enemy_librarian, ally_librarian, remaining_attack, result2, result1
                )
                continue

            if enemy_librarian.confused_turn > 0:
                enemy_page.dice_list.clear()
                enemy_librarian.stock.clear()
                remaining_attack = SeparateRemainingDice(ally_librarian, ally_page)
                EstimateOnesidedAttack(
                    ally_librarian, enemy_librarian, remaining_attack, result1, result2
                )
                continue

            _, _, match_result1, match_result2 = EstimatePageMatch(
                ally_librarian, ally_page, enemy_librarian, enemy_page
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
            EstimateOnesidedAttack(
                ally_librarian, enemy_librarian, remaining_attack, result1, result2
            )

        elif action["type"] == "enemy_onesided":
            info = action["info"]
            page = info["page"]
            enemy_librarian = FindLibrarianBySpeedDice(info["speed_dice"], enemy_team)
            ally_librarian = FindLibrarianBySpeedDice(info["target"], ally_team)
            if ally_librarian is None or enemy_librarian is None:
                raise ValueError("敵の一方攻撃の参加者を特定できません")

            if info["target"] not in assigned_speed_dice:
                continue
            if enemy_librarian.dead or enemy_librarian.confused_turn > 0:
                page.dice_list.clear()
                enemy_librarian.stock.clear()
                continue
            if ally_librarian.dead:
                page.dice_list.clear()
                continue

            remaining_attack = SeparateRemainingDice(enemy_librarian, page)
            EstimateOnesidedAttack(
                enemy_librarian, ally_librarian, remaining_attack, result2, result1
            )

    used_pages = [
        action["page"] for action in candidate if action["page"] is not None
    ]
    save_light = (
        sum(librarian.light for librarian in ally_team)
        - sum(page.dec_light for page in used_pages)
        + sum(page.inc_light for page in used_pages)
        + sum(page.inc_page for page in used_pages)
    )

    evaluate = (
        result1.damage_dealt
        - result1.damage_received
        + result1.confuse_dealt
        - result1.confuse_received
        + 3.0 * save_light
    )
    return evaluate
