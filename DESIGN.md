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

Audio Tower is a macOS-native dark app. Every sound is a rounded card carrying an Activity-style level ring, and the 소리 길 view draws the PC's sound as smooth connectors between those cards around one centre axis: where a sound starts on the left (소리 나는 곳), what it passes through in the middle (거치는 곳), where it is heard on the right (들리는 곳). The owner glances at it beside a full-screen game in a dark room, so the window is calm grey Mac chrome and colour is spent only on sound that is actually running.

The window is the grey ladder of a Mac dark appearance: window ground, a slightly lighter source-list sidebar, cards one step up with a 1px edge, controls one step above that. Apple's system colours carry fixed roles everywhere (rings, connectors, switches, code badges, tags), so one hue means one kind of sound on every view. Controls are the standard Mac set only: green switches, popup buttons with up-down chevrons, segmented controls, bordered push buttons. 앱별 믹서 and 녹화 소리 read as Settings-style grouped lists; 녹음실 centres a 220px ring as the record control. The system refuses the category default of vertical channel strips with a neon accent.

Motion is Apple-quiet: rings ease to the live level quick up and slow down, a connector draws along its curve when its path turns on, sheets fade and settle a few pixels. Nothing bounces, nothing overshoots, and with the system's animation effects off every change is simply there.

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
- **Voice Green** (voice-green): my voice everywhere: its card's ring, its connectors, its V code, the playing take's tint, and every switch track when on (Apple's switch is green). The 녹음실 record ring is a dark green track (the voice green mixed 78% into the window ground) that the voice's level fills in green while ready.
- **Apps Blue** (apps-blue): Chrome and other apps: their rings, connectors, C code, slider fill, 재생 중 tags. Also the info alert symbol.

### Secondary
- **Virtual Mic Orange** (virtual-orange): the virtual mic (M code), what goes to it (가상 마이크로 가는 소리) and its ring.
- **Final Listen Purple** (listen-purple): the 최종 입력 듣기 path only.

### Tertiary
- **Record Red** (record-red): recording (the 220px ring while it records, the status ring, 녹음 중 text), clipping, errors and destructive buttons (모두 중지, 휴지통으로 보내기). Never decoration, never a role tint.
- **Attention Yellow** (attention-yellow): needs attention but is not an error: warning alert symbol, the one yellow instruction line on a page, the 증폭 중 check tag, a pitch far off. Kept apart from the virtual mic's orange by hue.
- **Focus Blue** (focus-blue): Apple's keyboard focus ring, drawn at 55% alpha, 3px, around the focused control (2px on segments).

### Neutral
- **Window** (window): window and content ground; the unified toolbar shares it, and the Windows title bar is painted in it (DWM caption colour `0x001E1C1C` plus immersive dark mode) so no white band sits over the app.
- **Sidebar** (sidebar): the source list down the left and the dock band.
- **Card** (card): cards, grouped lists, alerts, menus, popups.
- **Edge / Control** (edge, control): a card's 1px edge; controls at rest share the same grey. Hover (control-hover) and pressed (control-pressed) step up.
- **Sidebar Selected** (sidebar-selected): the rounded grey plate behind the current view.
- **Separator** (separator): hairlines, toolbar and sidebar borders, the centre axis, grouped-list row rules inset 14px from the left.
- **Track** (track): off connectors, switch-off and slider tracks, the grey ring of a sound with no service.
- **Idle Ring** (idle-ring): a mark with no service that must still read (3:1), hovered off connectors, a disabled switch's knob, and the selected segment's raised grey.
- **Title White / Label / Secondary / Tertiary** (title-white, label, secondary-label, tertiary-label): titles; normal text; secondary text (5.9:1 on window, 4.8:1 on card); tertiary is disabled text and placeholders only.
- **Ink** (ink): dark text on a light or coloured fill (the default button), where white would fall under 4.5:1.

### Named Rules
**The One Hue, One Sound Rule.** A role colour names one kind of sound on every view: green is my voice, blue is apps, orange is the virtual mic, purple is final listen. A new surface reuses these roles; it never borrows a role hue for emphasis.

**The Red Means Stop Rule.** Red is only recording, clipping, errors and destructive actions. Needs-attention is yellow, never red and never the virtual mic's orange.

**The Grey Is Off Rule.** A path that is off is a thin grey dashed connector (track, 1.5px, 3px dash / 3px gap; idle-ring at 2px on hover); a running path is solid in its role colour (2.5px, round caps; 4px hovered). Shape and words travel with colour: the off path also says so (공유 꺼짐, 꺼진 길).

## Typography

**Body Font:** Pretendard (with Malgun Gothic), bundled in Regular, Medium, SemiBold and Bold, pixel-sized, unhinted.

**Character:** One family carries every role, Mac-quiet: semibold for titles and figures, regular for prose, small semibold secondary labels for sections. Changing numbers use tabular figures (`tnum`) so a level or timer never jitters sideways.

### Hierarchy
- **Heading** (600, 20px): the page title in the toolbar (소리 길, 앱별 믹서, 녹화 소리, 녹음실), and large readings such as the sung note.
- **Number** (600, 22px, tabular): a card's dB reading beside its 44px ring; the unit (dB) follows in secondary 11-13px.
- **Title** (600, 15px): card titles, group headings such as Windows 장치.
- **Body** (400, 13px): the app's base font; row titles, popups, buttons (500), the status sentence (500).
- **Small** (400, 12px): secondary detail lines under row titles, tooltips, status tags (600).
- **Section** (600, 11px, secondary colour): source-list and grouped-list section labels (보기, 상태, 입력 2), the three column names over the board, connector words and the colour key.
- **Ring Figure** (600, 44px, tabular): the 220px record ring's timer or reading, with a 15px medium "dB" under it.

### Named Rules
**The Still Figures Rule.** Any number that changes while watched (dB, %, timer, latency) is set in tabular figures.

**The Three Steps Rule.** The core ramp is 20 / 13 / 11. 15, 12 and 22 are the only steps between them; do not invent new sizes for a new surface.

## Layout

A Mac window: a 220px source-list sidebar (보기 rows of 30px with a 16px line glyph, then a 상태 footer with a 14px ring and one status sentence), and a 52px unified toolbar over the content (page title left; help, 최종 입력 듣기 switch and 모두 중지 right). Below 1440px window width the sidebar folds to a 60px rail of glyphs, the status ring alone at its foot, and the status sentence moves into the toolbar beside the title.

The 소리 길 board is three columns around a centre axis (a hairline down the middle column): 소리 나는 곳 holds three source cards (내 목소리 V, Chrome C, and 다른 앱), 거치는 곳 two (튠 and 앱 소리 출력), 들리는 곳 two (가상 마이크 M and 듣는 장치); the middle and right columns sit on the first two rows of the left one. Cards are 188px tall, the two list cards (다른 앱, 듣는 장치) 214px, 48px between rows; cards take width first up to 440px, gutters 76px to 120px, side margins 38px (room for the share's way round), and past the widest the drawing stays together, centred. The board's height is fixed.

- **다른 앱** lists every app the volume engine reports besides Chrome (which keeps its own card): one 30px row per app with the program's own icon (22px, looked up once per app from its exe; a neutral window tile when unknown, never a letter), its own name (the exe's FileDescription: msedge reads Microsoft Edge), a 14px ring and 재생 중 / 대기 / 음소거 in tabular figures. The engine reports no level per app, so the ring only says playing (blue track) or waiting (grey), never a made-up dB. Playing apps first, idle ones greyed; four rows, then 외 N개 with the rest as its tooltip; empty, it says 재생 중인 앱 없음. Its header carries a neutral four-tile glyph and a quiet count (재생 중 N). Its blue line runs into 앱 소리 출력 while any app plays, grey and dashed while none does; a click opens 앱별 믹서.
- **앱 소리 출력** (the Windows default output) holds only the device: its popup and one quiet sentence (Chrome과 다른 앱 소리가 이 장치로 나갑니다.). The apps themselves are sources on the left.
- **듣는 장치** is a device list: one identical 52px row per output that matters now (the device my voice is heard on, and the one more that plays: the Windows default, Chrome's device, a mirror). A row is a 14px ring, the device's name device first (MiniFuse 1 Start (Main L/R), the raw Windows name in its tooltip), a 목소리 switch (my voice on that device: the first row's is the monitor, the second's the 기본 출력 / 동시 듣기 branch, shown where it can run), and under them what is heard there (내 목소리, 앱 소리, both, plus 재생 중, 대기, 음소거 or 연결됨 (소리 없음); never 무음) with its 음량 N% button. Rows are separated by an inset hairline; under them a 장치 추가… popup lists the other devices (the one picked becomes my voice's device) and 외 N개 counts more devices sounding. Each row has its own port: a voice line lands on the row of each device with 목소리 on, an apps line on the row of the device playing app sound. Under it sit a three-part summary band (112px, fixed: what Discord hears, what my device hears, what a recording holds) and the colour key, then the Windows 장치 grouped lists.

Settings-style pages (앱별 믹서, 녹화 소리) scroll as a whole in one centred reading column at most 960px wide. 녹음실 is three columns: 입력과 출력 and 튠 groups at the left, the 220px ring centred with pitch under it, takes (40px rows) at the right. Page margins are 28px; cards pad 16px by 18px; grouped rows are at least 44px with a 14px inset; row items space 10px.

### Named Rules
**The Nothing Moves Rule.** A state change never moves or resizes layout: tags are one fixed size (76 by 22), switches and push buttons keep their box when focused (the focus border takes the padding's place), the board, its list cards' row slots and the summary band have fixed heights, and long words are cut with the whole sentence as the tooltip.

## Elevation & Depth

Depth is tonal: window, sidebar, card and control are steps on one grey ladder, and cards and groups are outlined by a 1px edge rather than lifted. There is no Mica, acrylic or translucency; the window is opaque grey. Shadows appear in exactly two places: the switch knob's soft shadow and the alert sheet floating over the window.

### Shadow Vocabulary
- **Sheet** (`0 12px 42px rgba(0,0,0,0.59)`): the Mac alert panel dropped under the toolbar, with a 1px white-12% border.
- **Switch knob** (painted: a black 22% disc 0.4px larger than the knob, 0.5px lower): the white knob's contact shadow.

### Named Rules
**The Flat Card Rule.** Cards and grouped lists never carry a shadow; the edge and the tonal step are their depth.

## Shapes

Gently rounded Mac geometry on a strict radius ladder: controls 6px, segment 5px inside a 7px segmented track, menus and popup lists 8px, grouped lists 10px, alert sheet 12px, cards 14px. Switches, tags and slider knobs are full capsules and circles. The one recurring silhouette is the ring: a thick round-capped arc from twelve o'clock clockwise over a 20% track of its own colour, at exactly 14px (3px stroke, status), 44px (6px stroke, a card's level) or 220px (22px stroke, the record control). Connectors are straight runs with 16px rounded corners; code badges are rounded squares (radius 30% of their size).

### Named Rules
**The Three Rings Rule.** A ring is 14, 44 or 220px, never another size (the widget refuses other sizes). Every ring reads the same dB scale: -60 dBFS and below is empty, 0 dBFS is full, linear in dB between; no reading draws nothing.

## Components

### Buttons
- **Shape:** bordered Mac push button, 28px tall, 6px radius (control), 1px control-hover border, 12px side padding, medium 13px label.
- **Default:** the light fill (label background, ink text, semibold); one per sheet, rightmost, pressed by Enter.
- **Role on:** a pressed-in role state (a tune preset running, 재생 중 on a take) is the role colour at 20% fill, 55% border, role-coloured text; a picked-but-idle role is the role border at 75% only.
- **Destructive:** red text on the normal push button (모두 중지, 휴지통으로 보내기); red at 18% fill when engaged.
- **Hover / Focus:** hover steps the grey up; keyboard focus is a 3px focus-blue ring at 55% in place of the border, padding giving back the pixels so the label never moves. A mouse click leaves no focus ring.
- **Disabled:** tertiary text on a dimmed control; a button that is off for a reason says it in its tooltip and accessible description and stays in Tab order.
- **Borderless:** only icon buttons (mute speaker, trash can, help "?") are borderless. Text actions are always bordered push buttons.

### Popup Buttons and Segmented Controls
- **Popup:** the push-button box with an up-down chevron at the right (12px SVG), its list a card-coloured 8px menu with 5px-radius rows.
- **Segmented:** segments joined on one sunken track (ink at 45%, 1px edge, 7px radius); the chosen segment is raised in grey (idle-ring, white semibold text), never a role colour.

### Switches
- **Style:** Apple switch, 38 by 22 track, green on, grey track off, white knob with a soft shadow. A switch that cannot be pressed dims into the ground and its knob turns idle-ring, never white, so it never reads as enabled-off.
- **Behaviour:** it shows the model's state, not the last click: a click runs the action and the knob moves only when the state really changed. The knob slides 150ms, the track colour crossing with it.

### Sliders
- Thin 4px track (track grey) with an 18px white round knob; the part before the knob fills in the slider's role colour, or secondary grey when it names no role.

### Cards / Containers
- **Card:** card fill, 1px edge, 14px radius, 16px by 18px padding. A 소리 길 card holds a code or glyph and title, a switch top-right, a popup, then a 44px ring with its reading. The two list cards (다른 앱, 듣는 장치) hold fixed row slots instead, each row with a 14px ring (see Layout).
- **Grouped list:** Settings-style rows on one 10px card, separators inset 14px from the left, each row a title with an optional secondary line and a control at the right.
- **Summary band:** a grouped list split in three parts by hairlines, each a section label, codes and one sentence, plus a secondary detail.

### Navigation
- **Sidebar:** 보기 section label, then one row per view (line glyph at 1.5px stroke on a 16px grid, 13px name). The current view sits on a rounded grey plate (sidebar-selected) that fades in 150ms and out 100ms; nothing moves. Up and Down walk the rows; Space or Enter opens.
- **Toolbar:** shares the window ground with a separator under it; page title left, window-wide controls right.

### Level Ring (signature)
The Activity-style ring: see Shapes for sizes and scale. Role-coloured over a 20% track of the same hue, grey track with no service. Labelled rings (44, 220) write the reading inside in tabular figures; the accessible name says what it measures, the description the reading. The ring follows its level with an exponential ease, attack time constant 25ms and release 110ms (a rise 95% there in about 75ms, a fall in about 330ms), no overshoot; a deliberate fill (a take starting) sweeps in 350ms cubic ease-out. The 220px record ring is green-tracked while ready, red while recording, dimmed into the ground when it cannot record (its caption says why).

### Connectors
Runs between card ports, behind the cards; lit in their role colour while running, grey dashed while off, each switchable where it is drawn (click, or arrow keys then Space/Enter on the board). A connector whose arrival is level with its source runs straight across; the others leave a card 36px apart (room for a word between them), arrive 24px apart (one port per device row), and turn down or up the gutter each in its own channel 22px apart, corners rounded 16px and nested, so two lines never come closer than 16px and never cross where the cards' order allows. A click takes the nearest line within 8px either side; hovering marks that line (4px lit, 2px idle-ring off), turns the pointer to a hand and shows a tooltip naming the action (JBL Tour Pro 3에서 내 목소리 듣기 끄기, then the line and its state); nothing moves. A connector's word (송출 꺼짐, 동시 듣기) sits on its own line on a window-ground pill, nearest the line's middle where it is clear: off every card, every other word and 9px off every other line, so it never covers a line another click needs; the pill is a target for its line too. A connector draws in along its curve over 360ms when its path turns on and drains over 220ms when it stops (leaving quicker than arriving). The colour key under the board draws small samples of the connectors themselves with their words.

### Sound Codes and Tags
- **Code badge:** a rounded square with its letter: V 내 목소리, C Chrome, M 가상 마이크. Other apps never take a letter (it would read as one of these codes): on 소리 길 they show their own program icon. Tinted with its role at 20% while it runs, white 8% with secondary letter while it waits. The same code names the sound on every view.
- **Status tag:** a 76 by 22 capsule, semibold 12px, tinted 16% with its meaning (role for in service, yellow for check, red for error, white 7% for out), words in the hue lifted toward white for 4.5:1.

### Alert Sheet
A Mac alert dropped under the window's toolbar: card fill, 12px radius, white-12% border, sheet shadow; the kind's symbol at left (info blue, warning yellow, error red), bold title, message, then buttons at the bottom right in macOS order with the default always rightmost and labelled with its action verb (휴지통으로 보내기, 취소). Esc closes with no answer. It arrives in 160ms, fading in as it settles the last 8px into place.

### Motion
Every animation runs on one shared frame clock (16ms frames) that runs only while something moves and stops when all motions settle or their widget is hidden or minimised. With Windows animation effects off, every change is instant: rings jump to the level, connectors appear and vanish, switches snap, sheets are simply there. Easing is cubic ease-out or exponential approach; nothing bounces.

## Do's and Don'ts

### Do:
- **Do** bind every sound to its role colour: voice-green, apps-blue, virtual-orange, listen-purple; reuse V / C / M codes for the same sounds on any new view.
- **Do** draw any level as a ring at 14, 44 or 220px on the one -60 to 0 dBFS scale.
- **Do** draw an off path as a thin grey dashed connector and say it in words.
- **Do** keep every state change inside a fixed box: fixed-size tags, fixed-height bands, focus rings that take the padding's place.
- **Do** use standard Mac controls only: green switches, popup buttons with up-down chevrons, segmented controls with a grey raised selection, bordered push buttons.
- **Do** order sheet buttons as macOS does: default rightmost, every label an action verb.
- **Do** set changing numbers in Pretendard with tabular figures, on the 20 / 13 / 11 ramp.
- **Do** keep motion to the recorded timings (ring τ25ms up / τ110ms down, sweep 350ms, connector 360ms in / 220ms out, switch 150ms, sidebar plate 150 / 100ms, sheet 160ms with 8px settle), all instant when the system turns animation off.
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
