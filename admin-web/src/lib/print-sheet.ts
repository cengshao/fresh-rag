/**
 * 纸质核验单：把本地缓存名单渲染成可直接打印的 A4 页面。
 *
 * 为什么放在前端而不是后端出 PDF：
 * 1. 现场断网时也要能打——数据本来就在 localStorage 里；
 * 2. 不引入 reportlab/weasyprint 这类依赖，浏览器自带打印即 PDF；
 * 3. 打印样式可控（分页、表头重复、签字列宽度）。
 */

import type { RosterStudent } from './offline-roster'

function esc(text: string): string {
  return String(text ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

export interface SheetMeta {
  schoolName: string
  campusName?: string
  generatedAt?: string
}

/** 按院系分组，院系内按学号排序；未分配院系排最后 */
function groupByDept(items: RosterStudent[]): Map<string, RosterStudent[]> {
  const map = new Map<string, RosterStudent[]>()
  for (const item of [...items].sort((a, b) => a.student_no.localeCompare(b.student_no))) {
    const key = item.department_name || '未分配院系'
    if (!map.has(key)) map.set(key, [])
    map.get(key)!.push(item)
  }
  return new Map([...map.entries()].sort((a, b) => a[0].localeCompare(b[0], 'zh-CN')))
}

export function buildSheetHtml(items: RosterStudent[], meta: SheetMeta): string {
  const groups = groupByDept(items)
  const printedAt = new Date().toLocaleString('zh-CN', { hour12: false })

  const sections = [...groups.entries()]
    .map(([dept, list]) => {
      const rows = list
        .map(
          (s, i) => `
          <tr>
            <td class="idx">${i + 1}</td>
            <td class="no">${esc(s.student_no)}</td>
            <td class="name">${esc(s.name)}</td>
            <td>${esc(s.class_name || '—')}</td>
            <td>${esc(s.dorm_name || '—')} ${esc(s.room_no || '')}</td>
            <td class="nodes">${s.nodes.map((n) => esc(n.name)).join('、') || '—'}</td>
            <td class="sign"></td>
            <td class="sign"></td>
          </tr>`,
        )
        .join('')

      return `
      <section class="dept">
        <h2>${esc(dept)} <span class="count">共 ${list.length} 人</span></h2>
        <table>
          <thead>
            <tr>
              <th class="idx">#</th>
              <th class="no">学号</th>
              <th class="name">姓名</th>
              <th>班级</th>
              <th>宿舍</th>
              <th class="nodes">待核验环节</th>
              <th class="sign">学生签字</th>
              <th class="sign">核验人</th>
            </tr>
          </thead>
          <tbody>${rows}</tbody>
        </table>
      </section>`
    })
    .join('')

  return `<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>${esc(meta.schoolName)} · 现场核验单</title>
<style>
  @page { size: A4; margin: 14mm 10mm; }
  * { box-sizing: border-box; }
  body { font-family: "PingFang SC", "Microsoft YaHei", SimSun, sans-serif; color: #111; margin: 0; }
  header { display: flex; align-items: flex-end; justify-content: space-between; border-bottom: 1.5px solid #111; padding-bottom: 6px; }
  header h1 { font-size: 17px; margin: 0; letter-spacing: .5px; }
  header .sub { font-size: 10px; color: #555; margin-top: 3px; }
  header .meta { font-size: 9.5px; color: #555; text-align: right; line-height: 1.6; }
  .tip { font-size: 9px; color: #666; margin: 6px 0 10px; }
  .dept { margin-bottom: 12px; break-inside: auto; }
  .dept h2 { font-size: 12px; margin: 0 0 4px; padding: 3px 0; border-left: 3px solid #111; padding-left: 6px; }
  .dept h2 .count { font-weight: 400; font-size: 10px; color: #666; margin-left: 6px; }
  table { width: 100%; border-collapse: collapse; font-size: 9.5px; }
  th, td { border: .6px solid #999; padding: 3px 4px; text-align: left; vertical-align: middle; }
  th { background: #f0f0f0; font-weight: 600; }
  thead { display: table-header-group; }  /* 跨页时表头重复 */
  tr { break-inside: avoid; }
  .idx { width: 22px; text-align: center; color: #666; }
  .no { width: 78px; font-variant-numeric: tabular-nums; }
  .name { width: 56px; }
  .nodes { width: 110px; }
  .sign { width: 74px; height: 20px; }
  @media print { .dept { break-inside: avoid; } }
</style>
</head>
<body>
  <header>
    <div>
      <h1>${esc(meta.schoolName)} 新生报到现场核验单</h1>
      <div class="sub">${meta.campusName ? esc(meta.campusName) + ' · ' : ''}纸质兜底流程：核验人核对证件后签字，事后由辅导员在系统内补录</div>
    </div>
    <div class="meta">
      打印时间：${esc(printedAt)}<br />
      合计：${items.length} 人 / ${groups.size} 个院系
    </div>
  </header>
  <p class="tip">
    说明：本单用于网络中断或设备故障时的现场核验；「待核验环节」为空表示该校系统内已全部核验完成；
    签字后请按院系归档，避免个人信息外流。
  </p>
  ${sections || '<p style="padding:20px;text-align:center;color:#666">本地名单为空，请先在联网状态下打开核验台完成缓存</p>'}
</body>
</html>`
}

/** 打开新窗口并唤起打印；被浏览器拦截时返回 false */
export function printSheet(items: RosterStudent[], meta: SheetMeta): boolean {
  const win = window.open('', '_blank', 'width=900,height=1200')
  if (!win) return false
  win.document.write(buildSheetHtml(items, meta))
  win.document.close()
  win.focus()
  // 等样式应用后再唤起打印，否则部分浏览器会打出空白页
  window.setTimeout(() => win.print(), 350)
  return true
}
