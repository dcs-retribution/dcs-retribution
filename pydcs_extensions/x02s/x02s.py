from typing import Set

from dcs import task
from dcs.planes import PlaneType
from dcs.weapons_data import Weapons

from game.modsupport import planemod
from pydcs_extensions.weapon_injector import inject_weapons


class WeaponsX02S:
    AT_730_with_3_x_AASM_250_SBU_38 = {
        "clsid": "{X02S_STRIKE_WYVERN_AT730_SBU38_3}",
        "name": "AT-730 with 3 x AASM 250 SBU-38",
        "weight": 1170,
    }
    AT_730_with_3_x_AASM_250_SBU_54 = {
        "clsid": "{X02S_STRIKE_WYVERN_AT730_SBU54_3}",
        "name": "AT-730 with 3 x AASM 250 SBU-54",
        "weight": 1170,
    }
    AT_730_with_3_x_AASM_250_SBU_64 = {
        "clsid": "{X02S_STRIKE_WYVERN_AT730_SBU64_3}",
        "name": "AT-730 with 3 x AASM 250 SBU-64",
        "weight": 1170,
    }
    A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SBU38_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AASM 250 SBU-38",
        "weight": 385,
    }
    A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SBU38_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AASM 250 SBU-38",
        "weight": 385,
    }
    A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SBU54_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AASM 250 SBU-54",
        "weight": 385,
    }
    A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SBU54_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AASM 250 SBU-54",
        "weight": 385,
    }
    A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SBU64_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AASM 250 SBU-64",
        "weight": 385,
    }
    A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SBU64_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AASM 250 SBU-64",
        "weight": 385,
    }
    A_G_pylon__MAU_12C_A____1_x_AGM_154A = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_AGM154A_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AGM-154A",
        "weight": 530,
    }
    A_G_pylon__MAU_12C_A____1_x_AGM_154A_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_AGM154A_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AGM-154A",
        "weight": 530,
    }
    A_G_pylon__MAU_12C_A____1_x_AGM_154B = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_AGM154B_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AGM-154B",
        "weight": 530,
    }
    A_G_pylon__MAU_12C_A____1_x_AGM_154B_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_AGM154B_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AGM-154B",
        "weight": 530,
    }
    A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_AGM84H_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AGM-84H SLAM-ER",
        "weight": 720,
    }
    A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_AGM84H_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x AGM-84H SLAM-ER",
        "weight": 720,
    }
    A_G_pylon__MAU_12C_A____1_x_GBU_38 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_GBU38_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x GBU-38",
        "weight": 286,
    }
    A_G_pylon__MAU_12C_A____1_x_GBU_38_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_GBU38_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x GBU-38",
        "weight": 286,
    }
    A_G_pylon__MAU_12C_A____1_x_GBU_54 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_GBU54_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x GBU-54",
        "weight": 298,
    }
    A_G_pylon__MAU_12C_A____1_x_GBU_54_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_GBU54_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x GBU-54",
        "weight": 298,
    }
    A_G_pylon__MAU_12C_A____1_x_GB_6 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_GB6_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x GB-6",
        "weight": 665,
    }
    A_G_pylon__MAU_12C_A____1_x_GB_6_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_GB6_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x GB-6",
        "weight": 665,
    }
    A_G_pylon__MAU_12C_A____1_x_GB_6_SFW = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_GB6SFW_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x GB-6-SFW",
        "weight": 665,
    }
    A_G_pylon__MAU_12C_A____1_x_GB_6_SFW_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_GB6SFW_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x GB-6-SFW",
        "weight": 665,
    }
    A_G_pylon__MAU_12C_A____1_x_LS_6_100 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LS6100_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x LS-6-100",
        "weight": 133,
    }
    A_G_pylon__MAU_12C_A____1_x_LS_6_100_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LS6100_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x LS-6-100",
        "weight": 133,
    }
    A_G_pylon__MAU_12C_A____1_x_Mk_82 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_MK82_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x Mk-82",
        "weight": 273,
    }
    A_G_pylon__MAU_12C_A____1_x_Mk_82_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_MK82_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x Mk-82",
        "weight": 273,
    }
    A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SPEARL_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x SPEAR 3 L",
        "weight": 145,
    }
    A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SPEARL_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x SPEAR 3 L",
        "weight": 145,
    }
    A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SPEARR_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x SPEAR 3 R",
        "weight": 145,
    }
    A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SPEARR_1}",
        "name": "A/G pylon (MAU-12C/A) - 1 x SPEAR 3 R",
        "weight": 145,
    }
    A_G_pylon__MAU_12C_A____2_x_AGM_154A = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_AGM154A_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x AGM-154A",
        "weight": 1102.5,
    }
    A_G_pylon__MAU_12C_A____2_x_AGM_154A_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_AGM154A_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x AGM-154A",
        "weight": 1102.5,
    }
    A_G_pylon__MAU_12C_A____2_x_AGM_154B = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_AGM154B_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x AGM-154B",
        "weight": 1102.5,
    }
    A_G_pylon__MAU_12C_A____2_x_AGM_154B_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_AGM154B_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x AGM-154B",
        "weight": 1102.5,
    }
    A_G_pylon__MAU_12C_A____2_x_GBU_38 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_GBU38_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x GBU-38",
        "weight": 614.5,
    }
    A_G_pylon__MAU_12C_A____2_x_GBU_38_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_GBU38_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x GBU-38",
        "weight": 614.5,
    }
    A_G_pylon__MAU_12C_A____2_x_GBU_54 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_GBU54_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x GBU-54",
        "weight": 638.5,
    }
    A_G_pylon__MAU_12C_A____2_x_GBU_54_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_GBU54_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x GBU-54",
        "weight": 638.5,
    }
    A_G_pylon__MAU_12C_A____2_x_LS_6_100__left_wing_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LS6100_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x LS-6-100 (left wing)",
        "weight": 266,
    }
    A_G_pylon__MAU_12C_A____2_x_LS_6_100__left_wing__ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LS6100_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x LS-6-100 (left wing)",
        "weight": 266,
    }
    A_G_pylon__MAU_12C_A____2_x_LS_6_100__right_wing_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LS6100R_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x LS-6-100 (right wing)",
        "weight": 266,
    }
    A_G_pylon__MAU_12C_A____2_x_LS_6_100__right_wing__ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LS6100R_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x LS-6-100 (right wing)",
        "weight": 266,
    }
    A_G_pylon__MAU_12C_A____2_x_Mk_82 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_MK82_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x Mk-82",
        "weight": 592,
    }
    A_G_pylon__MAU_12C_A____2_x_Mk_82_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_MK82_2}",
        "name": "A/G pylon (MAU-12C/A) - 2 x Mk-82",
        "weight": 592,
    }
    A_G_pylon__MAU_12C_A____3_x_GBU_38 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_GBU38_3}",
        "name": "A/G pylon (MAU-12C/A) - 3 x GBU-38",
        "weight": 815.6,
    }
    A_G_pylon__MAU_12C_A____3_x_GBU_38_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_GBU38_3}",
        "name": "A/G pylon (MAU-12C/A) - 3 x GBU-38",
        "weight": 815.6,
    }
    A_G_pylon__MAU_12C_A____3_x_GBU_54 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_GBU54_3}",
        "name": "A/G pylon (MAU-12C/A) - 3 x GBU-54",
        "weight": 861.6,
    }
    A_G_pylon__MAU_12C_A____3_x_GBU_54_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_GBU54_3}",
        "name": "A/G pylon (MAU-12C/A) - 3 x GBU-54",
        "weight": 861.6,
    }
    A_G_pylon__MAU_12C_A____3_x_Mk_82 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_MK82_3}",
        "name": "A/G pylon (MAU-12C/A) - 3 x Mk-82",
        "weight": 776.6,
    }
    A_G_pylon__MAU_12C_A____3_x_Mk_82_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_MK82_3}",
        "name": "A/G pylon (MAU-12C/A) - 3 x Mk-82",
        "weight": 776.6,
    }
    A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SBU38_3}",
        "name": "A/G pylon (MAU-12C/A) - AT-730 - 3 x AASM 250 SBU-38",
        "weight": 1215,
    }
    A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SBU38_3}",
        "name": "A/G pylon (MAU-12C/A) - AT-730 - 3 x AASM 250 SBU-38",
        "weight": 1215,
    }
    A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SBU54_3}",
        "name": "A/G pylon (MAU-12C/A) - AT-730 - 3 x AASM 250 SBU-54",
        "weight": 1215,
    }
    A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SBU54_3}",
        "name": "A/G pylon (MAU-12C/A) - AT-730 - 3 x AASM 250 SBU-54",
        "weight": 1215,
    }
    A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64 = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SBU64_3}",
        "name": "A/G pylon (MAU-12C/A) - AT-730 - 3 x AASM 250 SBU-64",
        "weight": 1215,
    }
    A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SBU64_3}",
        "name": "A/G pylon (MAU-12C/A) - AT-730 - 3 x AASM 250 SBU-64",
        "weight": 1215,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65A = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU117_AGM65A}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65A",
        "weight": 314,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65A_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU117_AGM65A}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65A",
        "weight": 314,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65B = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU117_AGM65B}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65B",
        "weight": 314,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65B_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU117_AGM65B}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65B",
        "weight": 314,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65D = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU117_AGM65D}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65D",
        "weight": 322,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65D_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU117_AGM65D}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65D",
        "weight": 322,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65F = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU117_AGM65F}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65F",
        "weight": 410,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65F_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU117_AGM65F}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65F",
        "weight": 410,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65G = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU117_AGM65G}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65G",
        "weight": 405,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65G_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU117_AGM65G}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65G",
        "weight": 405,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65H = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU117_AGM65H}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65H",
        "weight": 312,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65H_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU117_AGM65H}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65H",
        "weight": 312,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65K = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU117_AGM65K}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65K",
        "weight": 464,
    }
    A_G_pylon__MAU_12C_A____LAU_117___AGM_65K_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU117_AGM65K}",
        "name": "A/G pylon (MAU-12C/A) - LAU-117 - AGM-65K",
        "weight": 464,
    }
    A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_AGM88C}",
        "name": "A/G pylon (MAU-12C/A) - LAU-118A - AGM-88C",
        "weight": 460,
    }
    A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_AGM88C}",
        "name": "A/G pylon (MAU-12C/A) - LAU-118A - AGM-88C",
        "weight": 460,
    }
    A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU88_AGM65D_3}",
        "name": "A/G pylon (MAU-12C/A) - LAU-88 - 3 x AGM-65D",
        "weight": 910,
    }
    A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU88_AGM65D_3}",
        "name": "A/G pylon (MAU-12C/A) - LAU-88 - 3 x AGM-65D",
        "weight": 910,
    }
    A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_LAU88_AGM65H_3}",
        "name": "A/G pylon (MAU-12C/A) - LAU-88 - 3 x AGM-65H",
        "weight": 880,
    }
    A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_LAU88_AGM65H_3}",
        "name": "A/G pylon (MAU-12C/A) - LAU-88 - 3 x AGM-65H",
        "weight": 880,
    }
    A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SPEARL_4}",
        "name": "A/G pylon (MAU-12C/A) - Quad rack - 4 x SPEAR 3 L",
        "weight": 520,
    }
    A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SPEARL_4}",
        "name": "A/G pylon (MAU-12C/A) - Quad rack - 4 x SPEAR 3 L",
        "weight": 520,
    }
    A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SPEARR_4}",
        "name": "A/G pylon (MAU-12C/A) - Quad rack - 4 x SPEAR 3 R",
        "weight": 520,
    }
    A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SPEARR_4}",
        "name": "A/G pylon (MAU-12C/A) - Quad rack - 4 x SPEAR 3 R",
        "weight": 520,
    }
    A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SPEARL_3}",
        "name": "A/G pylon (MAU-12C/A) - Triple rack - 3 x SPEAR 3 L",
        "weight": 405,
    }
    A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SPEARL_3}",
        "name": "A/G pylon (MAU-12C/A) - Triple rack - 3 x SPEAR 3 L",
        "weight": 405,
    }
    A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_SPEARR_3}",
        "name": "A/G pylon (MAU-12C/A) - Triple rack - 3 x SPEAR 3 R",
        "weight": 405,
    }
    A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_SPEARR_3}",
        "name": "A/G pylon (MAU-12C/A) - Triple rack - 3 x SPEAR 3 R",
        "weight": 405,
    }
    A_G_pylon___LAU_115___2_x_AIM_120C = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_TWIN_AIM120C}",
        "name": "A/G pylon - LAU-115 - 2 x AIM-120C",
        "weight": 511.96,
    }
    A_G_pylon___LAU_115___2_x_AIM_120C_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_TWIN_AIM120C}",
        "name": "A/G pylon - LAU-115 - 2 x AIM-120C",
        "weight": 511.96,
    }
    A_G_pylon___LAU_115___2_x_AIM_9M = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_TWIN_AIM9M}",
        "name": "A/G pylon - LAU-115 - 2 x AIM-9M",
        "weight": 360.46,
    }
    A_G_pylon___LAU_115___2_x_AIM_9M_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_TWIN_AIM9M}",
        "name": "A/G pylon - LAU-115 - 2 x AIM-9M",
        "weight": 360.46,
    }
    A_G_pylon___LAU_115___2_x_AIM_9X = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_TWIN_AIM9X}",
        "name": "A/G pylon - LAU-115 - 2 x AIM-9X",
        "weight": 357.92,
    }
    A_G_pylon___LAU_115___2_x_AIM_9X_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_TWIN_AIM9X}",
        "name": "A/G pylon - LAU-115 - 2 x AIM-9X",
        "weight": 357.92,
    }
    A_G_pylon___LAU_115___2_x_DARKFIRE = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_TWIN_DARKFIRE}",
        "name": "A/G pylon - LAU-115 - 2 x DARKFIRE",
        "weight": 571,
    }
    A_G_pylon___LAU_115___2_x_DARKFIRE_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_TWIN_DARKFIRE}",
        "name": "A/G pylon - LAU-115 - 2 x DARKFIRE",
        "weight": 571,
    }
    A_G_pylon___LAU_127_empty = {
        "clsid": "{X02S_STRIKE_WYVERN_WING1_EMPTY}",
        "name": "A/G pylon - LAU-127 empty",
        "weight": 90,
    }
    A_G_pylon___LAU_127_empty_ = {
        "clsid": "{X02S_STRIKE_WYVERN_WING2_EMPTY}",
        "name": "A/G pylon - LAU-127 empty",
        "weight": 90,
    }
    A_G_pylon___LAU_127___AIM120C = {
        "clsid": "{X02S_STRIKE_WYVERN_WING1_AIM120C}",
        "name": "A/G pylon - LAU-127 - AIM120C",
        "weight": 251.48,
    }
    A_G_pylon___LAU_127___AIM120C_ = {
        "clsid": "{X02S_STRIKE_WYVERN_WING2_AIM120C}",
        "name": "A/G pylon - LAU-127 - AIM120C",
        "weight": 251.48,
    }
    A_G_pylon___LAU_127___AIM9M = {
        "clsid": "{X02S_STRIKE_WYVERN_WING1_AIM9M}",
        "name": "A/G pylon - LAU-127 - AIM9M",
        "weight": 175.73,
    }
    A_G_pylon___LAU_127___AIM9M_ = {
        "clsid": "{X02S_STRIKE_WYVERN_WING2_AIM9M}",
        "name": "A/G pylon - LAU-127 - AIM9M",
        "weight": 175.73,
    }
    A_G_pylon___LAU_127___AIM9X = {
        "clsid": "{X02S_STRIKE_WYVERN_WING1_AIM9X}",
        "name": "A/G pylon - LAU-127 - AIM9X",
        "weight": 174.46,
    }
    A_G_pylon___LAU_127___AIM9X_ = {
        "clsid": "{X02S_STRIKE_WYVERN_WING2_AIM9X}",
        "name": "A/G pylon - LAU-127 - AIM9X",
        "weight": 174.46,
    }
    A_G_pylon___LAU_127___DARKFIRE = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_DARKFIRE}",
        "name": "A/G pylon - LAU-127 - DARKFIRE",
        "weight": 281,
    }
    A_G_pylon___LAU_127___DARKFIRE_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_DARKFIRE}",
        "name": "A/G pylon - LAU-127 - DARKFIRE",
        "weight": 281,
    }
    A_G_pylon___LAU_127___DARKFIRE__ = {
        "clsid": "{X02S_STRIKE_WYVERN_WING1_DARKFIRE}",
        "name": "A/G pylon - LAU-127 - DARKFIRE",
        "weight": 281,
    }
    A_G_pylon___LAU_127___DARKFIRE___ = {
        "clsid": "{X02S_STRIKE_WYVERN_WING2_DARKFIRE}",
        "name": "A/G pylon - LAU-127 - DARKFIRE",
        "weight": 281,
    }
    BRU_55_with_2_x_AGM_154B = {
        "clsid": "{X02S_STRIKE_WYVERN_BRU55_AGM154B_2}",
        "name": "BRU-55 with 2 x AGM-154B",
        "weight": 1057.5,
    }
    BRU_55_with_2_x_GBU_54_V_1_B = {
        "clsid": "{X02S_STRIKE_WYVERN_BRU55_GBU54_2}",
        "name": "BRU-55 with 2 x GBU-54(V)1/B",
        "weight": 593.5,
    }
    Darkfire = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_TOP}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire_ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_ROLLP80}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire__ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_ROLLN80}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire___ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_ROLLP100}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire____ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_ROLLN100}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire_____ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_ROLLP90}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire______ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_ROLLN90}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire_______ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_PODP90}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire________ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_PODN90}",
        "name": "Darkfire",
        "weight": 191,
    }
    Darkfire_________ = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE}",
        "name": "Darkfire",
        "weight": 191,
    }
    DURANDAL = {
        "clsid": "{X02S_STRIKE_WYVERN_P1_DURANDAL_1}",
        "name": "DURANDAL",
        "weight": 945,
    }
    DURANDAL_ = {
        "clsid": "{X02S_STRIKE_WYVERN_P2_DURANDAL_1}",
        "name": "DURANDAL",
        "weight": 945,
    }
    LAU_115___2_x_LAU_127___2_x_AIM_120C = {
        "clsid": "{X02S_STRIKE_WYVERN_TWIN_AIM120C}",
        "name": "LAU-115 - 2 x LAU-127 - 2 x AIM-120C",
        "weight": 466.96,
    }
    LAU_115___2_x_LAU_127___2_x_AIM_9M = {
        "clsid": "{X02S_STRIKE_WYVERN_TWIN_AIM9M}",
        "name": "LAU-115 - 2 x LAU-127 - 2 x AIM-9M",
        "weight": 315.46,
    }
    LAU_115___2_x_LAU_127___2_x_AIM_9X = {
        "clsid": "{X02S_STRIKE_WYVERN_TWIN_AIM9X}",
        "name": "LAU-115 - 2 x LAU-127 - 2 x AIM-9X",
        "weight": 312.92,
    }
    LAU_115___2_x_LAU_127___2_x_DARKFIRE = {
        "clsid": "{X02S_STRIKE_WYVERN_TWIN_DARKFIRE}",
        "name": "LAU-115 - 2 x LAU-127 - 2 x DARKFIRE",
        "weight": 526,
    }
    LAU_127_empty = {
        "clsid": "{X02S_STRIKE_WYVERN_LAU127_EMPTY}",
        "name": "LAU-127 empty",
        "weight": 45,
    }
    LAU_127__AIM_120C = {
        "clsid": "{X02S_STRIKE_WYVERN_LAU127_AIM120C}",
        "name": "LAU-127 + AIM-120C",
        "weight": 206.48,
    }
    LAU_127__AIM_9M = {
        "clsid": "{X02S_STRIKE_WYVERN_LAU127_AIM9M}",
        "name": "LAU-127 + AIM-9M",
        "weight": 130.73,
    }
    LAU_127__AIM_9X = {
        "clsid": "{X02S_STRIKE_WYVERN_LAU127_AIM9X}",
        "name": "LAU-127 + AIM-9X",
        "weight": 129.46,
    }
    LAU_127___DARKFIRE = {
        "clsid": "{X02S_STRIKE_WYVERN_LAU127_DARKFIRE}",
        "name": "LAU-127 - DARKFIRE",
        "weight": 236,
    }
    Quad_rack___4_x_SPEAR_3_L = {
        "clsid": "{X02S_STRIKE_WYVERN_SPEAR_SPEARL_4}",
        "name": "Quad rack - 4 x SPEAR 3 L",
        "weight": 475,
    }
    Quad_rack___4_x_SPEAR_3_R = {
        "clsid": "{X02S_STRIKE_WYVERN_SPEAR_SPEARR_4}",
        "name": "Quad rack - 4 x SPEAR 3 R",
        "weight": 475,
    }
    Triple_rack___3_x_SPEAR_3_L = {
        "clsid": "{X02S_STRIKE_WYVERN_SPEAR_SPEARL_3}",
        "name": "Triple rack - 3 x SPEAR 3 L",
        "weight": 360,
    }
    Triple_rack___3_x_SPEAR_3_R = {
        "clsid": "{X02S_STRIKE_WYVERN_SPEAR_SPEARR_3}",
        "name": "Triple rack - 3 x SPEAR 3 R",
        "weight": 360,
    }
    X02C_EML___30_rounds = {
        "clsid": "{X02S_STRIKE_WYVERN_EML}",
        "name": "X02C EML / 30 rounds",
        "weight": 1100,
    }
    X_02S_bay_AIM_120C__6_m_s_ejector = {
        "clsid": "{X02S_STRIKE_WYVERN_AIM120C_BAY}",
        "name": "X-02S bay: AIM-120C, 6 m/s ejector",
        "weight": 161.48,
    }
    X_02S_bay_Darkfire__6_m_s_ejector = {
        "clsid": "{X02S_STRIKE_WYVERN_DARKFIRE_BAY}",
        "name": "X-02S bay: Darkfire, 6 m/s ejector",
        "weight": 191,
    }
    X_02S_side_bay_AIM_9M__native_ignition_ = {
        "clsid": "{X02S_STRIKE_WYVERN_AIM9M_BAY}",
        "name": "X-02S side bay: AIM-9M (native ignition)",
        "weight": 85.73,
    }
    X_02S_side_bay_AIM_9X__native_ignition_ = {
        "clsid": "{X02S_STRIKE_WYVERN_AIM9X_BAY}",
        "name": "X-02S side bay: AIM-9X (native ignition)",
        "weight": 84.46,
    }


inject_weapons(WeaponsX02S)


@planemod
class X02S_STRIKE_WYVERN(PlaneType):
    id = "X02S_STRIKE_WYVERN"
    flyable = True
    height = 4.5
    width = 18.27
    length = 22.079
    fuel_max = 8000
    max_speed = 2340
    chaff = 120
    flare = 120
    charge_total = 240
    chaff_charge_size = 1
    flare_charge_size = 1
    category = "Air"  # {78EFB7A2-FD52-4e57-AF8E-568A5D182C34}

    panel_radio = {
        1: {
            "channels": {
                1: 124,
                2: 125,
                3: 126,
                4: 127,
                5: 128,
                6: 129,
                7: 130,
                8: 131,
                9: 132,
                10: 133,
                11: 134,
                12: 135,
                13: 136,
                14: 137,
                15: 138,
                16: 139,
                17: 140,
                18: 141,
                19: 142,
                20: 143,
            },
        },
        2: {
            "channels": {
                1: 251,
                2: 256,
                3: 261,
                4: 266,
                5: 271,
                6: 276,
                7: 281,
                8: 286,
                9: 291,
                10: 296,
                11: 301,
                12: 306,
                13: 311,
                14: 316,
                15: 321,
                16: 326,
                17: 331,
                18: 336,
                19: 341,
                20: 346,
            },
        },
    }

    livery_name = "X02S_STRIKE_WYVERN"  # from type

    class Pylon1:
        X_02S_bay_AIM_120C__6_m_s_ejector = (
            1,
            Weapons.X_02S_bay_AIM_120C__6_m_s_ejector,
        )
        X_02S_bay_Darkfire__6_m_s_ejector = (
            1,
            Weapons.X_02S_bay_Darkfire__6_m_s_ejector,
        )

    # ERRR <CLEAN>

    class Pylon2:
        X_02S_bay_AIM_120C__6_m_s_ejector = (
            2,
            Weapons.X_02S_bay_AIM_120C__6_m_s_ejector,
        )
        X_02S_bay_Darkfire__6_m_s_ejector = (
            2,
            Weapons.X_02S_bay_Darkfire__6_m_s_ejector,
        )

    # ERRR <CLEAN>

    class Pylon3:
        X_02S_bay_AIM_120C__6_m_s_ejector = (
            3,
            Weapons.X_02S_bay_AIM_120C__6_m_s_ejector,
        )
        X_02S_bay_Darkfire__6_m_s_ejector = (
            3,
            Weapons.X_02S_bay_Darkfire__6_m_s_ejector,
        )

    # ERRR <CLEAN>

    class Pylon4:
        X_02S_bay_AIM_120C__6_m_s_ejector = (
            4,
            Weapons.X_02S_bay_AIM_120C__6_m_s_ejector,
        )
        X_02S_bay_Darkfire__6_m_s_ejector = (
            4,
            Weapons.X_02S_bay_Darkfire__6_m_s_ejector,
        )

    # ERRR <CLEAN>

    class Pylon5:
        X_02S_side_bay_AIM_9X__native_ignition_ = (
            5,
            Weapons.X_02S_side_bay_AIM_9X__native_ignition_,
        )
        AIM_9M_Sidewinder_IR_AAM = (5, Weapons.AIM_9M_Sidewinder_IR_AAM)

    # ERRR <CLEAN>

    class Pylon6:
        X_02S_side_bay_AIM_9X__native_ignition_ = (
            6,
            Weapons.X_02S_side_bay_AIM_9X__native_ignition_,
        )
        AIM_9M_Sidewinder_IR_AAM = (6, Weapons.AIM_9M_Sidewinder_IR_AAM)

    # ERRR <CLEAN>

    class Pylon7:
        A_G_pylon___LAU_127_empty = (7, Weapons.A_G_pylon___LAU_127_empty)
        A_G_pylon___LAU_127___AIM120C = (7, Weapons.A_G_pylon___LAU_127___AIM120C)
        A_G_pylon___LAU_127___AIM9M = (7, Weapons.A_G_pylon___LAU_127___AIM9M)
        A_G_pylon___LAU_127___AIM9X = (7, Weapons.A_G_pylon___LAU_127___AIM9X)
        A_G_pylon___LAU_127___DARKFIRE = (7, Weapons.A_G_pylon___LAU_127___DARKFIRE)
        A_G_pylon___LAU_115___2_x_AIM_120C = (
            7,
            Weapons.A_G_pylon___LAU_115___2_x_AIM_120C,
        )
        A_G_pylon___LAU_115___2_x_AIM_9M = (7, Weapons.A_G_pylon___LAU_115___2_x_AIM_9M)
        A_G_pylon___LAU_115___2_x_AIM_9X = (7, Weapons.A_G_pylon___LAU_115___2_x_AIM_9X)
        A_G_pylon___LAU_115___2_x_DARKFIRE = (
            7,
            Weapons.A_G_pylon___LAU_115___2_x_DARKFIRE,
        )
        A_G_pylon__MAU_12C_A____1_x_Mk_82 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_Mk_82,
        )
        A_G_pylon__MAU_12C_A____2_x_Mk_82 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____2_x_Mk_82,
        )
        A_G_pylon__MAU_12C_A____3_x_Mk_82 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____3_x_Mk_82,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65A = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65A,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65B = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65B,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65D = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65D,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65F = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65F,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65G = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65G,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65H = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65H,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65K = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65K,
        )
        A_G_pylon__MAU_12C_A____1_x_GBU_38 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GBU_38,
        )
        A_G_pylon__MAU_12C_A____2_x_GBU_38 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____2_x_GBU_38,
        )
        A_G_pylon__MAU_12C_A____3_x_GBU_38 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____3_x_GBU_38,
        )
        A_G_pylon__MAU_12C_A____1_x_GBU_54 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GBU_54,
        )
        A_G_pylon__MAU_12C_A____2_x_GBU_54 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____2_x_GBU_54,
        )
        A_G_pylon__MAU_12C_A____3_x_GBU_54 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____3_x_GBU_54,
        )
        A_G_pylon__MAU_12C_A____1_x_LS_6_100 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_LS_6_100,
        )
        A_G_pylon__MAU_12C_A____2_x_LS_6_100__left_wing_ = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____2_x_LS_6_100__left_wing_,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64 = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64,
        )
        A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L,
        )
        A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L,
        )
        A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L,
        )
        A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R,
        )
        A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R,
        )
        A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_154A = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_154A,
        )
        A_G_pylon__MAU_12C_A____2_x_AGM_154A = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____2_x_AGM_154A,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_154B = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_154B,
        )
        A_G_pylon__MAU_12C_A____2_x_AGM_154B = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____2_x_AGM_154B,
        )
        A_G_pylon__MAU_12C_A____1_x_GB_6 = (7, Weapons.A_G_pylon__MAU_12C_A____1_x_GB_6)
        A_G_pylon__MAU_12C_A____1_x_GB_6_SFW = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GB_6_SFW,
        )
        A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER,
        )
        A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D,
        )
        A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H = (
            7,
            Weapons.A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H,
        )
        Fuel_tank_370_gal = (7, Weapons.Fuel_tank_370_gal)
        DURANDAL = (7, Weapons.DURANDAL)

    # ERRR <CLEAN>

    class Pylon8:
        A_G_pylon___LAU_127_empty = (8, Weapons.A_G_pylon___LAU_127_empty)
        A_G_pylon___LAU_127___AIM120C = (8, Weapons.A_G_pylon___LAU_127___AIM120C)
        A_G_pylon___LAU_127___AIM9M = (8, Weapons.A_G_pylon___LAU_127___AIM9M)
        A_G_pylon___LAU_127___AIM9X = (8, Weapons.A_G_pylon___LAU_127___AIM9X)
        A_G_pylon___LAU_127___DARKFIRE = (8, Weapons.A_G_pylon___LAU_127___DARKFIRE)
        A_G_pylon___LAU_115___2_x_AIM_120C = (
            8,
            Weapons.A_G_pylon___LAU_115___2_x_AIM_120C,
        )
        A_G_pylon___LAU_115___2_x_AIM_9M = (8, Weapons.A_G_pylon___LAU_115___2_x_AIM_9M)
        A_G_pylon___LAU_115___2_x_AIM_9X = (8, Weapons.A_G_pylon___LAU_115___2_x_AIM_9X)
        A_G_pylon___LAU_115___2_x_DARKFIRE = (
            8,
            Weapons.A_G_pylon___LAU_115___2_x_DARKFIRE,
        )
        A_G_pylon__MAU_12C_A____1_x_Mk_82 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_Mk_82,
        )
        A_G_pylon__MAU_12C_A____2_x_Mk_82 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____2_x_Mk_82,
        )
        A_G_pylon__MAU_12C_A____3_x_Mk_82 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____3_x_Mk_82,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65A = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65A,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65B = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65B,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65D = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65D,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65F = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65F,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65G = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65G,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65H = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65H,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65K = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65K,
        )
        A_G_pylon__MAU_12C_A____1_x_GBU_38 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GBU_38,
        )
        A_G_pylon__MAU_12C_A____2_x_GBU_38 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____2_x_GBU_38,
        )
        A_G_pylon__MAU_12C_A____3_x_GBU_38 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____3_x_GBU_38,
        )
        A_G_pylon__MAU_12C_A____1_x_GBU_54 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GBU_54,
        )
        A_G_pylon__MAU_12C_A____2_x_GBU_54 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____2_x_GBU_54,
        )
        A_G_pylon__MAU_12C_A____3_x_GBU_54 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____3_x_GBU_54,
        )
        A_G_pylon__MAU_12C_A____1_x_LS_6_100 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_LS_6_100,
        )
        A_G_pylon__MAU_12C_A____2_x_LS_6_100__right_wing_ = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____2_x_LS_6_100__right_wing_,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64 = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64,
        )
        A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L,
        )
        A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L,
        )
        A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L,
        )
        A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R,
        )
        A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R,
        )
        A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_154A = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_154A,
        )
        A_G_pylon__MAU_12C_A____2_x_AGM_154A = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____2_x_AGM_154A,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_154B = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_154B,
        )
        A_G_pylon__MAU_12C_A____2_x_AGM_154B = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____2_x_AGM_154B,
        )
        A_G_pylon__MAU_12C_A____1_x_GB_6 = (8, Weapons.A_G_pylon__MAU_12C_A____1_x_GB_6)
        A_G_pylon__MAU_12C_A____1_x_GB_6_SFW = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GB_6_SFW,
        )
        A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER,
        )
        A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D,
        )
        A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H = (
            8,
            Weapons.A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H,
        )
        Fuel_tank_370_gal = (8, Weapons.Fuel_tank_370_gal)
        DURANDAL = (8, Weapons.DURANDAL)

    # ERRR <CLEAN>

    class Pylon9:
        A_G_pylon___LAU_127_empty_ = (9, Weapons.A_G_pylon___LAU_127_empty_)
        A_G_pylon___LAU_127___AIM120C_ = (9, Weapons.A_G_pylon___LAU_127___AIM120C_)
        A_G_pylon___LAU_127___AIM9M_ = (9, Weapons.A_G_pylon___LAU_127___AIM9M_)
        A_G_pylon___LAU_127___AIM9X_ = (9, Weapons.A_G_pylon___LAU_127___AIM9X_)
        A_G_pylon___LAU_127___DARKFIRE_ = (9, Weapons.A_G_pylon___LAU_127___DARKFIRE_)
        A_G_pylon___LAU_115___2_x_AIM_120C_ = (
            9,
            Weapons.A_G_pylon___LAU_115___2_x_AIM_120C_,
        )
        A_G_pylon___LAU_115___2_x_AIM_9M_ = (
            9,
            Weapons.A_G_pylon___LAU_115___2_x_AIM_9M_,
        )
        A_G_pylon___LAU_115___2_x_AIM_9X_ = (
            9,
            Weapons.A_G_pylon___LAU_115___2_x_AIM_9X_,
        )
        A_G_pylon___LAU_115___2_x_DARKFIRE_ = (
            9,
            Weapons.A_G_pylon___LAU_115___2_x_DARKFIRE_,
        )
        A_G_pylon__MAU_12C_A____1_x_Mk_82_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_Mk_82_,
        )
        A_G_pylon__MAU_12C_A____2_x_Mk_82_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____2_x_Mk_82_,
        )
        A_G_pylon__MAU_12C_A____3_x_Mk_82_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____3_x_Mk_82_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65A_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65A_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65B_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65B_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65D_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65D_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65F_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65F_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65G_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65G_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65H_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65H_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65K_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65K_,
        )
        A_G_pylon__MAU_12C_A____1_x_GBU_38_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GBU_38_,
        )
        A_G_pylon__MAU_12C_A____2_x_GBU_38_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____2_x_GBU_38_,
        )
        A_G_pylon__MAU_12C_A____3_x_GBU_38_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____3_x_GBU_38_,
        )
        A_G_pylon__MAU_12C_A____1_x_GBU_54_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GBU_54_,
        )
        A_G_pylon__MAU_12C_A____2_x_GBU_54_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____2_x_GBU_54_,
        )
        A_G_pylon__MAU_12C_A____3_x_GBU_54_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____3_x_GBU_54_,
        )
        A_G_pylon__MAU_12C_A____1_x_LS_6_100_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_LS_6_100_,
        )
        A_G_pylon__MAU_12C_A____2_x_LS_6_100__left_wing__ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____2_x_LS_6_100__left_wing__,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38_,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38_,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54_,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54_,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64_,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64_,
        )
        A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L_,
        )
        A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L_,
        )
        A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L_,
        )
        A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R_,
        )
        A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R_,
        )
        A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R_,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_154A_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_154A_,
        )
        A_G_pylon__MAU_12C_A____2_x_AGM_154A_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____2_x_AGM_154A_,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_154B_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_154B_,
        )
        A_G_pylon__MAU_12C_A____2_x_AGM_154B_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____2_x_AGM_154B_,
        )
        A_G_pylon__MAU_12C_A____1_x_GB_6_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GB_6_,
        )
        A_G_pylon__MAU_12C_A____1_x_GB_6_SFW_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GB_6_SFW_,
        )
        A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C_,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER_,
        )
        A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D_,
        )
        A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H_ = (
            9,
            Weapons.A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H_,
        )
        DURANDAL_ = (9, Weapons.DURANDAL_)

    # ERRR <CLEAN>

    class Pylon10:
        A_G_pylon___LAU_127_empty_ = (10, Weapons.A_G_pylon___LAU_127_empty_)
        A_G_pylon___LAU_127___AIM120C_ = (10, Weapons.A_G_pylon___LAU_127___AIM120C_)
        A_G_pylon___LAU_127___AIM9M_ = (10, Weapons.A_G_pylon___LAU_127___AIM9M_)
        A_G_pylon___LAU_127___AIM9X_ = (10, Weapons.A_G_pylon___LAU_127___AIM9X_)
        A_G_pylon___LAU_127___DARKFIRE_ = (10, Weapons.A_G_pylon___LAU_127___DARKFIRE_)
        A_G_pylon___LAU_115___2_x_AIM_120C_ = (
            10,
            Weapons.A_G_pylon___LAU_115___2_x_AIM_120C_,
        )
        A_G_pylon___LAU_115___2_x_AIM_9M_ = (
            10,
            Weapons.A_G_pylon___LAU_115___2_x_AIM_9M_,
        )
        A_G_pylon___LAU_115___2_x_AIM_9X_ = (
            10,
            Weapons.A_G_pylon___LAU_115___2_x_AIM_9X_,
        )
        A_G_pylon___LAU_115___2_x_DARKFIRE_ = (
            10,
            Weapons.A_G_pylon___LAU_115___2_x_DARKFIRE_,
        )
        A_G_pylon__MAU_12C_A____1_x_Mk_82_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_Mk_82_,
        )
        A_G_pylon__MAU_12C_A____2_x_Mk_82_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____2_x_Mk_82_,
        )
        A_G_pylon__MAU_12C_A____3_x_Mk_82_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____3_x_Mk_82_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65A_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65A_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65B_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65B_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65D_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65D_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65F_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65F_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65G_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65G_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65H_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65H_,
        )
        A_G_pylon__MAU_12C_A____LAU_117___AGM_65K_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_117___AGM_65K_,
        )
        A_G_pylon__MAU_12C_A____1_x_GBU_38_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GBU_38_,
        )
        A_G_pylon__MAU_12C_A____2_x_GBU_38_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____2_x_GBU_38_,
        )
        A_G_pylon__MAU_12C_A____3_x_GBU_38_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____3_x_GBU_38_,
        )
        A_G_pylon__MAU_12C_A____1_x_GBU_54_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GBU_54_,
        )
        A_G_pylon__MAU_12C_A____2_x_GBU_54_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____2_x_GBU_54_,
        )
        A_G_pylon__MAU_12C_A____3_x_GBU_54_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____3_x_GBU_54_,
        )
        A_G_pylon__MAU_12C_A____1_x_LS_6_100_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_LS_6_100_,
        )
        A_G_pylon__MAU_12C_A____2_x_LS_6_100__right_wing__ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____2_x_LS_6_100__right_wing__,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_38_,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_38_,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_54_,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_54_,
        )
        A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AASM_250_SBU_64_,
        )
        A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____AT_730___3_x_AASM_250_SBU_64_,
        )
        A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_SPEAR_3_L_,
        )
        A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_L_,
        )
        A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_L_,
        )
        A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_SPEAR_3_R_,
        )
        A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____Triple_rack___3_x_SPEAR_3_R_,
        )
        A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____Quad_rack___4_x_SPEAR_3_R_,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_154A_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_154A_,
        )
        A_G_pylon__MAU_12C_A____2_x_AGM_154A_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____2_x_AGM_154A_,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_154B_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_154B_,
        )
        A_G_pylon__MAU_12C_A____2_x_AGM_154B_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____2_x_AGM_154B_,
        )
        A_G_pylon__MAU_12C_A____1_x_GB_6_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GB_6_,
        )
        A_G_pylon__MAU_12C_A____1_x_GB_6_SFW_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_GB_6_SFW_,
        )
        A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_118A___AGM_88C_,
        )
        A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____1_x_AGM_84H_SLAM_ER_,
        )
        A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65D_,
        )
        A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H_ = (
            10,
            Weapons.A_G_pylon__MAU_12C_A____LAU_88___3_x_AGM_65H_,
        )
        DURANDAL_ = (10, Weapons.DURANDAL_)

    # ERRR <CLEAN>

    class Pylon11:
        X02C_EML___30_rounds = (11, Weapons.X02C_EML___30_rounds)

    # ERRR <CLEAN>

    pylons: Set[int] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11}

    tasks = [
        task.CAP,
        task.Escort,
        task.FighterSweep,
        task.Intercept,
        task.GroundAttack,
    ]
    task_default = task.CAP
