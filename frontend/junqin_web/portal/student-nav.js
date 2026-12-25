const glyphs={
  overview:'M3 10 12 3l9 7v9a2 2 0 0 1-2 2h-5v-7h-4v7H5a2 2 0 0 1-2-2Z',
  applications:'M5 3h10l4 4v14H5zM14 3v5h5M8 12h8M8 16h5',
  academic:'m2 9 10-5 10 5-10 5zM6 11v5q6 5 12 0v-5M22 9v7',
  fees:'M3 8V6q0-2 2-2h12v4M4 8h15q2 0 2 2v9q0 1-2 1H5q-2 0-2-2V8zm17 4h-5a2 2 0 0 0 0 4h5',
  care:'M12 21C9 18 2 14 2 8.7 2 3.2 8.4 1.5 12 6c3.6-4.5 10-2.8 10 2.7C22 14 15 18 12 21Z M6 12h3l2-3 2 6 2-3h3',
  administration:'M5 5h14q2 0 2 2v13H3V7q0-2 2-2ZM8 5V3h8v2M3 10q9 4 18 0M10 12v2h4v-2',
  life:'M12 21v-5Q12 6 21 5q0 11-9 11ZM12 14Q3 14 3 4q9 1 9 10ZM6 21h12',
  forum:'M16 13H9l-5 4v-4H2V4h14zM9 16v1h6l5 4v-4h2V8h-3M6 8.5h.2m3 0h.2m3 0h.2',
  scores:'M5 20v-6m7 6V4m7 16V9',
  progress:'M4 5h16M4 12h16M4 19h16M7 3v4m9 3v4m-6 3v4',
  globe:'M21 12a9 9 0 1 0-18 0 9 9 0 1 0 18 0M3 12h18M12 3c-5 4.5-5 13.5 0 18 5-4.5 5-13.5 0-18Z',
  external:'M7 17 17 7M7 7h10v10'
}

// 导航只消费已经通过模块权限和 capability 检查的入口。
export function navigationItems(pages, links, current) {
  const section=({leave:'administration',feedback:'administration',scores:'academic',progress:'applications'})[current] || current
  const desktop=pages.filter(([key])=>key!=='butler').map(([key,title])=>({
    key, title:key==='overview'?'首页':title, active:key===section
  }))
  const service=links.some(([key])=>key===current)?current:section
  const services=[
    ...desktop.filter(item=>item.key!=='overview'),
    ...links.map(([key,title])=>({key,title}))
  ].map(item=>({...item,active:item.key===service}))
  const mobileKey=['overview','applications'].includes(current)?current:'services'
  return {desktop,services,mobileKey}
}

export function navGlyph(key) {
  const ns='http://www.w3.org/2000/svg'
  const svg=document.createElementNS(ns,'svg')
  svg.setAttribute('viewBox','0 0 24 24')
  svg.setAttribute('class','sd-nav-icon')
  svg.setAttribute('aria-hidden','true')
  const path=document.createElementNS(ns,'path')
  path.setAttribute('d',glyphs[key] || glyphs.applications)
  svg.append(path)
  return svg
}
