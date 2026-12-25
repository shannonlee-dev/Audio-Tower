---
name: Audio Tower
description: A macOS-native dark window where every sound is a rounded card with an Activity-style level ring, joined by connectors around one centre axis.
colors:
  window: "#1c1c1e"
  sidebar: "#252527"
  card: "#2c2c2e"
  edge: "#3a3a3c"
  control: "#3a3a3c"
  control-hover: "#444446"
  control-pressed: "#4e4e50"
  sidebar-selected: "#39393c"
  separator: "#38383a"
  track: "#48484a"
  idle-ring: "#6e6e73"
  title-white: "#ffffff"
  label: "#f5f5f7"
  secondary-label: "#98989d"
  tertiary-label: "#636366"
  ink: "#111113"
  voice-green: "#30d158"
  apps-blue: "#0a84ff"
  virtual-orange: "#ff9f0a"
  listen-purple: "#bf5af2"
  record-red: "#ff453a"
  attention-yellow: "#ffd60a"
  focus-blue: "#0a84ff"
typography:
  heading:
    fontFamily: "Pretendard, Malgun Gothic, sans-serif"
    fontSize: "20px"
    fontWeight: 600
  number:
    fontFamily: "Pretendard, Malgun Gothic, sans-serif"
    fontSize: "22px"
    fontWeight: 600
    fontFeature: "tnum"
  title:
    fontFamily: "Pretendard, Malgun Gothic, sans-serif"
    fontSize: "15px"
    fontWeight: 600
  body:
    fontFamily: "Pretendard, Malgun Gothic, sans-serif"
    fontSize: "13px"
    fontWeight: 400
  small:
    fontFamily: "Pretendard, Malgun Gothic, sans-serif"
    fontSize: "12px"
    fontWeight: 400
  section:
    fontFamily: "Pretendard, Malgun Gothic, sans-serif"
    fontSize: "11px"
    fontWeight: 600
  ring-figure:
    fontFamily: "Pretendard, Malgun Gothic, sans-serif"
    fontSize: "44px"
    fontWeight: 600
    fontFeature: "tnum"
rounded:
  segment: "5px"
  control: "6px"
  segmented: "7px"
  menu: "8px"
  group: "10px"
  alert: "12px"
  card: "14px"
spacing:
  row-gap: "10px"
  inset: "14px"
  card-x: "18px"
  card-y: "16px"
  page: "28px"
  board-row-gap: "48px"
components:
  button-push:
    backgroundColor: "{colors.control}"
    textColor: "{colors.label}"
    rounded: "{rounded.control}"
    padding: "0 12px"
    height: "28px"
  button-push-hover:
    backgroundColor: "{colors.control-hover}"
  button-push-pressed:
    backgroundColor: "{colors.control-pressed}"
  button-default:
    backgroundColor: "{colors.label}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "28px"
  button-default-hover:
    backgroundColor: "{colors.title-white}"
  button-voice-on:
    textColor: "{colors.voice-green}"
    rounded: "{rounded.control}"
    height: "28px"
  button-destructive:
    backgroundColor: "{colors.control}"
    textColor: "{colors.record-red}"
    rounded: "{rounded.control}"
    height: "28px"
  button-disabled:
    textColor: "{colors.tertiary-label}"
    rounded: "{rounded.control}"
  popup-button:
    backgroundColor: "{colors.control}"
    textColor: "{colors.label}"
    rounded: "{rounded.control}"
    padding: "0 28px 0 10px"
    height: "28px"
  segmented:
    rounded: "{rounded.segmented}"
    padding: "2px"
  segment-selected:
    backgroundColor: "{colors.idle-ring}"
    textColor: "{colors.title-white}"
    rounded: "{rounded.segment}"
    height: "24px"
  switch-on:
    backgroundColor: "{colors.voice-green}"
    width: "38px"
    height: "22px"
  switch-off:
    backgroundColor: "{colors.track}"
    width: "38px"
    height: "22px"
  card:
    backgroundColor: "{colors.card}"
    rounded: "{rounded.card}"
    padding: "16px 18px"
  group:
    backgroundColor: "{colors.card}"
    rounded: "{rounded.group}"
    padding: "8px 14px"
  sidebar:
    backgroundColor: "{colors.sidebar}"
    width: "220px"
  sidebar-item-selected:
    backgroundColor: "{colors.sidebar-selected}"
    textColor: "{colors.title-white}"
    height: "30px"
  toolbar:
    backgroundColor: "{colors.window}"
    height: "52px"
  status-tag:
    typography: "{typography.small}"
    width: "76px"
    height: "22px"
  code-badge:
    textColor: "{colors.voice-green}"
    size: "20px"
  slider-knob:
    backgroundColor: "{colors.label}"
    size: "18px"
  tooltip:
    backgroundColor: "{colors.control}"
    textColor: "{colors.label}"
    rounded: "{rounded.control}"
    padding: "4px 8px"
  alert:
    backgroundColor: "{colors.card}"
    rounded: "{rounded.alert}"
---

# Design System: Audio Tower

## Overview

**Creative North Star: "The Activity Ring Meter"**

Audio Tower is a macOS-native dark app. Every sound is a rounded card carrying an Activity-style level ring, and the 소리 길 view draws the PC's sound as smooth connectors between those cards around one centre axis: where a sound starts on the left (소리 나는 곳), what it passes through in the middle (거치는 곳), where it is heard on the right (들리는 곳). The owner glances at it beside a full-screen app in a dark room, so the window is calm grey Mac chrome and colour is spent only on sound that is actually running.

Apple's system colours carry fixed roles on every view (rings, connectors, switches, code badges, tags). 앱별 믹서 and 녹화 소리 read as Settings-style grouped lists; 녹음실 centres a 220px ring as the record control, and 키 찾기 sets the same ring as its answer. Motion is Apple-quiet: nothing bounces or overshoots, and with the system's animation effects off every change is simply there. The system refuses the category default of vertical channel strips with a neon accent.

**Key Characteristics:**
- macOS dark grey ladder (window, sidebar, card, control) with 1px edges; no Mica, no translucency.
- Fixed Apple system-colour roles: voice green, apps blue, virtual mic orange, final listen purple, red for recording and destruction only, yellow for needs-attention.
- One ring glyph at exactly three sizes (14, 44, 220) on one dB scale.
- V / C / M sound codes shared across every view.
- State never moves or resizes layout.
- Standard Mac controls only; bordered push buttons, never borderless text buttons.

## Colors

A neutral Mac dark-grey ladder with six Apple system colours, each bound to exactly one meaning.

### Primary
- **Voice Green** (voice-green): my voice everywhere: its ring, connectors, V code, the playing take's tint, and every switch track when on. The 녹음실 record ring while ready is a dark green track (voice green mixed 78% into the window ground) that the voice's level fills in green.
- **Apps Blue** (apps-blue): Chrome and other apps: rings, connectors, C code, slider fill, 재생 중 (ring and words, on 소리 길 and 앱별 믹서 alike); everything 키 찾기 measures (ring, settling bar, note bars); the info alert symbol.

### Secondary
- **Virtual Mic Orange** (virtual-orange): the virtual mic (M code), what goes to it (가상 마이크로 가는 소리) and its ring.
- **Final Listen Purple** (listen-purple): the 최종 입력 듣기 path only.

### Tertiary
- **Record Red** (record-red): recording (the 220px ring while recording, the status ring, 녹음 중), clipping, errors, destructive buttons (모두 중지, 휴지통으로 보내기). See Red Means Stop.
- **Attention Yellow** (attention-yellow): needs attention, not an error: warning alert symbol, a page's one yellow instruction line, 증폭 중 on 앱별 믹서, 키 찾기's 애매함 tag, a scene's 일부 빠짐, a pitch far off. Kept apart from the virtual mic's orange by hue.
- **Focus Blue** (focus-blue): the keyboard focus ring, 55% alpha, 3px around the control (2px on segments). A mouse click leaves no ring.

### Neutral
- **Window** (window): window and content ground and the unified toolbar; the Windows title bar is painted in it (DWM caption colour `0x001E1C1C` plus immersive dark mode) so no white band sits over the app.
- **Sidebar** (sidebar): the source list and the dock band.
- **Card** (card): cards, grouped lists, alerts, menus, popups.
- **Edge / Control** (edge, control): a card's 1px edge; controls at rest share it. Hover (control-hover) and pressed (control-pressed) step up.
- **Sidebar Selected** (sidebar-selected): the rounded plate behind the current view.
- **Separator** (separator): hairlines, toolbar and sidebar borders, grouped-list row rules inset 14px.
- **Track** (track): off connectors, switch-off and slider tracks, the grey ring of a sound with no service.
- **Idle Ring** (idle-ring): a no-service mark that must still read (3:1), hovered off connectors, a disabled switch's knob, the selected segment.
- **Title White / Label / Secondary / Tertiary** (title-white, label, secondary-label, tertiary-label): titles; text; secondary text (5.9:1 on window, 4.8:1 on card); tertiary is disabled text and placeholders only.
- **Ink** (ink): text on a light or coloured fill (the default button), where white would fall under 4.5:1.

### Named Rules
**The One Hue, One Sound Rule.** A role colour names one kind of sound on every view: green is my voice, blue is apps, orange is the virtual mic, purple is final listen. A new surface reuses these roles; it never borrows a role hue for emphasis.

**The Red Means Stop Rule.** Red is only recording, clipping, errors and destructive actions. Needs-attention is yellow, never red and never the virtual mic's orange.

**The Grey Is Off Rule.** A path that is off is a thin grey dashed connector (track, 1.5px, 3px dash / 3px gap; idle-ring at 2px on hover); a running path is solid in its role colour (2.5px, round caps; 4px hovered). Shape and words travel with colour: the off path also says so (공유 꺼짐, 꺼진 길).

## Typography

**Body Font:** Pretendard (with Malgun Gothic), bundled in Regular, Medium, SemiBold and Bold, pixel-sized, unhinted.

**Character:** One family carries every role, Mac-quiet: semibold for titles and figures, regular for prose, small semibold secondary labels for sections. Pretendard has no ♭ or ♯, so key names (키 찾기, its note names) draw them as paths on the font's own cap height and stroke, never from another font.

### Hierarchy
- **Heading** (600, 20px): the toolbar page title (소리 길, 앱별 믹서, 녹화 소리, 녹음실, 키 찾기); large readings such as the sung note.
- **Number** (600, 22px, tabular): a card's dB reading beside its 44px ring; the unit (dB) follows in secondary 11-13px.
- **Title** (600, 15px): card titles, group headings such as Windows 장치.
- **Body** (400, 13px): the base font; row titles, popups, buttons (500), the status sentence (500).
- **Small** (400, 12px): detail lines under row titles, tooltips, status tags (600).
- **Section** (600, 11px, secondary): section labels (보기, 상태, 입력 2), the board's three column names, connector words, the colour key.
- **Ring Figure** (600, 44px, tabular): the 220px ring's timer or reading, a 15px medium "dB" under it; on 키 찾기 the key's tonic (E♭) with 장조 or 단조 in that 15px medium place.

### Named Rules
**The Still Figures Rule.** Any number that changes while watched (dB, %, timer, latency) is set in tabular figures.

**The Three Steps Rule.** The core ramp is 20 / 13 / 11. 15, 12 and 22 are the only steps between them; do not invent new sizes for a new surface.

## Layout

**Window.** A 220px source-list sidebar (see Navigation) and a 52px unified toolbar over the content: page title left; at the right 장면, help, the 최종 입력 듣기 switch and 모두 중지, with the scene notice in the free room before them (and, while one is on offer, a 되돌리기 between the notice and 장면). Below 1440px window width the sidebar folds to a 60px rail and the status sentence moves into the toolbar beside the title.

**Spacing.** Page margins 28px; cards pad 16px by 18px; grouped rows at least 44px with a 14px inset; row items 10px apart.

**소리 길 board.** Three columns: 소리 나는 곳 holds three cards (내 목소리 V, Chrome C, 다른 앱), 거치는 곳 two (튠, 앱 소리 출력), 들리는 곳 three (가상 마이크 M, 듣는 장치, 앱 마이크; two on macOS, which has no per-app microphone); the middle column sits on the first two rows. Cards are 188px tall, the list cards (다른 앱, 듣는 장치, 앱 마이크) 214px, 48px between rows. Cards take width first up to 440px; gutters 76-120px; side margins 38px (room for the share's way round); past the widest the drawing stays together, centred. The board's height is fixed. The centre axis is the layout's spine, not a drawn line: no hairline runs down the middle column; only real connectors cross there. Under the board: the summary band (112px), the colour key, then the Windows 장치 grouped lists.

**Short window.** Under an 887px 소리 길 page (a window under about 940px tall) the board closes up and the band goes to one line. Only the window's height decides, never a state.
- The first two rows close from 48px to 36px apart (Chrome's share stub still shows); 다른 앱 rises to 24px under Chrome.
- **다른 앱** keeps three row slots (two apps, then 외 N개), 154px tall.
- **앱 마이크** is 154px too: three rows, closed up from 36px to 30px.
- **듣는 장치** is 188px like the other cards: 장치 추가… and 외 N개 move up to the right of its header, the popup no wider than its words; the header grows to the popup's 28px over a 1px smaller margin and space, so the title and device rows stay put.
- **Summary band** drops from 112px to 36px, one line per part: the listener label (same words as the tall band) in a fixed 100px slot (longer names cut with …), then codes and the sentence, so every sentence starts in one place. The label's sentence and the detail become the part's tooltip; a detail naming a setting to check turns the label yellow. Band margins go from 8 over / 10 under to 6 / 6.

**Settings-style pages** (앱별 믹서, 녹화 소리, 키 찾기) scroll as a whole in one centred column at most 960px wide.

**녹음실** is three columns: 입력과 출력 and 튠 at the left, the 220px ring centred with pitch under it, takes (40px rows) at the right. Every block's title sits above its card or group, never inside it, in the Title role on a 32px line: 입력과 출력 (새로고침 at its right), 튠 (the 원음 switch), 음정, 테이크 (count beside it, 폴더 at the right). 음정's header sits on 튠's line and 테이크's on 입력과 출력's; the 음정 and 테이크 cards run down to the page's bottom margin, so the three columns end on one line.

### Named Rules
**The Nothing Moves Rule.** A state change never moves or resizes layout: tags are one fixed size (76 by 22), a play state's words keep the width of its widest word so its ring stays put, switches and push buttons keep their box when focused (the focus border takes the padding's place), the board, its list cards' row slots and the summary band have fixed heights, a mark is a tint behind what is already there, and long words are cut with the whole sentence as the tooltip.

## Elevation & Depth

Depth is tonal: window, sidebar, card and control are steps on one grey ladder, and cards and groups are outlined by a 1px edge rather than lifted. No Mica, acrylic or translucency; the window is opaque grey. Shadows appear in exactly two places.

### Shadow Vocabulary
- **Sheet** (`0 12px 42px rgba(0,0,0,0.59)`): the alert sheet under the toolbar, with a 1px white-12% border.
- **Switch knob** (painted: a black 22% disc 0.4px larger than the knob, 0.5px lower): the white knob's contact shadow.

### Named Rules
**The Flat Card Rule.** Cards and grouped lists never carry a shadow; the edge and the tonal step are their depth.

## Shapes

Gently rounded Mac geometry on a strict radius ladder: controls 6px, segment 5px inside a 7px segmented track, menus and popup lists 8px, grouped lists 10px, alert sheet 12px, cards 14px. Switches, tags and slider knobs are full capsules and circles. Connectors are straight runs with 16px rounded corners; code badges are rounded squares (radius 30% of their size).

The one recurring silhouette is the ring: a thick round-capped arc from twelve o'clock clockwise over a 20% track of its own colour, at 14px (3px stroke, status), 44px (6px stroke, a card's level) or 220px (22px stroke, the 녹음실 record control and 키 찾기's answer).

### Named Rules
**The Three Rings Rule.** A ring is 14, 44 or 220px, never another size (the widget refuses other sizes); the taskbar badge is the 14px ring as a Windows icon, scaled only with the display (16px at 100%), not a fourth size. Every level ring reads the same dB scale: -60 dBFS and below is empty, 0 dBFS is full, linear in dB between; no reading draws nothing. One ring is not a level: 키 찾기's answer ring holds how settled the key is, 0 to whole, on the same arc.

## Components

### Buttons
- **Push:** bordered Mac push button, 28px tall, 6px radius, 1px control-hover border, 12px side padding, 13px medium label.
- **Default:** light fill (label background, ink text, semibold); one per sheet, rightmost, pressed by Enter.
- **Role on:** a pressed-in role state (재생 중 on a take) is the role colour at 20% fill, 55% border, role-coloured text; a picked-but-idle role is the role border at 75% only.
- **Destructive:** red text on the push button (모두 중지, 휴지통으로 보내기); red 18% fill when engaged.
- **Hover / Focus:** hover steps the grey up; keyboard focus is the 3px focus ring in place of the border, the padding giving back the pixels so the label never moves.
- **Disabled:** tertiary text, fill white 3%, 1px edge white 7.5% (on a card: #323234 under a #3a3a3c edge, still visible; on the window: #232325 under #2c2c2e), for push, popup and preset buttons alike, so the box never vanishes into a card. A button off for a reason says it in its tooltip and accessible description and stays in Tab order.
- **Borderless:** only icon buttons (mute speaker, trash can, help "?"). Text actions are always bordered.

### Popup Buttons and Segmented Controls
- **Popup:** the push-button box with a 12px SVG up-down chevron at the right; its list a card-coloured 8px menu with 5px-radius rows.
- **Segmented:** segments on one sunken track (ink at 45%, 1px edge, 7px radius); the chosen segment raised in grey (idle-ring, white semibold), never a role colour.

### Switches
- Apple switch, 38 by 22 track, green on, grey track off, white knob with a soft shadow. One that cannot be pressed dims into the ground and its knob turns idle-ring, so it never reads as enabled-off.
- It shows the model's state, not the last click: a click runs the action and the knob moves only when the state really changed (150ms slide, track colour crossing with it).

### Sliders
- Thin 4px track (track) with an 18px white round knob; the part before the knob fills in the slider's role colour, or secondary grey when it names no role.

### Cards and Containers
- **Card:** card fill, 1px edge, 14px radius, 16px by 18px padding. A 소리 길 card holds a code or glyph and title, a switch top-right, a popup, then a 44px ring with its reading.
- **Grouped list:** Settings-style rows on one 10px card, separators inset 14px, each row a title with an optional secondary line and a control at the right.
- **다른 앱** (list card): every app the volume engine reports besides Chrome (which keeps its own card), one 30px row each: the program's own icon (22px, from its exe, looked up once; a neutral window tile when unknown, never a letter), its own name (the exe's FileDescription: msedge reads Microsoft Edge), and its play state (see Sound Codes and Tags). The engine reports no level per app, so the ring only says playing (blue track) or waiting (grey), never a made-up dB. Playing apps first, idle ones greyed; four rows, then 외 N개 with the rest as its tooltip; empty, 재생 중인 앱 없음. Header: a neutral four-tile glyph and a quiet count (재생 중 N). Its blue line runs into 앱 소리 출력 while any app plays, grey dashed while none does; a click opens 앱별 믹서.
- **앱 소리 출력** (the Windows default output): only the device popup and one quiet sentence (Chrome과 다른 앱 소리가 이 장치로 나갑니다.). The apps are sources on the left.
- **듣는 장치** (list card): one identical 52px row per output that matters now (the device my voice is heard on, and one more that plays: the Windows default, Chrome's device, a mirror), separated by inset hairlines. A row: a 14px ring; the name device first (MiniFuse 1 Start (Main L/R), the raw Windows name as tooltip); a 목소리 switch (my voice on that device: the first row's is the monitor, the second's the 기본 출력 / 동시 듣기 branch, shown where it can run); under them what is heard there (내 목소리, 앱 소리 or both, plus 재생 중, 대기, 음소거 or 연결됨 (소리 없음), never 무음) with its 음량 N% button. Under the rows a 장치 추가… popup (the device picked becomes my voice's device) and 외 N개 for more devices sounding. Each row has its own port: a voice line lands on each row with 목소리 on, an apps line on the row playing app sound.
- **앱 마이크** (list card): which microphone each app gets, one row per app: icon, name (without Google or Microsoft, whole in the tooltip), a 14px ring (whole and orange while the app holds the virtual mic open, green for another microphone, a grey dot while none) and a popup taking half the row (Windows 기본, 가상 마이크, then the microphones; 연결 안 된 장치 only where that is the pick). Browsers first, then by name; a pick never reorders. Four rows; more go behind an 외 N개… button in the header, which opens every app in a sheet. Header count: 사용 중 N, else 적용 대기 N. The wheel scrolls the page, never a popup's choice. Its orange line runs from 가상 마이크 round the right of 듣는 장치 into the header.
- **Summary band:** a grouped list split in three parts by hairlines (112px, fixed), each a section label, codes and one sentence, plus a secondary detail: what Teams hears, what my device hears, what a recording holds. The label names who listens and never changes with a state or the band's height: the app holding the virtual mic open (Teams, or Teams 외 1개 앱; 가상 마이크 while none does), the device my sound plays on (JBL Tour Pro 3; two that hear the same, JBL Tour Pro 3 외 1개; 듣는 장치 with none), 녹화. Its sentence (Teams가 듣는 소리, JBL Tour Pro 3과 MiniFuse 1 Start로 듣는 소리) is its tooltip and the part's accessible name.
- **Hush (waiting on a missing device):** while a missing device leads the warning line (no mic, or no output at all), what waits on it dims into the ground at 40% opacity: the cards downstream (no mic: 튠 and 가상 마이크; no output: every card), their off connectors, the summary parts they feed, and with no output the colour key. The yellow line, the card holding 새로고침 and any sound that really runs stay lit, so the eye goes to the fix. A hushed part pointed at or holding the keyboard reads at full and works as before. It dims in 220ms and returns in 360ms (150ms for a pointer); nothing moves or resizes.

### Navigation
- **Sidebar:** the 보기 section label, then one 30px row per view (소리 길, 앱별 믹서, 녹화 소리, 녹음실, 키 찾기): a 16px line glyph at 1.5px stroke and the 13px name. The current view sits on the rounded sidebar-selected plate (fades in 150ms, out 100ms; nothing moves). Up and Down walk the rows; Space or Enter opens; Ctrl+1 to Ctrl+5 open the views in order, named in each row's tooltip. 키 찾기's glyph is a note under a magnifier's lens, handle down to the right. At the foot, the 상태 footer: a 14px ring and one status sentence.
- **Folded rail** (below 1440px): 60px wide, 56px rows, the glyph 6px from the row's top and under it the view's own name (the page title's words, 11px medium) centred in a fixed two-line slot, wrapping where too wide (앱별 / 믹서), a one-line name in the slot's middle, so every glyph sits on one even step; never a row of bare icons. The name is white on the current view, label colour otherwise. The status ring alone sits at the rail's foot.
- **Toolbar:** window ground with a separator under it; page title left, window-wide controls right.
- **Taskbar badge (Windows):** the 상태 ring seen from a full-screen app. The taskbar button carries the ring whole (a state, not a level) in the status ring's colour on a coin of the window ground one pixel wider all round, readable on a light or dark taskbar: orange while my voice or Chrome goes to the virtual mic (Teams hears it), green while I only hear my voice, purple for 최종 입력 듣기 alone, red while recording or when Windows devices cannot be read; nothing live, no badge. Its accessible description is the status sentence (녹음 중, then the sentence, during a take). Drawn at the system's small-icon size for the window's display (crisp from 100% to 200%); set only when its colour or sentence changes; a taskbar that refuses it is asked again after 2 seconds, never slowing the meter tick.

### Level Ring (signature)
Sizes and scale: see the Three Rings Rule. Role-coloured over a 20% track of its hue; grey track with no service. Labelled rings (44, 220) write the reading inside in tabular figures; the accessible name says what it measures, the description the reading. It follows its level with an exponential ease (attack τ25ms, release τ110ms), no overshoot; a deliberate fill (a take starting) sweeps in 350ms. The 220px record ring is green-tracked while ready, red while recording, dimmed into the ground when it cannot record (its caption says why). Its one other use is 키 찾기's answer (see 키 찾기), where it is never a control (no click, no focus).

### Connectors
- Runs between card ports, behind the cards; lit in their role colour while running, grey dashed while off (Grey Is Off), each switchable where it is drawn (click, or arrow keys then Space/Enter on the board).
- **Routing:** a connector level with its arrival runs straight across; others leave a card 36px apart (room for a word), arrive 24px apart (one port per device row), and turn along the gutter each in its own channel 36px apart, corners rounded 16px and nested, so two lines never come closer than 16px and never cross where the cards' order allows.
- **Hit and hover:** a click takes the nearest line within 12px either side. Hover marks that line (4px lit, 2px idle-ring off), tints the 듣는 장치 row it lands on (14%, white 6% for an off line), turns the pointer to a hand and shows a tooltip naming the action (JBL Tour Pro 3에서 내 목소리 듣기 끄기, then the line and its state); nothing moves.
- **Share stub:** Chrome's share while off is a short stub out of Chrome's head ending under its word (공유 꺼짐); hovering or choosing it shows its whole way into the virtual mic.
- **Words:** a connector's word (송출 꺼짐, 동시 듣기) sits on its own line on a window-ground pill, nearest the line's middle where clear: off every card and every other word, and 13px off every other line (one past its hit band). The pill is a target for its line too.
- **Colour key:** under the board, small samples of the connectors themselves with their words.

### Sound Codes and Tags
- **Code badge:** a rounded square with its letter: V 내 목소리, C Chrome, M 가상 마이크; the same code names the sound on every view. Other apps never take a letter (it would read as a code); on 소리 길 they show their own program icon. Role 20% tint while it runs; white 8% with secondary letter while it waits.
- **Play state:** whether an app plays, one form on every view (소리 길's 다른 앱 rows, 앱별 믹서's state column): a 14px ring and the words, 12px regular tabular, right-aligned in the widest word's width. 재생 중: the ring whole in apps blue, the words apps blue lifted toward white (4.5:1). 대기, 음소거 (a muted app is not heard, so never 재생 중) and 앱 종료됨: a grey dot and secondary words. On 앱별 믹서, 증폭 중 is yellow words (its device is muted) and 오류 red, the ring still saying whether it plays.
- **Status tag:** a 76 by 22 capsule, semibold 12px, tinted 16% with its meaning (role for in service, yellow for check, red for error, white 7% for out), words in the hue lifted toward white for 4.5:1. For states other than whether a sound plays: 녹화 소리's 포함 / 제외, 키 찾기's 애매함.

### 튠 Group (녹음실)
- **Header:** 튠 in the Title role; at its right the 튠 없이 부르기 (원음) switch, words at its left (as 새로고침 sits on 입력과 출력's header). 원음 is no tune: on, the voice is heard as sung (with 믹스 when on) and no preset is on; a preset turns it off and it turns a preset off. Ctrl+I.
- **Presets:** seven as 4 + 3 on one fixed four-column grid (스냅, 자연, 에코, 그립 / 글라이드, 무대, 플로우), equal columns, 8px between, 10px inside the group, so every button keeps one width. Each is a 42px tinted Mac button at least 72px wide: the name in 13px semibold, under it what it sounds like in 11px medium (스냅 빠르게 딱, 자연 티 안 나게, 에코 끝음 메아리, 그립 음절마다 꺾임, 글라이드 흐르다 붙음, 무대 로봇, 긴 잔향, 플로우 랩은 그대로), the same at every width, the widest fitting the narrowest button. Tooltip: the VER code (스냅 VER1), the whole description and the key (켜고 끄기: Alt+1). Accessible name: the name, the words and the code; accessible description: the state and the key (꺼짐. 단축키 Alt+1). Running: voice green at 22% fill (30% hovered), 60% edge, green name. Off for a reason: faded toward the ground, the reason as tooltip and accessible description.
- **Keys:** a button's place is its key: Alt+1 to Alt+4 the top row, Alt+5 to Alt+7 the bottom, digit row only (Alt with the number pad stays Windows' character entry). The first keys, Ctrl+T, N, U, K, J, 8 and 9 in the same order, keep working; only the F1 sheet names them. 소리 길's 튠 popup sets the same sound words quietly after each name.
- **믹스:** a switch row (secondary line: 튠 뒤에 컴프, EQ, 리버브), pressable wherever it changes the sound (every preset and 원음, but 에코, whose own chain is the mix). Under 에코, or with no preset, disabled, showing what really happens (on for 에코, its saved value with no preset) with why in its tooltip; the saved value is kept.
- Then 비트 키 (key and scale popups; the first entry is 크로매틱, every preset snapping to the nearest semitone; under them in voice green the notes a chosen key uses, or 반음 단위 while a preset tunes in 크로매틱) and 키 밖 음 허용.

### 키 찾기 (signature)
The fifth view finds the key of the accompaniment Chrome plays, from Chrome's sound alone, never the mic. One Settings-style column, every box fixed: under the section label Chrome 반주 a 300px stage card, under 음 분포 a 190px chart card, then a footnote.
- **Stage:** at the left a 252px zone with the 220px ring (KeyRing) and its one-line 13px medium caption (Chrome 소리, Chrome 소리 듣는 중, Chrome 공유에서 소리 듣는 중, Chrome 소리 없음, Chrome 창 없음; with an answer 키가 확실해진 정도). 32px beside it the word block: a Heading-role title, two fixed lines of what to do (13px, secondary), then the settling bar (a 4px track filling in apps blue with how far the key has settled, falling back when the key changes; it is not time) with the music heard in tabular figures (12.4초 들음 under a minute, then 2분 41초 들음, at most 4분 00초 들음; its slot the widest's width). The block is one fixed height on both pages (the taller one's), so the buttons sit 18px under it on one line on both.
- **Buttons:** fixed slots at the right, all one width (the widest label in semibold plus 32px), so a change of words or of the lit button moves nothing; the rightmost holds the default. Listening: 분석 시작 in the default slot turns to 취소 in place; 지금 결과 보기 waits in the slot beside it, its room kept while hidden. Answer: 다시 분석 and 녹음실 비트 키에 넣기 trade the two slots by how sure the key is; 되돌리기 takes a kept slot before them once 녹음실 took the key.
- **Answer:** the tonic is the ring's figure (Ring Figure, white) where the dB reading stood, 장조 or 단조 in 15px medium secondary where the unit sat. The arc then stops being a level: filled in apps blue on its 20% track as far as the key settled (the settling bar's fraction), sweeping there in one 350ms fill. A key that held to the end closes the ring and looks settled; one stopped short leaves it open where it got to and looks provisional (stopped at once, almost bare). Accessible description: the key and 확실함 or 애매함. Beside it 분석 완료 in the title's slot, the key with the same notes (C단조와 같은 음, 15px medium secondary, a plain-words tooltip), then on the listening page's own line the settling bar (full when the key held to the end, as far as it got when stopped early; its tooltip says which) with the music heard (28.8초 들음, 13px semibold tabular, secondary); then the confidence line.
- **음 분포:** the 12 notes C to B as rounded bars (at most 40px wide, 6px radius) on white 5% tracks, each as tall as its share of the strongest, names under them in 13px medium. Listening, every bar is apps blue. With an answer the key's seven notes stay apps blue (names in label colour), the other five turn track grey with secondary names, and the tonic's name sits on a raised capsule (white 14%, 22px tall) in white semibold, as a chosen segment sits. Bars ease on the ring timings, at once without motion; empty, the chart is one sentence over the note names, with no tracks.
- **States:**
  - Idle: Chrome 반주의 키를 찾습니다 and how to start; the ring grey.
  - Listening: 녹음실's 비트 키 turns to 크로매틱 the moment it starts. The ring reads Chrome's level in apps blue. With no music in the last second the title is the page's one yellow instruction line (Chrome에서 반주를 재생하세요; quiet parts do not count). Hearing music: 키를 찾는 중, then 키를 확인하는 중 once a key is clear and the bar fills, or past 8 seconds without settling 아직 확실하지 않아 더 듣는 중. It settles when the same notes are clearly best for 8 seconds of music, after at least 16.
  - Early stop: from 8 seconds of music 지금 결과 보기 stops with the answer so far, marked by how sure it really is; before that it is off with its reason as tooltip.
  - Cap: at 4 minutes of music it stops with its best answer, settled or not.
  - Sure: the ring closed; no tag (a grey capsule would read as 제외 or 대기); one secondary line names the next candidate. The key goes into 녹음실 by itself, so the page opens on Applied; 녹음실 비트 키에 넣기 is the lit default, 다시 분석 beside it, only after 되돌리기 or when the owner picked a key in 녹음실 meanwhile (theirs is kept).
  - Unsure: the ring open where the key got to, the yellow 애매함 status tag before the line (the row keeps the tag's height either way). 다시 분석 becomes the lit default; 넣기 moves to the second slot, unlit: a doubtful key is never the default and never goes in by itself; 녹음실 stays 크로매틱.
  - Applied: a sure key by itself, or 녹음실 비트 키에 넣기, picks the key in 녹음실's 비트 키 popups as the owner would. A 13px medium line says so (녹음실 비트 키를 E♭장조로 바꿨습니다.), the default slot turns to 녹음실 열기, and 되돌리기 appears before the slots and puts the studio's key back the same way (the one from before 분석 시작 when it went in by itself).
  - Stopped: 취소 puts the key from before 분석 시작 back and says so; a take, the Chrome share, Chrome closing or no notes found leave 크로매틱.
  - No Chrome: Chrome을 찾을 수 없습니다, or Chrome이 닫혔습니다 when it closes mid-run.
  - Engine missing (or a take recording): the title says what cannot happen, the body the cause and the fix; 분석 시작 is off with the reason as tooltip; the bar and the seconds hide, their row's room kept. A take or the Chrome share starting stops listening with a note.
- **Off the page:** leaving 키 찾기 does not stop it; the answer waits for the owner's return, with no chime and no popup on the other page. Ending by itself while the page is on screen plays a short 띠링 on the device the owner hears Chrome on (never a virtual cable); 지금 결과 보기 plays none. Ctrl+F starts and cancels it, on this page only.

### 장면 (Scenes)
A scene is a named setup recalled in one action: the microphone, the device my voice is heard on and 동시 듣기, where my voice is sent (듣는 장치, 가상 마이크 or both), the Chrome share, 녹화 소리's three picks, and the Windows default output (앱 소리 출력: where Chrome and the other apps play; a scene saved before it was kept leaves it as it is, and a change of it by hand is no change from that scene). Never the tune (preset, beat key, 원음, 믹스): a recall leaves it as it is. A scene is a setup, not a sound, so it takes no role hue anywhere. Stored with their slots beside the studio's settings (song-settings.json, scenes: name, slot 0 to 4, the setup).
- **Slots:** four, Ctrl+Shift+1 to Ctrl+Shift+4; each scene owns its number. Deleting a scene leaves its slot empty until a new scene or the owner fills it; no other scene changes number. A new scene takes the first empty slot; with all four taken it has no number and is listed after the numbered ones. A file from before the slots keeps every scene, its first four taking 1 to 4 in their old order, written back once.
- **Button:** the first window-wide control in the toolbar: a popup button at a fixed 184px plus the key's slot (the width of Ctrl+Shift+4 at 11px, and 10px before it), with the 16px 장면 glyph (one card in front of another, the sidebar's 1.5px line) in secondary. Against the chevron, the current scene's key in that slot (11px medium secondary, tabular, written as the menu writes it: Ctrl+Shift+2), kept in every state that names the scene (에서 바뀜, 일부 빠짐 too). With no scene recalled, or one with no number, the slot is empty and a long name may run into it; the name always starts in one place. Tooltip ends with the key (장면: 합창 (Ctrl+Shift+1)); a screen reader hears it after the words. Words, 13px regular: 장면 with none recalled; NAME in label colour while the app is in that scene; NAME에서 바뀜 in secondary once something was changed by hand (the name is cut, never 에서 바뀜; the tooltip names each change: 녹음할 오디오: 장면은 선택한 앱만, 지금 모두); NAME, 일부 빠짐 (일부 빠짐 in yellow) while the app is as a load left it that had to leave out a device not connected, named in the tooltip. The match is live: putting things back by hand brings the name back.
- **Menu:** the card-coloured 8px menu under the button, left edges aligned, in this order:
  1. Right after a load, while nothing was changed by hand since: the take-back line ‘합창’ 불러오기 전으로 되돌리기 (tooltip lists the setup it returns to; once; any change by hand drops it for good). Or, once something was changed by hand, the drift header: ‘합창’으로 돌아가기 (a scene row saying what going back would change) and 현재 상태로 ‘합창’ 덮어쓰기. Then a separator.
  2. The slots in order, each a two-line row: the name (with a check while the app is in it) and its Ctrl+Shift key at the right; under it in quiet 11px what choosing it would change right now (Teams로 가는 목소리 꺼짐, Chrome 공유 켜짐, 듣는 장치 JBL Tour Pro 3으로, 앱 소리: JBL Tour Pro 3, 녹음할 오디오: 모두; 지금과 같음 when nothing would; 앱 소리 comes after my voice's devices and before 녹화 소리), with a change that cuts my voice to the virtual mic's listeners, or a part left out for a missing device (JBL Tour Pro 3이 없어 일부 빠짐), in yellow and first. An empty slot with a scene after it is one disabled line, 비어 있음 with its key; trailing empty slots are not listed. Unnumbered scenes follow, without a key. 저장된 장면 없음 (disabled) when there are none.
  3. A separator, 현재 상태를 장면으로 저장…, and with scenes 현재 상태로 덮어쓰기, 이름 바꾸기 and 삭제 (each a submenu of scenes) and 단축키 바꾸기….
  - During a take (and while a take saves or tunes, or devices are read) the scenes are disabled under a first disabled line that says why.
- **Name sheet:** an alert sheet: heading; the note (what is saved; the tune is not); a grid of what the scene will hold (part in secondary, value in label colour) ending with 단축키: the slot it will take (Ctrl+Shift+3), or 없음 (네 번호가 모두 쓰이고 있습니다. 단축키 바꾸기에서 바꿀 수 있습니다) in secondary; the name field (at most 20 characters, placeholder 예: 합창, 커버 녹음) with one line kept under it for why the name cannot be used (yellow 12px: 같은 이름의 장면이 있습니다. 다른 이름을 쓰세요.; an empty field only keeps the button off); then 취소 and the default 저장, off until the name can be used. 이름 바꾸기 opens the same sheet filled in; a new name keeps its slot.
- **단축키 sheet (장면 단축키):** a sheet over one list on the window ground (10px radius, 1px edge): four 36px slot rows, Ctrl+Shift+1 to 4 in secondary tabular figures at the left (the keys belong to the rows), then the scene's name in label colour or 비어 있음 in secondary; then the 단축키 없음 section label and the unnumbered scenes (없음 when none). A scene row carries a three-line grip; the chosen row is the grey selection (white 14% with the keyboard, 8% without). Move a scene by dragging it onto a row (onto a slot: it takes the slot and that slot's scene takes its old place; onto the heading or an unnumbered scene: it loses its number; the target row shows a 2px focus-blue ring), or with 위로 옮기기 / 아래로 옮기기 (Alt+Up / Alt+Down): it trades places with its neighbour, an empty slot counting as a place, so moving down past slot 4 removes its number. Up and Down walk the scenes only. 취소 keeps the old slots; 완료 (default) keeps the new ones.
- **Recall:** through the handlers the clicks use, in order: the mic, my device (장치 추가), what frees the engine's second output (동시 듣기 off, the share off), my voice one line at a time, 동시 듣기, 앱 소리 출력 (its popup's call: it moves only the apps' sound, so it comes once my voice is where the scene puts it, and before the share so Chrome is on its device first), the share (키 찾기 stops listening first, as for a take), 녹화 소리's popups. A load that moves my device or 앱 소리 출력 ends a 튠 → 기본 출력 switch (no way back is drawn). A device not connected leaves out what needs it (my voice never moves to a device the scene does not name; 앱 소리 출력 stays as it is and is set once the device is back); the rest applies. Refused while a take runs; a take is never interrupted.
- **What a load changed:** shown on 소리 길 at a glance. Connectors the load turned on draw in and those it turned off drain, together; each card or device row whose switch, popup or line it flipped carries a mark: a tint behind its content in the colour of the line that turned on (12%, a step under a pointed row's 14%), white 8% for one turned off; a new 앱 소리 출력 marks its card in the apps' blue; 녹화 소리's picks mark the summary band's 녹화 part. Marks hold 600ms, then fade over 1400ms; without motion they hold steady 2 seconds and go at once. A scene loaded on another page marks 소리 길 if it is shown within 8 seconds (the notice's life); later the board just shows the setup. Leaving 소리 길 clears the marks. The take-back and a finished partial load mark the same way.
- **되돌리기 offer:** after 삭제 or 덮어쓰기 (done at once, with no question), or a recall from the keyboard that changed anything, the notice says what happened and a bordered 되돌리기 push button stands beside it, before the 장면 button, for UNDO_MS (10 seconds), as 모두 중지 offers 다시 켜기: in Tab order, Space or Enter presses it. When the action came from the keyboard (the key, or the 장면 menu with the focus ring) the keyboard moves onto 되돌리기 (the ring shows), so Space takes it back without the mouse; once taken or ended, the keyboard returns where it was (the 장면 button after a menu action; with the ring only if it had it). 되돌리기 puts back exactly what was there: a deleted or overwritten scene's name, setup and slot and what was active then; for a recall, the setup before it through the same clicks (the menu's take-back) and the scene active then. Its notices: ‘커버 녹음’을 삭제했습니다. / ‘합창’을 현재 상태로 덮어썼습니다. / ‘합창’을 불러왔습니다. (or what it left out, in yellow); undone, ‘커버 녹음’ 삭제를 되돌렸습니다. / ‘합창’ 불러오기를 되돌렸습니다. One offer at a time: it ends with its time, another notice or load, a save, a rename, new slots, or (for a recall) a change by hand, so a name or slot is never taken twice; the notice keeps its line while the offer stands, and the button and its notice go together. The menu's take-back line stays until something changes. A recall that changed nothing, an empty slot and a refusal offer nothing.
- **Partial load, finished by itself:** while NAME, 일부 빠짐 shows and a device it left out is connected again, the rest of the scene loads at once through the same recall, with the notice JBL Tour Pro 3이 연결되어 ‘합창’을 마저 불러왔습니다. (secondary) and the board's marks; the button goes back to the name. Only while nothing was changed by hand since the load; after a change by hand the scene is left as it is and the tooltip says the device is back (‘합창’으로 돌아가면 빠졌던 부분도 불러옵니다). Never during a take: it waits (tooltip: 녹음이 끝나면 마저 불러옵니다) and finishes once the take is saved. With two devices left out and one back, that part comes in (‘합창’의 그 부분을 불러왔습니다.) and the button keeps 일부 빠짐 for the other. The take-back line still goes back to before the first, partial load.
- **Notice:** one 13px sentence in the toolbar's free room, right-aligned against the controls, for 8 seconds: in yellow what could not be applied (JBL Tour Pro 3 빼고 불러왔습니다.), a refusal (녹음 중이라 ‘합창’을 불러오지 않았습니다.), an empty slot (Ctrl+Shift+3에 저장된 장면이 없습니다.); in secondary what was done (삭제, 덮어쓰기, 되돌리기, a finished partial load, a keyboard recall). A full load from the menu has no sentence: the button's name and the board's marks are the feedback. The line keeps its room when empty; cut short, the whole sentence is its tooltip; the controls right of it never move.
- **States:** none recalled; in a scene; changed by hand (drift header); refused (take running); part left out (일부 빠짐); finished; deleted or overwritten with 되돌리기 on offer; recalled from the keyboard with 되돌리기 on offer; empty slot.

### Alert Sheet
A Mac alert dropped under the toolbar: card fill, 12px radius, white-12% border, sheet shadow; the kind's symbol at left (info blue, warning yellow, error red), bold title, message, then buttons bottom right in macOS order, the default rightmost and labelled with its action verb (휴지통으로 보내기, 취소). Esc closes with no answer. It arrives in 160ms, fading in as it settles the last 8px.
- **Help sheet (F1, 도움말과 단축키):** two columns.
  - Left, under the section label 이럴 때: guide rows as one grouped list (white 4% fill, white 8% edge, 10px radius, hairlines between). Each 372px row: the moment in the owner's words in 13px semibold white (통화 상대가 제 목소리를 못 들어요), under it what to check and where, by the card or line's name on screen, in 13px secondary, and at the right the view it opens in 11px medium secondary with a 1.5px chevron. The whole row is a button (hover white 6%, pressed 10%; Tab reaches it; Space or Enter opens the view and closes the sheet). The view opens with what the row names marked, as a scene's load marks 소리 길 (tint in that sound's colour, held then faded): the 가상 마이크 card and the summary's first part in orange, the 듣는 장치 card in green, 녹화 소리's 상대방 목소리 rows or 키 찾기's Chrome 반주 card in apps blue. Chosen from the keyboard, the keyboard goes to what the row says to press (보내기, the first device row, the popup, 분석 시작). Under the guides, what the words mean (소리 길, 키 찾기, 장면, 녹음 파일).
  - Right, under 단축키: keys in semibold tabular beside their actions in secondary, then when they work. Tune presets are two rows, one per grid row (Alt+1~4 스냅 / 자연 / 에코 / 그립 켜기/끄기, Alt+5~7 글라이드 / 무대 / 플로우 켜기/끄기), by name only (VER codes live in the buttons' tooltips), then one keyless line (예전 키 Ctrl+T, N, U, K, J, 8, 9도 같은 순서로 됩니다), then 원음's Ctrl+I.

### Motion
One shared frame clock (16ms frames) runs only while something moves and stops when all motions settle or their widget is hidden or minimised. Easing is cubic ease-out or exponential approach; nothing bounces or overshoots. With Windows animation effects off every change is instant (rings jump, connectors appear and vanish, switches snap, sheets are simply there), except that marks hold steady for 2 seconds and go at once (a held tint is not motion).

| Motion | Timing |
|---|---|
| Ring follows level | exponential, τ25ms up (95% in ~75ms), τ110ms down (~330ms) |
| Ring deliberate fill (take start, 키 찾기 answer) | 350ms sweep |
| Connector draws in / drains | 360ms / 220ms |
| Switch knob | 150ms |
| Sidebar plate in / out | 150ms / 100ms |
| Alert sheet | 160ms, settling the last 8px |
| Marks (scene load, F1 landing) | 600ms held, then 1400ms fade |
| Hush dim / return / pointer | 220ms / 360ms / 150ms |

## Do's and Don'ts

### Do:
- **Do** bind every sound to its role colour: voice-green, apps-blue, virtual-orange, listen-purple; reuse V / C / M codes for the same sounds on any new view.
- **Do** draw any level as a ring at 14, 44 or 220px on the one -60 to 0 dBFS scale.
- **Do** draw an off path as a thin grey dashed connector and say it in words.
- **Do** keep every state change inside a fixed box: fixed-size tags, fixed-height bands, focus rings that take the padding's place.
- **Do** use standard Mac controls only: green switches, popup buttons with up-down chevrons, segmented controls with a grey raised selection, bordered push buttons.
- **Do** order sheet buttons as macOS does: default rightmost, every label an action verb.
- **Do** set changing numbers in Pretendard with tabular figures, on the 20 / 13 / 11 ramp.
- **Do** keep motion to the Motion table's timings, all instant when the system turns animation off.
- **Do** write Korean copy in the 하세요 form, as complete status sentences, choosing 을/를 (and 이/가) by the last syllable's 받침.
- **Do** paint the Windows title bar in the window ground with immersive dark mode.

### Don't:
- **Don't** use red for anything but recording, clipping, errors and destructive actions; needs-attention is yellow.
- **Don't** use a role colour for a segmented control's selection or for emphasis.
- **Don't** make a ring any other size or give it its own scale.
- **Don't** let a state change move or resize a card, row, tag or button.
- **Don't** make a borderless text button; borderless is for icon buttons only.
- **Don't** build vertical channel strips or a single neon accent.
- **Don't** use Mica, acrylic or translucent backdrops; the window is opaque grey.
- **Don't** add shadows to cards or grouped lists.
- **Don't** join words with middle dots (·); write a comma or a sentence.
- **Don't** animate with bounce or overshoot, or keep the frame clock running while nothing moves.
