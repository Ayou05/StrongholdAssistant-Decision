<script module lang="ts">
  // 切换首领时沿用上次选的地图、单人 / 联机、回合、小怪开关、播放状态、速度和循环（只在这次运行里）
  const reduced = typeof matchMedia !== 'undefined' && matchMedia('(prefers-reduced-motion: reduce)').matches
  const pref = $state<{ mapId: string | null; solo: boolean | null; round: number; minions: boolean; playing: boolean; speed: number; loop: boolean }>({
    mapId: null,
    solo: null,
    round: 14,
    minions: true,
    playing: !reduced,
    speed: 1,
    loop: true,
  })
  const cache = new Map<string, Promise<import('../lib/api').BoardView | null>>()
</script>

<script lang="ts">
  import { app } from '../lib/state.svelte'
  import { field, terrainOf } from '../lib/field.svelte'
  import { asset } from '../lib/assets'
  import { api, type BoardRoute, type BoardView } from '../lib/api'
  import Seg from './Seg.svelte'
  import Icon from './Icon.svelte'

  // 图鉴首领详情里的「路线」（SA-17）：这个首领在每张地图首领回合的棋盘，可以播放。
  // 单人画自己的棋盘（9 列）；联机两边连成 17 列，左侧那只走左边、右侧那只走右边（数据里右侧已镜像回自己棋盘，这里再翻回去），
  // 小怪路线两边都画。播放是示意：所有人按同一速度沿线走，首领走完一圈从巡逻起点再来，小怪走到防守点消失
  let { bossId }: { bossId: string } = $props()

  const boss = $derived(app.catalog.bosses.find((b) => b.id === bossId)!)
  const maps = $derived(app.catalog.maps ?? [])
  const here = $derived(field.board?.mapId ?? field.state?.mapId ?? null)
  const mapId = $derived(maps.find((m) => m.id === (pref.mapId ?? here))?.id ?? maps[0]?.id)
  const solo = $derived(pref.solo ?? (app.match.mode ? app.match.solo : false))
  const rounds = $derived(boss.routeRounds ?? [14])
  const round = $derived(rounds.includes(pref.round) ? pref.round : rounds[0])

  let b = $state<BoardView | null>(null)
  let loading = $state(true)
  $effect(() => {
    if (!mapId || round === undefined) return
    const q = { bossId, mapId, solo, round }
    const key = JSON.stringify(q)
    if (!cache.has(key)) cache.set(key, api.bossBoard(q).catch(() => null))
    let live = true
    loading = true
    cache.get(key)!.then((v) => {
      if (!live) return
      b = v
      t = 0
      loading = false
    })
    return () => (live = false)
  })

  const both = $derived(!!b && !b.solo)
  const nCols = $derived(both ? 17 : 9)
  const ROWS = [0, 1, 2, 3, 4]
  let w = $state(0)
  const cell = $derived(Math.max(14, Math.min(40, Math.floor((w || 320) / nCols))))

  /** 画面第 d 列 → 哪一侧、自己棋盘的第几列（中间出生点那列算左侧的列 7） */
  const colOf = (d: number) => (d <= 8 ? { right: false, col: d - 1 } : { right: true, col: 15 - d })
  /** 格坐标 → 画面坐标；right 是画到右边（镜像） */
  const px = (p: { col: number; row: number }, right: boolean) => [right ? 16 - p.col : p.col + 1, p.row] as const

  // ── 路线：首领线按 side 放到一边；小怪线联机两边各画一份。飞行线跟设置里的「飞行路线」
  const COLOR = { walk: 'var(--fb-walk)', fly: 'var(--fb-fly)', boss: 'var(--fb-boss)' }
  const shift = (r: BoardRoute) => (r.boss ? [-0.12, 0.12] : r.motion === 'fly' ? [0.14, -0.14] : [0, 0])
  const bossRoutes = $derived((b?.routes ?? []).filter((r) => r.boss))
  const minions = $derived.by(() => {
    const rs = (b?.routes ?? []).filter((r) => !r.boss)
    const fly = app.settings.routes.fly
    const flys = rs.filter((r) => r.motion === 'fly')
    const main = flys.reduce<BoardRoute | null>((m, r) => (!m || r.count > m.count ? r : m), null)
    return rs.filter((r) => r.motion !== 'fly' || fly === 'all' || (fly === 'main' && r === main))
  })

  /** 一段折线（画面坐标，已偏移），带累计长度；巡逻的首领 loop 是循环起点（第一次走到终点那格的距离） */
  type Path = { kind: 'boss' | 'walk' | 'fly'; pts: [number, number][]; cum: number[]; len: number; loop: number | null; width: number; approx: boolean }
  const near = (a: readonly number[], b: readonly number[]) => Math.abs(a[0] - b[0]) < 0.01 && Math.abs(a[1] - b[1]) < 0.01
  function makePath(r: BoardRoute, seg: BoardRoute['segments'][number], right: boolean, width: number): Path {
    const [dx, dy] = shift(r)
    const pts = seg.map((p) => px(p, right)).map(([x, y]) => [x + dx, y + dy] as [number, number])
    const cum = [0]
    for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    const path: Path = { kind: r.boss ? 'boss' : r.motion, pts, cum, len: cum[cum.length - 1], loop: null, width, approx: r.approx }
    if (r.patrol && path.len > 0) {
      const end = pts[pts.length - 1]
      for (let d = 0; d < path.len - 0.01; d += 0.25)
        if (near(at(path, d), end)) {
          path.loop = d
          break
        }
    }
    return path
  }
  /** 沿折线走 d 格后的位置（不循环） */
  function at(p: Path, d: number): [number, number] {
    let i = 1
    while (i < p.cum.length - 1 && p.cum[i] < d) i++
    const seg = p.cum[i] - p.cum[i - 1] || 1
    const k = Math.min(1, Math.max(0, (d - p.cum[i - 1]) / seg))
    return [p.pts[i - 1][0] + (p.pts[i][0] - p.pts[i - 1][0]) * k, p.pts[i - 1][1] + (p.pts[i][1] - p.pts[i - 1][1]) * k]
  }
  /**
   * 播放到 t 时走过的距离：巡逻的首领走完一圈从循环起点接着走（不回出生点）；
   * 小怪走到终点为 null（已到达），循环播放时隔一小会儿再从出生点出来
   */
  const GAP = 1.2
  const travel = (p: Path, t: number) => {
    if (t <= p.len) return t
    if (p.loop !== null && p.len - p.loop > 0.01) return p.loop + ((t - p.len) % (p.len - p.loop))
    if (!pref.loop) return null
    const d = t % (p.len + GAP)
    return d <= p.len ? d : null
  }
  /** 头后面一小截拖尾（巡逻跨过循环点时也连得上） */
  const tail = (p: Path, t: number, n = 2.2) => {
    const out: string[] = []
    for (let s = Math.max(0, t - n); s <= t + 1e-6; s += 0.2) {
      const d = travel(p, s)
      if (d !== null) out.push(at(p, d).join(','))
    }
    return out.join(' ')
  }

  const paths = $derived.by(() => {
    const out: Path[] = []
    if (pref.minions) {
      const max = Math.max(...minions.map((r) => r.count), 1)
      for (const r of minions) for (const right of both ? [false, true] : [false]) for (const s of r.segments) out.push(makePath(r, s, right, 0.04 + 0.05 * (r.count / max)))
    }
    for (const r of bossRoutes) for (const s of r.segments) out.push(makePath(r, s, both && r.side === 'right', 0.1))
    return out
  })
  const bossPaths = $derived(paths.filter((p) => p.kind === 'boss'))

  // 首领线上的走向箭头：每段（长于 1 格）中点一个
  const arrows = $derived(
    bossPaths.flatMap((p) =>
      p.pts.slice(1).flatMap(([x1, y1], i) => {
        const [x0, y0] = p.pts[i]
        if (Math.hypot(x1 - x0, y1 - y0) < 1) return []
        return [{ x: (x0 + x1) / 2, y: (y0 + y1) / 2, a: (Math.atan2(y1 - y0, x1 - x0) * 180) / Math.PI }]
      }),
    ),
  )
  // 出生点、防守点：小怪路线的起点和终点
  const ends = $derived.by(() => {
    const spawn = new Map<string, [number, number]>()
    const goal = new Map<string, [number, number]>()
    for (const r of b?.routes ?? []) {
      if (r.boss) continue
      for (const s of r.segments)
        for (const right of both ? [false, true] : [false]) {
          const a = px(s[0], right).map(Math.floor) as [number, number]
          const z = px(s[s.length - 1], right).map(Math.floor) as [number, number]
          spawn.set(`${a}`, a)
          goal.set(`${z}`, z)
        }
    }
    return { spawn: [...spawn.values()], goal: [...goal.values()] }
  })
  const spots = $derived.by(() => {
    const m = new Map<string, readonly [number, number]>()
    for (const p of b?.bossSpots ?? []) for (const right of both ? [false, true] : [false]) m.set(`${px(p, right)}`, px(p, right))
    return [...m.values()]
  })
  const walkN = $derived((b?.routes ?? []).filter((r) => r.motion === 'walk' && !r.boss).reduce((n, r) => n + r.count, 0))
  const flyN = $derived((b?.routes ?? []).filter((r) => r.motion === 'fly' && !r.boss).reduce((n, r) => n + r.count, 0))
  const moving = $derived(bossPaths.length > 0)

  // ── 播放：t 是走过的格数，按 1 秒 1.6 格 × 速度推进。一轮 = 最长那条线走完（首领多走一圈）。
  // 循环播放：t 一直往前走，首领一直绕圈、小怪一波波出来，不跳回开头；关掉循环就放完一轮停下
  const STEP = 1.6
  let t = $state(0)
  const T = $derived(Math.max(1, ...paths.map((p) => (p.loop !== null ? p.len + (p.len - p.loop) : p.len))) + 0.6)
  const canPlay = $derived(paths.length > 0)
  $effect(() => {
    if (!pref.playing || !canPlay) return
    const total = T
    const loop = pref.loop
    let last = performance.now()
    let id = requestAnimationFrame(function frame(now) {
      t += ((now - last) / 1000) * STEP * pref.speed
      last = now
      if (!loop && t >= total) {
        t = total
        pref.playing = false
        return
      }
      id = requestAnimationFrame(frame)
    })
    return () => cancelAnimationFrame(id)
  })
  const heads = $derived(
    paths.flatMap((p) => {
      const d = travel(p, t)
      return d === null ? [] : [{ p, xy: at(p, d) }]
    }),
  )
  const play = () => {
    if (!pref.playing && !pref.loop && t >= T) t = 0
    pref.playing = !pref.playing
  }
  const setLoop = () => {
    pref.loop = !pref.loop
    if (!pref.loop) t %= T
  }
  const pct = (x: number, y: number) => `left:${(x / nCols) * 100}%;top:${(y / 5) * 100}%`
</script>

<section class="br" style:--fb-walk="#ff5a4e" style:--fb-fly="#c79bff" style:--fb-boss="var(--gold)" style:--fb-goal="#4fb6ff">
  <div class="hph"><b>路线 · 首领回合</b>{#if round === 15}<em>第 15 回合只在部分难度出现</em>{/if}</div>
  {#if !maps.length || !rounds.length}
    <p class="note">还没有这个首领的路线数据。</p>
  {:else}
    <div class="ctl">
      <Seg items={[{ id: 's', label: '单人' }, { id: 'm', label: '联机' }]} value={solo ? 's' : 'm'} onchange={(v) => (pref.solo = v === 's')} height={24} />
      {#if rounds.length > 1}
        <Seg items={rounds.map((r) => ({ id: String(r), label: `第 ${r} 回合` }))} value={String(round)} onchange={(v) => (pref.round = +v)} height={24} />
      {/if}
    </div>
    <div class="maps">
      {#each maps as m (m.id)}
        <button class:on={m.id === mapId} onclick={() => (pref.mapId = m.id)}>{m.name}{#if m.id === here}<em>本局</em>{/if}</button>
      {/each}
    </div>

    {#if b}
      <!-- 图例 + 小怪路线开关：开关放在棋盘正上方右侧，带边框 -->
      <div class="legend">
        {#if moving}<span><i class="lg boss"></i>首领巡逻</span>{:else}<span><i class="dot"></i>首领站位</span>{/if}
        {#if pref.minions && (walkN || flyN)}
          <span><i class="lg"></i>地面 {walkN}</span>
          {#if flyN}<span><i class="lg fly"></i>飞行 {flyN}</span>{/if}
        {/if}
        <button class="mtg" class:on={pref.minions} aria-pressed={pref.minions} onclick={() => (pref.minions = !pref.minions)} title="同时画这一回合小怪的地面、飞行路线">
          <Icon name={pref.minions ? 'eye' : 'eyeOff'} size={13} />{pref.minions ? '隐藏小怪路线' : '显示小怪路线'}
        </button>
      </div>
    {/if}

    <div class="width-probe" bind:clientWidth={w} aria-hidden="true"></div>
    <div class="stage" style:--cell="{cell}px">
      {#if b}
        {#if both}
          <div class="sides" style:grid-template-columns="repeat(17, var(--cell))">
            <span style:grid-column="1 / span 8">左侧</span>
            <span style:grid-column="9 / span 1" class="mid">出生</span>
            <span style:grid-column="10 / span 8">右侧</span>
          </div>
        {/if}
        <div class="board" class:dim={loading} style:grid-template-columns="repeat({nCols}, var(--cell))">
          {#each ROWS as row (row)}
            {#each { length: nCols } as _, d (d)}
              {@const c = colOf(d)}
              {@const tt = terrainOf(b, c.col, row)}
              {@const walk = b.bossWalkable[row + 1]?.[d] ?? false}
              <div class="tile" class:walk class:high={!walk && tt === 'H'} class:special={walk && tt === 'T'} class:block={!walk && tt !== 'H'}></div>
            {/each}
          {/each}
          <svg class="routes" viewBox="0 0 {nCols} 5" preserveAspectRatio="none" aria-hidden="true">
            {#each ends.spawn as [x, y] (`s${x},${y}`)}<rect class="spawn" x={x + 0.1} y={y + 0.1} width="0.8" height="0.8" />{/each}
            {#each ends.goal as [x, y] (`g${x},${y}`)}<rect class="goal" x={x + 0.1} y={y + 0.1} width="0.8" height="0.8" />{/each}
            {#each paths as p, i (i)}
              <polyline points={p.pts.join(' ')} class={p.kind} class:approx={p.approx} stroke={COLOR[p.kind]} stroke-width={p.width} />
            {/each}
            {#each arrows as a, i (i)}<path class="arrow" d="M-0.17 -0.17L0.15 0L-0.17 0.17z" transform="translate({a.x} {a.y}) rotate({a.a})" />{/each}
            {#each bossPaths as p, i (i)}<circle class="start" cx={p.pts[0][0]} cy={p.pts[0][1]} r="0.2" />{/each}
            <!-- 播放：拖尾 + 小怪的点（首领头像在下面的 HTML 层） -->
            {#each heads as h, i (i)}
              {#if h.p.kind === 'boss'}
                <polyline class="trail" points={tail(h.p, t)} stroke={COLOR.boss} />
              {:else}
                <circle class="mhead" cx={h.xy[0]} cy={h.xy[1]} r="0.15" fill={COLOR[h.p.kind]} />
              {/if}
            {/each}
          </svg>
          {#each spots as [x, y] (`${x},${y}`)}
            <span class="face spot" style={pct(x, y)}><img src={asset.boss(bossId)} alt="" /></span>
          {/each}
          {#each heads.filter((h) => h.p.kind === 'boss') as h, i (i)}
            <span class="face" style={pct(h.xy[0], h.xy[1])}><img src={asset.boss(bossId)} alt="" /></span>
          {/each}
        </div>
      {:else if !loading}
        <p class="note">这张图没有这个首领的关卡数据。</p>
      {/if}
    </div>

    {#if b && canPlay}
      <div class="player">
        <button class="pp" onclick={play} title={pref.playing ? '暂停' : '播放'} aria-label={pref.playing ? '暂停' : '播放'}>
          <Icon name={pref.playing ? 'pause' : 'play'} size={14} />
        </button>
        <button class="rs" onclick={() => (t = 0)} title="从头播放" aria-label="从头播放"><Icon name="refresh" size={13} /></button>
        <input class="rng" type="range" min="0" max={T} step="0.05" value={pref.loop ? t % T : t} oninput={(e) => (t = +e.currentTarget.value)} aria-label="播放进度" />
        <button class="lp" class:on={pref.loop} aria-pressed={pref.loop} onclick={setLoop} title={pref.loop ? '循环播放：首领一直绕圈，小怪一波波出来' : '只放一轮，放完停下'}>
          <Icon name="repeat" size={13} />循环
        </button>
        <span class="spd">
          {#each [1, 2] as s (s)}
            <button class:on={pref.speed === s} onclick={() => (pref.speed = s)}>{s}×</button>
          {/each}
        </span>
      </div>
    {/if}

    {#if b}
      <p class="note">
        {#if moving}
          金线是首领的巡逻路线，圆圈是出发点、箭头是走向；一直绕圈，不走向防守点。{#if both}联机左右各一只，各走一边。{/if}
        {:else}
          这个首领不移动，头像是它站的位置，每张图都一样；红线、紫线是这一回合小怪的路线。
        {/if}
        播放是示意，大家按同一速度走，不代表实际快慢。
      </p>
    {/if}
  {/if}
</section>

<style>
  .br {
    position: relative;
    margin-top: 4px;
  }
  .width-probe { position: absolute; top: 0; left: 0; width: 100%; height: 0; pointer-events: none; }
  .hph {
    display: flex;
    align-items: baseline;
    gap: 8px;
    margin: 14px 0 6px;
    font-size: var(--fs-base);
  }
  .hph em {
    font-style: normal;
    font-size: var(--fs-sm);
    color: var(--fg-4);
  }
  .ctl {
    display: flex;
    gap: 8px;
  }
  .ctl > :global(*) {
    flex: 1;
  }
  .ctl :global(button) {
    font-size: var(--fs-sm);
  }
  /* 地图：标签换行排开，一眼看全，不用横向滑 */
  .maps {
    display: flex;
    flex-wrap: wrap;
    gap: 3px;
    margin: 6px 0 8px;
  }
  .maps button {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 7px;
    font-size: var(--fs-xs);
    color: var(--fg-3);
    background: var(--bg-2);
    box-shadow: inset 0 0 0 1px var(--line);
    transition:
      color var(--t-fast),
      background var(--t-fast);
  }
  .maps button:hover {
    color: var(--fg-1);
  }
  .maps button.on {
    color: var(--fg-1);
    background: var(--bg-4);
    box-shadow:
      inset 0 0 0 1px var(--line-strong),
      inset 0 -2px 0 var(--mint);
  }
  .maps em {
    font-style: normal;
    font-size: var(--fs-2xs);
    color: var(--mint);
  }

  /* 图例 + 小怪路线开关 */
  .legend {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 6px;
    font-size: var(--fs-xs);
    color: var(--fg-3);
  }
  .legend span {
    display: inline-flex;
    align-items: center;
    gap: 4px;
  }
  .lg {
    width: 12px;
    height: 2px;
    background: var(--fb-walk);
    opacity: 0.8;
  }
  .lg.fly {
    background: repeating-linear-gradient(90deg, var(--fb-fly) 0 3px, transparent 3px 5px);
  }
  .lg.boss {
    height: 3px;
    background: var(--fb-boss);
    opacity: 1;
  }
  .legend .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    box-shadow: 0 0 0 1.5px var(--fb-boss);
  }
  .mtg {
    margin-left: auto;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 24px;
    padding: 0 9px;
    font-size: var(--fs-sm);
    color: var(--fg-2);
    background: var(--bg-2);
    box-shadow: inset 0 0 0 1px var(--line-strong);
    transition:
      color var(--t-fast),
      background var(--t-fast);
  }
  .mtg:hover {
    color: var(--fg-1);
    background: var(--bg-3);
  }
  /* 小怪路线关着时薄荷色描边，提示现在是隐藏状态、点一下恢复 */
  .mtg:not(.on) {
    color: var(--mint);
    box-shadow: inset 0 0 0 1px rgb(var(--mint-rgb) / 0.6);
  }

  .stage {
    display: flex;
    flex-direction: column;
    align-items: center;
    width: 100%;
    min-width: 0;
    min-height: calc(var(--cell) * 5);
  }
  .sides {
    display: grid;
    font-size: var(--fs-2xs);
    color: var(--fg-3);
    text-align: center;
    margin-bottom: 2px;
  }
  .sides .mid {
    color: var(--fg-4);
  }
  .board {
    position: relative;
    display: grid;
    grid-auto-rows: var(--cell);
    box-shadow: 0 0 0 1px var(--line);
    background: var(--bg-1);
    transition: opacity var(--t-fast);
  }
  .board.dim {
    opacity: 0.6;
  }
  /* 地形同本局页小棋盘：路压暗凹下，高台亮一点带斜纹，障碍淡下去 */
  .tile {
    position: relative;
    background: var(--bg-4) var(--hatch);
    box-shadow:
      inset 1px 1px 0 rgb(var(--hl-rgb) / 0.1),
      inset -1px -2px 0 rgb(var(--shade-rgb) / 0.45);
  }
  .tile.walk {
    background: var(--bg-0);
    box-shadow: inset 0 0 0 1px rgb(var(--hl-rgb) / 0.03);
  }
  .tile.high::after {
    content: '';
    position: absolute;
    top: 2px;
    right: 2px;
    border: max(2px, calc(var(--cell) * 0.09)) solid transparent;
    border-top-color: var(--fg-3);
    border-right-color: var(--fg-3);
    opacity: 0.7;
  }
  .tile.special {
    background: rgb(var(--gold-rgb) / 0.1);
  }
  .tile.block {
    opacity: 0.45;
  }
  .routes {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
    overflow: visible;
  }
  .routes polyline {
    fill: none;
    stroke-linejoin: round;
    stroke-linecap: round;
    opacity: 0.45;
  }
  .routes polyline.fly {
    stroke-dasharray: 0.16 0.1;
  }
  .routes polyline.approx {
    opacity: 0.3;
  }
  .routes polyline.boss {
    opacity: 0.6;
  }
  .routes .trail {
    stroke-width: 0.17;
    opacity: 1;
    filter: drop-shadow(0 0 0.1px rgb(var(--gold-rgb)));
  }
  .routes .start {
    fill: var(--bg-0);
    stroke: var(--fb-boss);
    stroke-width: 0.07;
  }
  .routes .arrow {
    fill: var(--fb-boss);
    stroke: var(--bg-0);
    stroke-width: 0.03;
    opacity: 0.75;
  }
  .routes .mhead {
    stroke: var(--bg-0);
    stroke-width: 0.05;
  }
  .routes .spawn,
  .routes .goal {
    stroke-width: 0.05;
  }
  .routes .spawn {
    stroke: var(--fb-walk);
    fill: rgb(255 90 78 / 0.12);
  }
  .routes .goal {
    stroke: var(--fb-goal);
    fill: rgb(79 182 255 / 0.12);
  }
  /* 首领头像：走动的跟着拖尾，不走动的停在站位上（大一点） */
  .face {
    position: absolute;
    width: max(18px, calc(var(--cell) * 0.95));
    height: max(18px, calc(var(--cell) * 0.95));
    transform: translate(-50%, -50%);
    border-radius: 50%;
    overflow: hidden;
    background: var(--bg-0);
    box-shadow:
      0 0 0 1.5px var(--fb-boss),
      0 0 8px rgb(var(--gold-rgb) / 0.6);
    pointer-events: none;
  }
  .face.spot {
    width: max(24px, calc(var(--cell) * 1.25));
    height: max(24px, calc(var(--cell) * 1.25));
  }
  .face img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }

  /* 播放条 */
  .player {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-top: 8px;
    padding: 4px 6px;
    background: var(--bg-2);
    box-shadow: inset 0 0 0 1px var(--line);
  }
  .pp,
  .rs {
    flex: none;
    display: grid;
    place-items: center;
    width: 26px;
    height: 24px;
    color: var(--fg-2);
  }
  .pp {
    color: var(--bg-0);
    background: var(--mint);
  }
  .pp:hover {
    filter: brightness(1.1);
  }
  .rs:hover {
    color: var(--fg-1);
  }
  .lp {
    flex: none;
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 1px 6px;
    font-size: var(--fs-xs);
    color: var(--fg-3);
  }
  .lp:hover {
    color: var(--fg-1);
  }
  .lp.on {
    color: var(--mint);
    box-shadow: inset 0 0 0 1px rgb(var(--mint-rgb) / 0.55);
  }
  .rng {
    flex: 1;
    min-width: 0;
    accent-color: var(--mint);
  }
  .spd {
    flex: none;
    display: flex;
    gap: 1px;
  }
  .spd button {
    padding: 1px 6px;
    font-size: var(--fs-xs);
    font-variant-numeric: tabular-nums;
    color: var(--fg-3);
  }
  .spd button.on {
    color: var(--fg-1);
    background: var(--bg-4);
    box-shadow: inset 0 -2px 0 var(--mint);
  }
  .note {
    margin: 6px 0 0;
    font-size: var(--fs-sm);
    color: var(--fg-4);
  }
</style>
