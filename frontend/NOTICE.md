# 第三方组件参照与许可说明（NOTICE）

本项目前端 1.1.0「柔光胶囊」视觉与微交互风格，参照了 [LeiBox](https://leibox.pantoria.cn) 实时组件库中的以下组件设计，并在 `src/components/leibox/` 下以纯 Vue 3 + CSS 独立改造实现。项目不引入 React、GSAP 等额外运行时依赖，未使用任何许可不明的图片、头像、图标或内嵌字体（沿用系统字体与 Element Plus 图标），运行时不发起任何外部网络请求。

| 本项目组件 | 参照 LeiBox 组件 | 来源与设计参考 | 许可与署名说明 |
|---|---|---|---|
| `src/components/leibox/SegmentedPill.vue` | `glass-tab-menu`（玻璃标签栏展开菜单） | https://leibox.pantoria.cn/docs/animations/glass-tab-menu · 设计参考：`solutionb` (https://x.com/SolutionB2u/status/2113575003341881728/video/1) | 保留 LeiBox 来源声明与设计参考署名；独立 Vue 3 实现，仅用于胶囊底滑动选中块。 |
| `src/components/leibox/FluidTooltip.vue` | `fluid-tooltip`（流体提示气泡） | https://leibox.pantoria.cn/docs/animations/fluid-tooltip | 保留 LeiBox 来源声明；纯 Vue 3 + CSS 独立实现，用于 64px 紧凑导航的墨黑胶囊提示。 |
| `src/components/ImportSubscriptionsDrawer.vue`、`src/views/SettingsView.vue`（Cookie 列表） | `share-invite`（分享邀请面板） | https://leibox.pantoria.cn/docs/components/share-invite · 设计参考：`sucodee` (https://x.com/sucodeee/status/2111061993599713612/video/1) | 保留 LeiBox 来源声明与设计参考署名；改造为胶囊输入行、成员式列表行与底部并排操作。 |
| `src/components/leibox/FloatingBar.vue` | `bouncy-access`（访问申请展开） | https://leibox.pantoria.cn/docs/animations/bouncy-access | 保留 LeiBox 来源声明；纯 Vue 3 + CSS 独立实现，用于深色悬浮胶囊批量条与保存条的弹性出现。 |
| `src/components/leibox/MetaPill.vue` | `stacked-metadata`（标签叠放展开） | https://leibox.pantoria.cn/docs/animations/stacked-metadata · 设计参考：`Gabriel` (https://x.com/gabriell_lab/status/2117611847805272267/video/1) | 保留 LeiBox 来源声明与 Gabriel 设计参考署名；独立实现灰色小胶囊标签（不叠放遮挡，直接可见）。 |
| `src/components/leibox/ActionFeedbackButton.vue` | `otp-verification`（验证码输入验证） | https://leibox.pantoria.cn/docs/components/otp-verification · 设计参考：`sucodee` (https://x.com/bestsaasdesigns/status/2111020282551132539/video/1) | 保留 LeiBox 来源声明与设计参考署名；改造为登录与修改密码按钮内的等待 / 成功 / 失败反馈。 |
| `src/components/leibox/DotMatrixLoader.vue` | `ai-generating`（点阵加载） | https://leibox.pantoria.cn/docs/animations/ai-generating | 保留 LeiBox 来源声明；独立实现克制点阵呼吸占位，通过 IntersectionObserver 与 `prefers-reduced-motion` 控制仅在可见时运行。 |
| `src/components/leibox/BorderBeamCard.vue` | `border-beam`（流光描边） | https://leibox.pantoria.cn/docs/animations/border-beam · 上游参考：`Jakub Antalik · Libraries.dev` (https://github.com/Jakubantalik/Libraries.dev/tree/main/packages/border-beam) | MIT License · Copyright (c) 2026 Jakub Antalik；本仓库以纯 CSS 实现单色流光描边，未引入 React 依赖。 |

## 其他开源依赖
- Vue 3、Vue Router、Element Plus、`@element-plus/icons-vue`（均遵循 MIT 许可，见 `package.json`）。
