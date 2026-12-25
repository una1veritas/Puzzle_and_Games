# -*- coding: utf-8 -*-
"""行動探索アルゴリズム（全探索・ビームサーチ・ランダム探索）"""

import random
from itertools import product
from battle_engine import GetEnemySpeedDiceList, ResolveFinalTargets
from evaluator import (
    CanUseCandidate,
    IsValidCandidate,
    EvaluateCandidate,
    EvaluatePartialCandidate,
)
from io_utils import PrintCandidate


def GeneCandidate(ally_team, enemy_speed_dice_list):
    candidate = []
    libr_speed_dice_list = []
    page_options_list = []

    for librarian in ally_team:
        for speed_dice in librarian.speed_dice_list:
            libr_speed_dice_list.append(speed_dice)
            page_options_list.append([None] + librarian.page_list)

    for pages in product(*page_options_list):
        assigned_pages = [page for page in pages if page is not None]
        if len(set(map(id, assigned_pages))) != len(assigned_pages):
            continue

        target_options = []
        for page in pages:
            if page is None:
                target_options.append([None])
            else:
                target_options.append(enemy_speed_dice_list)

        for targets in product(*target_options):
            actions = []
            for speed_dice, page, target in zip(
                libr_speed_dice_list, pages, targets
            ):
                actions.append(
                    {"speed_dice": speed_dice, "page": page, "target": target}
                )
            candidate.append(actions)

    return candidate


def FilterValidCandidates(ally_team, enemy_speed_dice_list):
    candidates = GeneCandidate(ally_team, enemy_speed_dice_list)
    return [c for c in candidates if IsValidCandidate(c)]


def GeneSpeedDiceOptions(librarian, speed_dice, enemy_speed_dice_list, used_pages):
    options = [{"speed_dice": speed_dice, "page": None, "target": None}]
    used_page_ids = {id(page) for page in used_pages}

    for page in librarian.page_list:
        if id(page) in used_page_ids:
            continue
        for target in enemy_speed_dice_list:
            options.append(
                {"speed_dice": speed_dice, "page": page, "target": target}
            )

    return options


def BeamSearch(
    ally_team,
    enemy_team,
    beam_width,
    num_of_try,
    common_random_data,
    evaluation_method="Full",
):
    enemy_speed_dice_list = GetEnemySpeedDiceList(enemy_team)
    ally_speed_dice_list = []

    for librarian in ally_team:
        for speed_dice in librarian.speed_dice_list:
            ally_speed_dice_list.append((librarian, speed_dice))

    beam = [[]]

    for librarian, speed_dice in ally_speed_dice_list:
        new_beam = []
        for candidate in beam:
            used_pages = [
                action["page"] for action in candidate if action["page"] is not None
            ]
            options = GeneSpeedDiceOptions(
                librarian, speed_dice, enemy_speed_dice_list, used_pages
            )
            for option in options:
                new_candidate = candidate + [option]
                if not CanUseCandidate(ally_team, new_candidate):
                    continue
                evaluation = EvaluatePartialCandidate(
                    new_candidate, ally_team, enemy_team
                )
                new_beam.append((new_candidate, evaluation))

        new_beam.sort(key=lambda x: x[1], reverse=True)
        beam = [candidate for candidate, _ in new_beam[:beam_width]]

        print(
            "処理した速度ダイス:", speed_dice.speed, "残った候補数:", len(beam)
        )

        if len(beam) == 0:
            return []

    results = []
    for candidate in beam:
        if evaluation_method == "Full":
            evaluation = EvaluateCandidate(
                ally_team,
                enemy_team,
                candidate,
                enemy_speed_dice_list,
                num_of_try,
                common_random_data,
            )
        elif evaluation_method == "Partial":
            evaluation = EvaluatePartialCandidate(
                candidate, ally_team, enemy_team
            )
        else:
            raise ValueError(f"不正な評価方法です：{evaluation_method}")

        results.append((candidate, evaluation))

    results.sort(key=lambda x: x[1], reverse=True)
    return results


def GeneRandomCandidate(ally_team, enemy_speed_dice_list):
    candidate = []
    used_pages = {librarian: [] for librarian in ally_team}
    remaining_light = {librarian: librarian.light for librarian in ally_team}

    for librarian in ally_team:
        for speed_dice in librarian.speed_dice_list:
            available_pages = [
                page
                for page in librarian.page_list
                if page not in used_pages[librarian]
                and page.dec_light <= remaining_light[librarian]
            ]
            page_options = [None] + available_pages
            selected_page = random.choice(page_options)

            if selected_page is None:
                selected_target = None
            else:
                selected_target = random.choice(enemy_speed_dice_list)
                used_pages[librarian].append(selected_page)
                remaining_light[librarian] -= selected_page.dec_light

            candidate.append(
                {
                    "speed_dice": speed_dice,
                    "page": selected_page,
                    "target": selected_target,
                }
            )

    return candidate


def RandomSearch(
    ally_team,
    enemy_team,
    random_count,
    num_of_try,
    common_random_data=None,
    evaluation_method="Partial",
):
    enemy_speed_dice_list = GetEnemySpeedDiceList(enemy_team)
    candidates = [
        GeneRandomCandidate(ally_team, enemy_speed_dice_list)
        for _ in range(random_count)
    ]

    results = []
    for candidate in candidates:
        if evaluation_method == "Full":
            evaluation = EvaluateCandidate(
                ally_team,
                enemy_team,
                candidate,
                enemy_speed_dice_list,
                num_of_try,
                common_random_data,
            )
        elif evaluation_method == "Partial":
            evaluation = EvaluatePartialCandidate(
                candidate, ally_team, enemy_team
            )
        else:
            raise ValueError(f"不正な評価方法です：{evaluation_method}")
        results.append((candidate, evaluation))

    results.sort(key=lambda x: x[1], reverse=True)
    return results


def GetPartialFinalTargets(candidate, enemy_team):
    enemy_speed_dice_list = GetEnemySpeedDiceList(enemy_team)
    return ResolveFinalTargets(candidate, enemy_speed_dice_list)


def EvaluateAllCandidates(
    ally_team,
    enemy_team,
    enemy_speed_dice_list,
    num_of_try,
    common_random_data,
    evaluation_method="Full",
):
    candidates = GeneCandidate(ally_team, enemy_speed_dice_list)
    results = []

    for candidate in candidates:
        if not CanUseCandidate(ally_team, candidate):
            continue

        if evaluation_method == "Partial":
            evaluation = EvaluatePartialCandidate(
                candidate, ally_team, enemy_team
            )
        elif evaluation_method == "Full":
            evaluation = EvaluateCandidate(
                ally_team,
                enemy_team,
                candidate,
                enemy_speed_dice_list,
                num_of_try,
                common_random_data,
            )
        else:
            raise ValueError(f"不正な評価方法です:{evaluation_method}")

        results.append((candidate, evaluation))

    results.sort(key=lambda x: x[1], reverse=True)
    return results


def SelectBestCandidateAll(
    ally_team,
    enemy_team,
    enemy_speed_dice_list,
    num_of_try,
    beam_width,
    common_random_data,
):
    results = EvaluateAllCandidates(
        ally_team,
        enemy_team,
        enemy_speed_dice_list,
        num_of_try,
        common_random_data,
    )
    if len(results) == 0:
        return None, float("-inf")

    best_candidate, best_evaluation = results[0]
    PrintCandidate(best_candidate, ally_team, enemy_team)
    print(f"評価値：{best_evaluation}")
    print("候補数：", len(results))
    return best_candidate, best_evaluation


def SelectBestCandidateBeam(
    ally_team,
    enemy_team,
    enemy_speed_dice_list,
    num_of_try,
    beam_width,
    common_random_data=None,
):
    results = BeamSearch(
        ally_team, enemy_team, beam_width, num_of_try, common_random_data
    )
    if len(results) == 0:
        return None, float("-inf")

    best_candidate, best_evaluation = results[0]
    PrintCandidate(best_candidate, ally_team, enemy_team)
    print(f"評価値：{best_evaluation}")
    print("候補数：", len(results))
    return best_candidate, best_evaluation


def SelectCandidate(
    ally_team,
    enemy_team,
    enemy_speed_dice_list,
    num_of_try,
    common_random_data,
):
    random_candidate = GeneRandomCandidate(ally_team, enemy_speed_dice_list)
    if CanUseCandidate(ally_team, random_candidate):
        evaluation = EvaluatePartialCandidate(
            random_candidate, ally_team, enemy_team
        )
        print("\n【ランダム法】")
        PrintCandidate(random_candidate, ally_team, enemy_team)
        print("評価値：", evaluation)
        return random_candidate, evaluation
    else:
        print("この候補は使用できません")
        return None, None
