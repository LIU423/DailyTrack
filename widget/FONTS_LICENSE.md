# Third-Party Webfont Licenses

All self-hosted fonts prepared by `scripts/prepare-fonts.mjs` for the DailyTrack PWA widget are distributed under the **SIL Open Font License 1.1 (OFL-1.1)**, and the webfont subset CSS/tooling packages use OFL-1.1 or MIT.

| Role | Font Family | Package & Version | Upstream Repository | License |
|---|---|---|---|---|
| Display numbers & English headings | Newsreader Variable | `@fontsource-variable/newsreader@5.3.0` | `productiontype/Newsreader` | SIL OFL 1.1 |
| Monospace metrics, dates & units | JetBrains Mono Variable | `@fontsource-variable/jetbrains-mono@5.3.0` | `JetBrains/JetBrainsMono` | SIL OFL 1.1 |
| Simplified Chinese display & prose | LXGW WenKai / LXGW WenKai Screen | `lxgw-wenkai-webfont@1.7.0`, `lxgw-wenkai-screen-webfont@1.7.0` | `lxgw/LxgwWenKai` | SIL OFL 1.1 |
| Traditional Chinese display & prose | LXGW WenKai TC | `lxgw-wenkai-tc-webfont@1.2.0` | `lxgw/LxgwWenKaiTC` | SIL OFL 1.1 |
| Japanese display & prose | Klee One | `@fontsource/klee-one@5.3.1` | `fontworks-fonts/Klee` | SIL OFL 1.1 |

Generated binaries and per-locale `unicode-range` `.woff2` slices under `widget/public/fonts/` are gitignored and downloaded reproducibly via `npm run prepare-fonts` (or `node widget/scripts/prepare-fonts.mjs`).
