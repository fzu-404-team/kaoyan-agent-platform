import type { ScoreRange } from '@/api/estimate'

export function formatScoreRange(range: ScoreRange, signed = false) {
  function format(value: number) {
    const rounded = Number(value.toFixed(2))
    return signed && rounded > 0 ? `+${rounded}` : String(rounded)
  }
  const lower = format(range.lower)
  const upper = format(range.upper)
  return lower === upper ? lower : `${lower} ～ ${upper}`
}
