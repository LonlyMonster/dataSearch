from itertools import chain

from openpyxl.utils.cell import column_index_from_string

TEMPLATE_COLUMN_COUNT = 630

# Existing database field codes stay tied to their original meaning.
_MOVED_RANGES = (
    ("A", "DE", "A"), ("DF", "DF", "EP"), ("DH", "DI", "FE"),
    ("DJ", "OS", "FX"), ("OT", "OT", "RJ"), ("OU", "OV", "RH"),
    ("OW", "QF", "RK"), ("QG", "QP", "SX"), ("QQ", "QV", "TJ"),
    ("QW", "RH", "TR"), ("RI", "RJ", "UF"), ("RK", "RL", "UJ"),
    ("RM", "RP", "UN"), ("RQ", "RR", "UZ"), ("RS", "RT", "VH"),
    ("RU", "SB", "VR"), ("SC", "SH", "XA"),
)
LEGACY_INDEX_BY_POSITION = {}
for first, last, destination in _MOVED_RANGES:
    start, end, target = map(column_index_from_string, (first, last, destination))
    LEGACY_INDEX_BY_POSITION.update({target + offset: index for offset, index in enumerate(range(start, end + 1))})

ALIAS_BY_POSITION = {
    column_index_from_string(column): code for column, code in {
        "SU": "col_002", "SV": "col_005", "SW": "col_017",
        "VZ": "col_002", "WA": "col_013", "WB": "col_017",
    }.items()
}


def field_code_for_position(position: int) -> str:
    return f"col_{LEGACY_INDEX_BY_POSITION.get(position, 502 + position):03d}"


DATE_COLUMNS = frozenset({15, 16, 17, 18, 499})
EXCLUDED_CONTACT_FIELDS = frozenset(f"col_{index:03d}" for index in range(7, 13))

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

assert set(chain.from_iterable(GROUP_COLUMNS.values())) == set(range(1, 503))
assert sum(len(columns) for columns in GROUP_COLUMNS.values()) == 502


GROUP_NAMES = {
    "patient_basic": "患者基本信息",
    "hospitalization": "住院信息",
    "risk_factors": "既往疾病史",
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
