// DailyTrack presentation layer — Warm Swiss Satin Grid.
// Zero imports. Exports two pure HTML renderers; all dynamic text is written client-side via textContent.

const IC = {
  overview:
    '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="7" height="7" rx="1.6"/><rect x="13" y="4" width="7" height="7" rx="1.6"/><rect x="4" y="13" width="7" height="7" rx="1.6"/><path d="M13 20 20 13v5.4a1.6 1.6 0 0 1-1.6 1.6Z" fill="currentColor" stroke="none"/><rect x="13" y="13" width="7" height="7" rx="1.6"/></svg>',
  matrix:
    '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M4 9.5h16M4 14.5h16M9.5 4v16M14.5 4v16"/></svg>',
  insights:
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h16"/><path d="M6.5 17v-5M11 17V7M15.5 17v-7M20 17V5" stroke-width="2.2"/></svg>',
  log: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6.5h11M9 12h11M9 17.5h7"/><circle cx="5" cy="6.5" r="1.2" fill="currentColor"/><circle cx="5" cy="12" r="1.2" fill="currentColor"/><circle cx="5" cy="17.5" r="1.2" fill="currentColor"/></svg>',
  theme:
    '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7.5"/><path d="M6.7 17.3 17.3 6.7a7.5 7.5 0 0 1-10.6 10.6Z" fill="currentColor" stroke="none"/></svg>',
  refresh:
    '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M19 12a7 7 0 1 1-2.05-4.95"/><path d="M19.2 4.5v3.8h-3.8"/></svg>',
  lock: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="10.5" width="14" height="9.5" rx="2"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/></svg>',
};

const LIGHT =
  "--canvas:#F5F1E9;--paper:#FCFBF8;--paper2:#F0EBE1;--ink:#1B201D;--ink2:#545953;--ink3:#86877F;--rule:#E4DDD0;--rule2:#CDC4B2;--pine:#1F4D3B;--pine2:#2E6B53;--pinet:rgba(31,77,59,.085);--brass:#D4964B;--brassInk:#93601F;--brasst:rgba(212,150,75,.14);--inc:#D3CAB9;--note:#93AE9F;--rest-bg:rgba(104,126,114,.11);--rest-bdr:#8FA096;--rest-ink:#3D5146;--unplan-bg:rgba(134,135,127,.085);--unplan-bdr:#A4A196;--hi:rgba(255,255,255,.95);--ground:rgba(70,55,30,.09);color-scheme:light;";
const DARK =
  "--canvas:#151716;--paper:#1D211F;--paper2:#232825;--ink:#E6E4DE;--ink2:#A5AAA3;--ink3:#767C76;--rule:#2A302C;--rule2:#3A423D;--pine:#68A889;--pine2:#86C0A3;--pinet:rgba(104,168,137,.13);--brass:#D4964B;--brassInk:#E3AF6D;--brasst:rgba(212,150,75,.15);--inc:#3E4541;--note:#44705B;--rest-bg:rgba(122,164,142,.13);--rest-bdr:#5D7B6C;--rest-ink:#9BB9A9;--unplan-bg:rgba(165,170,163,.09);--unplan-bdr:#6A716B;--hi:rgba(255,255,255,.05);--ground:rgba(0,0,0,.45);color-scheme:dark;";

const BASE_CSS = `
:root{${LIGHT}--lat-sans:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI Variable","Segoe UI","Inter",system-ui;--num-font:"Newsreader Variable","New York","Iowan Old Style","Charter",Georgia,serif;--sans:var(--lat-sans),"PingFang SC","Hiragino Sans GB","Microsoft YaHei UI","Microsoft YaHei","Noto Sans CJK SC","Noto Sans",sans-serif;--serif:var(--num-font),"Songti SC","STSong","Noto Serif CJK SC",serif;--disp-font:"LXGW WenKai","LXGW WenKai Screen","PingFang SC","Microsoft YaHei",serif;--prose-font:"LXGW WenKai Screen","LXGW WenKai",var(--sans);--mono:"JetBrains Mono Variable","SF Mono","Cascadia Mono",ui-monospace,Menlo,Consolas,monospace;--ease:cubic-bezier(.2,0,0,1)}
:root:lang(zh-CN){--sans:var(--lat-sans),"PingFang SC","Hiragino Sans GB","Microsoft YaHei UI","Microsoft YaHei","Noto Sans CJK SC","Noto Sans SC",sans-serif;--serif:var(--num-font),"Songti SC","STSong","Noto Serif CJK SC","Noto Serif SC",serif;--disp-font:"LXGW WenKai","LXGW WenKai Screen","PingFang SC","Microsoft YaHei",serif;--prose-font:"LXGW WenKai Screen","LXGW WenKai",var(--sans)}
:root:lang(zh-TW){--sans:var(--lat-sans),"PingFang TC","Microsoft JhengHei UI","Microsoft JhengHei","Noto Sans CJK TC","Noto Sans TC",sans-serif;--serif:var(--num-font),"Songti TC","LiSong Pro","PMingLiU","Noto Serif CJK TC","Noto Serif TC",serif;--disp-font:"LXGW WenKai TC","PingFang TC","Microsoft JhengHei",serif;--prose-font:"LXGW WenKai TC",var(--sans)}
:root:lang(en){--sans:var(--lat-sans),"PingFang SC","Noto Sans",sans-serif;--serif:var(--num-font),serif;--disp-font:var(--num-font);--prose-font:var(--sans)}
:root:lang(ja){--sans:var(--lat-sans),"Hiragino Sans","Hiragino Kaku Gothic ProN","Yu Gothic UI","Yu Gothic","Meiryo","Noto Sans CJK JP","Noto Sans JP",sans-serif;--serif:var(--num-font),"Hiragino Mincho ProN","Yu Mincho","YuMincho","Noto Serif CJK JP","Noto Serif JP",serif;--disp-font:"Klee One","Hiragino Mincho ProN","Yu Mincho",serif;--prose-font:"Klee One",var(--sans)}
:root[data-theme="dark"]{${DARK}}
@media (prefers-color-scheme:dark){:root[data-theme="auto"]{${DARK}}}
*,*::before,*::after{box-sizing:border-box}
html{background:var(--canvas);color:var(--ink);font:14px/1.5 var(--sans);-webkit-text-size-adjust:100%;-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
body{margin:0;min-height:100vh;background:var(--canvas);font-family:var(--sans)}
button,input,select{font:inherit;color:inherit}
button{-webkit-tap-highlight-color:transparent}
:focus-visible{outline:2px solid var(--pine);outline-offset:2px}
.mono{font-family:var(--mono);font-variant-numeric:tabular-nums}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
.brand-icon{display:block;border-radius:22%;border:1px solid var(--rule2)}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.3}}
@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}
`;

const GATE_CSS = `
.gate{display:grid;place-items:center;min-height:100vh;padding:24px}
.gate-card{width:min(360px,100%);background:var(--paper);border:1px solid var(--rule);border-radius:12px;box-shadow:inset 0 1px 0 var(--hi),0 1px 0 var(--ground);padding:34px 28px 28px;text-align:center}
.gate-icon{width:64px;height:64px;margin:0 auto 18px}
.gate h1{font:500 28px/1.1 var(--num-font);letter-spacing:-.02em;font-optical-sizing:auto;margin:0 0 6px}
.gate-sub{margin:0 0 24px;font:11px var(--mono);color:var(--ink3);letter-spacing:.08em;text-transform:uppercase}
.gate form{display:grid;gap:10px;text-align:left}
.gate input{width:100%;height:44px;padding:0 14px;border:1px solid var(--rule2);border-radius:9px;background:var(--canvas);font-family:var(--mono);letter-spacing:.12em}
.gate input:focus{outline:none;border-color:var(--pine);box-shadow:0 0 0 3px var(--pinet)}
.gate button{height:44px;border:1px solid var(--pine);border-radius:9px;background:var(--pine);color:var(--paper);font-weight:600;cursor:pointer;transition:transform 150ms var(--ease),opacity 150ms var(--ease)}
.gate button:hover{opacity:.92}.gate button:active{transform:translateY(1px)}
.gate-err{margin:0 0 16px;padding:9px 12px;border:1px solid var(--brass);border-radius:8px;background:var(--brasst);color:var(--brassInk);font-size:13px;text-align:left}
`;

const APP_CSS = `
.surface{background:var(--paper);border:1px solid var(--rule);border-radius:12px;box-shadow:inset 0 1px 0 var(--hi),0 1px 0 var(--ground)}
.disp{font-family:var(--disp-font);font-weight:700;letter-spacing:.005em}
:root:lang(ja) .disp{font-weight:600;letter-spacing:.005em}
:root:lang(en) .disp{font-weight:500;letter-spacing:-.025em;font-optical-sizing:auto}
/* rail */
.rail{position:fixed;inset:0 auto 0 0;width:208px;display:flex;flex-direction:column;padding:22px 14px 16px;border-right:1px solid var(--rule);background:var(--canvas);z-index:20}
.brand{display:flex;align-items:center;gap:10px;padding:0 8px 26px}
.brand-name{font:600 15px/1 var(--sans);letter-spacing:-.01em}
.nav{display:flex;flex-direction:column;gap:2px}
.nav-btn{display:flex;align-items:center;gap:12px;height:40px;padding:0 10px;border:1px solid transparent;border-radius:9px;background:none;color:var(--ink2);font-weight:500;font-size:14px;cursor:pointer;text-align:left;transition:background 150ms var(--ease),color 150ms var(--ease),transform 150ms var(--ease)}
.nav-btn .idx{font:11px var(--mono);color:var(--ink3);width:18px}
.nav-btn:hover{color:var(--ink);background:var(--paper2)}
.nav-btn:active{transform:translateY(1px)}
.nav-btn[aria-current="page"]{background:var(--paper);border-color:var(--rule);color:var(--ink);box-shadow:inset 0 1px 0 var(--hi),0 1px 0 var(--ground)}
.nav-btn[aria-current="page"] .idx{color:var(--pine)}
.rail-foot{margin-top:auto;padding:14px 4px 0;border-top:1px solid var(--rule)}
.ctls{display:flex;align-items:center;gap:6px}
.ctls form{margin:0;display:contents}
.ctl{height:34px;min-width:34px;padding:0 9px;display:inline-flex;align-items:center;justify-content:center;border:1px solid var(--rule);border-radius:8px;background:var(--paper);color:var(--ink2);font:600 12px var(--mono);cursor:pointer;box-shadow:inset 0 1px 0 var(--hi);transition:color 150ms var(--ease),border-color 150ms var(--ease),transform 150ms var(--ease)}
.ctl:hover{color:var(--ink);border-color:var(--rule2)}
.ctl:active{transform:translateY(1px)}
.ctl svg{width:16px;height:16px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
.lang-wrap{position:relative;overflow:hidden}
.lang-wrap:focus-within{outline:2px solid var(--pine);outline-offset:2px}
.lang-sel{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer;font-size:14px;background:var(--paper);color:var(--ink)}
.lang-sel option{background:var(--paper);color:var(--ink)}
main{margin-left:208px;padding:26px 44px 72px}
.wrap{max-width:1180px;margin:0 auto}
.mhead,.tabbar{display:none}
/* status line */
.statusline{display:flex;align-items:center;gap:6px 16px;flex-wrap:wrap;font:11.5px/1.4 var(--mono);color:var(--ink3);padding-bottom:18px;letter-spacing:.02em}
.statusline .sp{margin-left:auto}
.flag{color:var(--brassInk)}
.live{display:inline-flex;align-items:center;gap:7px;color:var(--brassInk)}
.dot{width:7px;height:7px;border-radius:50%;background:var(--brass);flex:none;animation:pulse 2.4s var(--ease) infinite}
/* glyph */
.g{width:var(--s,14px);height:var(--s,14px);border-radius:3px;position:relative;display:inline-block;flex:none;vertical-align:middle}
.g-c{background:var(--pine)}
.g-p{background:linear-gradient(135deg,var(--pine) 49.4%,transparent 50.6%);box-shadow:inset 0 0 0 1px var(--pine)}
.g-i{background:var(--inc)}
.g-u{box-shadow:inset 0 0 0 1px var(--ink3);opacity:.5;background:repeating-linear-gradient(135deg,transparent 0 3px,var(--rule) 3px 4px)}
.g-n{background:var(--pinet)}
.g-n::after{content:"";position:absolute;inset:0;margin:auto;width:38%;height:38%;border-radius:50%;background:var(--note)}
.g-w{background:transparent}
.g-w::after{content:"";position:absolute;inset:0;margin:auto;width:44%;height:44%;border-radius:50%;border:1.5px solid var(--ink3);opacity:.55}
.g-off,.g-b{background:transparent}
.g-pre{background:transparent}
.legend .g-off{box-shadow:inset 0 0 0 1px var(--rule);opacity:.7}
.g .pd{position:absolute;top:-3px;right:-3px;width:7px;height:7px;border-radius:50%;background:var(--brass);box-shadow:0 0 0 1.5px var(--paper)}
.g-pend{box-shadow:inset 0 0 0 1px var(--rule2)}
/* sections */
.sec{margin-top:34px;min-width:0}
.sec-h{display:flex;align-items:center;gap:10px;height:44px;padding-bottom:0;border-bottom:1px solid var(--rule2);margin-bottom:14px}
.sec-h .no{font:11px var(--mono);color:var(--pine)}
.sec-h h2{margin:0;font:600 12px/1 var(--sans);letter-spacing:.08em;text-transform:uppercase;color:var(--ink2)}
.sec-h .tools{margin-left:auto;display:flex;gap:8px;align-items:center}
.ph{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;margin:2px 0 18px}
.ph h1{margin:0;font-size:34px;line-height:1.1}
.ph .mono{color:var(--ink3);font-size:12px}
.seg{display:inline-flex;border:1px solid var(--rule);border-radius:8px;padding:2px;background:var(--paper2)}
.seg button{height:26px;padding:0 10px;border:0;border-radius:6px;background:none;font:600 11px var(--mono);color:var(--ink2);cursor:pointer;transition:background 150ms var(--ease),color 150ms var(--ease)}
.seg button[aria-pressed="true"]{background:var(--paper);color:var(--ink);box-shadow:inset 0 1px 0 var(--hi),0 0 0 1px var(--rule)}
.chips{display:flex;gap:6px;overflow-x:auto;scrollbar-width:none;padding:1px 1px 2px;margin-bottom:18px;max-width:100%}
.chips::-webkit-scrollbar{display:none}
.chips.sub-chips{margin-top:-10px;padding-left:10px;border-left:2px solid var(--rule2)}
.chips.sub-chips .chip{height:26px;padding:0 10px;font-size:12px}
.chip{flex:none;height:30px;padding:0 12px;border:1px solid var(--rule);border-radius:8px;background:var(--paper);color:var(--ink2);font-size:13px;cursor:pointer;white-space:nowrap;transition:background 150ms var(--ease),color 150ms var(--ease),border-color 150ms var(--ease),transform 150ms var(--ease)}
.chip.sub{color:var(--ink3)}
.chip:hover{border-color:var(--rule2);color:var(--ink)}
.chip:active{transform:translateY(1px)}
.chip[aria-pressed="true"]{background:var(--pine);border-color:var(--pine);color:var(--paper)}
.legend{display:flex;flex-wrap:wrap;gap:6px 16px;font-size:12px;color:var(--ink2);margin:-4px 0 14px}
.legend>span{display:inline-flex;align-items:center;gap:6px}
.legend .g{--s:11px}
.empty{color:var(--ink3);font-size:13px;padding:18px 0;margin:0}
.badge{display:inline-flex;align-items:center;gap:5px;height:19px;padding:0 6px;border:1px solid var(--rule2);border-radius:5px;font:10.5px var(--mono);color:var(--ink2);white-space:nowrap}
.badge.pend{color:var(--brassInk);border-color:var(--brass);background:var(--brasst)}
.badge.pend::before{content:"";width:5px;height:5px;border-radius:50%;background:var(--brass)}
/* hero */
.hero{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr)}
.hero-main{padding:26px 30px 24px;min-width:0}
.hero-side{padding:26px 28px 22px;border-left:1px solid var(--rule);background:var(--paper2);border-radius:0 11px 11px 0;min-width:0;display:flex;flex-direction:column}
.kicker{display:flex;gap:12px;flex-wrap:wrap;align-items:center;font:11px/1 var(--mono);color:var(--ink3);letter-spacing:.07em;text-transform:uppercase}
.hero-date{margin:12px 0 22px;font-size:36px;line-height:1.15}
.big{display:flex;align-items:flex-end;gap:10px;flex-wrap:wrap}
.big .num{font:400 104px/.82 var(--num-font);letter-spacing:-.045em;font-optical-sizing:auto;font-variant-numeric:lining-nums tabular-nums;font-feature-settings:"lnum" 1,"tnum" 1}
.big .den{font:400 28px/1 var(--num-font);color:var(--ink3);letter-spacing:-.02em;font-variant-numeric:lining-nums tabular-nums;font-feature-settings:"lnum" 1,"tnum" 1}
.big .lbl{font-size:13px;color:var(--ink2);padding-bottom:3px}
.tally{display:flex;flex-wrap:wrap;gap:6px 18px;margin-top:20px;font-size:12.5px;color:var(--ink2)}
.tl{display:inline-flex;align-items:center;gap:7px}
.tl b{font:600 12.5px var(--mono);color:var(--ink)}
.tl .g{--s:11px}
.today-mods{display:flex;flex-wrap:wrap;gap:6px;margin-top:20px;padding-top:18px;border-top:1px solid var(--rule)}
.mchip{display:inline-flex;align-items:center;gap:8px;height:30px;padding:0 11px 0 8px;border:1px solid var(--rule);border-radius:8px;font-size:12.5px;color:var(--ink2);background:var(--paper);max-width:100%;flex:none;cursor:pointer;transition:border-color 150ms var(--ease),color 150ms var(--ease),transform 150ms var(--ease)}
.mchip:hover{border-color:var(--rule2);color:var(--ink)}
.mchip:active{transform:translateY(1px)}
.mchip .t{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.mchip.sub{color:var(--ink3)}
.mchip.off{opacity:.62}
.mchip .g{--s:12px}
.pace-big{display:flex;align-items:baseline;gap:10px;margin-top:14px}
.pace-big .num{font:400 60px/.9 var(--num-font);letter-spacing:-.035em;font-optical-sizing:auto;font-variant-numeric:lining-nums tabular-nums;font-feature-settings:"lnum" 1,"tnum" 1}
.pace-big .num small{font:500 20px var(--mono);color:var(--ink3);margin-left:3px;letter-spacing:0}
.pace-big .lbl{font:11px var(--mono);color:var(--ink3)}
.pace-row{display:flex;gap:14px;flex-wrap:wrap;margin-top:10px;font:12px var(--mono);color:var(--ink2)}
.delta.up{color:var(--pine)}.delta.down{color:var(--ink3)}
.week{margin-top:auto;padding-top:18px}
.streaks{display:grid;grid-template-columns:1fr 1fr;border-top:1px solid var(--rule2);margin-top:14px}
.streaks .stat{padding:12px 0 0}
.streaks .stat+.stat{border-left:1px solid var(--rule);padding-left:16px}
.stat .k{font:10.5px var(--mono);color:var(--ink3);letter-spacing:.06em;text-transform:uppercase;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.stat .v{font:440 30px/1.1 var(--num-font);letter-spacing:-.025em;margin-top:5px;font-optical-sizing:auto;font-variant-numeric:lining-nums tabular-nums;font-feature-settings:"lnum" 1,"tnum" 1;white-space:nowrap}
.stat .v small{font:500 11.5px var(--mono);color:var(--ink3);margin-left:3px;letter-spacing:0}
.stat .v .du-h{margin-right:7px}
.band{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));border-bottom:1px solid var(--rule2);margin-top:6px}
.band .stat{padding:16px 16px 14px;border-left:1px solid var(--rule)}
.band .stat:first-child{border-left:0;padding-left:2px}
.split{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,340px);gap:32px;align-items:start}
.split.solo{grid-template-columns:minmax(0,1fr)}
/* charts */
.chart{min-width:0;width:100%}
.readout{display:flex;flex-wrap:wrap;align-items:center;gap:4px 14px;min-height:22px;font:12px var(--mono);color:var(--ink2);margin-bottom:10px}
.readout b{font:600 12.5px var(--sans);color:var(--ink)}
.readout .ri{display:inline-flex;align-items:center;gap:6px}
.readout .g{--s:10px}
.svgc{display:block;overflow:visible;touch-action:pan-y}
.svgc text{font-family:var(--mono)}
.ax{font-size:10px;fill:var(--ink3)}
.ref{stroke:var(--rule)}.ref0{stroke:var(--rule2)}
.refd{stroke:var(--ink3);stroke-dasharray:2 3;opacity:.7}
.hov{fill:var(--pinet)}
.seg-c,.f-c{fill:var(--pine)}
.seg-p{fill:url(#dt-hatch);stroke:var(--pine);stroke-width:1}
.seg-i,.f-i{fill:var(--inc)}
.seg-n,.f-n{fill:var(--note)}
.f-w{fill:none;stroke:var(--ink3);stroke-width:1.4;stroke-opacity:.55}
.seg-u,.f-u{fill:none;stroke:var(--ink3);stroke-opacity:.55;stroke-dasharray:2 2}
.f-pt{fill:var(--pinet)}
.s-p{fill:none;stroke:var(--pine)}
.f-brass{fill:var(--brass)}
.ring{fill:none;stroke:var(--ink3);stroke-width:1.2}
.hatch-ln{stroke:var(--pine)}
.trk{fill:var(--paper2)}
.lv0{fill:var(--paper2);stroke:var(--rule)}
.lv1{fill:var(--pine);fill-opacity:.2}.lv2{fill:var(--pine);fill-opacity:.42}.lv3{fill:var(--pine);fill-opacity:.7}.lv4{fill:var(--pine)}
.hc-n{font-size:9.5px;fill:var(--ink2);pointer-events:none}.hc-n.on{fill:var(--paper)}
.hc{transition:opacity 150ms var(--ease)}.hc.dim{opacity:.25}
.hsel{fill:none;stroke:var(--ink);stroke-width:1.5;pointer-events:none}
.wd .bar{fill:var(--pine);transition:fill 150ms var(--ease)}
.wd .trk{transition:fill 150ms var(--ease)}
.wd.on .trk{fill:var(--pinet)}
.wd.on .wdl,.wd.on .val{fill:var(--ink)}
.hit{fill:transparent;cursor:crosshair}
.pulse{animation:pulse 2.4s var(--ease) infinite}
.cap{display:flex;gap:6px 18px;flex-wrap:wrap;font:11.5px var(--mono);color:var(--ink3);margin-top:10px}
.cap b{color:var(--ink);font-weight:600}
/* advice & elastic planning */
.adv-stack{display:flex;flex-direction:column;gap:12px}
.plan-card{padding:18px 20px 16px;border:1px solid var(--rule);transition:border-color 150ms var(--ease)}
.plan-card.is-complete{border:1.5px solid var(--pine);background:linear-gradient(180deg,var(--pinet) 0%,transparent 58%),var(--paper)}
.plan-card.is-rest{border-color:var(--rest-bdr);background:linear-gradient(180deg,var(--rest-bg) 0%,transparent 65%),var(--paper)}
.plan-card.is-unplanned{border:1px dashed var(--unplan-bdr);background:linear-gradient(180deg,var(--unplan-bg) 0%,transparent 65%),var(--paper)}
.plan-card.is-incomplete{border-color:var(--rule2)}
.plan-card.is-unknown{border-color:var(--rule)}
.pf-meta{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.pf-badges{display:flex;align-items:center;gap:6px;flex-wrap:wrap;min-width:0}
.pf-date{font:11px var(--mono);color:var(--ink3)}
.badge.slot{color:var(--rest-ink);border-color:var(--rest-bdr);background:var(--rest-bg)}
.badge.mode-rest,.badge.mode-rest_am,.badge.mode-rest_pm{color:var(--rest-ink);border-color:var(--rest-bdr);background:var(--rest-bg)}
.badge.mode-work{color:var(--ink2);border-color:var(--rule2);background:var(--paper2)}
.pf-pill{display:inline-flex;align-items:center;gap:5px;min-height:22px;padding:2px 8px;border:1px solid var(--rule2);border-radius:6px;font:600 11px/1.2 var(--mono);color:var(--ink2);background:var(--paper2);white-space:nowrap}
.pf-pill svg{width:13px;height:13px;flex:none;stroke:currentColor;fill:none;stroke-width:2.1;stroke-linecap:round;stroke-linejoin:round}
.pf-pill.st-complete{color:var(--paper);border-color:var(--pine);background:var(--pine)}
.pf-pill.st-rest{color:var(--rest-ink);border-color:var(--rest-bdr);background:var(--rest-bg)}
.pf-pill.st-unplanned{color:var(--ink2);border-style:dashed;border-color:var(--unplan-bdr);background:var(--unplan-bg)}
.pf-pill.st-incomplete{color:var(--ink2);border-color:var(--rule2);background:var(--paper2)}
.pf-pill.st-unknown{color:var(--ink3);border-color:var(--rule);background:var(--paper)}
.pf-kicker{margin:12px 0 4px;font:10.5px/1.2 var(--mono);color:var(--ink3);letter-spacing:.06em;text-transform:uppercase}
.pf-title{margin:4px 0 0;font-size:20px;line-height:1.38;overflow-wrap:anywhere}
.pf-sub{margin:8px 0 0;font-size:12.5px;color:var(--ink2);line-height:1.5}
.pf-vol{display:inline-flex;align-items:center;gap:6px;margin-top:10px;padding:4px 9px;border:1px solid var(--rule);border-radius:7px;background:var(--paper);color:var(--ink2);font-size:12px;cursor:pointer;transition:border-color 150ms var(--ease),color 150ms var(--ease)}
.pf-vol:hover{border-color:var(--pine);color:var(--ink)}
.pf-foot{display:flex;justify-content:space-between;align-items:center;gap:6px 12px;flex-wrap:wrap;margin-top:12px;padding-top:10px;border-top:1px solid var(--rule);font:11px var(--mono);color:var(--ink3)}
.pf-warns{display:flex;gap:6px;flex-wrap:wrap}
/* matrix plan row & glyphs */
.pg{width:var(--s,14px);height:var(--s,14px);border-radius:3px;position:relative;display:inline-flex;align-items:center;justify-content:center;flex:none;vertical-align:middle}
.pg-rest{border:1px solid var(--rest-bdr);background:var(--rest-bg)}
.pg-rest::after{content:"";width:56%;height:1.8px;border-radius:1px;background:var(--rest-ink)}
.pg-rest-am{box-shadow:inset 0 0 0 1px var(--rest-bdr);background:linear-gradient(180deg,var(--rest-bdr) 50%,transparent 50%)}
.pg-rest-pm{box-shadow:inset 0 0 0 1px var(--rest-bdr);background:linear-gradient(180deg,transparent 50%,var(--rest-bdr) 50%)}
.pg-unplanned{border:1.5px dashed var(--unplan-bdr);background:var(--unplan-bg)}
.pg-complete{background:var(--pine);color:var(--paper)}
.pg-complete svg{width:76%;height:76%;stroke:currentColor;fill:none;stroke-width:2.3;stroke-linecap:round;stroke-linejoin:round}
.pg-incomplete{border:1px solid var(--rule2);background:var(--paper2)}
.pg-incomplete::after{content:"";width:46%;height:1.6px;background:var(--ink2)}
.pg-unknown{box-shadow:inset 0 0 0 1px var(--ink3);opacity:.55}
.pg.pg-done{box-shadow:inset 0 0 0 1.5px var(--pine)}
.pg-chk{position:absolute;top:-3px;right:-3px;width:7px;height:7px;border-radius:50%;background:var(--pine);box-shadow:0 0 0 1.5px var(--paper)}
.mx-plan-hd{font:10.5px var(--mono);color:var(--ink2);letter-spacing:.04em}
.mx-p{background:var(--paper);border-bottom:1px solid var(--rule2)!important;cursor:pointer}
.mx-p .pg,.legend .pg{--s:12px}
.mx .plan-rest{background:var(--rest-bg)}
.mx .plan-rest-am,.mx .plan-rest-pm{background:color-mix(in srgb,var(--rest-bg) 55%,transparent)}
.mx .plan-unplanned{background:var(--unplan-bg)}
.mx .sel{background:var(--pinet)}
.detail-plan{display:flex;align-items:center;justify-content:space-between;gap:8px 14px;flex-wrap:wrap;margin-top:12px;padding:10px 12px;border:1px solid var(--rule);border-radius:8px;background:var(--paper2);font-size:13px}
.detail-plan.is-complete{border-color:var(--pine);background:var(--pinet)}
.detail-plan.is-rest{border-color:var(--rest-bdr);background:var(--rest-bg)}
.detail-plan.is-unplanned{border-style:dashed;border-color:var(--unplan-bdr);background:var(--unplan-bg)}
.detail-plan-l{display:flex;align-items:center;gap:8px;flex-wrap:wrap;min-width:0}
.detail-plan-t{font-weight:600;color:var(--ink);overflow-wrap:anywhere}
.advice{padding:20px 22px 18px;border-top:2px solid var(--brass)}
.adv-h{display:flex;align-items:center;gap:10px;font:11px var(--mono);color:var(--ink3)}
.badge.tm-today,.badge.tm-upcoming{color:var(--brassInk);border-color:var(--brass);background:var(--brasst)}
.adv-t{margin:12px 0 10px;font-size:20.5px;line-height:1.38}
.adv-l{list-style:none;margin:0;padding:0}
.adv-l li{display:grid;grid-template-columns:24px minmax(0,1fr);gap:8px;padding:10px 0;border-top:1px solid var(--rule);font-family:var(--prose-font);font-size:14.5px;line-height:1.66}
:root:lang(en) .adv-l li{font-size:13.5px;line-height:1.58}
.adv-l .idx{font:11px/2.05 var(--mono);color:var(--pine)}
.adv-f{display:flex;justify-content:space-between;align-items:center;gap:10px;margin-top:10px;padding-top:12px;border-top:1px solid var(--rule);font:11px var(--mono);color:var(--ink3)}
.lnk{color:var(--pine);text-decoration:none;font:600 12px var(--sans);border-bottom:1px solid currentColor}
.lnk:hover{opacity:.8}
/* roster */
.roster{display:flex;flex-direction:column}
.rrow{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,2fr) 64px 74px 22px;grid-template-areas:"t s cov stk td";align-items:center;gap:18px;padding:9px 8px;margin:0 -8px;border:0;border-bottom:1px solid var(--rule);background:none;text-align:left;cursor:pointer;border-radius:8px;transition:background 150ms var(--ease)}
.rrow:hover{background:var(--paper)}
.rrow.hd{cursor:default;font:10.5px var(--mono);color:var(--ink3);letter-spacing:.06em;text-transform:uppercase;padding-top:0}
.rrow.hd:hover{background:none}
.rt{grid-area:t;display:flex;align-items:center;gap:8px;min-width:0;font-size:13.5px}
.rt .t{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tree{width:9px;height:9px;border-left:1px solid var(--rule2);border-bottom:1px solid var(--rule2);flex:none;margin-top:-5px}
.strip{grid-area:s;display:grid;grid-template-columns:repeat(14,minmax(0,1fr));gap:3px;align-items:center;justify-items:center}
.strip .g{--s:auto;width:100%;max-width:18px;aspect-ratio:1;height:auto}
.rc{grid-area:cov;font:12px var(--mono);color:var(--ink2);text-align:right}
.rs{grid-area:stk;font:12px var(--mono);color:var(--ink2);text-align:right}
.rd{grid-area:td;display:flex;justify-content:flex-end}
/* matrix */
.mx-bar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;justify-content:space-between;margin-bottom:14px}
.mx-wrap{overflow-x:auto;overscroll-behavior-x:contain}
.mx{display:grid}
.mx>*{border-bottom:1px solid var(--rule);min-height:38px;display:flex;align-items:center;justify-content:center;min-width:0}
.mx-name{position:sticky;left:0;z-index:2;background:var(--paper);justify-content:flex-start!important;gap:8px;padding:0 12px;border-right:1px solid var(--rule);font-size:13px}
.mx-btn{border:0;border-right:1px solid var(--rule);border-bottom:1px solid var(--rule);text-align:left;cursor:pointer;transition:background 150ms var(--ease)}
.mx-btn:hover{background:var(--paper2)}
.mx-name .t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mx-hd,.mx-ft{font:10.5px var(--mono);color:var(--ink3);letter-spacing:.06em;text-transform:uppercase}
.mx-h{flex-direction:column;gap:3px;height:50px;border:0;border-bottom:1px solid var(--rule2)!important;background:none;cursor:pointer;font:10px/1 var(--mono);color:var(--ink3);position:relative;padding:0;transition:background 150ms var(--ease)}
.mx-h .d{font-size:12px;color:var(--ink2)}
.mx-c{cursor:pointer;transition:background 150ms var(--ease)}
.mx-c:hover{background:var(--paper2)}
.mx .today{background:var(--paper2)}
.mx .sel{background:var(--pinet)}
.mx-h.sel .d{color:var(--pine);font-weight:700}
.tdot{position:absolute;bottom:6px;width:5px;height:5px;border-radius:50%;background:var(--brass)}
.mx-f,.mx-ft{border-bottom:0!important}
.mx-f{font:11px var(--mono);color:var(--ink2)}
.mx .g{--s:16px}
.mx.r30 .g{--s:13px}
.fstats{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));border-bottom:1px solid var(--rule2);margin-bottom:18px}
.fstats .stat{padding:4px 14px 14px;border-left:1px solid var(--rule)}
.fstats .stat:first-child{border-left:0;padding-left:2px}
.fstats .stat .v{font-size:24px}
.detail{margin-top:18px;padding:20px 22px}
.detail-h{display:flex;align-items:baseline;gap:14px;flex-wrap:wrap;padding-bottom:12px;border-bottom:1px solid var(--rule)}
.detail-h h3{margin:0;font-size:22px}
.detail-h .tally{margin:0 0 0 auto}
.detail-b{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);gap:28px;margin-top:6px}
.ds-list{list-style:none;margin:0;padding:0}
.ds{display:grid;grid-template-columns:16px minmax(0,1fr) auto;gap:10px;align-items:center;padding:8px 0;border-bottom:1px solid var(--rule);font-size:13px}
.ds .t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ds .mono{font-size:11px;color:var(--ink3)}
/* entries */
.entry{display:grid;grid-template-columns:16px minmax(0,1fr);gap:12px;align-items:start;padding:10px 0;border-bottom:1px solid var(--rule)}
.entry .g{margin-top:3px}
.eb{min-width:0}
.et,.eb a{font-size:14px;color:var(--ink);overflow-wrap:anywhere}
.eb a{text-decoration:none;border-bottom:1px solid var(--rule2);transition:color 150ms var(--ease),border-color 150ms var(--ease)}
.eb a:hover{color:var(--pine);border-color:var(--pine)}
.meta{display:flex;flex-wrap:wrap;align-items:center;gap:6px 10px;margin-top:4px;font:11px var(--mono);color:var(--ink3)}
/* insights */
.ins-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:36px;align-items:start}
.ins-grid .sec{margin-top:0}
.ins-grid+.ins-grid,.ins-grid+.sec{margin-top:34px}
.bd-top{display:flex;align-items:baseline;gap:12px;margin-bottom:14px}
.bd-top .num{font:400 52px/.9 var(--num-font);letter-spacing:-.035em;font-optical-sizing:auto;font-variant-numeric:lining-nums tabular-nums;font-feature-settings:"lnum" 1,"tnum" 1}
.bd-top .num small{font:500 18px var(--mono);color:var(--ink3);margin-left:3px;letter-spacing:0}
.bd-top .lbl{font:11px var(--mono);color:var(--ink3)}
.sbar{display:flex;gap:2px;height:12px;border-radius:3px;overflow:hidden}
.sb{display:block;height:100%;min-width:2px}
.sb-c{background:var(--pine)}
.sb-p{background:repeating-linear-gradient(135deg,var(--pine) 0 1.4px,transparent 1.4px 4px);box-shadow:inset 0 0 0 1px var(--pine)}
.sb-i{background:var(--inc)}
.sb-n{background:var(--note)}
.sb-w{background:var(--paper2);box-shadow:inset 0 0 0 1px var(--rule2)}
.sb-u{box-shadow:inset 0 0 0 1px var(--rule2);background:repeating-linear-gradient(135deg,transparent 0 3px,var(--rule) 3px 4px)}
.bd-leg{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));margin-top:14px;border-top:1px solid var(--rule)}
.bd-leg.c6{grid-template-columns:repeat(6,minmax(0,1fr))}
.bd-leg>div{padding:10px 10px 0;border-left:1px solid var(--rule);min-width:0}
.bd-leg>div:first-child{border-left:0;padding-left:0}
.bd-leg .k{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--ink2);white-space:nowrap}
.bd-leg .k .g{--s:10px}
.bd-leg .v{font:440 22px/1.2 var(--num-font);margin-top:4px;font-optical-sizing:auto;font-variant-numeric:lining-nums tabular-nums;font-feature-settings:"lnum" 1,"tnum" 1}
.bd-leg .v small{font:10.5px var(--mono);color:var(--ink3);margin-left:4px}
.prow{display:grid;grid-template-columns:72px minmax(0,1fr) 48px;gap:12px;align-items:center;padding:10px 0;border-bottom:1px solid var(--rule)}
.prow .pl{font:11.5px var(--mono);color:var(--ink2)}
.ptrack{height:10px;background:var(--paper2);border-radius:3px;overflow:hidden;box-shadow:inset 0 0 0 1px var(--rule)}
.pfill{display:block;height:100%;background:var(--pine);border-radius:3px}
.pfill.r30{background:var(--note)}
.prow .pv{font-size:12px;text-align:right}
.dd{display:flex;flex-direction:column}
.dd-row{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,2fr) 60px 60px 78px 22px;grid-template-areas:"t b dec cov stk td";gap:16px;align-items:center;padding:11px 8px;margin:0 -8px;border:0;border-bottom:1px solid var(--rule);background:none;text-align:left;cursor:pointer;border-radius:8px;transition:background 150ms var(--ease)}
.dd-row:hover{background:var(--paper)}
.dd-row[aria-pressed="true"]{background:var(--pinet)}
.dd-row.hd{cursor:default;font:10.5px var(--mono);color:var(--ink3);letter-spacing:.06em;text-transform:uppercase;padding-top:0}
.dd-row.hd:hover{background:none}
.dd-b{grid-area:b}
.dd-n{font:12px var(--mono);color:var(--ink2);text-align:right}
.dd-dec{grid-area:dec}.dd-cov{grid-area:cov}.dd-stk{grid-area:stk}
/* log */
.feed-day{display:grid;grid-template-columns:170px minmax(0,1fr);gap:28px;padding:16px 0 6px;border-top:1px solid var(--rule2)}
.feed-date{position:sticky;top:20px;align-self:start}
.fd-d{font-size:19px;line-height:1.2}
.feed-date .mono{display:block;font-size:11px;color:var(--ink3);margin-top:4px}
.feed-list .entry:first-child{padding-top:2px}
.feed-list .entry:last-child{border-bottom:0}
@media (max-width:1180px){.band{grid-template-columns:repeat(3,minmax(0,1fr))}.band .stat:nth-child(3n+1){border-left:0;padding-left:2px}.band .stat:nth-child(n+4){border-top:1px solid var(--rule)}.split{grid-template-columns:minmax(0,1fr)}}
@media (max-width:1080px){.ins-grid{grid-template-columns:minmax(0,1fr)}.ins-grid>.sec+.sec{margin-top:34px}}
@media (max-width:899px){
.rail{display:none}
main{margin-left:0;padding:0 14px calc(92px + env(safe-area-inset-bottom))}
.mhead{display:flex;align-items:center;gap:10px;position:sticky;top:0;z-index:30;height:54px;margin:0 -14px 0;padding:0 14px;background:var(--canvas);border-bottom:1px solid var(--rule)}
.mh-date{font:600 13px var(--sans);color:var(--ink);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
.mhead .ctls{margin-left:auto}
.mhead .ctl{height:32px;min-width:32px;padding:0 7px}
.tabbar{display:grid;grid-template-columns:repeat(4,1fr);position:fixed;left:0;right:0;bottom:0;z-index:40;padding:0 6px env(safe-area-inset-bottom);background:var(--paper);border-top:1px solid var(--rule2);box-shadow:inset 0 1px 0 var(--hi)}
.tab{position:relative;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;height:62px;border:0;background:none;color:var(--ink3);font-size:11px;font-weight:500;cursor:pointer;transition:color 150ms var(--ease)}
.tab svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}
.tab:active svg{transform:translateY(1px)}
.tab[aria-current="page"]{color:var(--pine)}
.tab[aria-current="page"]::before{content:"";position:absolute;top:-1px;left:50%;width:22px;margin-left:-11px;height:2px;border-radius:0 0 2px 2px;background:var(--pine)}
.statusline{padding:10px 0 12px;font-size:11px}
.statusline .tz{display:none}
.sec{margin-top:26px}
.ph h1{font-size:26px}
.hero{grid-template-columns:minmax(0,1fr)}
.hero-main{padding:18px 18px 16px}
.hero-side{border-left:0;border-top:1px solid var(--rule);border-radius:0 0 11px 11px;padding:16px 18px 14px;display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.2fr);column-gap:16px}
.hero-side .kicker{grid-column:1/-1}
.hero-side .week{grid-column:2;grid-row:2/4;padding-top:10px;margin-top:0}
.hero-side .streaks{grid-column:1/-1}
.pace-big{margin-top:10px}.pace-big .num{font-size:44px}
.pace-row{flex-direction:column;gap:4px;font-size:11px}
.hero-date{font-size:24px;margin:8px 0 14px}
.big .num{font-size:72px}
.big .den{font-size:24px}
.tally{margin-top:14px;gap:6px 14px}
.today-mods{flex-wrap:nowrap;overflow-x:auto;scrollbar-width:none;margin:16px -18px 0;padding:14px 18px 0}
.today-mods::-webkit-scrollbar{display:none}
.stat .v{font-size:24px}
.stat .v .du-h{margin-right:5px}
.band .stat{padding:12px 10px 12px}
.rrow{grid-template-columns:minmax(0,1fr) auto auto 22px;grid-template-areas:"t cov stk td" "s s s s";gap:8px 12px;padding:11px 8px}
.dd-row{grid-template-columns:repeat(3,minmax(0,1fr)) 22px;grid-template-areas:"t t t td" "b b b b" "dec cov stk stk";gap:8px 10px;padding:12px 8px}
.dd-row.hd{display:none}
.dd-n{text-align:left}
.dd-n::before{content:attr(data-k) " ";color:var(--ink3)}
.fstats{grid-template-columns:repeat(3,minmax(0,1fr))}
.fstats .stat:nth-child(3n+1){border-left:0;padding-left:2px}
.fstats .stat:nth-child(n+4){border-top:1px solid var(--rule);padding-top:10px}
.detail{padding:16px}
.detail-b{grid-template-columns:minmax(0,1fr);gap:8px}
.detail-h .tally{margin:4px 0 0}
.bd-leg,.bd-leg.c6{grid-template-columns:repeat(3,minmax(0,1fr))}
.bd-leg>div:nth-child(3n+1){border-left:0;padding-left:0}
.bd-leg>div:nth-child(n+4){border-top:1px solid var(--rule);margin-top:10px}
.feed-day{grid-template-columns:minmax(0,1fr);gap:4px;padding-top:0}
.feed-date{position:sticky;top:54px;z-index:5;background:var(--canvas);padding:12px 0 8px;display:flex;align-items:baseline;gap:10px;border-bottom:1px solid var(--rule)}
.fd-d{font-size:16px}
.feed-date .mono{display:inline;margin:0}
}
@media (max-width:420px){
.mhead .lang-ctl{min-width:30px;padding:0 6px}
.plan-card{padding:14px 14px 12px}
.pf-title{font-size:17.5px}
.advice{padding:16px 14px 14px}
.adv-t{font-size:18px}
.hero-main{padding:16px 14px 14px}
.hero-side{padding:14px 14px 12px;column-gap:10px}
.mx-name{padding:0 8px;font-size:12px}
.detail-plan{padding:9px 10px}
}
`;

const HEAD = (title, extraHead = "") =>
  `<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><meta name="robots" content="noindex, nofollow"><meta name="theme-color" content="#F5F1E9" media="(prefers-color-scheme: light)"><meta name="theme-color" content="#151716" media="(prefers-color-scheme: dark)"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="DailyTrack"><title>${title}</title><link rel="manifest" href="/manifest.webmanifest"><link rel="icon" type="image/png" href="/icon.png"><link rel="apple-touch-icon" href="/icon.png"><link rel="stylesheet" href="/fonts/latin.css">${extraHead}`;

function cjkFontHref(lang) {
  if (lang === "zh-CN") return "/fonts/zh-cn.css";
  if (lang === "zh-TW") return "/fonts/zh-tw.css";
  if (lang === "ja") return "/fonts/ja.css";
  return null;
}

export function renderGateHtml({ invalid = false } = {}) {
  const err = invalid
    ? '<p class="gate-err" role="alert">密钥无效，请重试 · Invalid key, please try again.</p>'
    : "";
  return `<!doctype html><html lang="zh-CN" data-theme="auto"><head>${HEAD("DailyTrack")}<style>${BASE_CSS}${GATE_CSS}</style></head><body class="gate"><main class="gate-card"><img class="brand-icon gate-icon" src="/icon.png" alt="" width="64" height="64"><h1>DailyTrack</h1><p class="gate-sub">私人 · Private</p>${err}<form method="post" action="/auth"><label><span class="sr">访问密钥 · Access key</span><input type="password" name="k" required></label><button type="submit">解锁 · Unlock</button></form></main></body></html>`;
}

const NAV = [
  ["overview", "01", { "zh-CN": "概览", "zh-TW": "總覽", en: "Overview", ja: "概要" }],
  ["matrix", "02", { "zh-CN": "矩阵", "zh-TW": "矩陣", en: "Matrix", ja: "マトリクス" }],
  ["insights", "03", { "zh-CN": "洞察", "zh-TW": "洞察", en: "Insights", ja: "分析" }],
  ["log", "04", { "zh-CN": "日志", "zh-TW": "日誌", en: "Log", ja: "履歴" }],
];
const LANG_SHORT = { "zh-CN": "简", "zh-TW": "繁", en: "EN", ja: "日" };
const LANG_OPTS = [
  ["zh-CN", "简体中文"],
  ["zh-TW", "繁體中文"],
  ["en", "English"],
  ["ja", "日本語"],
];

function normLang(raw) {
  if (!raw || raw === "auto") return "auto";
  const s = String(raw).trim().toLowerCase();
  if (s === "en" || s.startsWith("en-")) return "en";
  if (s === "ja" || s.startsWith("ja-")) return "ja";
  if (s === "zh-tw" || s === "zh-hk" || s === "zh-mo" || s.indexOf("hant") >= 0) return "zh-TW";
  if (s === "zh" || s === "zh-cn" || s === "zh-sg" || s.indexOf("hans") >= 0 || s.startsWith("zh")) return "zh-CN";
  return "auto";
}

export const ELASTIC_PLANNING_MARKER = "DAILYTRACK_ELASTIC_PLANNING_V1";

export function createPlanningHelpers() {
  const MARKER = "DAILYTRACK_ELASTIC_PLANNING_V1";
  const DAY_MODES = ["work", "rest", "rest_am", "rest_pm"];
  const FOCUS_STATUSES = ["rest", "unplanned", "unknown", "incomplete", "complete"];
  const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
  const ISO_OFFSET_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/;

  function isPlainObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  function isValidDateStr(s) {
    if (typeof s !== "string" || !DATE_RE.test(s)) return false;
    const parts = s.split("-").map(Number);
    const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    return dt.getUTCFullYear() === parts[0] && dt.getUTCMonth() === parts[1] - 1 && dt.getUTCDate() === parts[2];
  }

  function localDateInTz(d, tz) {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: tz,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(d);
    const byType = {};
    for (let i = 0; i < parts.length; i++) byType[parts[i].type] = parts[i].value;
    return byType.year + "-" + byType.month + "-" + byType.day;
  }

  function isValidTimeZone(tz) {
    if (typeof tz !== "string" || !tz || tz.trim() !== tz) return false;
    try {
      new Intl.DateTimeFormat("en-CA", { timeZone: tz }).format(new Date(0));
      return true;
    } catch {
      return false;
    }
  }

  function validatePlanningProjection(proj) {
    if (!isPlainObject(proj)) return { valid: false, reason: "not_object" };
    if (!Number.isInteger(proj.schema_version) || proj.schema_version !== 1) {
      return { valid: false, reason: "unsupported_version" };
    }
    if (proj.marker !== MARKER) return { valid: false, reason: "invalid_marker" };
    if (!isValidTimeZone(proj.timezone)) return { valid: false, reason: "invalid_timezone" };
    if (!isValidDateStr(proj.date)) return { valid: false, reason: "invalid_date" };
    if (
      typeof proj.as_of !== "string" ||
      !ISO_OFFSET_RE.test(proj.as_of) ||
      !isValidDateStr(proj.as_of.slice(0, 10)) ||
      !Number.isFinite(Date.parse(proj.as_of))
    ) {
      return { valid: false, reason: "invalid_as_of" };
    }
    if (proj.day_mode !== null && DAY_MODES.indexOf(proj.day_mode) < 0) {
      return { valid: false, reason: "invalid_day_mode" };
    }
    if (typeof proj.focus_status !== "string" || FOCUS_STATUSES.indexOf(proj.focus_status) < 0) {
      return { valid: false, reason: "invalid_focus_status" };
    }
    if (proj.plan_revision !== null && (!Number.isInteger(proj.plan_revision) || proj.plan_revision < 1)) {
      return { valid: false, reason: "invalid_plan_revision" };
    }
    if (!Array.isArray(proj.warnings) || proj.warnings.some((w) => typeof w !== "string")) {
      return { valid: false, reason: "invalid_warnings" };
    }
    let focus = null;
    if (proj.focus !== null) {
      if (!isPlainObject(proj.focus)) return { valid: false, reason: "invalid_focus" };
      const did = proj.focus.delivery_id;
      const lbl = proj.focus.label;
      const ref = proj.focus.evidence_ref;
      if (
        typeof did !== "string" || !did.trim() ||
        typeof lbl !== "string" || lbl.trim().length < 1 || lbl.trim().length > 60 ||
        typeof ref !== "string" || !ref.trim()
      ) {
        return { valid: false, reason: "invalid_focus_fields" };
      }
      focus = { delivery_id: did, label: lbl.trim(), evidence_ref: ref };
    }
    if (proj.day_mode === "rest") {
      if (proj.focus_status !== "rest" || focus !== null || proj.plan_revision !== null) {
        return { valid: false, reason: "inconsistent_rest" };
      }
    } else if (proj.focus_status === "rest") {
      return { valid: false, reason: "inconsistent_rest" };
    }
    if (proj.day_mode === null) {
      if (focus !== null || proj.focus_status === "complete" || proj.focus_status === "incomplete" || proj.focus_status === "unplanned") {
        return { valid: false, reason: "inconsistent_null_mode" };
      }
    }
    if ((proj.focus_status === "complete" || proj.focus_status === "incomplete") && focus === null) {
      return { valid: false, reason: "missing_focus_for_decision" };
    }
    if (proj.focus_status === "unplanned" && focus !== null) {
      return { valid: false, reason: "unexpected_focus_for_unplanned" };
    }
    return {
      valid: true,
      projection: {
        schema_version: 1,
        marker: MARKER,
        timezone: proj.timezone,
        as_of: proj.as_of,
        date: proj.date,
        day_mode: proj.day_mode,
        plan_revision: proj.plan_revision,
        focus,
        focus_status: proj.focus_status,
        warnings: proj.warnings.slice(),
      },
    };
  }

  function resolveRenderDate(renderAt) {
    const dt = renderAt == null ? new Date() : (renderAt instanceof Date ? renderAt : new Date(renderAt));
    return Number.isNaN(dt.getTime()) ? null : dt;
  }

  function evaluateTodayPlanning(proj, renderAt) {
    const check = validatePlanningProjection(proj);
    if (!check.valid) return { valid: false, useForToday: false, reason: check.reason };
    const p = check.projection;
    if (p.day_mode === null) return { valid: true, useForToday: false, reason: "no_day_mode" };
    const renderDate = resolveRenderDate(renderAt);
    if (!renderDate) return { valid: true, useForToday: false, reason: "invalid_render_at" };
    const asOfMs = Date.parse(p.as_of);
    if (asOfMs > renderDate.getTime()) return { valid: true, useForToday: false, reason: "future_as_of" };
    const renderLocal = localDateInTz(renderDate, p.timezone);
    const asOfLocal = localDateInTz(new Date(asOfMs), p.timezone);
    if (p.date !== renderLocal || asOfLocal !== renderLocal) {
      const reason = p.date > renderLocal || asOfLocal > renderLocal ? "future" : "stale";
      return { valid: true, useForToday: false, reason };
    }
    return { valid: true, useForToday: true, projection: p };
  }

  function evaluateDayPlanning(proj, targetDate, renderAt) {
    const check = validatePlanningProjection(proj);
    if (!check.valid) return null;
    const p = check.projection;
    if (p.day_mode === null || p.date !== targetDate) return null;
    const renderDate = resolveRenderDate(renderAt);
    if (!renderDate) return null;
    const asOfMs = Date.parse(p.as_of);
    if (asOfMs > renderDate.getTime()) return null;
    const renderLocal = localDateInTz(renderDate, p.timezone);
    if (targetDate > renderLocal) return null;
    return p;
  }

  return { validatePlanningProjection, evaluateTodayPlanning, evaluateDayPlanning };
}

export const {
  validatePlanningProjection,
  evaluateTodayPlanning,
  evaluateDayPlanning,
} = createPlanningHelpers();

export function renderHtml(
  data,
  { lang = "auto", theme = "auto", canLogout = false, analyticsFnSource = "" } = {},
) {
  const pref = normLang(lang);
  const htmlLang = pref === "auto" ? "zh-CN" : pref;
  const activeTag = LANG_SHORT[htmlLang] || "简";
  const htmlTheme = theme === "dark" || theme === "light" ? theme : "auto";
  const payload = JSON.stringify(data).replace(/</g, "\\u003c");
  const planningFnSource = createPlanningHelpers.toString().replace(/<\//g, "<\\/");
  const langPicker = `<label class="ctl lang-ctl lang-wrap" title="Language / 语言 / 語言 / 言語"><span data-lang-tag>${activeTag}</span><select class="lang-sel" data-act="lang-select" aria-label="Language">${LANG_OPTS.map(
    ([val, lbl]) => `<option value="${val}"${val === htmlLang ? " selected" : ""}>${lbl}</option>`,
  ).join("")}</select></label>`;
  const controls = `<div class="ctls">${langPicker}<button type="button" class="ctl" data-act="theme" aria-label="Theme" data-i18n-label="theme">${IC.theme}</button><button type="button" class="ctl" data-act="refresh" aria-label="Refresh" data-i18n-label="refresh">${IC.refresh}</button>${
    canLogout
      ? `<form method="post" action="/logout"><button type="submit" class="ctl" aria-label="Lock" data-i18n-label="logout">${IC.lock}</button></form>`
      : ""
  }</div>`;
  const rail = `<aside class="rail"><div class="brand"><img class="brand-icon" src="/icon.png" alt="" width="30" height="30"><span class="brand-name">DailyTrack</span></div><nav class="nav" aria-label="Primary">${NAV.map(
    ([v, i, labs]) =>
      `<button type="button" class="nav-btn" data-view="${v}"><span class="idx">${i}</span><span data-i18n="${v}">${labs[htmlLang] || labs["zh-CN"]}</span></button>`,
  ).join("")}</nav><div class="rail-foot">${controls}</div></aside>`;
  const mhead = `<header class="mhead"><img class="brand-icon" src="/icon.png" alt="" width="26" height="26"><span class="mh-date" data-today></span>${controls}</header>`;
  const tabbar = `<nav class="tabbar" aria-label="Primary">${NAV.map(
    ([v, , labs]) =>
      `<button type="button" class="tab" data-view="${v}">${IC[v]}<span data-i18n="${v}">${labs[htmlLang] || labs["zh-CN"]}</span></button>`,
  ).join("")}</nav>`;
  const defs = `<svg width="0" height="0" style="position:absolute" aria-hidden="true" focusable="false"><defs><pattern id="dt-hatch" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="1" y1="0" x2="1" y2="4" class="hatch-ln" stroke-width="1.6"/></pattern></defs></svg>`;
  const cjkHref = cjkFontHref(htmlLang);
  const extraHead = cjkHref ? `<link id="dt-cjk-font" rel="stylesheet" href="${cjkHref}">` : "";
  return `<!doctype html><html lang="${htmlLang}" data-theme="${htmlTheme}" data-lang-pref="${pref}"><head>${HEAD("DailyTrack", extraHead)}<style>${BASE_CSS}${APP_CSS}</style></head><body>${defs}${rail}<main>${mhead}<div class="wrap"><div class="statusline" id="status"></div><div id="view"></div></div></main>${tabbar}<script id="dt-data" type="application/json">${payload}</script><script>
const __name = (fn, value) => Object.defineProperty(fn, "name", { value, configurable: true });
const DATA = JSON.parse(document.getElementById("dt-data").textContent);
const computeAnalytics = ${analyticsFnSource || "null"};
const planningHelpers = (${planningFnSource})();
(${clientMain.toString()})(DATA, computeAnalytics, planningHelpers);
if ("serviceWorker" in navigator) { navigator.serviceWorker.register("/sw.js").catch(function () {}); }
</script></body></html>`;
}

/* ------------------------------------------------------------------ */
/* Client runtime (serialized into the page; must not reference module scope). */
function clientMain(DATA, computeAnalytics, planningHelpers) {
  "use strict";
  const doc = document;
  const root = doc.documentElement;
  const NS = "http://www.w3.org/2000/svg";
  const CODES = ["c", "p", "i", "n", "u"];
  const VIEWS = ["overview", "matrix", "insights", "log"];
  const LANGS = ["zh-CN", "zh-TW", "en", "ja"];
  const LANG_SHORT = { "zh-CN": "简", "zh-TW": "繁", en: "EN", ja: "日" };
  const CJK_CSS = { "zh-CN": "/fonts/zh-cn.css", "zh-TW": "/fonts/zh-tw.css", ja: "/fonts/ja.css" };
  function syncFontCss(code) {
    const href = CJK_CSS[code] || null;
    let link = doc.getElementById("dt-cjk-font");
    if (!href) {
      if (link) link.remove();
      return;
    }
    if (!link) {
      link = doc.createElement("link");
      link.id = "dt-cjk-font";
      link.rel = "stylesheet";
      doc.head.appendChild(link);
    }
    if (link.getAttribute("href") !== href) link.setAttribute("href", href);
  }
  const I18N = {
    "zh-CN": {
      overview: "概览", matrix: "矩阵", insights: "洞察", log: "日志",
      theme: "切换主题", refresh: "刷新", logout: "锁定",
      today: "今日", completedToday: "项完成",
      s_c: "完成", s_p: "部分", s_i: "未完成", s_u: "未知", s_n: "记录", s_w: "待反馈", s_off: "未排", s_pre: "未开始",
      a_w: "已排待反馈", a_off: "明确未排", a_pre: "未开始", a_u: "状态未知", a_b: "今天暂无记录或排期信息",
      pending: "待同步", pendingN: "条待同步", review: "待复核", stale: "数据可能已过期", asOf: "更新",
      pace: "完成节奏", rate7: "近 7 日", rate30: "近 30 日", streak: "当前连续", best: "最佳连续", streakBest: "连续/最佳", dayUnit: "天",
      activeDays: "活跃天数", recordedDays: "记录天数", coverage: "记录率", duration: "时长", duration30: "30 日时长",
      activity: "活跃", decided: "完成率", c7: "7 日完成", c30: "30 日完成",
      trend: "30 日走势", advice: "建议", modules: "模块",
      tm_today: "今日", tm_upcoming: "即将", tm_past: "过往", tm_latest: "最新", open: "打开",
      all: "全部", heat: "30 日热力", rhythm: "周节律", breakdown: "状态构成", deep: "模块对比",
      peak: "高峰", quiet: "低谷", avg: "均值", byRecords: "按记录", byDays: "按天", active7: "7 日活跃",
      noEntries: "当日无记录", noData: "暂无数据", items: "条", noteOnly: "仅记录", since: "始于",
      composition: "构成", tracked: "追踪", feed: "收件箱", select: "选择日期", avgDone: "日均完成",
      ptUnit: "百分点", paceVs: "百分点 · 近 7 日 vs 30 日", langLabel: "语言",
      planRow: "日计划", dm_work: "工作日", dm_rest: "全天休息", dm_rest_am: "上午休息", dm_rest_pm: "下午休息",
      slot_am: "可用时段：上午", slot_pm: "可用时段：下午",
      fs_rest: "全天休息", fs_unplanned: "未排", fs_unknown: "未知", fs_incomplete: "明确未做",
      fs_complete: "今日重点已完成", fs_complete_short: "重点完成",
      planRestTitle: "今日全天休息", planUnplannedTitle: "今日未排核心交付", planFocusLabel: "今日核心交付",
      planVoluntary: "今日主动记录", viewDayActivity: "查看当日活动",
      warn_conflicting_evidence: "存在冲突回执", warn_evidence_unavailable: "事实库暂不可用",
    },
    "zh-TW": {
      overview: "總覽", matrix: "矩陣", insights: "洞察", log: "日誌",
      theme: "切換主題", refresh: "重新整理", logout: "鎖定",
      today: "今日", completedToday: "項完成",
      s_c: "完成", s_p: "部分", s_i: "未完成", s_u: "未知", s_n: "記錄", s_w: "待回饋", s_off: "未排", s_pre: "尚未開始",
      a_w: "已排待回饋", a_off: "明確未排", a_pre: "尚未開始", a_u: "狀態未知", a_b: "今天暫無紀錄或排程資訊",
      pending: "待同步", pendingN: "筆待同步", review: "待覆核", stale: "資料可能已過期", asOf: "更新",
      pace: "完成節奏", rate7: "近 7 日", rate30: "近 30 日", streak: "目前連續", best: "最佳連續", streakBest: "連續/最佳", dayUnit: "天",
      activeDays: "活躍天數", recordedDays: "記錄天數", coverage: "記錄率", duration: "時長", duration30: "30 日時長",
      activity: "活躍", decided: "完成率", c7: "7 日完成", c30: "30 日完成",
      trend: "30 日走勢", advice: "建議", modules: "模組",
      tm_today: "今日", tm_upcoming: "即將", tm_past: "過往", tm_latest: "最新", open: "開啟",
      all: "全部", heat: "30 日熱力", rhythm: "週節律", breakdown: "狀態構成", deep: "模組對比",
      peak: "高峰", quiet: "低谷", avg: "均值", byRecords: "按記錄", byDays: "按天", active7: "7 日活躍",
      noEntries: "當日無記錄", noData: "尚無資料", items: "筆", noteOnly: "僅記錄", since: "始於",
      composition: "構成", tracked: "追蹤", feed: "收件匣", select: "選擇日期", avgDone: "日均完成",
      ptUnit: "百分點", paceVs: "百分點 · 近 7 日 vs 30 日", langLabel: "語言",
      planRow: "日計畫", dm_work: "工作日", dm_rest: "全天休息", dm_rest_am: "上午休息", dm_rest_pm: "下午休息",
      slot_am: "可用時段：上午", slot_pm: "可用時段：下午",
      fs_rest: "全天休息", fs_unplanned: "未排", fs_unknown: "未知", fs_incomplete: "明確未做",
      fs_complete: "今日重點已完成", fs_complete_short: "重點完成",
      planRestTitle: "今日全天休息", planUnplannedTitle: "今日未排核心交付", planFocusLabel: "今日核心交付",
      planVoluntary: "今日主動記錄", viewDayActivity: "查看當日活動",
      warn_conflicting_evidence: "存在衝突回執", warn_evidence_unavailable: "事實庫暫不可用",
    },
    en: {
      overview: "Overview", matrix: "Matrix", insights: "Insights", log: "Log",
      theme: "Toggle theme", refresh: "Refresh", logout: "Lock",
      today: "Today", completedToday: "complete",
      s_c: "Complete", s_p: "Partial", s_i: "Incomplete", s_u: "Unknown", s_n: "Note", s_w: "Awaiting", s_off: "Unscheduled", s_pre: "Not started",
      a_w: "Scheduled, awaiting feedback", a_off: "Explicitly unscheduled", a_pre: "Not started", a_u: "Status unknown", a_b: "No record or schedule information for today",
      pending: "Pending", pendingN: "pending sync", review: "Review", stale: "Data may be stale", asOf: "Updated",
      pace: "Completion pace", rate7: "Last 7d", rate30: "Last 30d", streak: "Streak", best: "Best", streakBest: "Streak", dayUnit: "d",
      activeDays: "Active days", recordedDays: "Recorded", coverage: "Log rate", duration: "Duration", duration30: "30d time",
      activity: "Activity", decided: "Completion", c7: "Done · 7d", c30: "Done · 30d",
      trend: "30-day trend", advice: "Advice", modules: "Modules",
      tm_today: "Today", tm_upcoming: "Upcoming", tm_past: "Past", tm_latest: "Latest", open: "Open",
      all: "All", heat: "30-day heatmap", rhythm: "Weekday rhythm", breakdown: "Status mix", deep: "Module comparison",
      peak: "Peak", quiet: "Quiet", avg: "avg", byRecords: "by records", byDays: "by days", active7: "Active 7d",
      noEntries: "No entries this day", noData: "No data yet", items: "items", noteOnly: "Notes only", since: "Since",
      composition: "Mix", tracked: "Tracked", feed: "Inbox", select: "Select day", avgDone: "Avg done",
      ptUnit: "pt", paceVs: "pt · 7d vs 30d", langLabel: "Language",
      planRow: "Plan", dm_work: "Workday", dm_rest: "Full rest", dm_rest_am: "Morning rest", dm_rest_pm: "Afternoon rest",
      slot_am: "Available: Morning", slot_pm: "Available: Afternoon",
      fs_rest: "Rest day", fs_unplanned: "Unplanned", fs_unknown: "Unknown", fs_incomplete: "Not done",
      fs_complete: "Today's focus complete", fs_complete_short: "Focus done",
      planRestTitle: "Full rest day", planUnplannedTitle: "No core delivery scheduled", planFocusLabel: "Core delivery",
      planVoluntary: "Logged today", viewDayActivity: "View day log",
      warn_conflicting_evidence: "Conflicting evidence", warn_evidence_unavailable: "Evidence unavailable",
    },
    ja: {
      overview: "概要", matrix: "マトリクス", insights: "分析", log: "履歴",
      theme: "テーマ切替", refresh: "更新", logout: "ロック",
      today: "今日", completedToday: "件完了",
      s_c: "完了", s_p: "一部", s_i: "未実施", s_u: "不明", s_n: "記録", s_w: "未入力", s_off: "予定外", s_pre: "開始前",
      a_w: "予定あり・未入力", a_off: "予定外", a_pre: "開始前", a_u: "状態不明", a_b: "今日の記録・予定情報なし",
      pending: "同期待ち", pendingN: "件の同期待ち", review: "要確認", stale: "更新が古い可能性", asOf: "更新",
      pace: "完了ペース", rate7: "直近 7日", rate30: "直近 30日", streak: "現在連続", best: "最長連続", streakBest: "連続/最長", dayUnit: "日",
      activeDays: "活動日数", recordedDays: "記録日数", coverage: "記録率", duration: "時間", duration30: "30日合計",
      activity: "活動", decided: "完了率", c7: "7日完了", c30: "30日完了",
      trend: "30日推移", advice: "提案", modules: "モジュール",
      tm_today: "今日", tm_upcoming: "予定", tm_past: "過去", tm_latest: "最新", open: "開く",
      all: "すべて", heat: "30日ヒートマップ", rhythm: "曜日リズム", breakdown: "状態内訳", deep: "モジュール比較",
      peak: "最多", quiet: "最少", avg: "平均", byRecords: "記録数基準", byDays: "日数基準", active7: "7日活動",
      noEntries: "この日の記録はありません", noData: "データなし", items: "件", noteOnly: "記録のみ", since: "開始",
      composition: "内訳", tracked: "追跡", feed: "受信箱", select: "日付選択", avgDone: "日平均",
      ptUnit: "pt", paceVs: "pt · 7日 vs 30日", langLabel: "言語",
      planRow: "日計画", dm_work: "稼働日", dm_rest: "終日休息", dm_rest_am: "午前休息", dm_rest_pm: "午後休息",
      slot_am: "稼働枠：午前", slot_pm: "稼働枠：午後",
      fs_rest: "終日休息", fs_unplanned: "未設定", fs_unknown: "不明", fs_incomplete: "未実施",
      fs_complete: "本日の重点完了", fs_complete_short: "重点完了",
      planRestTitle: "本日は終日休息", planUnplannedTitle: "本日のコア成果物は未設定", planFocusLabel: "本日のコア成果物",
      planVoluntary: "本日の自主記録", viewDayActivity: "当日の記録を見る",
      warn_conflicting_evidence: "記録に競合あり", warn_evidence_unavailable: "事実データ未接続",
    },
  };
  const WD = {
    "zh-CN": ["一", "二", "三", "四", "五", "六", "日"],
    "zh-TW": ["一", "二", "三", "四", "五", "六", "日"],
    en: ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"],
    ja: ["月", "火", "水", "木", "金", "土", "日"],
  };
  const WDL = {
    "zh-CN": ["周一", "周二", "周三", "周四", "周五", "周六", "周日"],
    "zh-TW": ["週一", "週二", "週三", "週四", "週五", "週六", "週日"],
    en: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
    ja: ["月曜", "火曜", "水曜", "木曜", "金曜", "土曜", "日曜"],
  };
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

  function parseLang(raw) {
    if (!raw || raw === "auto") return null;
    const s = String(raw).trim().toLowerCase();
    if (s === "en" || s.slice(0, 3) === "en-") return "en";
    if (s === "ja" || s.slice(0, 3) === "ja-") return "ja";
    if (s === "zh-tw" || s === "zh-hk" || s === "zh-mo" || s.indexOf("hant") >= 0) return "zh-TW";
    if (s === "zh" || s === "zh-cn" || s === "zh-sg" || s.indexOf("hans") >= 0 || s.slice(0, 3) === "zh-") return "zh-CN";
    return null;
  }

  const store = {
    get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage unavailable */ } },
  };
  const oneOf = (v, list) => (list.indexOf(v) >= 0 ? v : null);
  const qs = new URLSearchParams(location.search);
  const qLang = parseLang(qs.get("lang"));
  const qTheme = oneOf(qs.get("theme"), ["light", "dark"]);
  if (qLang) store.set("dt_lang", qLang);
  if (qTheme) store.set("dt_theme", qTheme);
  let lang = qLang || parseLang(store.get("dt_lang")) || parseLang(root.getAttribute("data-lang-pref")) ||
    parseLang(navigator.language || "") || "en";
  let theme = qTheme || oneOf(store.get("dt_theme"), ["light", "dark"]) || oneOf(root.getAttribute("data-theme"), ["light", "dark"]) || "auto";
  root.setAttribute("data-theme", theme);

  const modules = Array.isArray(DATA.modules) ? DATA.modules : [];
  const daily = DATA.daily || {};
  const entriesBy = DATA.entries || {};
  const dates = (Array.isArray(DATA.dates) ? DATA.dates.slice() : []).sort();
  const today = DATA.today || dates[dates.length - 1] || "";
  const modById = {};
  modules.forEach((m) => { modById[m.source_id] = m; });
  const rootModules = [];
  const parentOf = {};
  const rootOf = {};
  const subtreeOf = {};
  const mStack = [];
  modules.forEach((m) => {
    const d = Number(m.depth) || 0;
    while (mStack.length && (Number(mStack[mStack.length - 1].depth) || 0) >= d) mStack.pop();
    const par = mStack.length ? mStack[mStack.length - 1] : null;
    parentOf[m.source_id] = par ? par.source_id : null;
    rootOf[m.source_id] = par ? rootOf[par.source_id] : m.source_id;
    if (!par) rootModules.push(m);
    subtreeOf[m.source_id] = [];
    mStack.forEach((anc) => subtreeOf[anc.source_id].push(m));
    subtreeOf[m.source_id].push(m);
    mStack.push(m);
  });
  const descendantIdsOf = {};
  modules.forEach((m) => {
    const set = new Set();
    (subtreeOf[m.source_id] || [m]).forEach((x) => {
      if (x.source_id) set.add(x.source_id);
      if (x.title) set.add(x.title);
    });
    descendantIdsOf[m.source_id] = set;
  });

  const state = {
    view: oneOf(qs.get("view"), VIEWS) || "overview",
    range: 14, mxFocus: null, insFocus: null, logFocus: null, sel: today, metric: "activity",
  };

  /* ---------- helpers ---------- */
  const t = (k) => (I18N[lang] && I18N[lang][k] != null ? I18N[lang][k] : k);
  function add(el, kids) {
    if (kids == null || kids === false) return el;
    (Array.isArray(kids) ? kids : [kids]).forEach((c) => {
      if (c == null || c === false) return;
      if (Array.isArray(c)) { add(el, c); return; }
      el.appendChild(typeof c === "object" ? c : doc.createTextNode(String(c)));
    });
    return el;
  }
  function setAttrs(el, attrs, svg) {
    if (!attrs) return;
    Object.keys(attrs).forEach((k) => {
      const v = attrs[k];
      if (v == null || v === false) return;
      if (k === "text") el.textContent = String(v);
      else if (k === "class") { if (svg) el.setAttribute("class", v); else el.className = v; }
      else if (k.slice(0, 2) === "on" && typeof v === "function") el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : String(v));
    });
  }
  function h(tag, attrs, kids) { const el = doc.createElement(tag); setAttrs(el, attrs, false); return add(el, kids); }
  function s(tag, attrs, kids) { const el = doc.createElementNS(NS, tag); setAttrs(el, attrs, true); return add(el, kids); }
  const px = (v) => Math.round(v) + 0.5;
  function parts(d) { const a = String(d || "").split("-").map(Number); return { y: a[0] || 1970, m: a[1] || 1, d: a[2] || 1 }; }
  function dowOf(d) { const p = parts(d); return (new Date(Date.UTC(p.y, p.m - 1, p.d)).getUTCDay() + 6) % 7; }
  function fmtDay(d) {
    if (!d) return "—";
    const p = parts(d), w = dowOf(d);
    if (lang === "en") return WDL.en[w] + ", " + MON[p.m - 1] + " " + p.d;
    if (lang === "ja") return p.m + "月" + p.d + "日 (" + WD.ja[w] + ")";
    return p.m + "月" + p.d + "日 " + (WDL[lang] || WDL["zh-CN"])[w];
  }
  function fmtShort(d) {
    const p = parts(d);
    return lang === "en" ? MON[p.m - 1] + " " + p.d : p.m + "/" + p.d;
  }
  const wdShort = (w) => (WD[lang] || WD["zh-CN"])[w] || "";
  function fmtTime(iso) {
    if (!iso) return "—";
    const dt = new Date(iso);
    if (isNaN(dt.getTime())) return String(iso);
    const loc = lang === "ja" ? "ja-JP" : lang === "zh-TW" ? "zh-TW" : lang === "en" ? "en-GB" : "zh-CN";
    const o = { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false };
    try { return dt.toLocaleString(loc, Object.assign({ timeZone: DATA.timezone || undefined }, o)); }
    catch (e) { return dt.toLocaleString(loc, o); }
  }
  const isNum = (x) => typeof x === "number" && isFinite(x);
  const asPct = (x) => (isNum(x) ? (Math.abs(x) <= 1 ? x * 100 : x) : null);
  const fmtPct = (x) => { const v = asPct(x); return v == null ? "—" : Math.round(v) + "%"; };
  const fmtRawPct = (x) => (isNum(x) ? Math.round(x) + "%" : "—");
  function fmtMin(m) {
    if (!isNum(m)) return "—";
    m = Math.round(m);
    if (m < 60) return m + "m";
    return Math.floor(m / 60) + "h" + (m % 60 ? " " + String(m % 60).padStart(2, "0") + "m" : "");
  }
  function durNode(m) {
    if (!isNum(m)) return "—";
    m = Math.round(m);
    if (m < 60) return [String(m), h("small", { class: "du", text: "m" })];
    const hrs = Math.floor(m / 60), mins = m % 60;
    if (!mins) return [String(hrs), h("small", { class: "du", text: "h" })];
    return [String(hrs), h("small", { class: "du du-h", text: "h" }), String(mins).padStart(2, "0"), h("small", { class: "du", text: "m" })];
  }
  const fmtN = (x) => (isNum(x) ? String(Math.round(x * 10) / 10) : "—");
  function pctNode(v) { return v == null ? "—" : [String(Math.round(v)), h("small", { text: "%" })]; }
  const ALL_GLYPHS = ["c", "p", "i", "n", "w", "u", "off", "pre", "b"];
  const safeCode = (c) => (ALL_GLYPHS.indexOf(c) >= 0 ? c : "n");
  function scheduleStateFor(schedule, d) {
    if (!schedule || !d) return null;
    const rules = Array.isArray(schedule) ? schedule : [schedule];
    let active = null;
    for (let k = 0; k < rules.length; k++) {
      const r = rules[k];
      if (!r || typeof r.effective_from !== "string" || !Array.isArray(r.weekdays)) continue;
      if (r.effective_from <= d && (!active || r.effective_from > active.effective_from)) active = r;
    }
    if (!active) return null;
    return active.weekdays.indexOf(dowOf(d) + 1) >= 0 ? "scheduled" : "unscheduled";
  }
  function codeFor(m, d) {
    const c = m.days && m.days[d];
    if (c === "c" || c === "p" || c === "i" || c === "n" || c === "u") return c;
    if (m.since && d < m.since) return "pre";
    const sched = scheduleStateFor(m.schedule, d);
    if (sched === "unscheduled") return "off";
    if (sched === "scheduled") return "w";
    return d === today ? "b" : "u";
  }
  const pendFor = (m, d) => !!(m.pending_days && m.pending_days[d]);
  function glyphLabel(code) {
    const a = "a_" + code;
    return I18N[lang] && I18N[lang][a] != null ? I18N[lang][a] : t("s_" + code);
  }
  function glyph(code, opts) {
    opts = opts || {};
    code = safeCode(code || "u");
    const el = h("span", { class: "g g-" + code, role: "img", "data-status": code, "aria-label": glyphLabel(code) + (opts.pending ? " · " + t("pending") : "") });
    if (opts.pending) el.appendChild(h("span", { class: "pd" }));
    return el;
  }
  function modName(key) {
    if (key == null) return "";
    if (modById[key]) return modById[key].title;
    const m = modules.find((x) => x.title === key);
    return m ? m.title : String(key);
  }
  function entryMatches(e, sid) {
    const s = descendantIdsOf[sid];
    if (s) return s.has(e.module);
    const m = modById[sid];
    return e.module === sid || (m && e.module === m.title);
  }
  const safeUrl = (u) => typeof u === "string" && /^https?:\/\//i.test(u);
  function stat(k, v, unit, cls) {
    return h("div", { class: "stat" + (cls ? " " + cls : "") }, [
      h("div", { class: "k", text: k }),
      h("div", { class: "v" }, [v == null || v === "" ? "—" : v, unit ? h("small", { text: unit }) : null]),
    ]);
  }
  function seg(options, cur, on) {
    return h("div", { class: "seg", role: "group" }, options.map((o) =>
      h("button", { type: "button", "aria-pressed": String(o.v === cur), text: o.label, onclick: () => on(o.v) })));
  }
  function chips(cur, on) {
    const activeRoot = cur && modById[cur] ? rootOf[cur] : null;
    const topBar = h("div", { class: "chips", role: "group" }, [{ v: null, label: t("all") }]
      .concat(rootModules.map((m) => ({ v: m.source_id, label: m.title })))
      .map((o) => h("button", { type: "button", class: "chip", "aria-pressed": String(o.v === activeRoot), text: o.label, onclick: () => on(o.v) })));
    const subTree = activeRoot ? (subtreeOf[activeRoot] || []) : [];
    if (subTree.length <= 1) return topBar;
    const subBar = h("div", { class: "chips sub-chips", role: "group" }, [{ v: activeRoot, label: t("all") }]
      .concat(subTree.slice(1).map((m) => ({ v: m.source_id, label: m.title })))
      .map((o) => h("button", {
        type: "button",
        class: "chip sub",
        "aria-pressed": String(o.v === cur),
        text: o.label,
        onclick: () => on(o.v === activeRoot ? activeRoot : (cur === o.v ? activeRoot : o.v)),
      })));
    return h("div", {}, [topBar, subBar]);
  }
  function sec(no, title, tools, body, cls) {
    return h("section", { class: "sec" + (cls ? " " + cls : "") }, [
      h("header", { class: "sec-h" }, [h("span", { class: "no", text: no }), h("h2", { text: title }), tools ? h("div", { class: "tools" }, tools) : null]),
      body,
    ]);
  }
  function ph(title, sub) { return h("header", { class: "ph" }, [h("h1", { class: "disp", text: title }), sub ? h("span", { class: "mono", text: sub }) : null]); }
  function tally(dy, labels, keys) {
    const list = keys || CODES;
    return h("div", { class: "tally" }, list.map((k) =>
      h("span", { class: "tl" }, [glyph(k), labels ? h("span", { text: t("s_" + k) }) : null, h("b", { text: String((dy && dy[k]) || 0) })])));
  }
  function checkIconSvg() {
    return s("svg", { viewBox: "0 0 16 16", "aria-hidden": "true", "data-icon": "check" }, [
      s("path", { d: "M3.2 8.4 6.5 11.7 12.8 4.4" }),
    ]);
  }
  function planGlyph(p) {
    if (!p) return null;
    if (p.day_mode === "rest") {
      return h("span", { class: "pg pg-rest", role: "img", "aria-label": t("dm_rest") });
    }
    if (p.day_mode === "rest_am" || p.day_mode === "rest_pm") {
      const done = p.focus_status === "complete";
      const cls = "pg " + (p.day_mode === "rest_am" ? "pg-rest-am" : "pg-rest-pm") + (done ? " pg-done" : "");
      const lbl = t("dm_" + p.day_mode) + " · " + t("fs_" + p.focus_status);
      return h("span", { class: cls, role: "img", "aria-label": lbl }, done ? [h("span", { class: "pg-chk" })] : null);
    }
    if (p.focus_status === "unplanned") {
      return h("span", { class: "pg pg-unplanned", role: "img", "aria-label": t("fs_unplanned") });
    }
    if (p.focus_status === "complete") {
      return h("span", { class: "pg pg-complete", role: "img", "aria-label": t("fs_complete") }, [checkIconSvg()]);
    }
    if (p.focus_status === "incomplete") {
      return h("span", { class: "pg pg-incomplete", role: "img", "aria-label": t("fs_incomplete") });
    }
    return h("span", { class: "pg pg-unknown", role: "img", "aria-label": t("fs_unknown") });
  }
  function legend(hasPlans) {
    const list = ["c", "p", "i", "n", "w", "u", "off"];
    const items = list.map((k) => h("span", {}, [glyph(k), h("span", { text: t("s_" + k) })]))
      .concat([h("span", {}, [h("span", { class: "g g-pend" }, [h("span", { class: "pd" })]), h("span", { text: t("pending") })])]);
    if (hasPlans) {
      items.push(
        h("span", {}, [h("span", { class: "pg pg-rest", role: "img", "aria-label": t("dm_rest") }), h("span", { text: t("dm_rest") })]),
        h("span", {}, [h("span", { class: "pg pg-rest-am", role: "img", "aria-label": t("dm_rest_am") }), h("span", { text: t("dm_rest_am") })]),
        h("span", {}, [h("span", { class: "pg pg-rest-pm", role: "img", "aria-label": t("dm_rest_pm") }), h("span", { text: t("dm_rest_pm") })]),
        h("span", {}, [h("span", { class: "pg pg-unplanned", role: "img", "aria-label": t("fs_unplanned") }), h("span", { text: t("fs_unplanned") })]),
        h("span", {}, [h("span", { class: "pg pg-complete", role: "img", "aria-label": t("fs_complete_short") }, [checkIconSvg()]), h("span", { text: t("fs_complete_short") })]),
      );
    }
    return h("div", { class: "legend" }, items);
  }
  function readoutItems(d, metric) {
    const out = [h("b", { text: fmtDay(d.date) })];
    if (d.preStart) { out.push(h("span", { text: t("a_pre") })); return out; }
    if (d.unscheduled) { out.push(h("span", { text: t("a_off") })); return out; }
    if (metric === "duration") out.push(h("span", { text: t("duration") + " " + fmtMin(d.min) }));
    ["c", "p", "i", "n", "w", "u"].forEach((k) => { if (d[k]) out.push(h("span", { class: "ri" }, [glyph(k), h("span", { text: t("s_" + k) + " " + fmtN(d[k]) })])); });
    if (d.pending) out.push(h("span", { class: "live" }, [h("span", { class: "dot" }), h("span", { text: t("pending") })]));
    return out;
  }
  function sbar(o, total) {
    const keys = o && o.w > 0 ? ["c", "p", "i", "n", "w", "u"] : CODES;
    const tot = total || keys.reduce((x, k) => x + (o[k] || 0), 0);
    const bar = h("div", { class: "sbar", role: "img", "aria-label": keys.map((k) => t("s_" + k) + " " + (o[k] || 0)).join(", ") });
    if (!tot) { bar.appendChild(h("span", { class: "sb sb-u", style: "width:100%" })); return bar; }
    keys.forEach((k) => { const v = o[k] || 0; if (v > 0) bar.appendChild(h("span", { class: "sb sb-" + k, style: "width:" + (100 * v / tot).toFixed(2) + "%" })); });
    return bar;
  }

  /* ---------- analytics ---------- */
  function fallback(D, focus) {
    const m = focus ? modById[focus] : null;
    const series = dates.map((d) => {
      const o = { date: d, dow: dowOf(d), c: 0, p: 0, i: 0, n: 0, w: 0, u: 0, min: null, pending: false, preStart: false, unscheduled: false, awaiting: false };
      if (m) {
        const c = codeFor(m, d);
        if (c === "pre") o.preStart = true;
        else if (c === "off") o.unscheduled = true;
        else { o[c === "b" ? "u" : c] += 1; if (c === "w") o.awaiting = true; }
        o.pending = pendFor(m, d);
      } else {
        const x = daily[d] || {};
        CODES.forEach((k) => { o[k] = x[k] || 0; });
        o.min = isNum(x.min) ? x.min : null; o.pending = !!x.pending;
      }
      o.recorded = o.c + o.p + o.i + o.n > 0; o.active = o.c + o.p > 0; o.score = o.c + o.p * 0.5;
      return o;
    });
    return { focusMod: m, dailySeries: series, trackedDays: series.filter((x) => !x.preStart && !x.unscheduled).length,
      activeDays: series.filter((x) => x.active).length, recordedDays: series.filter((x) => x.recorded).length,
      hasDuration: series.some((x) => isNum(x.min) && x.min > 0) };
  }
  function normalize(a) {
    a = a || {};
    a.dailySeries = Array.isArray(a.dailySeries) ? a.dailySeries : [];
    a.weekdays = Array.isArray(a.weekdays) ? a.weekdays : [];
    a.perModule = Array.isArray(a.perModule) ? a.perModule : [];
    a.breakdown = a.breakdown || { mode: "days", total: 0, c: 0, p: 0, i: 0, n: 0, u: 0, decided: 0, decidedRate: null };
    a.pace = a.pace || {};
    return a;
  }
  const cache = {};
  function A(focus) {
    const k = focus || "*";
    if (!cache[k]) {
      let r = null;
      if (typeof computeAnalytics === "function") { try { r = computeAnalytics(DATA, focus || null); } catch (e) { r = null; } }
      cache[k] = normalize(r || fallback(DATA, focus || null));
    }
    return cache[k];
  }
  const wdIndex = (x) => (x == null ? -1 : typeof x === "object" ? (isNum(x.dow) ? x.dow : -1) : isNum(Number(x)) ? Number(x) : -1);

  /* ---------- charts ---------- */
  function drawBars(box, readout, series, metric, opt) {
    opt = opt || {};
    box.textContent = "";
    if (!series.length) { box.appendChild(h("p", { class: "empty", text: t("noData") })); return; }
    const W = Math.max(120, box.clientWidth || 600), H = opt.h || 210;
    const padL = opt.compact ? 0 : metric === "duration" ? 44 : 30, padR = 2, padT = 8, padB = opt.compact ? 24 : 24;
    const n = series.length, iw = W - padL - padR, ih = H - padT - padB, step = iw / n;
    const bw = Math.max(2, Math.min(opt.compact ? 20 : 16, step * 0.64));
    const tot = (d) => CODES.reduce((x, k) => x + (d[k] || 0), 0);
    const max = Math.max(1, ...series.map((d) => (metric === "duration" ? d.min || 0 : tot(d))));
    const svg = s("svg", { class: "svgc", width: W, height: H, viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": opt.label || t("trend") });
    if (!opt.compact) {
      [0, 0.5, 1].forEach((f) => {
        const y = px(padT + ih - ih * f);
        svg.appendChild(s("line", { class: f === 0 ? "ref0" : "ref", x1: padL, x2: W - padR, y1: y, y2: y }));
        svg.appendChild(s("text", { class: "ax", x: padL - 8, y: y + 3, "text-anchor": "end", text: metric === "duration" ? fmtMin(max * f) : fmtN(max * f) }));
      });
    } else {
      const y = px(padT + ih);
      svg.appendChild(s("line", { class: "ref0", x1: 0, x2: W, y1: y, y2: y }));
    }
    const hov = s("rect", { class: "hov", x: -999, y: padT, width: step, height: ih });
    svg.appendChild(hov);
    series.forEach((d, k) => {
      const cx = padL + step * k + step / 2, x = Math.round(cx - bw / 2);
      const g = s("g", { "shape-rendering": "crispEdges" });
      if (!d.preStart) {
        if (metric === "duration") {
          const v = d.min || 0, hh = Math.round(ih * v / max);
          if (v > 0) g.appendChild(s("rect", { class: "seg-c", x, y: padT + ih - hh, width: Math.round(bw), height: hh }));
        } else {
          let y = padT + ih;
          ["c", "p", "i", "n", "u"].forEach((key) => {
            const v = d[key] || 0; if (!v) return;
            const hh = ih * v / max; const top = Math.round(y - hh);
            const ht = Math.max(1, Math.round(y) - top - 1);
            if (key === "p") g.appendChild(s("rect", { class: "seg-p", x: x + 0.5, y: top + 0.5, width: Math.round(bw) - 1, height: Math.max(0, ht - 1) }));
            else if (key === "u") g.appendChild(s("rect", { class: "seg-u", x: x + 0.5, y: top + 0.5, width: Math.round(bw) - 1, height: Math.max(0, ht - 1) }));
            else g.appendChild(s("rect", { class: "seg-" + key, x, y: top, width: Math.round(bw), height: ht }));
            y = top;
          });
        }
      }
      svg.appendChild(g);
      if (d.pending || d.date === today) {
        svg.appendChild(s("circle", { class: "f-brass" + (d.date === today ? " pulse" : ""), cx, cy: padT + ih + 6, r: 2.4 }));
      }
      if (opt.compact) svg.appendChild(s("text", { class: "ax", x: cx, y: H - 2, "text-anchor": "middle", text: wdShort(isNum(d.dow) ? d.dow : dowOf(d.date)) }));
      else if ((n - 1 - k) % 7 === 0) svg.appendChild(s("text", { class: "ax", x: cx, y: H - 4, "text-anchor": "middle", text: fmtShort(d.date) }));
    });
    function show(k) {
      hov.setAttribute("x", padL + step * k);
      if (readout) readout.replaceChildren(...readoutItems(series[k], metric));
    }
    series.forEach((d, k) => {
      svg.appendChild(s("rect", { class: "hit", x: padL + step * k, y: 0, width: step, height: H,
        onpointerenter: () => show(k), onclick: () => show(k) }));
    });
    svg.addEventListener("pointerleave", () => { if (readout) show(n - 1); else hov.setAttribute("x", -999); });
    box.appendChild(svg);
    if (readout) show(n - 1);
  }

  function drawWeekday(box, a, onHover) {
    box.textContent = "";
    const wk = [0, 1, 2, 3, 4, 5, 6].map((dw) => a.weekdays.find((w) => w && w.dow === dw) || { dow: dw, activeRate: null });
    const W = Math.max(220, box.clientWidth || 360), H = box.clientWidth > 380 ? 300 : 210, pT = 34, pB = 26, ih = H - pT - pB;
    const step = W / 7, bw = Math.round(Math.min(30, step * 0.46));
    const vals = wk.map((w) => asPct(w.activeRate));
    const valid = vals.filter((v) => v != null);
    const mean = valid.length ? valid.reduce((x, y) => x + y, 0) / valid.length : null;
    const pk = wdIndex(a.peakWeekday), qt = wdIndex(a.quietWeekday);
    const svg = s("svg", { class: "svgc", width: W, height: H, viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": t("rhythm") });
    const groups = wk.map((w, k) => {
      const cx = step * k + step / 2, x = Math.round(cx - bw / 2);
      const g = s("g", { class: "wd" });
      g.appendChild(s("rect", { class: "trk", x, y: pT, width: bw, height: ih, rx: 2 }));
      const v = vals[k];
      if (v != null && v > 0) { const hh = Math.round(ih * Math.min(100, v) / 100); g.appendChild(s("rect", { class: "bar", x, y: pT + ih - hh, width: bw, height: hh, rx: 2 })); }
      g.appendChild(s("text", { class: "ax val", x: cx, y: pT - 9, "text-anchor": "middle", text: v == null ? "—" : Math.round(v) + "%" }));
      g.appendChild(s("text", { class: "ax wdl", x: cx, y: H - 6, "text-anchor": "middle", text: wdShort(k) }));
      if (k === pk) g.appendChild(s("circle", { class: "f-brass", cx, cy: pT - 25, r: 3 }));
      else if (k === qt) g.appendChild(s("circle", { class: "ring", cx, cy: pT - 25, r: 2.6 }));
      svg.appendChild(g);
      return g;
    });
    if (mean != null) {
      const y = px(pT + ih - ih * mean / 100);
      svg.appendChild(s("line", { class: "refd", x1: 0, x2: W, y1: y, y2: y }));
    }
    svg.appendChild(s("line", { class: "ref0", x1: 0, x2: W, y1: px(pT + ih), y2: px(pT + ih) }));
    wk.forEach((w, k) => {
      svg.appendChild(s("rect", { class: "hit", x: step * k, y: 0, width: step, height: H,
        onpointerenter: () => { hi(k); onHover && onHover(k); }, onclick: () => { hi(k); onHover && onHover(k); } }));
    });
    svg.addEventListener("pointerleave", () => { hi(-1); onHover && onHover(null); });
    function hi(dw) { groups.forEach((g, i) => g.classList.toggle("on", i === dw)); }
    box.appendChild(svg);
    box.appendChild(h("div", { class: "cap" }, [
      pk >= 0 ? h("span", {}, [t("peak") + " ", h("b", { text: WDL[lang][pk] })]) : null,
      qt >= 0 ? h("span", {}, [t("quiet") + " ", h("b", { text: WDL[lang][qt] })]) : null,
      mean != null ? h("span", { text: t("avg") + " " + Math.round(mean) + "%" }) : null,
    ]));
    return { hi };
  }

  function drawHeat(box, readout, a, focus, sync) {
    box.textContent = "";
    const series = a.dailySeries;
    if (!series.length) { box.appendChild(h("p", { class: "empty", text: t("noData") })); return { row() {} }; }
    const off = isNum(series[0].dow) ? series[0].dow : dowOf(series[0].date);
    const cols = Math.ceil((off + series.length) / 7);
    const W0 = Math.max(220, box.clientWidth || 420), labW = 28, gap = 4, topH = 18;
    const cell = Math.max(14, Math.min(58, Math.floor((W0 - labW) / cols) - gap));
    const W = labW + cols * (cell + gap), H = topH + 7 * (cell + gap);
    const maxScore = Math.max(0, ...series.map((d) => d.score || 0)) || 1;
    const svg = s("svg", { class: "svgc", width: W, height: H, viewBox: "0 0 " + W + " " + H, role: "img", "aria-label": t("heat") });
    for (let r = 0; r < 7; r++) svg.appendChild(s("text", { class: "ax", x: 0, y: topH + r * (cell + gap) + cell / 2 + 3, text: wdShort(r) }));
    const cells = [];
    series.forEach((d, k) => {
      const idx = off + k, col = Math.floor(idx / 7), row = idx % 7;
      const x = labW + col * (cell + gap), y = topH + row * (cell + gap);
      if (row === 0 || k === 0) svg.appendChild(s("text", { class: "ax", x, y: 11, text: fmtShort(d.date) }));
      const g = s("g", { class: "hc" });
      let dark = false;
      if (d.preStart || d.unscheduled) { /* pre-start or explicitly unscheduled: intentionally blank */ }
      else if (focus) {
        const code = d.c ? "c" : d.p ? "p" : d.i ? "i" : d.n ? "n" : d.w ? "w" : "u";
        if (code === "c") { g.appendChild(s("rect", { class: "f-c", x, y, width: cell, height: cell, rx: 3 })); dark = true; }
        else if (code === "p") {
          g.appendChild(s("polygon", { class: "f-c", points: x + "," + y + " " + (x + cell) + "," + y + " " + x + "," + (y + cell) }));
          g.appendChild(s("rect", { class: "s-p", x: x + 0.5, y: y + 0.5, width: cell - 1, height: cell - 1, rx: 2.5 }));
        } else if (code === "i") g.appendChild(s("rect", { class: "f-i", x, y, width: cell, height: cell, rx: 3 }));
        else if (code === "n") {
          g.appendChild(s("rect", { class: "f-pt", x, y, width: cell, height: cell, rx: 3 }));
          g.appendChild(s("circle", { class: "f-n", cx: x + cell / 2, cy: y + cell / 2, r: cell * 0.19 }));
        } else if (code === "w") {
          g.appendChild(s("circle", { class: "f-w", cx: x + cell / 2, cy: y + cell / 2, r: Math.max(2.6, cell * 0.17) }));
        } else g.appendChild(s("rect", { class: "f-u", x: x + 0.5, y: y + 0.5, width: cell - 1, height: cell - 1, rx: 2.5 }));
      } else {
        const any = CODES.slice(0, 4).some((c) => d[c]);
        if (!any) g.appendChild(s("rect", { class: "f-u", x: x + 0.5, y: y + 0.5, width: cell - 1, height: cell - 1, rx: 2.5 }));
        else {
          const lvl = Math.max(0, Math.min(4, Math.ceil(4 * (d.score || 0) / maxScore)));
          g.appendChild(s("rect", { class: "lv" + lvl, x: lvl ? x : x + 0.5, y: lvl ? y : y + 0.5, width: lvl ? cell : cell - 1, height: lvl ? cell : cell - 1, rx: 3 }));
          dark = lvl >= 3;
          if (d.p > 0 && cell >= 18) {
            const q = Math.round(cell * 0.34);
            g.appendChild(s("polygon", { class: dark ? "f-pt" : "f-c", points: (x + cell - q) + "," + (y + cell) + " " + (x + cell) + "," + (y + cell - q) + " " + (x + cell) + "," + (y + cell) }));
          }
        }
      }
      if (cell >= 24 && !d.preStart && !d.unscheduled) g.appendChild(s("text", { class: "hc-n" + (dark ? " on" : ""), x: x + 4, y: y + 11, text: String(parts(d.date).d) }));
      if (d.pending || d.date === today) g.appendChild(s("circle", { class: "f-brass" + (d.date === today ? " pulse" : ""), cx: x + cell - 4, cy: y + 4, r: 2.6 }));
      g.appendChild(s("rect", { class: "hit", x, y, width: cell + gap, height: cell + gap,
        onpointerenter: () => show(k), onclick: () => show(k) }));
      svg.appendChild(g);
      cells.push({ g, row, x, y });
    });
    const sel = s("rect", { class: "hsel", x: -999, y: 0, width: cell + 2, height: cell + 2, rx: 4 });
    svg.appendChild(sel);
    function show(k) {
      const c = cells[k];
      sel.setAttribute("x", c.x - 1); sel.setAttribute("y", c.y - 1);
      readout.replaceChildren(...readoutItems(series[k], "activity"));
      if (sync.wd) sync.wd.hi(c.row);
    }
    svg.addEventListener("pointerleave", () => { if (sync.wd) sync.wd.hi(-1); });
    box.appendChild(svg);
    show(series.length - 1);
    if (sync.wd) sync.wd.hi(-1);
    return { row(r) { cells.forEach((c) => c.g.classList.toggle("dim", r != null && c.row !== r)); } };
  }

  /* ---------- elastic planning ---------- */
  const renderAt = DATA.render_at || null;
  const evalTodayPlan = planningHelpers && typeof planningHelpers.evaluateTodayPlanning === "function"
    ? planningHelpers.evaluateTodayPlanning
    : () => ({ valid: false, useForToday: false, reason: "unavailable" });
  const evalDayPlan = planningHelpers && typeof planningHelpers.evaluateDayPlanning === "function"
    ? planningHelpers.evaluateDayPlanning
    : () => null;
  function planForDate(d) {
    const map = DATA.planning_days && typeof DATA.planning_days === "object" ? DATA.planning_days : null;
    if (map && map[d]) {
      const p = evalDayPlan(map[d], d, renderAt);
      if (p) return p;
    }
    if (DATA.planning) return evalDayPlan(DATA.planning, d, renderAt);
    return null;
  }
  function slotLabel(dayMode) {
    if (dayMode === "rest_am") return t("slot_pm");
    if (dayMode === "rest_pm") return t("slot_am");
    return null;
  }
  function statusPill(plan) {
    const st = plan.focus_status;
    const isComplete = st === "complete";
    return h("span", {
      class: "pf-pill st-" + st,
      "data-focus-status": st,
      "aria-label": isComplete ? "✓ " + t("fs_complete") : t("fs_" + st),
    }, [
      isComplete ? checkIconSvg() : null,
      h("span", { text: t("fs_" + st) }),
    ]);
  }
  function planCard(plan, todayActCount) {
    const slot = slotLabel(plan.day_mode);
    const hasFocus = !!(plan.focus && plan.focus.label);
    const cardState = plan.focus_status === "complete" ? "is-complete"
      : plan.day_mode === "rest" ? "is-rest"
      : plan.focus_status === "unplanned" ? "is-unplanned"
      : plan.focus_status === "incomplete" ? "is-incomplete"
      : "is-unknown";
    const headline = hasFocus
      ? plan.focus.label
      : (plan.day_mode === "rest" ? t("planRestTitle") : t("planUnplannedTitle"));
    const warns = Array.isArray(plan.warnings) ? plan.warnings : [];
    const volBtn = plan.day_mode === "rest" && todayActCount > 0
      ? h("button", {
          type: "button",
          class: "pf-vol",
          onclick: () => { state.sel = plan.date; state.mxFocus = null; setView("matrix"); },
        }, [
          h("span", { text: t("planVoluntary") + " " + todayActCount + " " + t("items") + " · " + t("viewDayActivity") }),
        ])
      : null;
    return h("article", {
      class: "plan-card surface " + cardState,
      "data-day-mode": plan.day_mode,
      "data-focus-status": plan.focus_status,
      "aria-label": t("planRow") + " " + plan.date,
    }, [
      h("div", { class: "pf-meta" }, [
        h("div", { class: "pf-badges" }, [
          h("span", { class: "badge mode-" + plan.day_mode, text: t("dm_" + plan.day_mode) }),
          slot ? h("span", { class: "badge slot", text: slot }) : null,
          h("span", { class: "pf-date", text: plan.date }),
        ]),
        statusPill(plan),
      ]),
      hasFocus ? h("div", { class: "pf-kicker", text: t("planFocusLabel") }) : null,
      h("h3", { class: "pf-title disp", text: headline }),
      volBtn,
      h("div", { class: "pf-foot" }, [
        h("span", {
          text: (plan.plan_revision != null ? "r" + plan.plan_revision + " · " : "") + t("asOf") + " " + fmtTime(plan.as_of),
        }),
        warns.length ? h("span", { class: "pf-warns" }, warns.map((w) =>
          h("span", { class: "badge", text: I18N[lang] && I18N[lang]["warn_" + w] ? t("warn_" + w) : w }))) : null,
      ]),
    ]);
  }
  function planDetailStrip(plan) {
    if (!plan) return null;
    const slot = slotLabel(plan.day_mode);
    const hasFocus = !!(plan.focus && plan.focus.label);
    const headline = hasFocus
      ? plan.focus.label
      : (plan.day_mode === "rest" ? t("planRestTitle") : t("planUnplannedTitle"));
    const cls = "detail-plan" + (plan.focus_status === "complete" ? " is-complete"
      : plan.day_mode === "rest" ? " is-rest"
      : plan.focus_status === "unplanned" ? " is-unplanned" : "");
    return h("div", { class: cls, "data-day-mode": plan.day_mode, "data-focus-status": plan.focus_status }, [
      h("div", { class: "detail-plan-l" }, [
        h("span", { class: "badge mode-" + plan.day_mode, text: t("dm_" + plan.day_mode) }),
        slot ? h("span", { class: "badge slot", text: slot }) : null,
        h("span", { class: "detail-plan-t", text: headline }),
        plan.plan_revision != null ? h("span", { class: "mono", style: "font-size:11px;color:var(--ink3)", text: "r" + plan.plan_revision }) : null,
      ]),
      statusPill(plan),
    ]);
  }

  /* ---------- views ---------- */
  let mounts = [];

  function adviceBlock(ad) {
    const tm = oneOf(ad.timing, ["today", "upcoming", "past", "latest"]) || "latest";
    return h("aside", { class: "advice surface" }, [
      h("div", { class: "adv-h" }, [h("span", { class: "badge tm-" + tm, text: t("tm_" + tm) }), ad.target_date ? h("span", { text: ad.target_date }) : null]),
      h("h3", { class: "adv-t disp", text: ad.title || t("advice") }),
      h("ol", { class: "adv-l" }, (Array.isArray(ad.bullets) ? ad.bullets : []).map((b, i) =>
        h("li", {}, [h("span", { class: "idx", text: String(i + 1).padStart(2, "0") }), h("span", { text: String(b) })]))),
      h("div", { class: "adv-f" }, [h("span", { text: fmtTime(ad.generated_at) }),
        safeUrl(ad.url) ? h("a", { class: "lnk", href: ad.url, target: "_blank", rel: "noopener noreferrer", text: t("open") + " ↗" }) : null]),
    ]);
  }

  function viewOverview() {
    const a = A(null);
    const dy = daily[today] || {};
    const tracked = rootModules.filter((m) => codeFor(m, today) !== "pre");
    const todayRootTally = { c: 0, p: 0, i: 0, n: 0, w: 0, u: 0, off: 0 };
    tracked.forEach((m) => { const c = codeFor(m, today); if (todayRootTally[c] != null) todayRootTally[c] += 1; });
    const dueTodayCount = tracked.length - todayRootTally.off;
    const heroTallyKeys = ["c", "p", "i", "n"]
      .concat(todayRootTally.w > 0 ? ["w"] : [])
      .concat(todayRootTally.u > 0 ? ["u"] : []);
    const pmBy = {}; a.perModule.forEach((p) => { pmBy[p.source_id] = p; });
    const p = a.pace;
    const frac = Math.max(Math.abs(p.rate7 || 0), Math.abs(p.rate30 || 0)) <= 1;
    const dPts = isNum(p.rateDelta) ? (frac ? p.rateDelta * 100 : p.rateDelta) : null;
    const hasDur = !!a.hasDuration;
    const weekBox = h("div", { class: "week chart" });
    mounts.push(() => drawBars(weekBox, null, a.dailySeries.slice(-7), "activity", { compact: true, h: 92, label: t("rate7") }));

    const hero = h("section", { class: "hero surface" }, [
      h("div", { class: "hero-main" }, [
        h("div", { class: "kicker" }, [h("span", { text: t("today") }), h("span", { text: today }),
          dy.pending ? h("span", { class: "live" }, [h("span", { class: "dot" }), h("span", { text: t("pending") })]) : null]),
        h("h1", { class: "hero-date disp", text: fmtDay(today) }),
        h("div", { class: "big" }, [h("span", { class: "num", text: String(todayRootTally.c) }), h("span", { class: "den", text: "/ " + dueTodayCount }), h("span", { class: "lbl", text: t("completedToday") })]),
        tally(todayRootTally, true, heroTallyKeys),
        tracked.length ? h("div", { class: "today-mods" }, tracked.map((m) => {
          const mc = codeFor(m, today);
          return h("button", { type: "button", class: "mchip" + (mc === "off" ? " off" : ""), onclick: () => { state.mxFocus = m.source_id; setView("matrix"); } }, [glyph(mc, { pending: pendFor(m, today) }), h("span", { class: "t", text: m.title })]);
        })) : null,
      ]),
      h("div", { class: "hero-side" }, [
        h("div", { class: "kicker", text: t("pace") }),
        h("div", { class: "pace-big" }, [h("span", { class: "num" }, pctNode(asPct(p.rate7))), h("span", { class: "lbl", text: t("rate7") })]),
        h("div", { class: "pace-row" }, [h("span", { text: t("rate30") + " " + fmtPct(p.rate30) }),
          dPts == null ? null : h("span", { class: "delta " + (dPts >= 0 ? "up" : "down"), text: (dPts >= 0 ? "▲ +" : "▼ ") + Math.round(dPts) + " " + t("ptUnit") })]),
        weekBox,
        h("div", { class: "streaks" }, [stat(t("streak"), fmtN(a.currentStreak), t("dayUnit")), stat(t("best"), fmtN(a.bestStreak), t("dayUnit"))]),
      ]),
    ]);

    const s7 = DATA.summary_7d || {}, s30 = DATA.summary_30d || {};
    const band = h("div", { class: "band" }, [
      stat(t("activeDays"), fmtN(a.activeDays), "/ " + fmtN(a.trackedDays)),
      stat(t("coverage"), pctNode(isNum(a.coveragePct) ? a.coveragePct : null)),
      hasDur ? stat(t("duration30"), durNode(s30.min)) : stat(t("recordedDays"), fmtN(a.recordedDays), "/ " + fmtN(a.trackedDays)),
      stat(t("decided"), pctNode(asPct(a.breakdown.decidedRate))),
      stat(t("c7"), fmtN(s7.c)),
      stat(t("c30"), fmtN(s30.c)),
    ]);

    const metric = hasDur && state.metric === "duration" ? "duration" : "activity";
    const trendBox = h("div", { class: "chart" }), trendRead = h("div", { class: "readout" });
    mounts.push(() => drawBars(trendBox, trendRead, a.dailySeries, metric, {}));
    const trend = sec("02", t("trend"),
      hasDur ? [seg([{ v: "activity", label: t("activity") }, { v: "duration", label: t("duration") }], metric, (v) => { state.metric = v; render(); })] : null,
      [trendRead, trendBox]);

    const ad = DATA.advice;
    const todayPlan = evalTodayPlan(DATA.planning, renderAt);
    const todayEntries = Array.isArray(entriesBy[today]) ? entriesBy[today].length : 0;
    const todayRecCount = todayEntries || ((dy.c || 0) + (dy.p || 0) + (dy.i || 0) + (dy.n || 0));
    let adviceSection = null;
    if (todayPlan.useForToday && ad) {
      adviceSection = sec("03", t("advice"), null, h("div", { class: "adv-stack" }, [planCard(todayPlan.projection, todayRecCount), adviceBlock(ad)]));
    } else if (todayPlan.useForToday) {
      adviceSection = sec("03", t("advice"), null, planCard(todayPlan.projection, todayRecCount));
    } else if (ad) {
      adviceSection = sec("03", t("advice"), null, adviceBlock(ad));
    }
    const split = h("div", { class: "split" + (adviceSection ? "" : " solo") }, [trend, adviceSection]);

    const last14 = dates.slice(-14);
    const roster = h("div", { class: "roster" }, [
      h("div", { class: "rrow hd" }, [h("span", { class: "rt", text: t("modules") }), h("span", { class: "strip-h", style: "grid-area:s", text: "14d" }),
        h("span", { class: "rc", text: t("coverage") }), h("span", { class: "rs", text: t("streakBest") }), h("span", { class: "rd" })]),
    ].concat(rootModules.map((m) => {
      const pm = pmBy[m.source_id] || {};
      return h("button", { type: "button", class: "rrow", onclick: () => { state.mxFocus = m.source_id; setView("matrix"); } }, [
        h("span", { class: "rt" }, [h("span", { class: "t", text: m.title })]),
        h("span", { class: "strip" }, last14.map((d) => glyph(codeFor(m, d), { pending: pendFor(m, d) }))),
        h("span", { class: "rc", text: isNum(pm.coveragePct) ? fmtRawPct(pm.coveragePct) : "—" }),
        h("span", { class: "rs", text: fmtN(pm.currentStreak) + "/" + fmtN(pm.bestStreak) }),
        h("span", { class: "rd" }, [glyph(codeFor(m, today), { pending: pendFor(m, today) })]),
      ]);
    })));

    return [hero, band, split, sec("04", t("modules"), null, rootModules.length ? roster : h("p", { class: "empty", text: t("noData") }))];
  }

  function viewMatrix() {
    const N = state.range, ds = dates.slice(-N);
    const focus = state.mxFocus && modById[state.mxFocus] ? state.mxFocus : null;
    if (ds.indexOf(state.sel) < 0) state.sel = ds.indexOf(today) >= 0 ? today : ds[ds.length - 1];
    const rows = focus ? (subtreeOf[focus] || [modById[focus]]) : rootModules;
    const baseDepth = focus ? (Number(modById[focus].depth) || 0) : 0;
    const cw = N === 7 ? 46 : N === 14 ? 32 : 22;
    const nameW = (window.innerWidth || 1280) <= 420 ? 124 : 150;
    const planMap = {};
    let hasPlans = false;
    ds.forEach((d) => {
      const p = planForDate(d);
      if (p) { planMap[d] = p; hasPlans = true; }
    });
    const planColCls = (d) => {
      const p = planMap[d];
      if (!p) return "";
      if (p.day_mode === "rest") return " plan-rest";
      if (p.day_mode === "rest_am") return " plan-rest-am";
      if (p.day_mode === "rest_pm") return " plan-rest-pm";
      if (p.focus_status === "unplanned") return " plan-unplanned";
      return "";
    };
    const colCls = (d) => (d === today ? " today" : "") + (d === state.sel ? " sel" : "");
    const grid = h("div", { class: "mx" + (N === 30 ? " r30" : ""), role: "grid", style: "grid-template-columns:minmax(" + nameW + "px,240px) repeat(" + N + ",minmax(" + cw + "px,1fr));min-width:" + (nameW + N * cw) + "px" });
    grid.appendChild(h("div", { class: "mx-name mx-hd", text: t("modules") }));
    ds.forEach((d) => {
      const p = planMap[d];
      const lbl = fmtDay(d) + (p ? " · " + t("dm_" + p.day_mode) + " · " + t("fs_" + p.focus_status) : "");
      grid.appendChild(h("button", { type: "button", class: "mx-h" + colCls(d), "data-date": d, "aria-pressed": String(d === state.sel), "aria-label": lbl },
        [h("span", { class: "w", text: wdShort(dowOf(d)) }), h("span", { class: "d", text: String(parts(d).d) }), d === today ? h("span", { class: "tdot" }) : null]));
    });
    if (hasPlans) {
      grid.appendChild(h("div", { class: "mx-name mx-plan-hd", text: t("planRow") }));
      ds.forEach((d) => grid.appendChild(h("div", { class: "mx-p" + planColCls(d) + colCls(d), "data-date": d }, [planMap[d] ? planGlyph(planMap[d]) : null])));
    }
    rows.forEach((m) => {
      const relDepth = focus ? Math.max(0, (Number(m.depth) || 0) - baseDepth) : 0;
      const canDrill = !focus || m.source_id !== focus;
      grid.appendChild(canDrill
        ? h("button", { type: "button", class: "mx-name mx-btn", style: "padding-left:" + (12 + relDepth * 14) + "px", onclick: () => { state.mxFocus = m.source_id; render(); } },
          [relDepth ? h("span", { class: "tree" }) : null, h("span", { class: "t", text: m.title })])
        : h("div", { class: "mx-name", style: "padding-left:" + (12 + relDepth * 14) + "px" },
          [relDepth ? h("span", { class: "tree" }) : null, h("span", { class: "t", text: m.title })]));
      ds.forEach((d) => {
        const c = codeFor(m, d);
        grid.appendChild(h("div", { class: "mx-c" + planColCls(d) + colCls(d), "data-date": d, "data-status": c }, [glyph(c, { pending: pendFor(m, d) })]));
      });
    });
    grid.appendChild(h("div", { class: "mx-name mx-ft", text: t("s_c") }));
    ds.forEach((d) => {
      const v = focus ? (codeFor(modById[focus], d) === "c" ? 1 : 0) : rows.filter((m) => codeFor(m, d) === "c").length;
      grid.appendChild(h("div", { class: "mx-f" + colCls(d), "data-date": d, text: String(v) }));
    });
    const wrap = h("div", { class: "mx-wrap surface" }, grid);
    const detail = h("div", {});
    function select(d) {
      state.sel = d;
      grid.querySelectorAll(".sel").forEach((x) => x.classList.remove("sel"));
      grid.querySelectorAll('[data-date="' + d + '"]').forEach((x) => x.classList.add("sel"));
      grid.querySelectorAll(".mx-h").forEach((b) => b.setAttribute("aria-pressed", String(b.getAttribute("data-date") === d)));
      detail.replaceChildren(dayDetail(d, focus));
    }
    grid.addEventListener("click", (e) => { const c = e.target.closest("[data-date]"); if (c) select(c.getAttribute("data-date")); });
    grid.addEventListener("keydown", (e) => {
      const btn = e.target.closest(".mx-h[data-date]");
      if (!btn) return;
      const curIdx = ds.indexOf(btn.getAttribute("data-date"));
      if (curIdx < 0) return;
      let nextIdx = -1;
      if (e.key === "ArrowLeft") nextIdx = Math.max(0, curIdx - 1);
      else if (e.key === "ArrowRight") nextIdx = Math.min(ds.length - 1, curIdx + 1);
      else if (e.key === "Home") nextIdx = 0;
      else if (e.key === "End") nextIdx = ds.length - 1;
      if (nextIdx >= 0 && nextIdx !== curIdx) {
        e.preventDefault();
        const nextDate = ds[nextIdx];
        select(nextDate);
        const nextBtn = grid.querySelector('.mx-h[data-date="' + nextDate + '"]');
        if (nextBtn) nextBtn.focus();
      }
    });
    detail.appendChild(dayDetail(state.sel, focus));
    mounts.push(() => { wrap.scrollLeft = wrap.scrollWidth; });

    let fstats = null;
    if (focus) {
      const fa = A(focus), m = modById[focus];
      const pm = fa.perModule.find((x) => x.source_id === focus) || {};
      fstats = h("div", { class: "fstats" }, [
        stat(t("since"), m.since ? h("span", { class: "mono", style: "font-size:.62em", text: m.since }) : "—"),
        stat(t("coverage"), pctNode(isNum(fa.coveragePct) ? fa.coveragePct : isNum(pm.coveragePct) ? pm.coveragePct : null)),
        stat(t("decided"), pm.isNoteOnly ? h("span", { style: "font-size:.6em", text: t("noteOnly") }) : pctNode(asPct(isNum(pm.decidedRate) ? pm.decidedRate : fa.breakdown.decidedRate))),
        stat(t("streak"), fmtN(fa.currentStreak), t("dayUnit")),
        stat(t("best"), fmtN(fa.bestStreak), t("dayUnit")),
      ]);
    }
    return [
      ph(t("matrix"), ds.length ? ds[0] + " — " + ds[ds.length - 1] : ""),
      chips(focus, (v) => { state.mxFocus = v; render(); }),
      fstats,
      h("div", { class: "mx-bar" }, [legend(hasPlans), seg([7, 14, 30].map((v) => ({ v, label: v + "d" })), N, (v) => { state.range = v; render(); })]),
      wrap,
      detail,
    ];
  }

  function entryRow(e) {
    const title = safeUrl(e.url)
      ? h("a", { href: e.url, target: "_blank", rel: "noopener noreferrer", text: e.title || "—" })
      : h("span", { class: "et", text: e.title || "—" });
    return h("div", { class: "entry" }, [
      glyph(e.code || "n", { pending: !!e.pending }),
      h("div", { class: "eb" }, [title, h("div", { class: "meta" }, [
        e.module ? h("span", { text: modName(e.module) }) : null,
        e.pending ? h("span", { class: "badge pend", text: t("pending") }) : null,
        e.need_review ? h("span", { class: "badge", text: t("review") }) : null,
      ])]),
    ]);
  }

  function dayDetail(d, focus) {
    if (!d) return h("p", { class: "empty", text: t("noData") });
    let ents = Array.isArray(entriesBy[d]) ? entriesBy[d] : [];
    if (focus) ents = ents.filter((e) => entryMatches(e, focus));
    const baseDepth = focus && modById[focus] ? (Number(modById[focus].depth) || 0) : 0;
    const mods = (focus ? (subtreeOf[focus] || [modById[focus]]) : rootModules).filter((m) => m && codeFor(m, d) !== "pre");
    const dayPlan = planForDate(d);
    return h("section", { class: "detail surface", "aria-live": "polite" }, [
      h("div", { class: "detail-h" }, [h("h3", { class: "disp", text: fmtDay(d) }), h("span", { class: "mono", style: "font-size:11px;color:var(--ink3)", text: d }), tally(focus ? null : daily[d], false)]),
      planDetailStrip(dayPlan),
      h("div", { class: "detail-b" }, [
        h("ul", { class: "ds-list" }, mods.map((m) => {
          const c = codeFor(m, d);
          const relDepth = focus ? Math.max(0, (Number(m.depth) || 0) - baseDepth) : 0;
          return h("li", { class: "ds", style: relDepth ? "padding-left:" + (relDepth * 14) + "px" : null }, [glyph(c, { pending: pendFor(m, d) }), h("span", { class: "t", text: m.title }), h("span", { class: "mono", text: t("s_" + c) })]);
        })),
        h("div", {}, ents.length ? ents.map(entryRow) : [h("p", { class: "empty", text: t("noEntries") })]),
      ]),
    ]);
  }

  function viewInsights() {
    const focus = state.insFocus && modById[state.insFocus] ? state.insFocus : null;
    const a = A(focus);
    const all = A(null);
    const hmBox = h("div", { class: "chart" }), hmRead = h("div", { class: "readout" }), wdBox = h("div", { class: "chart" });
    mounts.push(() => {
      const sync = { wd: null };
      let heat = null;
      sync.wd = drawWeekday(wdBox, a, (dw) => { if (heat) heat.row(dw); });
      heat = drawHeat(hmBox, hmRead, a, focus, sync);
    });

    const b = a.breakdown;
    const bdKeys = b.w > 0 ? ["c", "p", "i", "n", "w", "u"] : CODES;
    const tot = b.total || bdKeys.reduce((x, k) => x + (b[k] || 0), 0);
    const bd = h("div", {}, [
      h("div", { class: "bd-top" }, [h("span", { class: "num" }, pctNode(asPct(b.decidedRate))), h("span", { class: "lbl", text: t("decided") + " · " + (b.mode === "records" ? t("byRecords") : t("byDays")) })]),
      sbar(b, tot),
      h("div", { class: "bd-leg" + (bdKeys.length === 6 ? " c6" : "") }, bdKeys.map((k) => h("div", {}, [
        h("div", { class: "k" }, [glyph(k), h("span", { text: t("s_" + k) })]),
        h("div", { class: "v" }, [fmtN(b[k] || 0), h("small", { text: tot ? Math.round(100 * (b[k] || 0) / tot) + "%" : "—" })]),
      ]))),
    ]);

    const p = a.pace;
    const frac = Math.max(Math.abs(p.rate7 || 0), Math.abs(p.rate30 || 0)) <= 1;
    const dPts = isNum(p.rateDelta) ? (frac ? p.rateDelta * 100 : p.rateDelta) : null;
    const prow = (lab, v, cls) => h("div", { class: "prow" }, [h("span", { class: "pl", text: lab }),
      h("div", { class: "ptrack" }, v == null ? null : h("span", { class: "pfill " + cls, style: "width:" + Math.max(0, Math.min(100, v)) + "%" })),
      h("span", { class: "pv mono", text: v == null ? "—" : Math.round(v) + "%" })]);
    const pace = h("div", {}, [
      h("div", { class: "bd-top" }, [h("span", { class: "num", text: dPts == null ? "—" : (dPts >= 0 ? "+" : "−") + Math.abs(Math.round(dPts)) }), h("span", { class: "lbl", text: t("paceVs") })]),
      prow(t("rate7"), asPct(p.rate7), "r7"),
      prow(t("rate30"), asPct(p.rate30), "r30"),
      h("div", { class: "cap" }, [h("span", {}, [t("active7") + " ", h("b", { text: fmtN(p.active7Days) + "/" + (isNum(p.recent7Window) ? p.recent7Window : 7) })]),
        h("span", {}, [t("streak") + " ", h("b", { text: fmtN(a.currentStreak) })]), h("span", {}, [t("best") + " ", h("b", { text: fmtN(a.bestStreak) })])]),
    ]);

    const allRows = all.perModule.length ? all.perModule : modules.map((m) => ({ source_id: m.source_id, title: m.title, depth: m.depth }));
    const activeRoot = focus ? rootOf[focus] : null;
    const subSids = activeRoot && (subtreeOf[activeRoot] || []).length > 1 ? new Set(subtreeOf[activeRoot].map((m) => m.source_id)) : null;
    const baseDepth = subSids && modById[activeRoot] ? (Number(modById[activeRoot].depth) || 0) : 0;
    const ddRows = subSids ? allRows.filter((pm) => subSids.has(pm.source_id)) : allRows.filter((pm) => (Number(pm.depth) || 0) === 0);
    const dd = h("div", { class: "dd" }, [
      h("div", { class: "dd-row hd" }, [h("span", { style: "grid-area:t", text: t("modules") }), h("span", { class: "dd-b", text: t("composition") }),
        h("span", { class: "dd-n dd-dec", text: t("decided") }), h("span", { class: "dd-n dd-cov", text: t("coverage") }), h("span", { class: "dd-n dd-stk", text: t("streakBest") }), h("span", { style: "grid-area:td" })]),
    ].concat(ddRows.map((pm) => {
      const w = isNum(pm.w) ? pm.w : 0;
      const u = isNum(pm.u) ? pm.u : Math.max(0, (pm.trackedDays || 0) - ["c", "p", "i", "n"].reduce((x, k) => x + (pm[k] || 0), 0) - w);
      const relDepth = subSids ? Math.max(0, (Number(pm.depth) || 0) - baseDepth) : 0;
      return h("button", { type: "button", class: "dd-row", "aria-pressed": String(focus === pm.source_id),
        onclick: () => { state.insFocus = focus === pm.source_id ? (pm.source_id === activeRoot ? null : activeRoot) : pm.source_id; render(); window.scrollTo({ top: 0 }); } }, [
        h("span", { class: "rt", style: relDepth ? "padding-left:" + (relDepth * 14 - 4) + "px" : null }, [relDepth ? h("span", { class: "tree" }) : null, h("span", { class: "t", text: pm.title || modName(pm.source_id) })]),
        h("span", { class: "dd-b" }, sbar({ c: pm.c, p: pm.p, i: pm.i, n: pm.n, w, u })),
        h("span", { class: "dd-n dd-dec", "data-k": t("decided"), text: pm.isNoteOnly ? t("noteOnly") : fmtPct(pm.decidedRate) }),
        h("span", { class: "dd-n dd-cov", "data-k": t("coverage"), text: fmtRawPct(pm.coveragePct) }),
        h("span", { class: "dd-n dd-stk", "data-k": t("streak"), text: fmtN(pm.currentStreak) + " / " + fmtN(pm.bestStreak) }),
        h("span", { class: "rd", style: "grid-area:td" }, [glyph(pm.todayCode || (modById[pm.source_id] ? codeFor(modById[pm.source_id], today) : "u"), { pending: !!pm.todayPending })]),
      ]);
    })));

    return [
      ph(t("insights"), focus ? modById[focus].title : t("all") + " · 30d"),
      chips(focus, (v) => { state.insFocus = v; render(); }),
      h("div", { class: "ins-grid" }, [sec("01", t("heat"), null, [hmRead, hmBox]), sec("02", t("rhythm"), null, wdBox)]),
      h("div", { class: "ins-grid" }, [sec("03", t("breakdown"), null, bd), sec("04", t("pace"), null, pace)]),
      sec("05", t("deep"), null, dd),
    ];
  }

  function viewLog() {
    const focus = state.logFocus && modById[state.logFocus] ? state.logFocus : null;
    const keys = Object.keys(entriesBy).sort().reverse();
    const days = keys.map((d) => ({ d, list: (Array.isArray(entriesBy[d]) ? entriesBy[d] : []).filter((e) => !focus || entryMatches(e, focus)) })).filter((x) => x.list.length);
    const total = days.reduce((x, y) => x + y.list.length, 0);
    return [
      ph(t("log"), t("feed") + " · " + total + " " + t("items")),
      chips(focus, (v) => { state.logFocus = v; render(); }),
      days.length ? h("div", { class: "feed" }, days.map((x) => h("section", { class: "feed-day" }, [
        h("div", { class: "feed-date" }, [h("div", { class: "fd-d disp", text: fmtDay(x.d) }), h("span", { class: "mono", text: x.d + " · " + x.list.length + " " + t("items") })]),
        h("div", { class: "feed-list" }, x.list.map(entryRow)),
      ]))) : h("p", { class: "empty", text: t("noData") }),
    ];
  }

  /* ---------- shell ---------- */
  const viewEl = doc.getElementById("view");
  const statusEl = doc.getElementById("status");
  const VIEWFN = { overview: viewOverview, matrix: viewMatrix, insights: viewInsights, log: viewLog };
  let lastW = 0;

  function renderStatus() {
    statusEl.replaceChildren(...[
      h("span", { class: "tz", text: DATA.timezone || "" }),
      h("span", { text: t("asOf") + " " + fmtTime(DATA.as_of) }),
      DATA.stale ? h("span", { class: "flag", text: t("stale") }) : null,
      h("span", { class: "sp" }),
      DATA.pending_count > 0 ? h("span", { class: "live" }, [h("span", { class: "dot" }), h("span", { text: DATA.pending_count + " " + t("pendingN") })]) : null,
    ].filter(Boolean));
  }

  function render() {
    root.lang = lang;
    syncFontCss(lang);
    doc.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.getAttribute("data-i18n")); });
    doc.querySelectorAll("[data-i18n-label]").forEach((el) => { const v = t(el.getAttribute("data-i18n-label")); el.setAttribute("aria-label", v); el.setAttribute("title", v); });
    doc.querySelectorAll("[data-lang-tag]").forEach((el) => { el.textContent = LANG_SHORT[lang] || "简"; });
    doc.querySelectorAll('[data-act="lang-select"]').forEach((el) => { el.value = lang; el.setAttribute("aria-label", t("langLabel")); });
    doc.querySelectorAll("[data-today]").forEach((el) => { el.textContent = fmtDay(today); });
    doc.querySelectorAll("[data-view]").forEach((el) => { if (el.getAttribute("data-view") === state.view) el.setAttribute("aria-current", "page"); else el.removeAttribute("aria-current"); });
    doc.title = "DailyTrack · " + t(state.view);
    renderStatus();
    mounts = [];
    const kids = VIEWFN[state.view]().filter(Boolean);
    viewEl.replaceChildren(...kids);
    mounts.forEach((f) => f());
    lastW = viewEl.clientWidth;
  }

  function setParam(k, v) {
    try { const u = new URL(location.href); u.searchParams.set(k, v); history.replaceState(null, "", u.toString()); } catch (e) { /* ignore */ }
  }
  function setView(v) {
    if (VIEWS.indexOf(v) < 0) return;
    state.view = v;
    setParam("view", v);
    render();
    window.scrollTo(0, 0);
  }

  doc.addEventListener("change", (e) => {
    if (e.target && e.target.getAttribute && e.target.getAttribute("data-act") === "lang-select") {
      const next = parseLang(e.target.value);
      if (next && LANGS.indexOf(next) >= 0) { lang = next; store.set("dt_lang", lang); setParam("lang", lang); render(); }
    }
  });
  doc.addEventListener("click", (e) => {
    const nav = e.target.closest("[data-view]");
    if (nav) { setView(nav.getAttribute("data-view")); return; }
    const act = e.target.closest("[data-act]");
    if (!act) return;
    const k = act.getAttribute("data-act");
    if (k === "theme") {
      const cur = theme === "auto" ? (window.matchMedia && matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light") : theme;
      theme = cur === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", theme); store.set("dt_theme", theme); setParam("theme", theme);
    } else if (k === "refresh") { location.reload(); }
  });

  let rt = 0;
  window.addEventListener("resize", () => {
    clearTimeout(rt);
    rt = setTimeout(() => { if (viewEl.clientWidth !== lastW) render(); }, 140);
  });

  render();
}
