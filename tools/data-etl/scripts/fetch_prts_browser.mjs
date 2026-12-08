import { chromium } from 'playwright'
import { createHash } from 'node:crypto'
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../../..')
const outDir = process.env.PRTS_REVIEW_DIR || path.join(root, 'tools/data-etl/review')
const rawDir = path.join(outDir, 'raw')
const textDir = path.join(outDir, 'text')
const shotDir = path.join(outDir, 'screenshots')

const targets = JSON.parse(await readFile(path.join(root, 'tools/data-etl/prts-pages.json'), 'utf8'))
const expectedRevisions = process.env.PRTS_EXPECTED_REVISIONS
  ? new Map(JSON.parse(await readFile(process.env.PRTS_EXPECTED_REVISIONS, 'utf8')).pages.map((page) => [page.title, page.revid]))
  : null

const browserCandidates = [
  process.env.PRTS_BROWSER_PATH,
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge',
].filter(Boolean)

const sha256 = (value) => createHash('sha256').update(value).digest('hex')

async function findBrowserPath() {
  for (const candidate of browserCandidates) {
    try {
      await readFile(candidate)
      return candidate
    } catch {
      continue
    }
  }
  throw new Error('未找到可用桌面浏览器，请设置 PRTS_BROWSER_PATH。')
}

function wikiTitle(url) {
  return decodeURIComponent(new URL(url).pathname.replace(/^\/w\//, '')).replaceAll('_', ' ')
}

async function alignWithPreflight(page, target) {
  const browserRevisionId = await page.evaluate(() => {
    const link = [...document.querySelectorAll('a[href*="oldid="]')]
      .map((entry) => entry.href).find((href) => /[?&]oldid=\d+/.test(href))
    return link ? Number(new URL(link).searchParams.get('oldid')) : null
  })
  const expected = expectedRevisions?.get(wikiTitle(target.url))
  if (expected == null || browserRevisionId === expected)
    return { method: 'browser', browserRevisionId }
  if (browserRevisionId != null && browserRevisionId > expected)
    throw new Error(`${target.title} 在预检后更新为 ${browserRevisionId}，请重新预检`)

  // PRTS can serve stale HTML after its revision API has advanced. Pin the
  // official parsed text to the preflight revision and keep the stale page for review.
  const api = await page.evaluate(async (revision) => {
    const params = new URLSearchParams({ action: 'parse', oldid: String(revision),
      prop: 'text|revid|title', format: 'json' })
    const url = `/api.php?${params}`
    const response = await fetch(url, { cache: 'no-store' })
    if (!response.ok) throw new Error(`PRTS parse API HTTP ${response.status}`)
    const result = (await response.json()).parse
    return { url: new URL(url, location.origin).href, revisionId: result?.revid,
      title: result?.title, html: result?.text?.['*'] }
  }, expected)
  if (api.revisionId !== expected || api.title !== wikiTitle(target.url) ||
      typeof api.html !== 'string' || !api.html.includes('mw-parser-output'))
    throw new Error(`${target.title} 的 API 正文与预检修订不符`)
  const staleHtml = await page.content()
  await writeFile(path.join(rawDir, `${target.id}.browser-stale.html`), staleHtml)
  await page.evaluate((html) => {
    const content = document.querySelector('.mw-parser-output')
    if (!content) throw new Error('PRTS 网页缺少正文容器')
    content.outerHTML = html
    document.documentElement.dataset.prtsCaptureMethod = 'api-parse-pinned'
    document.querySelectorAll('.mw-collapsible-content').forEach((element) => {
      element.style.display = 'block'
    })
  }, api.html)
  return { method: 'api-parse-pinned', browserRevisionId,
    revisionId: api.revisionId, apiSourceUrl: api.url,
    browserStaleHtmlSha256: sha256(staleHtml) }
}

async function extractPage(page, target, status, source = { method: 'browser', browserRevisionId: null }) {
  if (target.expandAll && source.method !== 'api-parse-pinned') {
    await page.evaluate(() => {
      document
        .querySelectorAll('.mw-collapsible-toggle.mw-collapsible-toggle-collapsed')
        .forEach((button) => button.click())
      document.querySelector('.AKCollapse-button-all')?.click()
    })
    await page.waitForTimeout(900)
  }

  const data = await page.evaluate(() => {
    const content = document.querySelector('.mw-parser-output') || document.body
    const oldid = [...document.querySelectorAll('a')]
      .map((link) => link.href)
      .find((href) => /[?&]oldid=\d+/.test(href))
    return {
      title: document.title,
      finalUrl: location.href,
      text: content.innerText,
      html: document.documentElement.outerHTML,
      lastModified: document.querySelector('#footer-info-lastmod')?.textContent?.trim() || null,
      revisionId: oldid ? Number(new URL(oldid).searchParams.get('oldid')) : null,
      headings: [...content.querySelectorAll('h2, h3, h4')]
        .map((heading) => heading.textContent?.trim())
        .filter(Boolean),
      tableCount: content.querySelectorAll('table').length,
    }
  })
  if (source.method === 'api-parse-pinned') data.revisionId = source.revisionId

  if (target.id === 'covenant-report') {
    data.covenants = await page.evaluate(() => {
      const tables = [...document.querySelectorAll('.mw-parser-output table')]
      return tables
        .filter((table) => !table.classList.contains('mw-collapsible'))
        .map((table) => {
          const text = table.innerText
          const firstRow = table.querySelector('tr')?.innerText || text
          const memberTable = table.querySelector('table.mw-collapsible')
          const members = memberTable
            ? [...memberTable.querySelectorAll('a[title]')]
                .map((link) => ({
                  name: link.getAttribute('title') || link.textContent?.trim() || '',
                  url: new URL(link.href, location.origin).href,
                }))
                .filter(
                  (member, index, all) =>
                    member.name && all.findIndex((item) => item.name === member.name) === index,
                )
            : []
          return {
            name:
              firstRow
                .split('\n')
                .map((line) => line.trim())
                .find(Boolean) || '',
            activationRequired: Number(firstRow.match(/激活所需人数\s+(\d+)/)?.[1] || 0),
            members,
            text,
          }
        })
    })
  }

  if (target.id === 'operator-database') {
    data.operators = await page.evaluate(() => {
      return [...document.querySelectorAll('.mw-parser-output table')].flatMap((table) => {
        const tier = table.querySelector('th')?.innerText.match(/[ⅠⅡⅢⅣⅤⅥ]阶干员/)?.[0] || ''
        return [...table.querySelectorAll('tr')]
          .map((row) => {
            const cells = [...row.querySelectorAll('td')]
            const link = cells[0]?.querySelector('a[title]')
            if (!link || cells.length < 3) return null
            return {
              tier,
              name: link.getAttribute('title') || link.textContent?.trim() || '',
              url: new URL(link.href, location.origin).href,
              covenants: cells[1]?.innerText.trim() || '',
              traits: cells[2]?.innerText.trim() || '',
            }
          })
          .filter(Boolean)
      })
    })
  }

  if (target.id === 'strategy-report') {
    data.strategyTableCount = await page.locator('.mw-parser-output table').count()
  }

  const fetchedAt = new Date().toISOString()
  const htmlHash = sha256(data.html)
  const textHash = sha256(data.text)
  const markdown = `---\ntitle: ${JSON.stringify(target.title)}\nsource: ${JSON.stringify(data.finalUrl)}\nrevision: ${data.revisionId ?? 'null'}\ncapture_method: ${source.method}\nbrowser_revision: ${source.browserRevisionId ?? 'null'}\napi_source: ${JSON.stringify(source.apiSourceUrl ?? null)}\nfetched_at: ${JSON.stringify(fetchedAt)}\nhtml_sha256: ${htmlHash}\ntext_sha256: ${textHash}\n---\n\n# ${target.title}\n\n> 来源：${data.finalUrl}\n> 页面修订：${data.revisionId ?? '未获取'}\n> 正文取得方式：${source.method === 'api-parse-pinned' ? `PRTS API 固定修订（普通网页仍为 ${source.browserRevisionId ?? '未知'}；[API 正文](${source.apiSourceUrl})）` : 'PRTS 普通网页'}\n> 抓取时间：${fetchedAt}\n\n${data.text}\n`

  await Promise.all([
    writeFile(path.join(rawDir, `${target.id}.html`), data.html),
    writeFile(path.join(textDir, `${target.id}.md`), markdown),
    writeFile(path.join(textDir, `${target.id}.txt`), data.text),
  ])
  await page.screenshot({
    path: path.join(shotDir, `${target.id}.png`),
    fullPage: false,
  })

  return {
    id: target.id,
    title: target.title,
    status,
    finalUrl: data.finalUrl,
    revisionId: data.revisionId,
    captureMethod: source.method,
    browserRevisionId: source.browserRevisionId,
    apiSourceUrl: source.apiSourceUrl ?? null,
    browserStaleHtmlSha256: source.browserStaleHtmlSha256 ?? null,
    lastModified: data.lastModified,
    fetchedAt,
    htmlSha256: htmlHash,
    textSha256: textHash,
    headings: data.headings,
    tableCount: data.tableCount,
    covenants: data.covenants,
    operators: data.operators,
    strategyTableCount: data.strategyTableCount,
    files: {
      html: `raw/${target.id}.html`,
      markdown: `text/${target.id}.md`,
      text: `text/${target.id}.txt`,
      screenshot: `screenshots/${target.id}.png`,
    },
  }
}

async function fetchTorappu() {
  const gamedataUrl = 'https://torappu.prts.wiki/gamedata/latest/excel/gamedata_const.json'
  const activityUrl = 'https://torappu.prts.wiki/gamedata/latest/excel/activity_table.json'
  const [gamedataResponse, activityResponse] = await Promise.all([
    fetch(gamedataUrl),
    fetch(activityUrl),
  ])
  if (!gamedataResponse.ok || !activityResponse.ok) {
    throw new Error('Torappu 数据抓取失败。')
  }
  const [gamedataText, activityText] = await Promise.all([
    gamedataResponse.text(),
    activityResponse.text(),
  ])
  const gamedata = JSON.parse(gamedataText)
  const activity = JSON.parse(activityText)
  const gamedataHash = sha256(gamedataText)
  const activityHash = sha256(activityText)
  const snapshotId = `${gamedata.dataVersion}-${gamedataHash.slice(0, 12)}`
  const snapshotDir = path.join(rawDir, 'torappu', snapshotId)
  await mkdir(snapshotDir, { recursive: true })
  await Promise.all([
    writeFile(path.join(snapshotDir, 'gamedata_const.json'), gamedataText),
    writeFile(path.join(snapshotDir, 'activity_table.json'), activityText),
  ])

  const findAutoChessData = (value) => {
    if (!value || typeof value !== 'object') return null
    if (value.bondInfoDict && value.bandDataDict) return value
    for (const child of Object.values(value)) {
      const found = findAutoChessData(child)
      if (found) return found
    }
    return null
  }

  const autoChessData = findAutoChessData(activity)
  if (!autoChessData) throw new Error('Torappu activity_table 中未找到 autoChessData。')

  return {
    dataVersion: gamedata.dataVersion,
    seasonId: Object.keys(autoChessData.versionInfoDict || {})[0] ?? null,
    versionInfo: autoChessData.versionInfoDict ?? null,
    bonds: Object.values(autoChessData.bondInfoDict).map((bond) => ({
      id: bond.bondId,
      name: bond.name,
    })),
    strategyCount: Object.keys(autoChessData.bandDataDict || {}).length,
    source: {
      gamedata: gamedataUrl,
      activity: activityUrl,
      gamedataSha256: gamedataHash,
      activitySha256: activityHash,
      snapshotId,
      snapshotDir: `raw/torappu/${snapshotId}`,
    },
  }
}

function latestUpdateNotice(text) {
  const lines = text.split('\n').map((line) => line.trim()).filter(Boolean)
  const start = lines.findIndex((line) => /^20\d{2}\/\d{2}\/\d{2}\b/.test(line))
  if (start < 0) return null
  const endOffset = lines.slice(start + 1).findIndex((line) => /^20\d{2}\/\d{2}\/\d{2}\b/.test(line))
  const end = endOffset < 0 ? lines.length : start + 1 + endOffset
  return {
    title: lines[start],
    date: lines[start].slice(0, 10),
    hasUnknownValues: lines.slice(start, end).some((line) => /[?？]/.test(line)),
  }
}

function buildComparison(prtsPages, torappu, updateLogText) {
  const covenantPage = prtsPages.find((page) => page.id === 'covenant-report')
  const updateLogPage = prtsPages.find((page) => page.id === 'update-log')
  const prtsBonds = (covenantPage?.covenants || []).map((bond) => bond.name)
  const torappuBonds = torappu.bonds.map((bond) => bond.name)
  const onlyInTorappu = torappuBonds.filter((name) => !prtsBonds.includes(name))
  const onlyInPrts = prtsBonds.filter((name) => !torappuBonds.includes(name))
  const lateranoEvidence = updateLogText
    .split('\n')
    .map((line) => line.trim())
    .find((line) => line.includes('轮替：拉特兰'))
  const latestUpdate = latestUpdateNotice(updateLogText)

  return {
    generatedAt: new Date().toISOString(),
    prts: {
      covenantCount: prtsBonds.length,
      covenantNames: prtsBonds,
      strategyTableCount: covenantPage
        ? prtsPages.find((page) => page.id === 'strategy-report')?.strategyTableCount
        : null,
      operatorCount:
        prtsPages.find((page) => page.id === 'operator-database')?.operators?.length ?? null,
      sourceRevision: covenantPage?.revisionId ?? null,
      updateLogRevision: updateLogPage?.revisionId ?? null,
      lateranoRotationEvidence: lateranoEvidence || null,
      latestUpdate,
      pendingUpdate: latestUpdate?.hasUnknownValues ?? false,
    },
    torappu,
    diff: {
      onlyInTorappu,
      onlyInPrts,
    },
  }
}

function escapeHtml(value) {
  return String(value)
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
}

function buildCovenantMembersMarkdown(pages) {
  const covenants = pages.find((page) => page.id === 'covenant-report')?.covenants || []
  return (
    `# PRTS 盟约与成员稿\n\n` +
    covenants
      .map(
        (bond) =>
          `## ${bond.name}\n\n` +
          `- 激活所需人数：${bond.activationRequired}\n` +
          `- 成员：${bond.members.map((member) => member.name).join('、') || '未获取'}\n\n` +
          `${bond.text}\n`,
      )
      .join('\n')
  )
}

function buildOperatorsMarkdown(pages) {
  const operators = pages.find((page) => page.id === 'operator-database')?.operators || []
  return (
    `# PRTS 干员数据库稿\n\n` +
    `共解析 ${operators.length} 条干员记录。\n\n` +
    operators
      .map(
        (operator) =>
          `## ${operator.tier} ${operator.name}\n\n` +
          `- 盟约：${operator.covenants.replaceAll('\n', '、')}\n` +
          `- 特质：\n\n${operator.traits}\n`,
      )
      .join('\n')
  )
}

function buildReviewHtml(manifest, comparison) {
  const rows = manifest.pages
    .map(
      (page) => `<tr>
        <td><strong>${escapeHtml(page.title)}</strong><br><span class="muted">rev. ${page.revisionId ?? '未获取'}</span></td>
        <td>${page.tableCount}</td>
        <td><a href="${page.files.markdown}">可读稿</a> · <a href="${page.files.text}">纯文本</a> · <a href="${page.files.html}">原始 HTML</a> · <a href="${page.files.screenshot}">截图</a></td>
        <td><a href="${escapeHtml(page.finalUrl)}" target="_blank" rel="noreferrer">PRTS 原页</a></td>
      </tr>`,
    )
    .join('\n')

  const covenantRows = (
    manifest.pages.find((page) => page.id === 'covenant-report')?.covenants || []
  )
    .map(
      (bond) =>
        `<tr><td>${escapeHtml(bond.name)}</td><td>${bond.activationRequired}</td><td>${comparison.diff.onlyInTorappu.includes(bond.name) ? '仅 Torappu' : comparison.diff.onlyInPrts.includes(bond.name) ? '仅 PRTS' : '双方一致'}</td></tr>`,
    )
    .join('\n')

  return `<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>PRTS 抓取审阅稿 · 卫戍协议平台</title>
    <style>
      :root { color-scheme: light; font-family: Inter, "PingFang SC", "Microsoft YaHei", system-ui, sans-serif; color: #1d2a32; background: #f4f1e8; }
      * { box-sizing: border-box; }
      body { margin: 0; }
      main { width: min(1120px, calc(100% - 32px)); margin: 0 auto; padding: 40px 0 64px; }
      h1 { margin: 0 0 8px; font-size: clamp(30px, 5vw, 46px); letter-spacing: -0.04em; }
      h2 { margin-top: 36px; font-size: 20px; }
      p { line-height: 1.7; }
      a { color: #a84028; text-underline-offset: 3px; }
      .muted { color: #6d6a61; font-size: 12px; }
      .notice { margin: 24px 0; padding: 16px 18px; border-left: 4px solid #a84028; background: #fbf8ef; }
      .grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin: 24px 0; }
      .metric { padding: 16px; border: 1px solid #c9c2b3; background: #fbf8ef; }
      .metric strong { display: block; font-size: 30px; }
      .metric span { color: #6d6a61; font-size: 12px; }
      table { width: 100%; border-collapse: collapse; background: #fbf8ef; }
      th, td { padding: 12px 10px; border-bottom: 1px solid #d8d1c3; text-align: left; vertical-align: top; }
      th { font-size: 12px; color: #6d6a61; }
      code { font-family: "SFMono-Regular", Consolas, monospace; font-size: 12px; }
      @media (max-width: 720px) { .grid { grid-template-columns: 1fr; } table { display: block; overflow-x: auto; } }
    </style>
  </head>
  <body>
    <main>
      <p class="muted">卫戍协议平台 · 本地证据包</p>
      <h1>PRTS 抓取审阅稿</h1>
      <p>本页由桌面 Chrome 实际访问 PRTS 后生成。原始 HTML、可读 Markdown、纯文本与首屏截图均保存在本目录，可直接打开核对。</p>
      <div class="notice">
        <strong>时效性结论：</strong>PRTS 当前盟约报告为 <code>${comparison.prts.covenantCount}</code> 个盟约；Torappu <code>latest ${escapeHtml(comparison.torappu.dataVersion)}</code> 为 <code>${comparison.torappu.bonds.length}</code> 个。
        Torappu 多出：<strong>${escapeHtml(comparison.diff.onlyInTorappu.join('、') || '无')}</strong>。PRTS 更新记录明确写着“${escapeHtml(comparison.prts.lateranoRotationEvidence || '未获取')}”，说明 Torappu 的 latest 数据不能直接视为当前规程权威数据。
        ${comparison.prts.latestUpdate ? `<br><strong>最近公告：</strong><code>${escapeHtml(comparison.prts.latestUpdate.title)}</code>。${comparison.prts.latestUpdate.hasUnknownValues ? '仍有未定数值，先等 PRTS 补齐。' : '公告已有具体数值；须对照资料页审核后才能更新计算规则。'}` : ''}
      </div>
      <div class="grid">
        <div class="metric"><strong>${comparison.prts.covenantCount}</strong><span>PRTS 当前盟约</span></div>
        <div class="metric"><strong>${comparison.torappu.bonds.length}</strong><span>Torappu latest 盟约</span></div>
        <div class="metric"><strong>${comparison.prts.strategyTableCount ?? '未获取'}</strong><span>PRTS 策略表数量</span></div>
      </div>
      <h2>抓取页面</h2>
      <table>
        <thead><tr><th>页面</th><th>表格数</th><th>本地文件</th><th>在线来源</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <h2>盟约对账</h2>
      <table>
        <thead><tr><th>PRTS 盟约</th><th>激活人数</th><th>状态</th></tr></thead>
        <tbody>${covenantRows}</tbody>
      </table>
      <h2>复核入口</h2>
      <ul>
        <li><a href="manifest.json">抓取清单与 SHA-256</a></li>
        <li><a href="comparison.json">PRTS / Torappu 结构化差异</a></li>
        <li><a href="extracts.json">盟约与干员结构化提取</a></li>
        <li><a href="covenant-members.md">盟约成员可读稿</a></li>
        <li><a href="operators.md">干员数据库可读稿</a></li>
        <li><a href="抓取摘要.md">文字版抓取摘要</a></li>
      </ul>
      <p class="muted">生成时间：${escapeHtml(manifest.generatedAt)} · 浏览器：${escapeHtml(manifest.browser)}</p>
    </main>
  </body>
</html>`
}

async function main() {
  await Promise.all([
    mkdir(rawDir, { recursive: true }),
    mkdir(textDir, { recursive: true }),
    mkdir(shotDir, { recursive: true }),
  ])
  const executablePath = await findBrowserPath().catch(() => undefined)
  const browser = await chromium.launch({
    headless: true,
    ...(executablePath ? { executablePath } : {}),
    args: ['--disable-blink-features=AutomationControlled'],
  })
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1000 },
    locale: 'zh-CN',
    userAgent:
      'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
  })

  const pages = []
  try {
    for (const target of targets) {
      await rm(path.join(rawDir, `${target.id}.browser-stale.html`), { force: true })
      for (let attempt = 1; attempt <= 3; attempt++) {
        const page = await context.newPage()
        try {
          // PRTS 正文是服务端 HTML。外部图片或脚本卡住时不应一直等整页 load。
          const response = await page.goto(target.url, { waitUntil: 'domcontentloaded', timeout: 40_000 })
          await page.waitForSelector('.mw-parser-output', { timeout: 20_000 })
          await page.waitForTimeout(800)
          const status = response?.status() ?? 0
          if (status < 200 || status >= 400) throw new Error(`${target.title} 返回 HTTP ${status}`)
          const source = await alignWithPreflight(page, target)
          const captured = await extractPage(page, target, status, source)
          pages.push(captured)
          console.log(
            `${target.title}: HTTP ${status}, rev. ${captured.revisionId ?? '?'}, ${captured.tableCount} tables`,
          )
          break
        } catch (error) {
          if (attempt === 3) throw error
          console.warn(`${target.title} 第 ${attempt} 次抓取未完成，稍后重试：${error.message}`)
          await new Promise((resolve) => setTimeout(resolve, attempt * 2000))
        } finally {
          await page.close()
        }
      }
    }
  } finally {
    await browser.close()
  }

  const torappu = await fetchTorappu()
  const updateLogText = await readFile(path.join(textDir, 'update-log.txt'), 'utf8')
  const comparison = buildComparison(pages, torappu, updateLogText)
  const manifest = {
    generatedAt: new Date().toISOString(),
    browser: executablePath,
    pages,
  }

  await Promise.all([
    writeFile(path.join(outDir, 'manifest.json'), `${JSON.stringify(manifest, null, 2)}\n`),
    writeFile(path.join(outDir, 'comparison.json'), `${JSON.stringify(comparison, null, 2)}\n`),
    writeFile(path.join(outDir, 'covenant-members.md'), buildCovenantMembersMarkdown(pages)),
    writeFile(path.join(outDir, 'operators.md'), buildOperatorsMarkdown(pages)),
    writeFile(
      path.join(outDir, 'extracts.json'),
      `${JSON.stringify(
        {
          covenants: pages.find((page) => page.id === 'covenant-report')?.covenants || [],
          operators: pages.find((page) => page.id === 'operator-database')?.operators || [],
        },
        null,
        2,
      )}\n`,
    ),
    writeFile(path.join(outDir, 'index.html'), buildReviewHtml(manifest, comparison)),
    writeFile(
      path.join(outDir, '抓取摘要.md'),
      `# PRTS 抓取摘要\n\n` +
        `- 抓取时间：${manifest.generatedAt}\n` +
        `- 浏览器：${manifest.browser}\n` +
        `- PRTS 当前盟约：${comparison.prts.covenantCount}\n` +
        `- PRTS 当前策略表：${comparison.prts.strategyTableCount ?? '未获取'}\n` +
        `- PRTS 干员记录：${comparison.prts.operatorCount ?? '未获取'}\n` +
        `- Torappu 数据版本：${torappu.dataVersion}\n` +
        `- Torappu 盟约：${torappu.bonds.length}\n` +
        `- Torappu 独有：${comparison.diff.onlyInTorappu.join('、') || '无'}\n` +
        `- PRTS 独有：${comparison.diff.onlyInPrts.join('、') || '无'}\n` +
        `- 拉特兰轮替证据：${comparison.prts.lateranoRotationEvidence || '未获取'}\n` +
        `- 最近公告：${comparison.prts.latestUpdate ? `${comparison.prts.latestUpdate.title}；${comparison.prts.latestUpdate.hasUnknownValues ? '仍有未定数值' : '已有具体数值，计算规则待核对'}` : '未获取'}\n\n` +
        `结论：Torappu latest 与 PRTS 当前规程页面存在实体差异，不能直接覆盖权威语义数据。\n`,
    ),
  ])

  console.log(
    `PRTS ${comparison.prts.covenantCount} covenants; Torappu ${torappu.dataVersion} ${torappu.bonds.length} covenants`,
  )
  console.log(`Only in Torappu: ${comparison.diff.onlyInTorappu.join(', ') || 'none'}`)
  console.log(`Review: ${path.join(outDir, 'index.html')}`)
}

main().catch((error) => {
  console.error(error)
  process.exitCode = 1
})
