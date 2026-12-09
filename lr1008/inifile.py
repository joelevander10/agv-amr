"""Area configuration files (AreaConfig.ini / CTemp-LR-1008.ini style).

The Windows tool reads and writes these with the Win32 profile API, so they
are in the system ANSI code page (GBK on Chinese Windows) and the section
names follow the UI language:  [文件属性]/[轮廓参数]  or
[File Properties]/[Contour Parameters]. Both are accepted on import."""

from __future__ import annotations

import time
from typing import Dict, List, Optional

from . import protocol as P

SEC_FILE = ("文件属性", "File Properties")
SEC_CONTOUR = ("轮廓参数", "Contour Parameters")
EXTRA_KEYS = ["LevelType", "AngleResolution", "DetectionEnable", "OuLamp", "MiLamp", "InLamp", "StartAngle", "EndAngle"]


class IniError(ValueError):
    pass


def fmt_num(v: float) -> str:
    s = "%.15g" % v
    return s


def decode(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("gb18030", "replace")


def read_sections(text: str) -> Dict[str, Dict[str, str]]:
    secs: Dict[str, Dict[str, str]] = {}
    cur: Optional[Dict[str, str]] = None
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(";"):
            continue
        if s.startswith("[") and s.endswith("]"):
            cur = secs.setdefault(s[1:-1].strip(), {})
            continue
        if cur is not None and "=" in s:
            k, v = s.split("=", 1)
            cur.setdefault(k.strip(), v.strip())
    return secs


def _section(secs, names):
    for n in names:
        if n in secs:
            return secs[n]
    lower = {k.lower(): v for k, v in secs.items()}
    for n in names:
        if n.lower() in lower:
            return lower[n.lower()]
    return None


class AreaConfig:
    def __init__(self):
        self.laser_type = ""
        self.config_time = ""
        self.areas: List[P.Area] = []
        self.packs: List[int] = []
        self.points: List[int] = []
        self.recovery = 0
        self.min_width = 0
        self.inher_inside = 0
        self.inher_env: List[str] = []
        self.extras: Dict[str, str] = {}

    def extras_complete(self) -> bool:
        return all(k in self.extras for k in EXTRA_KEYS)

    def to_json(self):
        return {"laser_type": self.laser_type, "config_time": self.config_time,
                "areas": [a.to_json() for a in self.areas], "packs": self.packs, "points": self.points,
                "recovery": self.recovery, "min_width": self.min_width, "extras": self.extras}


def _ints(s: str) -> List[int]:
    return [int(x) for x in s.split(",") if x.strip() != ""]


def parse_ini(raw: bytes) -> AreaConfig:
    """Mirrors the validation done by WinImpExp.Import/F3X_Import."""
    secs = read_sections(decode(raw))
    f = _section(secs, SEC_FILE)
    c = _section(secs, SEC_CONTOUR)
    if not f or not c:
        raise IniError("No valid data was read from the file")
    cfg = AreaConfig()
    cfg.laser_type = f.get("LaserType", "")
    cfg.config_time = f.get("AreaConfigTime", "")
    for i in range(48):
        key = "Area%d" % i
        if key not in c:
            raise IniError("Import failed: [%s] is missing" % key)
        head, _, body = c[key].partition(":")
        try:
            h = _ints(head)
            nums = [int(x) for x in body.split(",")[:-1]] if body.endswith(",") else _ints(body)
        except ValueError:
            raise IniError("Import failed: [%s] data exception" % key)
        if len(h) < 3:
            raise IniError("Import failed: [%s] data exception" % key)
        shape, start, end = h[0], h[1], h[2]
        if start == 0 and end == 0:
            raise IniError("Import failed: [%s] data exception (start and end angle are both 0)" % key)
        pairs = [(nums[2 * k], nums[2 * k + 1]) for k in range(len(nums) // 2)]
        if shape == P.SHAPE_RECT:
            pts = pairs
            if len(pts) != 4:
                raise IniError("Import failed: [%s] rectangle needs 4 points" % key)
            if not (pts[0][1] != pts[2][1] and pts[1][1] != pts[3][1] and pts[0][0] != pts[1][0] and pts[2][0] != pts[3][0]):
                raise IniError("Import failed: [%s] data exception" % key)
        elif shape == P.SHAPE_SECTOR:
            pts = pairs
            if len(pts) != 2 or (pts[0] == (0, 0) and pts[1] == (0, 0)):
                raise IniError("Import failed: [%s] data exception" % key)
        elif shape == P.SHAPE_POLYGON:
            pts = pairs[1:]
        else:
            raise IniError("Import failed: [%s] unknown shape type %d" % (key, shape))
        for (x, y) in pts:
            if x > P.MAX_DISTANCE_CM or y > P.MAX_DISTANCE_CM:
                raise IniError("Error: [%s] coordinate exceeds the maximum range" % key)
        cfg.areas.append(P.Area(i, shape, start, end, pts))
    try:
        for i in range(48):
            cfg.packs.append(int(c["AreaPack%d" % i]))
            if "AreaPoint%d" % i not in c:
                raise IniError("AreaPoint data abnormal, please use another file")
            cfg.points.append(int(c["AreaPoint%d" % i]))
        cfg.recovery = int(c["AreaDectCoverTime"])
        cfg.min_width = int(c["AreaDectMinWidth"])
        cfg.inher_inside = int(c.get("AreaInherEnvInside", "0"))
        for k in range(16):
            v = c.get("AreaInherEnvMsg%d" % k, "0,0," + "[0,0,0,]," * 8)
            parts = v.replace("[", "").replace("],", "").split(",")
            if len(parts) < 26:
                raise IniError("[AreaInherEnvMsg%d] data exception" % k)
            [int(x) for x in parts[:26]]
            cfg.inher_env.append(v)
    except KeyError as e:
        raise IniError("Import failed: key %s is missing" % e)
    except ValueError as e:
        if isinstance(e, IniError):
            raise
        raise IniError("Import failed: %s" % e)
    for k in EXTRA_KEYS:
        if k in c:
            cfg.extras[k] = c[k]
    return cfg


def area_line(a: P.Area) -> str:
    s = "%d,%d,%d,:" % (a.shape, a.start, a.end)
    if a.shape == P.SHAPE_POLYGON:
        s += "%d,%d," % (a.reserved, len(a.points))
    for (x, y) in a.points:
        s += "%d,%d," % (x, y)
    return s


def build_ini(exp: P.ExportData, extras: Dict[str, str], chinese: bool = True) -> bytes:
    fs, cs = (SEC_FILE[0], SEC_CONTOUR[0]) if chinese else (SEC_FILE[1], SEC_CONTOUR[1])
    lines = ["[%s]" % fs,
             "AreaConfigTime=%s" % time.strftime("%Y-%m-%d %H:%M:%S"),
             "LaserType=LR-1008",
             "[%s]" % cs]
    for a in sorted(exp.areas, key=lambda a: a.code):
        lines.append("Area%d=%s" % (a.code, area_line(a)))
    for i in range(48):
        lines.append("AreaPack%d=%d" % (i, exp.packs[i]))
        lines.append("AreaPoint%d=%d" % (i, exp.points[i]))
    lines.append("AreaDectCoverTime=%d" % exp.recovery_delay)
    lines.append("AreaDectMinWidth=%d" % exp.min_width)
    lines.append("AreaInherEnvInside=%d" % exp.inher_inside)
    for k in range(16):
        lines.append("AreaInherEnvMsg%d=%s" % (k, exp.inher_env[k]))
    for k in EXTRA_KEYS:
        if k in extras:
            lines.append("%s=%s" % (k, extras[k]))
    text = "\r\n".join(lines) + "\r\n"
    return text.encode("gbk" if chinese else "utf-8")
