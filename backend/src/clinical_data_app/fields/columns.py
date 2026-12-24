from itertools import chain


def inclusive(start: int, end: int) -> set[int]:
    return set(range(start, end + 1))

NUMERIC_COLUMNS = set().union(
    {19, 21, 25, 26, 27, 28},
    inclusive(54, 58), {60, 61}, inclusive(63, 136),
    inclusive(137, 169), {178, 179}, inclusive(181, 216), {223, 224},
    {232, 243, 246, 247, 248, 250, 255},
    {268, 269, 275, 277, 282, 284, 289, 291, 296, 298, 303, 305, 310, 312},
    {325, 338, 349},
    inclusive(394, 398), inclusive(400, 405), {407, 409, 410, 411, 412},
    set(range(450, 489, 2)), {490, 492, 494, 496},
)

DATE_COLUMNS = {1, 15, 16, 17, 18, 50, 51, 53, 254, 259, 260, 264, 265, 499}
AMBIGUOUS_TEXT_COLUMNS = {44, 46, 253, 258, 263}

GROUP_COLUMNS = {
    "patient_basic": {2, *range(6, 13), 15, *range(20, 25), 26, 27, 28},
    "hospitalization": {13, 14, 16, 17, 18, 19, 25},
    "risk_factors": set(range(29, 37)),
    "history_preop": {3, 4, *range(37, 54)},
    "preop_labs": set(range(54, 114)),
    "postop_labs": set(range(114, 137)),
    "preop_echo": set(range(137, 180)),
    "postop_echo": set(range(180, 225)),
    "imaging_vascular": set(range(225, 231)),
    "surgery_basic": {5, *range(231, 267)},
    "cabg": set(range(267, 313)),
    "valve": set(range(313, 354)),
    "other_surgery": set(range(354, 392)),
    "periop_recovery": set(range(392, 419)),
    "preop_medication": set(range(419, 435)),
    "discharge_medication": set(range(435, 449)),
    "ecg_followup": {1, *range(449, 499)},
    "document_management": set(range(499, 503)),
}

assert len(NUMERIC_COLUMNS) == 224
assert len(DATE_COLUMNS) == 14
assert not NUMERIC_COLUMNS & DATE_COLUMNS
assert set(chain.from_iterable(GROUP_COLUMNS.values())) == set(range(1, 503))
assert sum(len(columns) for columns in GROUP_COLUMNS.values()) == 502


GROUP_NAMES = {
    "patient_basic": "患者基本信息",
    "hospitalization": "住院信息",
    "risk_factors": "危险因素",
    "history_preop": "病史与术前状态",
    "preop_labs": "术前检验",
    "postop_labs": "术后检验",
    "preop_echo": "术前超声",
    "postop_echo": "术后超声",
    "imaging_vascular": "影像与血管评估",
    "surgery_basic": "手术基本信息",
    "cabg": "冠脉搭桥",
    "valve": "瓣膜手术",
    "other_surgery": "其他手术",
    "periop_recovery": "围术期与术后恢复",
    "preop_medication": "术前用药",
    "discharge_medication": "出院用药",
    "ecg_followup": "心电图与长期随访",
    "document_management": "文档管理",
}
SEARCHABLE_COLUMNS = {2, 5, 13, 17, 267, 313, 354, 390, 391}
SENSITIVE_COLUMNS = {7, 8, 9, 10, 11}
