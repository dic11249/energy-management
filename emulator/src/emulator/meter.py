"""住戶智慧電表模型。

任一時刻的功率 = 待機用電（常開設備 + 冰箱壓縮機循環）
              + 日常活動用電（平日／假日曲線 × 季節係數 × 緩慢漂移的雜訊）
              + 家電事件（電鍋、吹風機等，依時段隨機啟動）

每戶的特性由以電表編號為種子的亂數產生器決定，所以每次執行都是同一批住戶；
但每一刻的實際用電仍會隨機變化。
"""

import math
import random
from dataclasses import dataclass
from datetime import datetime, timedelta

NOMINAL_VOLTAGE = 220.0  # 台灣住宅單相三線，兩條火線之間為 220V
NOMINAL_FREQUENCY = 60.0  # 台灣市電頻率

# 各月份的用電倍率（台灣夏季開冷氣），1.0 代表春秋季
SEASON_FACTOR = {1: 0.95, 2: 0.95, 3: 0.95, 4: 1.0, 5: 1.2, 6: 1.5,
                 7: 1.7, 8: 1.7, 9: 1.5, 10: 1.15, 11: 1.0, 12: 0.95}
WEEKEND_FACTOR = 1.15  # 假日在家時間長，日常活動用電較多

# 冰箱壓縮機：開 15 分鐘、關 25 分鐘輪流
FRIDGE_KW = 0.12
FRIDGE_ON_MIN, FRIDGE_OFF_MIN = 15, 25


def _bump(h: float, center: float, width: float, height: float) -> float:
    """高斯形狀的用電高峰：center 為尖峰時刻（小時），width 越大高峰越寬。"""
    return height * math.exp(-((h - center) ** 2) / (2 * width**2))


def _weekday_shape(h: float) -> float:
    # 平日白天上班上學：早上出門前、晚上回家後兩個高峰，中午只有小幅用電
    return (0.15 + _bump(h, 7.5, 1.0, 0.6) + _bump(h, 12.5, 1.0, 0.15)
            + _bump(h, 20.5, 1.8, 1.0))


def _weekend_shape(h: float) -> float:
    # 假日大多在家：早上較晚起，中午與下午也持續用電
    return (0.2 + _bump(h, 9.0, 1.5, 0.5) + _bump(h, 12.5, 1.5, 0.5)
            + _bump(h, 15.5, 2.0, 0.3) + _bump(h, 20.0, 2.0, 1.0))


def _normalised(shape):
    """把每日曲線縮放成 24 小時平均值為 1，方便乘上每戶的平均功率。"""
    mean = sum(shape(m / 60) for m in range(1440)) / 1440
    return lambda h: shape(h) / mean


WEEKDAY_SHAPE = _normalised(_weekday_shape)
WEEKEND_SHAPE = _normalised(_weekend_shape)


@dataclass(frozen=True)
class Appliance:
    """家電規格：啟動後以固定功率運轉一段時間。"""

    name: str
    power_kw: float  # 運轉時的功率
    duration_min: float  # 每次使用的時間（分鐘）
    uses_per_day: float  # 平均每天使用次數
    hours: tuple[tuple[int, int], ...]  # 常用時段 (開始, 結束) 小時，只會在這些時段啟動
    owned_prob: float = 1.0  # 住戶擁有這項家電的機率
    weekend_mult: float = 1.0  # 假日使用次數倍率

    def hour_weight(self, hour: int) -> float:
        """此小時是否落在常用時段（1 或 0）。"""
        return 1.0 if any(a <= hour < b for a, b in self.hours) else 0.0

    @property
    def active_hours(self) -> int:
        """一天中常用時段的總時數，用來把每日次數平均分攤到各時段。"""
        return sum(self.hour_weight(h) for h in range(24))

    @property
    def kwh_per_day(self) -> float:
        """平均每天的用電度數。"""
        return self.power_kw * self.duration_min / 60 * self.uses_per_day


APPLIANCES = (
    Appliance("rice_cooker", 0.8, 30, 1.5, ((6, 8), (11, 12), (17, 19))),  # 電鍋
    Appliance("microwave", 1.1, 4, 1.5, ((7, 9), (11, 13), (18, 21))),  # 微波爐
    Appliance("hair_dryer", 1.2, 8, 1.0, ((7, 8), (21, 24))),  # 吹風機
    Appliance("kettle", 1.5, 5, 1.0, ((6, 9), (14, 16), (19, 22))),  # 快煮壺
    Appliance("washing_machine", 0.5, 50, 0.4, ((8, 22),), weekend_mult=2.0),  # 洗衣機
    # 多數台灣住戶使用瓦斯熱水器，只有部分住戶是電熱水器
    Appliance("electric_water_heater", 2.5, 20, 1.0, ((6, 8), (19, 23)), owned_prob=0.3),
    Appliance("dishwasher", 1.2, 60, 0.7, ((20, 23),), owned_prob=0.15),  # 洗碗機
)


class SmartMeter:
    def __init__(self, meter_id: str) -> None:
        self.meter_id = meter_id
        rng = self.rng = random.Random(meter_id)  # 以電表編號為種子，每次執行結果相同

        # 住戶特性（每個電表編號固定）
        self.daily_kwh = round(rng.uniform(7, 16), 1)  # 春秋季平日的目標每日用電（度）
        self.always_on_kw = round(rng.uniform(0.05, 0.15), 3)  # 網路設備、電視待機等常開用電
        self.appliances = tuple(a for a in APPLIANCES if rng.random() < a.owned_prob)
        self.energy_total = round(rng.uniform(1_000, 50_000), 3)  # 起始累積度數（有存檔時會被覆蓋）
        # 目標用電扣掉待機和家電的固定用電，剩下的就是日常活動的平均功率
        fridge_avg_kw = FRIDGE_KW * FRIDGE_ON_MIN / (FRIDGE_ON_MIN + FRIDGE_OFF_MIN)
        fixed_kwh = (self.always_on_kw + fridge_avg_kw) * 24 + sum(
            a.kwh_per_day for a in self.appliances)
        self.activity_avg_kw = max(0.05, (self.daily_kwh - fixed_kwh) / 24)

        # 隨時間變化的狀態
        self._fridge_phase = rng.uniform(0, FRIDGE_ON_MIN + FRIDGE_OFF_MIN)  # 錯開各戶冰箱的循環
        self._noise = 0.0
        self._running: dict[str, datetime] = {}  # 運轉中的家電名稱 -> 結束時間

    def _fridge_kw(self, now: datetime) -> float:
        """依時間判斷冰箱壓縮機目前是開還是關。"""
        cycle = FRIDGE_ON_MIN + FRIDGE_OFF_MIN
        minute = (now.timestamp() / 60 + self._fridge_phase) % cycle
        return FRIDGE_KW if minute < FRIDGE_ON_MIN else 0.0

    def _activity_kw(self, now: datetime) -> float:
        """日常活動用電：平均功率 × 每日曲線 × 季節／假日倍率 × 雜訊。"""
        weekend = now.weekday() >= 5
        shape = WEEKEND_SHAPE if weekend else WEEKDAY_SHAPE
        h = now.hour + now.minute / 60
        # AR(1) 雜訊：保留 90% 上一次的值再加上小擾動，用電會緩慢漂移而不是每次亂跳
        self._noise = 0.9 * self._noise + self.rng.gauss(0, 0.05)
        factor = SEASON_FACTOR[now.month] * (WEEKEND_FACTOR if weekend else 1.0)
        return self.activity_avg_kw * shape(h) * factor * max(0.2, 1 + self._noise)

    def _appliances_kw(self, now: datetime, interval_s: float) -> float:
        """目前運轉中家電的總功率；沒在運轉的家電依機率決定是否啟動。"""
        weekend = now.weekday() >= 5
        total = 0.0
        for a in self.appliances:
            end = self._running.get(a.name)
            if end and now < end:  # 還在運轉
                total += a.power_kw
                continue
            self._running.pop(a.name, None)
            weight = a.hour_weight(now.hour)
            if not weight:
                continue
            # 把每天的使用次數平均分攤到常用時段，再換算成這一個發送間隔內的啟動機率
            rate = a.uses_per_day * (a.weekend_mult if weekend else 1.0)
            p_start = rate * weight / a.active_hours * interval_s / 3600
            if self.rng.random() < p_start:
                self._running[a.name] = now + timedelta(minutes=a.duration_min)
                total += a.power_kw
        return total

    def power_kw(self, now: datetime, interval_s: float) -> float:
        """此刻的總功率（kW）= 待機 + 冰箱 + 日常活動 + 家電。"""
        return (self.always_on_kw + self._fridge_kw(now)
                + self._activity_kw(now) + self._appliances_kw(now, interval_s))

    def read(self, now: datetime, interval_s: float) -> dict:
        """產生一筆讀值，並把這段間隔的用電累加到 energy_total。"""
        rng = self.rng
        power = self.power_kw(now, interval_s)
        voltage = NOMINAL_VOLTAGE * (1 + rng.uniform(-0.03, 0.03))  # ±3%
        power_factor = min(0.99, max(0.85, rng.gauss(0.95, 0.015)))
        current = power * 1000 / (voltage * power_factor)  # 由功率反推電流，數值彼此一致
        frequency = NOMINAL_FREQUENCY + rng.uniform(-0.05, 0.05)
        self.energy_total += power * interval_s / 3600  # kW × 小時 = 度

        return {
            "meter_id": self.meter_id,
            "ts": now.isoformat(timespec="seconds"),
            "voltage": round(voltage, 1),
            "current": round(current, 2),
            "power": round(power, 3),
            "power_factor": round(power_factor, 3),
            "frequency": round(frequency, 2),
            "energy_total": round(self.energy_total, 3),
        }
