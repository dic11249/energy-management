/** 圖表 y 軸：從 0 開始，刻度間隔取「好讀」的數字（1、2、2.5、5 × 10^n），大約 4 格。 */
export function niceTicks(maxValue: number, count = 4): number[] {
  const raw = maxValue > 0 ? maxValue / count : 0.25
  const exp = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].find((s) => s * exp >= raw)! * exp
  const top = Math.max(step, Math.ceil(maxValue / step - 1e-9) * step)
  const ticks: number[] = []
  // 用乘法產生刻度，避免連加造成 0.30000000000000004 這類誤差
  for (let i = 0; i * step <= top + step / 1000; i++) ticks.push(+(i * step).toPrecision(12))
  return ticks
}
