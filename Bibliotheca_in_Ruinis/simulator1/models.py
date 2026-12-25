# -*- coding: utf-8 -*-
"""データクラスおよび基本ユーティリティ"""

import random


def GetExpectedDiceValue(dice):
    return (dice.start + dice.end) / 2


class Dice:
    ATTRIBUTES = ("slash", "thrust", "blow", "guard", "avoid")
    OFFENSIVE_ATTRIBUTES = ("slash", "thrust", "blow")
    DEFENSIVE_ATTRIBUTES = ("guard", "avoid")

    def __init__(self, start, end, attribute):
        self.start = start
        self.end = end

        if attribute not in self.ATTRIBUTES:
            raise ValueError(
                f"Invalid attribute '{attribute}'. Must be one of {self.ATTRIBUTES}"
            )

        self.attribute = attribute
        self.current_value = None
        self.roll()

    def is_offensive(self):
        return self.attribute in self.OFFENSIVE_ATTRIBUTES

    def is_defensive(self):
        return self.attribute in self.DEFENSIVE_ATTRIBUTES

    def attr(self):
        return self.attribute

    def roll(self, common_value=None):
        if common_value is None:
            self.current_value = random.randint(self.start, self.end)
        else:
            self.current_value = (
                int(common_value * (self.end - self.start + 1)) + self.start
            )
        return self.current_value

    def showing(self):
        return self.current_value

    def __str__(self):
        return (
            f"Dice(Attribute: {self.attribute}, "
            f"Range: [{self.start}-{self.end}], Showing: {self.current_value})"
        )


class BattlePage:
    def __init__(self, name, dice_list, dec_light, inc_light, inc_page):
        self.name = name
        self.dice_list = dice_list
        self.dec_light = dec_light
        self.inc_light = inc_light
        self.inc_page = inc_page

    def num_of_dice(self):
        return len(self.dice_list)


class Librarian:
    def __init__(
        self,
        no,
        page_list,
        speed_dice_list,
        light,
        maxlight,
        hp,
        maxhp,
        cp,
        maxcp,
        resi_slash,
        resi_con_slash,
        resi_thrust,
        resi_con_thrust,
        resi_blow,
        resi_con_blow,
    ):
        self.no = no
        self.page_list = page_list
        self.speed_dice_list = speed_dice_list
        self.light = light
        self.minlight = 0
        self.maxlight = maxlight
        self.hp = hp
        self.minhp = 0
        self.maxhp = maxhp
        self.cp = cp
        self.mincp = 0
        self.maxcp = maxcp
        self.resi_slash = resi_slash
        self.resi_con_slash = resi_con_slash
        self.resi_thrust = resi_thrust
        self.resi_con_thrust = resi_con_thrust
        self.resi_blow = resi_blow
        self.resi_con_blow = resi_con_blow
        self.stock = []
        self.confused_turn = 0
        self.dead = False


class SpeedDice:
    def __init__(self, no, start, end):
        self.no = no
        self.start = start
        self.end = end

        self.speed = None
        self.roll()

        self.page = None
        self.ini_target = None
        self.target = None

    def roll(self):
        self.speed = random.randint(self.start, self.end)
        return self.speed


class BattleResult:
    def __init__(self):
        self.damage_dealt = 0
        self.damage_received = 0
        self.confuse_dealt = 0
        self.confuse_received = 0
        self.enemy_confused = False
        self.self_confused = False
        self.enemy_dead = False
        self.self_dead = False


class AverageResult:
    def __init__(self):
        self.ave_damage_dealt = 0
        self.ave_damage_received = 0
        self.ave_confuse_dealt = 0
        self.ave_confuse_received = 0
        self.enemy_confused_rate = 0
        self.self_confused_rate = 0
        self.enemy_dead_rate = 0
        self.self_dead_rate = 0
        self.save_light = 0
