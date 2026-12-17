# -*- coding: utf-8 -*-
import re, html, io

SRC = r'开发引导new.md'
OUT = r'开发引导手册.html'

raw = io.open(SRC, encoding='utf-8').read()
lines = raw.split('\n')

COUNTS = {'tables': 0, 'code': 0}

def esc(s):
    return html.escape(s)

def inline(s):
    parts = s.split('`')
    out = []
    for i, p in enumerate(parts):
        if i % 2 == 1:
            out.append('<code>' + html.escape(p) + '</code>')
        else:
            p2 = html.escape(p)
            p2 = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', p2)
            out.append(p2)
    return ''.join(out)

def parse_table(rows):
    def cells(row):
        r = row.strip()
        if r.startswith('|'): r = r[1:]
        if r.endswith('|'): r = r[:-1]
        return [c.strip() for c in r.split('|')]
    header = cells(rows[0])
    body = []
    for r in rows[1:]:
        c = cells(r)
        if all(re.fullmatch(r':?-{2,}:?', x) for x in c):
            continue
        body.append(c)
    COUNTS['tables'] += 1
    o = ['<div class="table-wrap"><table><thead><tr>']
    for h in header:
        o.append('<th>' + inline(h) + '</th>')
    o.append('</tr></thead><tbody>')
    for row in body:
        o.append('<tr>')
        for c in row:
            o.append('<td>' + inline(c) + '</td>')
        o.append('</tr>')
    o.append('</tbody></table></div>')
    return ''.join(o)

def block_parser(ls):
    out = []
    i = 0
    n = len(ls)
    while i < n:
        line = ls[i]
        s = line.strip()
        if not s:
            i += 1
            continue
        if s == '---':
            out.append('<hr class="divider">')
            i += 1
            continue
        if line.startswith('```'):
            lang = line[3:].strip().lower() or 'text'
            buf = []
            i += 1
            while i < n and not ls[i].startswith('```'):
                buf.append(ls[i]); i += 1
            i += 1
            code = '\n'.join(buf)
            if lang == 'mermaid':
                out.append(
                    '<div class="mb-label">技术架构图 · ARCHITECTURE</div>'
                    '<div class="arch">'
                    '  <div class="ab ad-frontend"><div class="ab-t">前端 / Web Chat</div>'
                    '    <div class="ab-d">Dify WebApp 或自建前端</div></div>'
                    '  <div class="aa"><span class="aa-arrow">▼</span></div>'
                    '  <div class="a-row">'
                    '    <div class="a-main">'
                    '      <div class="ab ad-platform"><div class="ab-t">Dify 平台 <em>LLM + Workflow</em></div>'
                    '        <div class="ab-d">负责：意图识别、对话生成、RAG 检索、工作流编排</div></div>'
                    '      <div class="aa"><span class="aa-arrow">▼</span>'
                    '        <span class="aa-label">模式 A · HTTP 调用（Dify 调 FastAPI）</span></div>'
                    '      <div class="ab ad-backend"><div class="ab-t">FastAPI 服务 <em>Python 后端</em></div>'
                    '        <div class="ab-d">业务数据增删改查、提供工具 API、回调通知、定时任务</div></div>'
                    '    </div>'
                    '    <div class="a-side"><div class="as-arrow">↑</div>'
                    '      <div class="as-txt">模式 B<br>FastAPI 主动调 Dify 的 Chat API</div></div>'
                    '  </div>'
                    '  <div class="aa"><span class="aa-arrow">▼</span></div>'
                    '  <div class="ab ad-database"><div class="ab-t">MySQL（及其他存储）</div>'
                    '    <div class="ab-d">db_init.sql 已建好 30 张表</div></div>'
                    '</div>'
                    '<details class="arch-src"><summary>查看 Mermaid 源码</summary><pre>' + esc(code) + '</pre></details>'
                )
            else:
                COUNTS['code'] += 1
                out.append('<div class="code-block"><div class="cb-head">'
                           '<span class="cb-lang">' + esc(lang) + '</span>'
                           '<button class="cb-copy" type="button">复制</button></div>'
                           '<pre><code>' + esc(code) + '</code></pre></div>')
            continue
        if line.strip().startswith('|'):
            rows = []
            while i < n and ls[i].strip().startswith('|'):
                rows.append(ls[i]); i += 1
            out.append(parse_table(rows))
            continue
        if line.startswith('>'):
            buf = []
            while i < n and ls[i].startswith('>'):
                t = re.sub(r'^>\s?', '', ls[i])
                buf.append(t); i += 1
            rawq = ' '.join(buf)
            cls = 'callout warn' if '⚠️' in rawq else 'callout'
            inner = '<br>'.join(inline(t) if t.strip() else '' for t in buf)
            out.append('<div class="' + cls + '">' + inner + '</div>')
            continue
        if re.match(r'^-\s', line):
            items = []
            while i < n and re.match(r'^-\s', ls[i]):
                items.append(re.sub(r'^-\s', '', ls[i])); i += 1
            out.append('<ul>' + ''.join('<li>' + inline(t) + '</li>' for t in items) + '</ul>')
            continue
        if re.match(r'^\d+\.\s', line):
            items = []
            while i < n and re.match(r'^\d+\.\s', ls[i]):
                items.append(re.sub(r'^\d+\.\s', '', ls[i])); i += 1
            out.append('<ol>' + ''.join('<li>' + inline(t) + '</li>' for t in items) + '</ol>')
            continue
        if line.startswith('#'):
            i += 1
            continue
        buf = [line]
        i += 1
        while i < n and ls[i].strip() and not ls[i].strip().startswith(('|', '>', '#', '-', '---')) and not re.match(r'^\d+\.\s', ls[i]) and not ls[i].startswith('```'):
            buf.append(ls[i]); i += 1
        out.append('<p>' + inline(''.join(buf)) + '</p>')
    return '\n'.join(out)

tokens = []
hero = []
cur = None
in_fence = False
for line in lines:
    if line.startswith('```'):
        in_fence = not in_fence
        if cur is None: hero.append(line)
        else: cur['lines'].append(line)
        continue
    if in_fence:
        if cur is None: hero.append(line)
        else: cur['lines'].append(line)
        continue
    m2 = re.match(r'^## (.+)', line)
    m3 = re.match(r'^### (.+)', line)
    if m2 or m3:
        if cur is not None: tokens.append(cur)
        cur = {'level': 2 if m2 else 3, 'title': (m2 or m3).group(1).strip(), 'lines': []}
    else:
        if cur is None: hero.append(line)
        else: cur['lines'].append(line)
if cur is not None: tokens.append(cur)

CN = ['壹','贰','叁','肆','伍','陆','柒','捌','玖','拾']
def h2_info(title):
    m = re.match(r'第\s*(\d+)\s*部分\s*(.*)', title)
    if m:
        n = int(m.group(1))
        return CN[n-1], '第 ' + m.group(1) + ' 部分 · PART ' + str(n).zfill(2), (m.group(2) or title)
    if title.startswith('开始之前'): return '序', 'PRELUDE · 序章', title
    if title.startswith('附录'): return '附', 'APPENDIX · 附录', title
    if title.startswith('收尾'): return '跋', 'AFTERWORD · 跋', title
    return '·', 'SECTION', title

sec_html = []
toc_html = []
n2 = n3 = 0
sec_idx = 0
sec_open = False
for t in tokens:
    if t['level'] == 2:
        if sec_open:
            sec_html.append('</section>')
        sec_open = True
        n2 += 1
        seal, kicker, disp_title = h2_info(t['title'])
        sec_id = 'sec-' + str(sec_idx)
        toc_html.append('<a class="toc-h2" href="#' + sec_id + '" data-sec="' + sec_id + '">'
                        '<span class="no">' + seal + '</span><span class="t">' + esc(disp_title) + '</span></a>')
        sec_html.append('<section class="chapter" id="' + sec_id + '">'
                        '<div class="ch-head"><div class="seal">' + seal + '</div>'
                        '<div class="ch-txt"><div class="ch-meta">' + kicker + '</div>'
                        '<h2>' + inline(t['title']) + '</h2></div></div>'
                        '<div class="ch-body">' + block_parser(t['lines']) + '</div>')
        sec_idx += 1
    else:
        n3 += 1
        m = re.match(r'^((?:\d+(?:\.\d+)*\.?)|(?:附录\s*[A-I]))\s*', t['title'])
        badge = m.group(1) if m else '·'
        sub_id = 'sec-' + str(sec_idx - 1) + '-' + str(n3)
        toc_html.append('<a class="toc-h3" href="#' + sub_id + '" data-sec="sec-' + str(sec_idx - 1) + '">'
                        '<span class="no">' + esc(badge) + '</span><span class="t">' + esc(t['title']) + '</span></a>')
        sec_html.append('<div class="sub-head" id="' + sub_id + '">'
                        '<span class="sh-badge">' + esc(badge) + '</span>'
                        '<h3>' + inline(t['title']) + '</h3></div>'
                        '<div class="sub-body">' + block_parser(t['lines']) + '</div>')

if sec_open:
    sec_html.append('</section>')

hero_html = block_parser([l for l in hero if not re.match(r'^# ', l)])
body_html = '\n'.join(sec_html)
toc_inner = '\n'.join(toc_html)
stats = f'{n2} 章 · {n3} 节 · {COUNTS["tables"]} 张表格 · {COUNTS["code"]} 段代码/模板'

tpl = r'''<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=ZCOOL+XiaoWei&family=Noto+Serif+SC:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500&display=swap');
:root{
  --bg:#f4f0e6; --bg-soft:#eae2d0; --card:#faf7ee; --ink:#26221a; --ink-soft:#6c6350;
  --line:#d6cab1; --accent:#2e5375; --accent-deep:#1d3a56; --gold:#9a7b2f;
  --code-bg:#fdfaf1; --shadow:rgba(60,50,25,.10); --glow:rgba(46,83,117,.09);
  --ad1:#e7f1f8; --ad1b:#4a84a8; --ad2:#f8ecdc; --ad2b:#b9854a; --ad3:#e4efe4; --ad3b:#4f8a58; --ad4:#f7e4e4; --ad4b:#a85656;
}
[data-theme="dark"]{
  --bg:#15130f; --bg-soft:#1f1b13; --card:#1d1912; --ink:#e8e0cf; --ink-soft:#a79b83;
  --line:#3a3325; --accent:#7ba3c7; --accent-deep:#a7c6e0; --gold:#c9a94f;
  --code-bg:#1a160f; --shadow:rgba(0,0,0,.45); --glow:rgba(123,163,199,.10);
  --ad1:#16222b; --ad1b:#6d9cc0; --ad2:#251f17; --ad2b:#c19459; --ad3:#1a241b; --ad3b:#79a882; --ad4:#261b1b; --ad4b:#bb6f6f;
}
*{box-sizing:border-box;margin:0;padding:0}
html{scroll-behavior:smooth}
body{
  background:var(--bg); color:var(--ink);
  font-family:'Noto Serif SC','Songti SC','STSong','SimSun',serif;
  line-height:1.85; font-size:16px;
  transition:background .4s ease,color .4s ease;
}
::selection{background:var(--accent);color:#fff}
body::after{
  content:""; position:fixed; inset:0; z-index:90; pointer-events:none; opacity:.04;
  background-image:url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='180' height='180'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2'/><feColorMatrix type='saturate' values='0'/></filter><rect width='100%25' height='100%25' filter='url(%23n)'/></svg>");
}
.mono{font-family:'IBM Plex Mono','SFMono-Regular',Consolas,monospace}
#progress{position:fixed;top:0;left:0;height:3px;width:0;background:var(--accent);z-index:100}
#themeBtn,#topBtn{
  position:fixed;z-index:99;width:42px;height:42px;border-radius:50%;
  border:1px solid var(--line);background:var(--card);color:var(--ink);font-size:17px;cursor:pointer;
  box-shadow:0 4px 14px var(--shadow);transition:transform .25s ease,border-color .25s ease;
}
#themeBtn{top:20px;right:20px}
#topBtn{bottom:28px;right:24px;opacity:0;pointer-events:none;transition:opacity .3s ease,transform .25s ease;font-family:'IBM Plex Mono',monospace}
#topBtn.show{opacity:1;pointer-events:auto}
#themeBtn:hover,#topBtn:hover{transform:scale(1.08);border-color:var(--accent)}

.masthead{
  padding:88px 32px 56px; text-align:center; position:relative;
  border-bottom:1px solid var(--line);
  background:linear-gradient(180deg,var(--bg-soft) 0%,transparent 46%),var(--bg);
}
.masthead .kicker{
  font-family:'IBM Plex Mono',monospace;font-size:12px;letter-spacing:.4em;
  color:var(--ink-soft);text-transform:uppercase;margin-bottom:24px;
}
.masthead h1{
  font-family:'ZCOOL XiaoWei','STKaiti','KaiTi',serif;
  font-size:clamp(36px,5vw,64px);font-weight:400;letter-spacing:.12em;line-height:1.25;
  display:inline-flex;align-items:center;gap:20px;
}
.masthead .seal-lg{
  width:58px;height:58px;flex:0 0 58px;border:2px solid var(--accent);color:var(--accent);
  display:grid;place-items:center;font-family:'ZCOOL XiaoWei',serif;font-size:30px;
  transform:rotate(-5deg);outline:1px solid var(--accent);outline-offset:3px;
  animation:stampIn .7s cubic-bezier(.2,1.4,.4,1) both;
}
@keyframes stampIn{from{opacity:0;transform:rotate(-5deg) scale(2)}to{opacity:1;transform:rotate(-5deg) scale(1)}}
.masthead .sub{margin-top:16px;font-size:17px;color:var(--ink-soft);letter-spacing:.22em}
.masthead .sub b{color:var(--accent);font-weight:600}
.meta-row{margin-top:30px;display:flex;flex-wrap:wrap;gap:10px;justify-content:center}
.meta-row span{
  font-family:'IBM Plex Mono',monospace;font-size:11.5px;letter-spacing:.08em;color:var(--ink-soft);
  border:1px solid var(--line);border-radius:999px;padding:5px 15px;background:var(--card);
}

.layout{
  max-width:1320px;margin:0 auto;padding:48px 32px 110px;
  display:grid;grid-template-columns:288px minmax(0,1fr);gap:56px;align-items:start;
}
aside.toc{position:sticky;top:22px;max-height:calc(100vh - 44px);display:flex;flex-direction:column}
.toc-summary{
  display:none;cursor:pointer;list-style:none;font-family:'IBM Plex Mono',monospace;
  font-size:12px;letter-spacing:.3em;color:var(--ink-soft);padding:10px 14px;
  border:1px solid var(--line);border-radius:8px;background:var(--card);
}
.toc-summary::-webkit-details-marker{display:none}
.toc-body{display:flex;flex-direction:column;overflow-y:auto;padding-right:6px;flex:1}
.toc-body::-webkit-scrollbar{width:5px}
.toc-body::-webkit-scrollbar-thumb{background:var(--line);border-radius:3px}
.toc-title{
  font-family:'IBM Plex Mono',monospace;font-size:11px;letter-spacing:.34em;color:var(--ink-soft);
  padding-bottom:12px;border-bottom:1px solid var(--line);margin-bottom:12px;text-transform:uppercase;
}
.search-box{position:relative;margin-bottom:14px}
.search-box input{
  width:100%;padding:9px 12px;font-size:13.5px;font-family:'Noto Serif SC',serif;
  background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:8px;outline:none;
}
.search-box input:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--glow)}
.q-info{font-family:'IBM Plex Mono',monospace;font-size:11px;color:var(--gold);margin:-6px 0 10px;min-height:16px}
.toc a{
  display:flex;align-items:baseline;gap:10px;text-decoration:none;color:var(--ink-soft);
  padding:7px 10px;border-left:2px solid transparent;font-size:14.5px;line-height:1.55;
  transition:color .2s ease,border-color .2s ease,background .2s ease;border-radius:0 6px 6px 0;
}
.toc a .no{font-family:'IBM Plex Mono',monospace;font-size:11px;color:var(--gold);min-width:30px;flex:0 0 30px;text-align:left}
.toc a .t{flex:1}
.toc a:hover{color:var(--ink);background:var(--bg-soft)}
.toc a.active{color:var(--accent);border-left-color:var(--accent);background:var(--glow)}
.toc a.active .no{color:var(--accent)}
.toc-h2{font-weight:600;margin-top:6px}
.toc-h3{padding-left:22px!important;font-size:13px!important}
.toc-h3 .no{color:var(--ink-soft)!important;min-width:34px!important;flex:0 0 34px!important}

main{min-width:0;max-width:960px}
.hero-q{
  border-left:3px solid var(--gold);background:var(--card);border:1px solid var(--line);
  border-left-width:3px;padding:18px 22px;margin-bottom:14px;font-size:15.5px;line-height:1.9;color:var(--ink-soft);
}
.hero-q strong{color:var(--ink)}
.chapter{margin-top:84px;scroll-margin-top:26px}
.ch-head{display:flex;gap:20px;align-items:flex-start;border-bottom:2px solid var(--ink);padding-bottom:24px}
.seal{
  width:54px;height:54px;flex:0 0 54px;border:2px solid var(--accent);color:var(--accent);
  display:grid;place-items:center;font-family:'ZCOOL XiaoWei',serif;font-size:27px;line-height:1;
  transform:rotate(-4deg);outline:1px solid var(--accent);outline-offset:3px;margin-top:6px;
}
.ch-meta{font-family:'IBM Plex Mono',monospace;font-size:11px;letter-spacing:.3em;color:var(--gold);margin-bottom:8px;text-transform:uppercase}
.ch-txt h2{font-family:'ZCOOL XiaoWei',serif;font-weight:400;font-size:clamp(25px,3vw,36px);letter-spacing:.08em}
.ch-body{margin-top:26px}
.sub-head{display:flex;align-items:baseline;gap:12px;margin:40px 0 14px;scroll-margin-top:24px}
.sh-badge{
  font-family:'IBM Plex Mono',monospace;font-size:11.5px;color:var(--accent);letter-spacing:.06em;
  border:1px solid var(--accent);border-radius:6px;padding:2px 9px;flex:0 0 auto;transform:rotate(-2deg);
}
.sub-head h3{font-family:'ZCOOL XiaoWei',serif;font-weight:400;font-size:22px;letter-spacing:.06em}
.sub-body{margin-bottom:8px}

p{margin:14px 0}
p code, li code, td code, th code, .callout code, .hero-q code{
  font-family:'IBM Plex Mono','SFMono-Regular',Consolas,monospace;font-size:.88em;
  background:var(--bg-soft);border:1px solid var(--line);border-radius:4px;padding:1px 6px;color:var(--accent-deep);
}
strong{font-weight:700;color:var(--ink)}
.callout{
  border-left:3px solid var(--accent);background:var(--glow);padding:14px 18px;
  margin:18px 0;font-size:15px;line-height:1.85;border-radius:0 8px 8px 0;
}
.callout.warn{border-left-color:var(--gold);background:rgba(154,123,47,.08)}
.callout code{background:var(--bg)}

.table-wrap{overflow-x:auto;border:1px solid var(--line);background:var(--card);margin:18px 0;border-radius:8px}
table{width:100%;border-collapse:collapse;min-width:620px}
thead th{
  font-family:'IBM Plex Mono',monospace;font-size:12px;letter-spacing:.16em;text-align:left;color:var(--ink-soft);
  padding:12px 15px;background:var(--bg-soft);border-bottom:1px solid var(--line);white-space:nowrap;
}
tbody td{padding:11px 15px;border-bottom:1px dashed var(--line);font-size:14px;vertical-align:top}
tbody tr:last-child td{border-bottom:none}
tbody tr:hover td{background:var(--glow)}

.code-block{border:1px solid var(--line);border-radius:8px;background:var(--code-bg);margin:18px 0;overflow:hidden}
.cb-head{display:flex;justify-content:space-between;align-items:center;padding:8px 14px;border-bottom:1px solid var(--line);background:var(--bg-soft)}
.cb-lang{font-family:'IBM Plex Mono',monospace;font-size:11px;letter-spacing:.22em;color:var(--ink-soft);text-transform:uppercase}
.cb-copy{
  font-family:'IBM Plex Mono',monospace;font-size:11px;color:var(--ink-soft);background:transparent;
  border:1px solid var(--line);border-radius:6px;padding:3px 12px;cursor:pointer;transition:all .2s ease;
}
.cb-copy:hover{color:var(--accent);border-color:var(--accent)}
.code-block pre{padding:16px 18px;overflow-x:auto}
.code-block pre code{
  font-family:'IBM Plex Mono','SFMono-Regular',Consolas,monospace;font-size:13px;line-height:1.75;color:var(--ink);
  background:none;border:none;padding:0;
}

.mb-label{font-family:'IBM Plex Mono',monospace;font-size:10.5px;letter-spacing:.3em;color:var(--gold);margin:18px 0 10px}
.arch{border:1px solid var(--line);border-radius:8px;background:var(--card);padding:26px 22px;margin-bottom:10px}
.ab{border:2px solid;border-radius:8px;padding:13px 18px;max-width:600px}
.ab-t{font-family:'ZCOOL XiaoWei',serif;font-size:18px;letter-spacing:.04em}
.ab-t em{font-family:'IBM Plex Mono',monospace;font-style:normal;font-size:12px;color:var(--ink-soft);margin-left:10px;letter-spacing:.06em}
.ab-d{font-size:13.5px;color:var(--ink-soft);margin-top:5px;line-height:1.7}
.ad-frontend{background:var(--ad1);border-color:var(--ad1b)}
.ad-platform{background:var(--ad2);border-color:var(--ad2b)}
.ad-backend{background:var(--ad3);border-color:var(--ad3b)}
.ad-database{background:var(--ad4);border-color:var(--ad4b)}
.aa{display:flex;align-items:center;gap:12px;margin:7px 0 7px 30px}
.aa-arrow{color:var(--accent);font-size:13px}
.aa-label{font-family:'IBM Plex Mono',monospace;font-size:11px;letter-spacing:.06em;border:1px dashed var(--accent);border-radius:999px;padding:2px 10px;color:var(--accent)}
.a-row{display:flex;gap:16px;align-items:stretch}
.a-main{flex:1;min-width:0}
.a-side{flex:0 0 170px;border:1.5px dashed var(--gold);border-radius:8px;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;padding:12px 10px;text-align:center}
.as-arrow{font-size:20px;line-height:1;color:var(--gold)}
.as-txt{font-family:'IBM Plex Mono',monospace;font-size:11px;line-height:1.8;color:var(--gold)}
.arch-src{border:1px dashed var(--line);border-radius:8px;padding:8px 14px;margin-bottom:22px}
.arch-src summary{cursor:pointer;font-family:'IBM Plex Mono',monospace;font-size:11px;letter-spacing:.2em;color:var(--ink-soft)}
.arch-src pre{font-family:'IBM Plex Mono',monospace;font-size:12px;line-height:1.7;color:var(--ink-soft);margin-top:10px;white-space:pre-wrap;overflow-x:auto}
@media (max-width:640px){.a-row{flex-direction:column}.a-side{flex:1 1 auto}}
.mb-label{font-family:'IBM Plex Mono',monospace;font-size:10.5px;letter-spacing:.3em;color:var(--gold);margin-bottom:12px}
.mermaid-src{font-family:'IBM Plex Mono',monospace;font-size:12px;line-height:1.7;color:var(--ink-soft);white-space:pre-wrap}

ul{list-style:none;margin:14px 0}
ul li{padding-left:24px;position:relative;margin:9px 0;font-size:15px}
ul li::before{content:"";position:absolute;left:6px;top:.62em;width:7px;height:7px;background:var(--accent);transform:rotate(45deg)}
ol{margin:14px 0;counter-reset:li}
ol li{counter-increment:li;position:relative;padding-left:40px;margin:11px 0;font-size:15px}
ol li::before{
  content:counter(li);position:absolute;left:0;top:.05em;font-family:'IBM Plex Mono',monospace;
  font-size:12px;color:var(--accent);border:1px solid var(--line);border-radius:5px;
  width:26px;height:26px;display:grid;place-items:center;background:var(--card);
}
hr.divider{
  height:1px;border:none;background:var(--line);margin:52px auto;width:72%;position:relative;
}
hr.divider::after{
  content:"◆";position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);
  background:var(--bg);color:var(--gold);padding:0 12px;font-size:11px;
}

section.chapter.dim, .chapter.dim{opacity:.16;pointer-events:none}

footer{border-top:1px solid var(--line);padding:40px 32px 56px;text-align:center}
footer p{font-family:'IBM Plex Mono',monospace;font-size:11px;color:var(--ink-soft);letter-spacing:.1em;margin:6px 0}

@media (max-width:1024px){
  .layout{grid-template-columns:1fr;padding:24px 18px 90px}
  aside.toc{position:static;max-height:none}
  .toc-summary{display:block}
  .toc details:not([open]) .toc-body{display:none}
  .toc-body{max-height:60vh}
}
@media (min-width:1025px){
  .toc details .toc-body{display:flex!important}
}
@media print{
  #themeBtn,#topBtn,#progress,aside.toc{display:none}
  body{background:#fff;color:#111}
  .chapter{margin-top:44px}
}
</style>
</head>
<body>
<div id="progress"></div>
<button id="themeBtn" aria-label="切换深色模式" title="切换深色模式">☾</button>
<button id="topBtn" aria-label="回到顶部" title="回到顶部">↑</button>

<header class="masthead">
  <div class="kicker">Development Playbook · 小组协作开发引导手册</div>
  <h1>教育服务系统<span class="seal-lg">引</span></h1>
  <p class="sub">4～5 天极速交付 · <b>不做多、做深</b> · 先保底、再冲刺</p>
  <div class="meta-row">
    <span>__STATS__</span><span>单文件 · 可离线浏览</span><span>小组 5～6 人</span><span>MVP 答辩</span>
  </div>
</header>

<div class="layout">
  <aside class="toc" id="toc">
    <details id="tocDetails">
      <summary class="toc-summary">☰ 目录 · CONTENTS</summary>
      <div class="toc-body">
        <div class="toc-title">目录 · Contents</div>
        <div class="search-box"><input type="text" id="q" placeholder="搜索章节内容…" autocomplete="off"></div>
        <div class="q-info" id="q-info"></div>
__TOC__
      </div>
    </details>
  </aside>

  <main>
    <div class="hero">__HERO__</div>
__BODY__
  </main>
</div>

<footer>
  <p>本手册由《开发引导new.md》自动生成 · 教育服务系统 · DEVELOPMENT PLAYBOOK</p>
  <p>字体需联网加载（离线时自动回退系统字体）· 其余功能完全本地可用</p>
</footer>

<script>
(function(){
  var btn = document.getElementById('themeBtn');
  var saved = null;
  try { saved = localStorage.getItem('guide-theme'); } catch(e){}
  if (saved === 'dark') { document.documentElement.setAttribute('data-theme','dark'); btn.textContent = '☀'; }
  btn.addEventListener('click', function(){
    var cur = document.documentElement.getAttribute('data-theme');
    var next = cur === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    btn.textContent = next === 'dark' ? '☀' : '☾';
    try { localStorage.setItem('guide-theme', next); } catch(e){}
  });

  var bar = document.getElementById('progress');
  var topBtn = document.getElementById('topBtn');
  function onScroll(){
    var h = document.documentElement;
    var max = h.scrollHeight - h.clientHeight;
    bar.style.width = (max > 0 ? (h.scrollTop / max) * 100 : 0) + '%';
    if (h.scrollTop > 600) topBtn.classList.add('show'); else topBtn.classList.remove('show');
  }
  document.addEventListener('scroll', onScroll, {passive:true});
  onScroll();
  topBtn.addEventListener('click', function(){ window.scrollTo({top:0, behavior:'smooth'}); });

  var links = Array.prototype.slice.call(document.querySelectorAll('.toc a'));
  var sections = Array.prototype.slice.call(document.querySelectorAll('main section.chapter'));
  if ('IntersectionObserver' in window) {
    var spy = new IntersectionObserver(function(entries){
      entries.forEach(function(en){
        if (en.isIntersecting) {
          var id = en.target.getAttribute('id');
          links.forEach(function(a){ a.classList.toggle('active', a.getAttribute('href') === '#' + id); });
        }
      });
    }, { rootMargin: '-15% 0px -70% 0px', threshold: 0 });
    sections.forEach(function(s){ spy.observe(s); });
  }

  var q = document.getElementById('q');
  var qInfo = document.getElementById('q-info');
  if (q) {
    q.addEventListener('input', function(){
      var term = q.value.trim().toLowerCase();
      var count = 0;
      sections.forEach(function(sec){
        var hit = !term || sec.textContent.toLowerCase().indexOf(term) > -1;
        sec.classList.toggle('dim', !hit);
        if (hit && term) count++;
      });
      links.forEach(function(a){
        var target = document.querySelector(a.getAttribute('href'));
        var hit = !term || (target && target.textContent.toLowerCase().indexOf(term) > -1);
        a.style.display = hit ? '' : 'none';
      });
      qInfo.textContent = term ? (count + ' 个章节匹配') : '';
    });
  }

  document.querySelectorAll('.cb-copy').forEach(function(btn){
    btn.addEventListener('click', function(){
      var code = btn.closest('.code-block').querySelector('pre code').textContent;
      function done(){ btn.textContent = '已复制 ✓'; setTimeout(function(){ btn.textContent = '复制'; }, 1600); }
      function fallback(){
        var ta = document.createElement('textarea');
        ta.value = code; ta.style.position = 'fixed'; ta.style.opacity = '0';
        document.body.appendChild(ta); ta.select();
        try { document.execCommand('copy'); } catch(e){}
        document.body.removeChild(ta);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(code).then(done).catch(function(){ fallback(); done(); });
      } else { fallback(); done(); }
    });
  });

  var details = document.getElementById('tocDetails');
  if (details && window.innerWidth >= 1025) { details.open = true; }
})();
</script>
</body>
</html>'''

html_out = (tpl
    .replace('__TITLE__', '教育服务系统 · 小组协作开发引导手册')
    .replace('__STATS__', stats)
    .replace('__TOC__', toc_inner)
    .replace('__HERO__', hero_html)
    .replace('__BODY__', body_html))

io.open(OUT, 'w', encoding='utf-8').write(html_out)
print('written:', OUT)
print('bytes:', len(html_out.encode('utf-8')))
print('stats:', stats)
print('tokens:', len(tokens), 'h2:', n2, 'h3:', n3)
