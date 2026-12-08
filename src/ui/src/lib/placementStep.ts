import type { BoardView, FieldCell, FieldState, MatchInfo, PlacementPlan } from './api/types'

const cellCode = (c: FieldCell) => `${String.fromCharCode(65 + c.row)}${c.col + 3}`
const sameCell = (a: FieldCell, b: FieldCell) => a.zone === b.zone && a.col === b.col && a.row === b.row
const sameNames = (a: string[], b: string[]) => a.length === b.length && a.every(n => b.includes(n))

export function placementStep(plan: PlacementPlan, field: FieldState, board: BoardView | null, match: MatchInfo) {
  const pause = (note: string) => ({ title: '先核对站位依据', note, ready: false })
  if (!field.mapId || !board || board.mapId !== field.mapId) return pause('需要与本次棋盘一致的地图。')
  if (field.round == null || field.round !== match.economy?.round || board.round !== field.round)
    return pause('棋盘、资金和敌路需要来自同一回合。')
  if (!match.mode || board.solo !== match.solo || board.routeReason || !board.routes.some(r => r.count > 0 && r.segments.some(s => s.length >= 2)))
    return pause('需要确认模式和本回合的地图敌路。')
  const step = plan.step
  if (!step) return pause(plan.stepReason || '尚无经过单步比较的摆位，休整时重新识别棋盘。')
  const enemies = match.roundEnemies?.round === field.round ? match.roundEnemies.enemies.map(e => e.name) : []
  if (step.basedOn !== field.updatedAt || plan.basedOn !== field.updatedAt || step.mapId !== field.mapId ||
    step.round !== field.round || step.mode !== match.mode.id || step.solo !== match.solo || step.bossId !== match.bossId ||
    !sameNames(step.enemyTypes, match.enemyTypes) || !sameNames(step.roundEnemyNames, enemies))
    return pause('局面已变化，重新识别棋盘后再比较。')
  const { from, to, operator, facing } = step.move
  const source = field.units.find(u => sameCell(u, from))
  if (from.zone !== 'board' || to.zone !== 'board' || !facing || source?.operator !== operator ||
      !['auto','sure'].includes(source.status) || field.units.some(u => sameCell(u, to)) || field.summons?.some(s => sameCell(s, to)))
    return pause('需要确认起点干员和目标空格。')
  if (!(step.afterLeaks < step.beforeLeaks)) return pause('这一步没有可核对的漏怪改善。')
  const direction = { up:'上', down:'下', left:'左', right:'右' }[facing]
  return { title: `把${operator}从 ${cellCode(from)} 移到 ${cellCode(to)}，朝${direction}`,
    note: `其他人保持原位和推演朝向，只改这一步，预计漏怪从 ${step.beforeLeaks} 降至 ${step.afterLeaks} 只。${step.solo ? '单人敌人强度按联机标准估算。' : ''}`,
    ready: true }
}
