# -*- coding: utf-8 -*-
"""実験ランナー・エントリーポイント"""

import copy
import time
from battle_engine import GetEnemySpeedDiceList, GenerateCommonRandomData
from evaluator import CanUseCandidate, EvaluateCandidate
from search import (
    SelectBestCandidateBeam,
    EvaluateAllCandidates,
    BeamSearch,
    GeneRandomCandidate,
)
from io_utils import (
    GenerateTestData,
    PreparePresetTestData,
    PrintBattleInfo,
    BattleToDict,
    CandidateToDict,
    InputHumanCandidate,
    SaveExperimentResults,
)


def RunSingleTest(ally_count, enemy_count, num_of_try, beam_width):
    ally_team, enemy_team = GenerateTestData(
        ally_count=ally_count, enemy_count=enemy_count
    )
    enemy_speed_dice_list = GetEnemySpeedDiceList(enemy_team)

    start_time = time.perf_counter()
    best_candidate, best_evaluation = SelectBestCandidateBeam(
        ally_team, enemy_team, enemy_speed_dice_list, num_of_try, beam_width
    )
    elapsed_time = time.perf_counter() - start_time

    print(f"\n評価値：{best_evaluation}")
    print(f"処理時間：{elapsed_time:.4f}秒")
    return ally_team, enemy_team, best_candidate, best_evaluation, elapsed_time


def RunPresetSingleTest(
    preset_ally_team, preset_enemy_team, num_of_try, beam_width
):
    ally_team, enemy_team = PreparePresetTestData(
        preset_ally_team, preset_enemy_team
    )
    enemy_speed_dice_list = GetEnemySpeedDiceList(enemy_team)

    start_time = time.perf_counter()
    best_candidate, best_evaluation = SelectBestCandidateBeam(
        ally_team, enemy_team, enemy_speed_dice_list, num_of_try, beam_width
    )
    elapsed_time = time.perf_counter() - start_time

    print(f"\n評価値：{best_evaluation}")
    print(f"処理時間：{elapsed_time:.4f}秒")
    return ally_team, enemy_team, best_candidate, best_evaluation, elapsed_time


def RunMultipleTests(
    test_count,
    ally_count,
    enemy_count,
    num_of_try,
    beam_width,
    test_mode="random",
    preset_ally_team=None,
    preset_enemy_team=None,
):
    results = []
    if test_mode == "preset":
        if preset_ally_team is None or preset_enemy_team is None:
            raise ValueError("事前設定した味方・敵チームを指定してください")
    elif test_mode != "random":
        raise ValueError("test_modeはrandomまたはpresetを指定してください")

    for i in range(test_count):
        print(f"\n========== テスト {i + 1}/{test_count} ==========")
        if test_mode == "random":
            _, _, best_candidate, evaluation, elapsed_time = RunSingleTest(
                ally_count, enemy_count, num_of_try, beam_width
            )
        else:
            _, _, best_candidate, evaluation, elapsed_time = RunPresetSingleTest(
                preset_ally_team, preset_enemy_team, num_of_try, beam_width
            )
        results.append(
            {
                "test_no": i + 1,
                "evaluation": evaluation,
                "elapsed_time": elapsed_time,
                "best_candidate": best_candidate,
            }
        )

    evaluations = [r["evaluation"] for r in results]
    times = [r["elapsed_time"] for r in results]
    print("\n========== テスト結果の集計 ==========")
    print(f"テスト回数：{test_count}")
    print(f"平均評価値：{sum(evaluations) / len(evaluations):.2f}")
    print(f"最高評価値：{max(evaluations):.2f}")
    print(f"最低評価値：{min(evaluations):.2f}")
    print(f"平均処理時間：{sum(times) / len(times):.4f}秒")
    print(f"合計処理時間：{sum(times):.4f}秒")
    return results


def RunOneAlgorithm(
    algorithm_name,
    ally_team,
    enemy_team,
    num_of_try,
    beam_width,
    common_random_data,
    evaluation_method="Partial",
    result_label=None,
):
    ally_team, enemy_team = copy.deepcopy((ally_team, enemy_team))
    enemy_speed_dice_list = GetEnemySpeedDiceList(enemy_team)

    candidate = None
    evaluation = None
    worst_candidate = None
    worst_evaluation = None
    candidate_count = 0

    if algorithm_name == "人間":
        candidate = InputHumanCandidate(ally_team, enemy_team)
        start_time = time.perf_counter()
        evaluation = EvaluateCandidate(
            ally_team,
            enemy_team,
            candidate,
            enemy_speed_dice_list,
            num_of_try,
            common_random_data,
        )
        elapsed_time = time.perf_counter() - start_time
        candidate_count = 1
    else:
        start_time = time.perf_counter()
        if algorithm_name == "全探索":
            results = EvaluateAllCandidates(
                ally_team,
                enemy_team,
                enemy_speed_dice_list,
                num_of_try,
                common_random_data,
                evaluation_method=evaluation_method,
            )
            candidate_count = len(results)
            if results:
                candidate, evaluation = results[0]
                worst_candidate, worst_evaluation = results[-1]
        elif algorithm_name == "ビームサーチ":
            results = BeamSearch(
                ally_team,
                enemy_team,
                beam_width,
                num_of_try,
                common_random_data,
                evaluation_method=evaluation_method,
            )
            candidate_count = len(results)
            if results:
                candidate, evaluation = results[0]
        elif algorithm_name == "ランダム法":
            candidate = GeneRandomCandidate(ally_team, enemy_speed_dice_list)
            if CanUseCandidate(ally_team, candidate):
                evaluation = EvaluateCandidate(
                    ally_team,
                    enemy_team,
                    candidate,
                    enemy_speed_dice_list,
                    num_of_try,
                    common_random_data,
                )
                candidate_count = 1
            else:
                candidate = None
                evaluation = None
        else:
            raise ValueError(f"未対応のアルゴリズム: {algorithm_name}")

        elapsed_time = time.perf_counter() - start_time

        if evaluation_method == "Partial" and candidate is not None:
            evaluation = EvaluateCandidate(
                ally_team,
                enemy_team,
                candidate,
                enemy_speed_dice_list,
                num_of_try,
                common_random_data,
            )
        if evaluation_method == "Partial" and worst_candidate is not None:
            worst_evaluation = EvaluateCandidate(
                ally_team,
                enemy_team,
                worst_candidate,
                enemy_speed_dice_list,
                num_of_try,
                common_random_data,
            )

    return {
        "algorithm": (
            result_label if result_label is not None else algorithm_name
        ),
        "candidate": CandidateToDict(candidate, ally_team, enemy_team),
        "worst_candidate": CandidateToDict(worst_candidate, ally_team, enemy_team),
        "worst_evaluation": worst_evaluation,
        "evaluation": evaluation,
        "elapsed_time": elapsed_time,
        "candidate_count": candidate_count,
    }


def RunComparisonTest(
    test_no,
    ally_team,
    enemy_team,
    num_of_try,
    beam_width,
    common_random_data,
):
    print(f"\n========== テスト {test_no} ==========")
    battle_data = BattleToDict(ally_team, enemy_team)
    PrintBattleInfo(ally_team, enemy_team)

    algorithm_list = [
        ("人間", "人間", "Partial"),
        ("全探索", "全探索", "Partial"),
        ("ビームサーチ", "ビームサーチ", "Partial"),
        ("ランダム法", "ランダム法", "Partial"),
    ]
    algorithm_results = []

    for result_label, algorithm_name, evaluation_method in algorithm_list:
        print(f"\n【{result_label}】")
        result = RunOneAlgorithm(
            algorithm_name,
            ally_team,
            enemy_team,
            num_of_try,
            beam_width,
            common_random_data,
            evaluation_method=evaluation_method,
            result_label=result_label,
        )
        if algorithm_name == "全探索":
            best_result = result.copy()
            best_result["algorithm"] = "全探索 最善手"
            algorithm_results.append(best_result)

            worst_result = result.copy()
            worst_result["algorithm"] = "全探索 最悪手"
            worst_result["candidate"] = result["worst_candidate"]
            worst_result["evaluation"] = result["worst_evaluation"]
            algorithm_results.append(worst_result)
        else:
            algorithm_results.append(result)

        print("評価値:", result["evaluation"])
        print("処理時間:", result["elapsed_time"])
        print("候補数:", result["candidate_count"])

    return {
        "test_no": test_no,
        "battle": battle_data,
        "results": algorithm_results,
    }


def RunMultipleComparisonTests(
    test_count,
    ally_count,
    enemy_count,
    num_of_try,
    beam_width,
    test_mode="random",
    preset_ally_team=None,
    preset_enemy_team=None,
):
    results = []
    if test_count < 1:
        raise ValueError("テスト回数は1以上にしてください")
    if test_mode == "preset":
        if preset_ally_team is None or preset_enemy_team is None:
            raise ValueError("味方・敵チームを指定してください")
    elif test_mode != "random":
        raise ValueError("test_modeはrandomまたはpresetを指定してください")

    for i in range(test_count):
        print(f"\n########## {i + 1}/{test_count} ##########")
        if test_mode == "random":
            ally_team, enemy_team = GenerateTestData(ally_count, enemy_count)
        else:
            ally_team, enemy_team = PreparePresetTestData(
                preset_ally_team, preset_enemy_team
            )

        common_random_data = GenerateCommonRandomData(
            ally_team, enemy_team, num_of_try
        )
        result = RunComparisonTest(
            i + 1, ally_team, enemy_team, num_of_try, beam_width, common_random_data
        )
        results.append(result)

    print("\n========== 全体集計 ==========")
    algorithm_names = [
        "人間",
        "全探索 最善手",
        "全探索 最悪手",
        "ビームサーチ",
        "ランダム法",
    ]
    for name in algorithm_names:
        evaluations = [
            r["evaluation"]
            for test in results
            for r in test["results"]
            if r["algorithm"] == name and r["evaluation"] is not None
        ]
        times = [
            r["elapsed_time"]
            for test in results
            for r in test["results"]
            if r["algorithm"] == name
        ]
        if not evaluations:
            continue
        print(f"\n【{name}】")
        print(f"平均評価値: {sum(evaluations) / len(evaluations):.2f}")
        print(f"最高評価値: {max(evaluations):.2f}")
        print(f"最低評価値: {min(evaluations):.2f}")
        print(f"平均処理時間: {sum(times) / len(times):.4f}秒")

    return results


if __name__ == "__main__":
    experiment_results = RunMultipleComparisonTests(
        test_count=1,
        ally_count=2,
        enemy_count=2,
        num_of_try=50,
        beam_width=50,
        test_mode="random",
    )
    SaveExperimentResults(experiment_results, filename_prefix="test_4vs4_sp1")
