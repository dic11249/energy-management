"""在重啟之間保存每台電表的累積度數（energy_total），讓讀值不會倒退。"""

import json
import logging
import os
from datetime import datetime
from pathlib import Path

from emulator.meter import SmartMeter

log = logging.getLogger(__name__)


def load_state(path: Path, meters: list[SmartMeter]) -> None:
    """從存檔還原每台電表的 energy_total；存檔裡沒有的電表維持隨機起始度數。

    檔案不存在或無法解析時只記錄訊息，不會中斷啟動。
    """
    if not path.exists():
        log.info("No state file at %s, starting from initial readings", path)
        return
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))["meters"]
    except (OSError, ValueError, KeyError) as e:
        log.warning("Could not read state file %s (%s), starting from initial readings", path, e)
        return

    restored = 0
    for m in meters:
        entry = saved.get(m.meter_id)
        if entry is not None:
            m.energy_total = float(entry["energy_total"])
            restored += 1
    log.info("Restored %d/%d meters from %s", restored, len(meters), path)


def save_state(path: Path, meters: list[SmartMeter], now: datetime) -> None:
    """寫入存檔。

    先寫到暫存檔，再用 os.replace 一次換掉舊檔（原子操作），
    就算寫到一半程式當掉或斷電，舊的存檔也還是完整的。
    """
    data = {
        "saved_at": now.isoformat(timespec="seconds"),
        "meters": {m.meter_id: {"energy_total": round(m.energy_total, 6)} for m in meters},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)
