"""Spotlight's own styles, on top of the shared card look (theme_css.py)."""



CSS = """
.search { padding: 10px 14px; margin: 8px 6px 4px 6px; }
.search-icon { font-family: "tabler-icons"; font-size: 19.2px; color: @text2; }
entry.query, entry.query:focus, entry.query:focus-within {
  background: none; border: none; box-shadow: none; outline: none; min-height: 0; padding: 0;
  font-family: "SF Pro Display"; font-size: var(--size-search); font-weight: 700; color: @fg;
}
entry.query > text > placeholder { color: @text3; font-weight: 400; }
.mode { color: @text3; font-size: var(--size-small); margin-left: 8px; }
.body { border-top: 1px solid @line; border-bottom: 1px solid @line; }
list.results, list.results > row { background: none; }
list.results { padding: 6px 0; }
list.results > row.result {
  border-radius: var(--r-card); padding: 0 10px; margin: 0 6px; outline: none; color: @fg; min-height: 40px;
}
list.results > row.result:hover { background: @hover; }
list.results > row.result:selected { background: @selected; color: @fg; }
.chip { background: @selected; color: @fg; border-radius: var(--r-chip); padding: 2px 9px;
        font-size: 12.5px; font-weight: 500; }
.dot { font-size: 9px; margin-left: 2px; }
.dot.on { color: #6ec882; }
.dot.off { color: @text3; }
.tag { color: @text3; font-size: var(--size-small); font-feature-settings: "tnum"; margin-left: 2px; }
.tag-glyph { font-family: "tabler-icons"; font-size: 12px; }
.tag.changed { color: alpha(@amber, 0.85); }
.tag.push { color: @text2; }
.pins { padding: 8px 12px 6px 12px; }
button.pin { min-height: 0; min-width: 0; padding: 8px; border-radius: var(--r-card); border: none;
             box-shadow: none; outline: none; background: none; }
button.pin:hover { background: @hover; }
button.pin.sel { background: @selected; }
.sec-btn .glyph { font-size: 13px; color: inherit; min-width: 0; min-height: 0; }
button.sec-btn { min-height: 0; padding: 1px 8px; margin: 0 14px 1px 0; border-radius: var(--r-chip); border: none;
                 box-shadow: none; outline: none; background: none; color: @text3; font-size: var(--size-small); }
button.sec-btn:hover { color: @fg; background: @hover; }
.sec { color: @text3; font-size: var(--size-small); font-weight: 500; padding: 8px 16px 3px 16px; }
.glyph { font-family: "tabler-icons"; font-size: 17.4px; color: @fg; min-width: 24px; min-height: 24px; }
.danger .glyph, .danger .title { color: @red; }
list.results > row.result.danger:selected { background: alpha(@red, 0.16); }
.title { font-size: 14px; }
.meta { color: @text3; font-size: var(--size-small); font-feature-settings: "tnum"; }
.switch { min-width: 26px; min-height: 15px; border-radius: 99px; background: @border; }
.switch.on { background: alpha(@fg, 0.75); }
.knob { min-width: 11px; min-height: 11px; border-radius: 99px; margin: 2px; background: @bg; }
.switch.on .knob { margin-left: 15px; }
.pane { border-left: 1px solid @line; padding: 16px; }
.pv-title { font-size: 15px; font-weight: 600; }
.pv-sub { color: @text2; font-size: 12px; }
.pv-cap { color: @text3; font-size: var(--size-small); }
.pv-big { font-family: "SF Pro Display"; font-size: 26px; font-weight: 600; }
.pv-glyph { font-family: "tabler-icons"; font-size: 46px; color: @text2; }
.pv-code { font-family: "JetBrains Mono", monospace; font-size: 10.5px; color: @text2; background: @fill;
           border-radius: var(--r-chip); padding: 8px 10px; }
.pv-err { color: @red; font-size: 12px; }
.thumb { border-radius: var(--r-chip); }
.pv-acts { border-top: 1px solid @line; padding-top: 6px; margin-top: 8px; }
scrolledwindow.pv-clip, scrolledwindow.pv-clip > viewport { background: none; }
button.pv-act { min-height: 0; padding: 5px 8px; border-radius: var(--r-chip); border: none; box-shadow: none;
                outline: none; background: none; color: @fg; font-size: 12.5px; font-weight: 400; }
button.pv-act:hover { background: @hover; }
.pv-act .item-icon { font-family: "tabler-icons"; font-size: 14.4px; color: @text2; }
.pv-act .item-meta { color: @text3; font-size: var(--size-small); }
.pv-act.danger .item-icon, .pv-act.danger .item-label { color: @red; }
.keys { padding: 8px 0 10px 0; }
"""
